"""Aliyun OpenAPI calls (RPC style) signed with ACS3-HMAC-SHA256.

The server sends SMS codes through Aliyun's 号码认证服务 with the key of a RAM
sub-user that may only call dypns:SendSmsVerifyCode (deploy/cloud/infra.py
sms up makes it), never with the account's own key.
"""

import hashlib
import hmac
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import quote

import httpx

ALGORITHM = "ACS3-HMAC-SHA256"
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()


class AliyunError(Exception):
    def __init__(self, code, message, request_id=""):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.request_id = request_id


def _encode(text):
    return quote(str(text), safe="-_.~")


def canonical_query(params):
    return "&".join("%s=%s" % (_encode(k), _encode(v)) for k, v in sorted(params.items()))


def sign(key_id, key_secret, method, host, query, headers):
    """The Authorization header; headers are the x-acs-* ones, without host."""
    signed = dict((k.lower(), str(v).strip()) for k, v in headers.items())
    signed["host"] = host
    names = sorted(signed)
    canonical = "\n".join([
        method, "/", query, "".join("%s:%s\n" % (n, signed[n]) for n in names), ";".join(names),
        signed.get("x-acs-content-sha256", EMPTY_SHA256)])
    to_sign = "%s\n%s" % (ALGORITHM, hashlib.sha256(canonical.encode()).hexdigest())
    signature = hmac.new(key_secret.encode(), to_sign.encode(), hashlib.sha256).hexdigest()
    return "%s Credential=%s,SignedHeaders=%s,Signature=%s" % (
        ALGORITHM, key_id, ";".join(names), signature)


class Aliyun:
    def __init__(self, key_id, key_secret, token="", http=None, clock=time.time,
                 nonce=lambda: uuid.uuid4().hex):
        self.enabled = bool(key_id and key_secret)
        self._id, self._secret, self._token = key_id, key_secret, token
        self._http = http or httpx.Client(timeout=10)
        self._clock, self._nonce = clock, nonce

    def call(self, host, version, action, params):
        """POST with the parameters in the query string; the JSON answer."""
        query = canonical_query(params)
        headers = {
            "x-acs-action": action, "x-acs-version": version,
            "x-acs-date": datetime.fromtimestamp(self._clock(), timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"),
            "x-acs-signature-nonce": self._nonce(), "x-acs-content-sha256": EMPTY_SHA256,
        }
        if self._token:
            headers["x-acs-security-token"] = self._token
        headers["Authorization"] = sign(self._id, self._secret, "POST", host, query, headers)
        try:
            response = self._http.post("https://%s/?%s" % (host, query), headers=headers)
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise AliyunError("Network", str(exc))
        if response.status_code != 200:
            raise AliyunError(body.get("Code", str(response.status_code)), body.get("Message", ""),
                              body.get("RequestId", ""))
        return body
