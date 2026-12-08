"""Encryption of the members' contact details in the database.

Phone numbers, emails, addresses and the partners' contacts are stored as
AES-256-GCM ciphertext under FOLLOWAPP_DATA_KEY, a random nonce per value and
"table.column" as associated data (a value cannot be moved to another column).
Lookups and uniqueness use an HMAC-SHA256 index of the normalized value, not
the value. A copy of the database or of a decrypted backup shows neither.
"""

import base64
import hashlib
import hmac
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

PREFIX = "enc1:"


class FieldKeyError(Exception):
    """A value was encrypted under another FOLLOWAPP_DATA_KEY."""


def _derive(key, info):
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(key)


class FieldCrypto:
    def __init__(self, key):
        if len(key) != 32:
            raise ValueError("FOLLOWAPP_DATA_KEY must be 32 bytes")
        self._aead = AESGCM(_derive(key, b"followapp fields v1"))
        self._index_key = _derive(key, b"followapp index v1")

    def seal(self, value, where):
        if value is None or value == "" or str(value).startswith(PREFIX):
            return value
        nonce = os.urandom(12)
        sealed = self._aead.encrypt(nonce, str(value).encode(), where.encode())
        return PREFIX + base64.b64encode(nonce + sealed).decode()

    def open(self, value, where):
        """The value; one stored before encryption (no prefix) passes through."""
        if not value or not str(value).startswith(PREFIX):
            return value
        raw = base64.b64decode(value[len(PREFIX):])
        try:
            return self._aead.decrypt(raw[:12], raw[12:], where.encode()).decode()
        except InvalidTag:
            raise FieldKeyError("%s was encrypted under another FOLLOWAPP_DATA_KEY" % where)

    def index(self, kind, value):
        if value is None or value == "":
            return None
        return hmac.new(self._index_key, ("%s|%s" % (kind, value)).encode(), hashlib.sha256).hexdigest()


def mask(key, value):
    """A contact detail as the audit trail and the logs show it."""
    if not value:
        return value
    text = str(value)
    if key == "email" or "@" in text:
        name, _, domain = text.partition("@")
        return "%s***@%s" % (name[:1], domain)
    if key in ("phone", "account") and len(text) >= 7:
        return "%s****%s" % (text[:3], text[-4:])
    return "***"


SENSITIVE = ("phone", "email", "address", "contact", "account")


def mask_detail(detail):
    if isinstance(detail, dict):
        return {key: mask(key, value) if key in SENSITIVE else mask_detail(value)
                for key, value in detail.items()}
    if isinstance(detail, list):
        return [mask_detail(item) for item in detail]
    return detail
