"""Password hashing and signed user tokens (standard library only)."""

import base64
import hashlib
import hmac
import json
import os
import time

_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}


def hash_password(password):
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return "scrypt$%s$%s" % (salt.hex(), digest.hex())


# what an account without a password (or an unknown one) is checked against: as slow as a real
# check, and nothing matches it
UNKNOWN_HASH = hash_password(os.urandom(16).hex())


def verify_password(password, stored):
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), dklen=32, **_SCRYPT)
    return hmac.compare_digest(digest.hex(), digest_hex)


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue_token(secret, user_id, token_version, device_id, session, now=None):
    """session: the binding's secret of this login (store.bind_device); a later login on the
    device replaces it, and this token ends."""
    fields = {"u": user_id, "v": token_version, "d": device_id, "s": session,
              "t": int(now if now is not None else time.time())}
    payload = _b64(json.dumps(fields).encode())
    signature = _b64(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())
    return "%s.%s" % (payload, signature)


def read_token(secret, token, ttl_seconds, now=None):
    """Returns (user_id, token_version, device_id, session) or None when invalid or expired."""
    try:
        payload, signature = token.split(".")
    except (AttributeError, ValueError):
        return None
    expected = _b64(hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(expected, signature):
        return None
    try:
        data = json.loads(_unb64(payload))
    except ValueError:
        return None
    issued = data.get("t", 0)
    if (now if now is not None else time.time()) - issued > ttl_seconds:
        return None
    return data.get("u"), data.get("v"), data.get("d"), data.get("s", "")
