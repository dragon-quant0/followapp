"""Tencent Cloud API 3.0 calls signed with TC3-HMAC-SHA256.

The server calls SES (verification emails) and SMS with the key of a CAM
sub-user that may only send (deploy/cloud/infra.py storage up makes it),
never with the account's own key.
"""

import hashlib
import hmac
import json
import time
from datetime import datetime, timezone

import httpx

ALGORITHM = "TC3-HMAC-SHA256"
SIGNED_HEADERS = "content-type;host;x-tc-action"
CONTENT_TYPE = "application/json; charset=utf-8"


class TencentError(Exception):
    def __init__(self, code, message, request_id=""):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.request_id = request_id


def _hmac(key, text):
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def sign(secret_id, secret_key, service, host, action, payload, timestamp):
    """The Authorization header of a POST with a JSON body."""
    day = datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d")
    canonical = "\n".join([
        "POST", "/", "",
        "content-type:%s\nhost:%s\nx-tc-action:%s\n" % (CONTENT_TYPE, host, action.lower()),
        SIGNED_HEADERS, hashlib.sha256(payload.encode()).hexdigest()])
    scope = "%s/%s/tc3_request" % (day, service)
    to_sign = "\n".join([ALGORITHM, str(timestamp), scope,
                         hashlib.sha256(canonical.encode()).hexdigest()])
    key = _hmac(_hmac(_hmac(("TC3" + secret_key).encode(), day), service), "tc3_request")
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    return "%s Credential=%s/%s, SignedHeaders=%s, Signature=%s" % (
        ALGORITHM, secret_id, scope, SIGNED_HEADERS, signature)


class TencentCloud:
    def __init__(self, secret_id, secret_key, token="", http=None, clock=time.time):
        self.enabled = bool(secret_id and secret_key)
        self._id, self._key, self._token = secret_id, secret_key, token
        self._http = http or httpx.Client(timeout=10)
        self._clock = clock

    def call(self, service, version, action, params, region=""):
        host = "%s.tencentcloudapi.com" % service
        payload = json.dumps(params, ensure_ascii=False, separators=(",", ":"))
        timestamp = int(self._clock())
        headers = {
            "Authorization": sign(self._id, self._key, service, host, action, payload, timestamp),
            "Content-Type": CONTENT_TYPE, "Host": host, "X-TC-Action": action,
            "X-TC-Timestamp": str(timestamp), "X-TC-Version": version,
        }
        if region:
            headers["X-TC-Region"] = region
        if self._token:
            headers["X-TC-Token"] = self._token
        try:
            response = self._http.post("https://%s/" % host, content=payload.encode(),
                                       headers=headers)
            body = response.json()["Response"]
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise TencentError("Network", str(exc))
        if "Error" in body:
            raise TencentError(body["Error"].get("Code", ""), body["Error"].get("Message", ""),
                               body.get("RequestId", ""))
        return body
