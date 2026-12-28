import base64
import json

import http_ece
import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from conftest import DATA_KEY_B64, SECRET
from followapp.server.config import Settings
from followapp.server.webpush import (Vapid, WebPushClient, b64url, encrypt, push_service_endpoint,
                                      unb64url)
from test_server import add_user, bearer, token_of, trade

APPLE = "https://web.push.apple.com/QGuQyavXutnMm"


def vapid_der():
    key = ec.generate_private_key(ec.SECP256R1())
    return base64.b64encode(key.private_bytes(serialization.Encoding.DER,
                                              serialization.PrivateFormat.TraditionalOpenSSL,
                                              serialization.NoEncryption())).decode()


class Browser:
    """A subscribing browser: its key pair and auth secret."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = b"0123456789abcdef"
        self.p256dh = b64url(self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))

    def decrypt(self, body):
        return http_ece.decrypt(body, private_key=self.key, auth_secret=self.auth, version="aes128gcm")


def test_the_payload_decrypts_with_an_independent_rfc8291_implementation():
    browser = Browser()
    body = encrypt("跟仓 贵州茅台".encode(), browser.p256dh, b64url(browser.auth))
    assert body[16:20] == (4096).to_bytes(4, "big") and body[20] == 65
    assert browser.decrypt(body).decode() == "跟仓 贵州茅台"
    assert encrypt(b"x", browser.p256dh, b64url(browser.auth)) != encrypt(b"x", browser.p256dh,
                                                                         b64url(browser.auth))


def test_the_vapid_token_is_signed_for_the_push_service():
    vapid = Vapid(vapid_der(), "mailto:noreply@dragon-quant0.site")
    header = vapid.authorization(APPLE + "/x", now=1767225600)
    token, key = header.removeprefix("vapid t=").split(", k=")
    assert key == vapid.public_key
    head, claims, signature = token.split(".")
    assert json.loads(unb64url(claims)) == {"aud": "https://web.push.apple.com", "exp": 1767268800,
                                            "sub": "mailto:noreply@dragon-quant0.site"}
    raw = unb64url(signature)
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64url(key))
    public.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
                  ("%s.%s" % (head, claims)).encode(), ec.ECDSA(hashes.SHA256()))


def test_only_the_push_services_are_endpoints():
    for good in (APPLE, "https://fcm.googleapis.com/fcm/send/abc",
                 "https://updates.push.services.mozilla.com/wpush/v2/x",
                 "https://wns2-sg2p.notify.windows.com/w/?token=x"):
        assert push_service_endpoint(good), good
    for bad in ("http://web.push.apple.com/x", "https://127.0.0.1/x", "https://example.com/push",
                "https://push.apple.com.evil.example/x", "https://localhost:8800/admin/users"):
        assert not push_service_endpoint(bad), bad


class PushService:
    def __init__(self, status=201):
        self.requests, self.status = [], status

    def handler(self, request):
        self.requests.append(request)
        return httpx.Response(self.status)


def subscribe(server, token, browser, endpoint=APPLE):
    return server.put("/api/web-push", headers=bearer(token), json={
        "endpoint": endpoint, "keys": {"p256dh": browser.p256dh, "auth": b64url(browser.auth)},
        "origin": "https://test-api.dragon-quant0.site"})


def test_a_ticket_reaches_the_subscribed_browsers(make_server, admin_headers):
    der = vapid_der()
    server = make_server(vapid_key=der, vapid_subject="mailto:noreply@dragon-quant0.site")
    service = PushService()
    server.app.state.ctx.web_push = WebPushClient(Vapid(der, "mailto:noreply@dragon-quant0.site"),
                                                  http=httpx.Client(transport=httpx.MockTransport(service.handler)))
    assert server.get("/api/config").json()["vapid_public_key"] == Vapid(der, "mailto:x@y").public_key
    user = add_user(server, admin_headers)["user"]
    token = token_of(server)
    browser = Browser()
    refused = subscribe(server, token, browser, "https://127.0.0.1:8800/admin/users")
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "not_a_push_service"
    assert subscribe(server, token, browser).json() == {"ok": True}
    signal = trade(server, admin_headers).json()["signal"]
    request = service.requests[0]
    assert str(request.url) == APPLE
    assert request.headers["content-encoding"] == "aes128gcm" and request.headers["urgency"] == "high"
    assert request.headers["authorization"].startswith("vapid t=")
    message = json.loads(browser.decrypt(request.content))
    assert message["web_push"] == 8030
    assert message["notification"]["navigate"] == "https://test-api.dragon-quant0.site/?signal=%d" % signal["id"]
    devices = server.get("/admin/users/%d/devices" % user["id"], headers=admin_headers).json()
    assert devices[0]["push_registered"] is True
    service.status = 410
    trade(server, admin_headers, "add", 30)
    assert server.app.state.store.web_push_subscriptions([user["id"]]) == []
    assert server.delete("/api/web-push", headers=bearer(token)).json() == {"ok": True}


def test_the_vapid_settings_are_checked():
    base = dict(secret=SECRET, data_key=DATA_KEY_B64)
    Settings(vapid_key=vapid_der(), vapid_subject="mailto:a@b.c", **base).validate()
    with pytest.raises(ValueError, match="VAPID_SUBJECT"):
        Settings(vapid_key=vapid_der(), vapid_subject="a@b.c", **base).validate()
    with pytest.raises(ValueError, match="VAPID_KEY"):
        Settings(vapid_key="bm90IGEga2V5", vapid_subject="mailto:a@b.c", **base).validate()
