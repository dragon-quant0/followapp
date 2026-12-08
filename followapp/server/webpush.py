"""Web Push (RFC 8030) for the web app: the server identifies itself with VAPID
(RFC 8292, an ES256 JWT) and encrypts every message for the browser that
subscribed (RFC 8291, aes128gcm), so the push service (Apple's for an iPhone,
Google's, Mozilla's, Microsoft's) carries it without reading it.

Messages use the declarative format (iOS 18.4+ shows them without the service
worker; mobile/public/sw.js shows them elsewhere)."""

import base64
import json
import logging
import os
import struct
import time
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

logger = logging.getLogger("followapp.webpush")

RECORD_SIZE = 4096
# the push services browsers subscribe with; a subscription elsewhere is refused,
# so a member cannot make the server send requests to any address
PUSH_HOSTS = ("push.apple.com", "fcm.googleapis.com", "updates.push.services.mozilla.com",
              "notify.windows.com")


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64url(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def push_service_endpoint(url):
    parts = urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)


def _hkdf(salt, ikm, info, length):
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def _public_bytes(key):
    return key.public_key().public_bytes(serialization.Encoding.X962,
                                         serialization.PublicFormat.UncompressedPoint)


def encrypt(payload, p256dh, auth, salt=None, private_key=None):
    """The aes128gcm body of payload for the browser's key p256dh and secret auth."""
    browser_key = unb64url(p256dh)
    secret = unb64url(auth)
    private_key = private_key or ec.generate_private_key(ec.SECP256R1())
    server_key = _public_bytes(private_key)
    shared = private_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), browser_key))
    ikm = _hkdf(secret, shared, b"WebPush: info\x00" + browser_key + server_key, 32)
    salt = salt or os.urandom(16)
    key = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    record = AESGCM(key).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!IB", RECORD_SIZE, len(server_key)) + server_key + record


class Vapid:
    """The server's VAPID key: an EC P-256 private key in DER (base64) and a contact."""

    def __init__(self, der_base64, subject):
        self.key = serialization.load_der_private_key(base64.b64decode(der_base64), None)
        self.subject = subject
        self.public_key = b64url(_public_bytes(self.key))

    def authorization(self, endpoint, now=None):
        parts = urlsplit(endpoint)
        claims = {"aud": "%s://%s" % (parts.scheme, parts.netloc),
                  "exp": int(now or time.time()) + 12 * 3600, "sub": self.subject}
        signing_input = "%s.%s" % (
            b64url(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode()),
            b64url(json.dumps(claims, separators=(",", ":")).encode()))
        r, s = decode_dss_signature(self.key.sign(signing_input.encode(), ec.ECDSA(hashes.SHA256())))
        signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
        return "vapid t=%s.%s, k=%s" % (signing_input, b64url(signature), self.public_key)


def message(title, body, url, tag):
    return {"web_push": 8030, "notification": {"title": title, "body": body, "navigate": url,
                                               "tag": tag, "silent": False}}


class WebPushClient:
    def __init__(self, vapid=None, http=None):
        self.vapid = vapid
        self.enabled = vapid is not None
        self._http = http or httpx.Client(timeout=10)

    def notify(self, subscriptions, title, body, signal_id, ttl_seconds):
        """subscriptions: (user id, device id, {endpoint, p256dh, auth, origin}). Returns the
        (user id, device id) whose subscription the push service says is gone."""
        if not self.enabled:
            return []
        gone, sent = [], 0
        for user_id, device_id, sub in subscriptions:
            url = "%s/?signal=%d" % (sub.get("origin", "").rstrip("/"), signal_id)
            content = json.dumps(message(title, body, url, "signal-%d" % signal_id),
                                 ensure_ascii=False).encode()
            try:
                response = self._http.post(sub["endpoint"], content=encrypt(
                    content, sub["p256dh"], sub["auth"]), headers={
                    "Authorization": self.vapid.authorization(sub["endpoint"]),
                    "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                    "TTL": str(int(ttl_seconds)), "Urgency": "high"})
            except httpx.HTTPError as exc:
                logger.warning("web push to user %s failed: %s", user_id, exc)
                continue
            if response.status_code in (404, 410):
                gone.append((user_id, device_id))
            elif response.status_code >= 300:
                logger.warning("web push to user %s: %s %s", user_id, response.status_code,
                               response.text[:200])
            else:
                sent += 1
        logger.info("signal %s sent as web push to %d of %d browsers", signal_id, sent,
                    len(subscriptions))
        return gone
