"""JPush (极光推送) REST v3 client: system notifications while the app is closed.

The server pushes to the JPush registration ids of the bound devices that are
not on screen (followapp/server/context.py), so an unbound phone, or one an
account moved away from, gets nothing more. Without credentials the client is
a no-op.

The free plan has no fixed quota for these pushes (2 million a day shared by
all its apps) but a shared, changing rate limit: over it JPush answers 429
with code 2002. The client retries then, and keeps the last result and the
rate-limit headers for the admin console (status()).
"""

import logging
import time
from datetime import datetime, timezone

import httpx

logger = logging.getLogger("followapp.push")

JPUSH_URL = "https://api.jpush.cn/v3/push"
MAX_IDS_PER_PUSH = 1000
MAX_TTL_SECONDS = 10 * 86400
RETRIES = 2


def alias_for(user_id):
    return "u%d" % user_id


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class JPushClient:
    def __init__(self, app_key, master_secret, apns_production=False, http=None, sleep=time.sleep):
        self.enabled = bool(app_key and master_secret)
        self.apns_production = apns_production
        self._auth = (app_key, master_secret)
        self._http = http or httpx.Client(timeout=10)
        self._sleep = sleep
        self.last_ok, self.last_error, self.rate_limit = None, None, None

    def status(self):
        return {"enabled": self.enabled, "last_ok": self.last_ok, "last_error": self.last_error,
                "rate_limit": self.rate_limit}

    def _record(self, response):
        headers = response.headers
        if "X-Rate-Limit-Limit" in headers:
            self.rate_limit = {key: int(headers.get("X-Rate-Limit-" + key.capitalize(), 0))
                               for key in ("limit", "remaining", "reset")}
        if response.status_code == 200:
            self.last_ok = _now()
            return
        try:
            error = response.json().get("error", {})
        except ValueError:
            error = {}
        self.last_error = {"at": _now(), "status": response.status_code,
                           "code": error.get("code"), "message": error.get("message", response.text[:200])}
        # 1011 "cannot find user by this audience": the registration ids are gone (app removed)
        logger.warning("JPush rejected the push: %s %s", response.status_code, response.text[:300])

    def notify(self, registration_ids, title, body, extras, ttl_seconds=86400):
        """Returns the number of push requests JPush accepted.

        ttl_seconds: how long JPush keeps the message for a device that is offline.
        """
        ids = sorted(set(filter(None, registration_ids)))
        if not self.enabled or not ids:
            return 0
        ttl_seconds = max(60, min(int(ttl_seconds), MAX_TTL_SECONDS))
        accepted = 0
        for start in range(0, len(ids), MAX_IDS_PER_PUSH):
            payload = {
                "platform": "all",
                "audience": {"registration_id": ids[start:start + MAX_IDS_PER_PUSH]},
                "notification": {
                    "android": {"alert": body, "title": title, "extras": extras},
                    "ios": {"alert": {"title": title, "body": body}, "sound": "default",
                            "extras": extras},
                },
                # 1: a system message. Sent as operational messages, the vendor channels
                # would cap tickets at a few a day per phone (docs/11_delivery.md).
                "options": {"apns_production": self.apns_production,
                            "time_to_live": ttl_seconds, "classification": 1},
            }
            for attempt in range(RETRIES + 1):
                try:
                    response = self._http.post(JPUSH_URL, json=payload, auth=self._auth)
                except httpx.HTTPError as exc:
                    self.last_error = {"at": _now(), "status": None, "code": None, "message": str(exc)}
                    logger.warning("JPush request failed: %s", exc)
                    break
                self._record(response)
                if response.status_code == 429 and attempt < RETRIES:
                    self._sleep(min(max((self.rate_limit or {}).get("reset", 1), 1), 10))
                    continue
                accepted += response.status_code == 200
                break
        return accepted
