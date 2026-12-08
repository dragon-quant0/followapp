"""JPush (极光推送) REST v3 client: system notifications while the app is closed.

Every app registers the JPush alias "u<user id>"; the server pushes to the
aliases of entitled users.  Without credentials the client is a no-op.
"""

import logging

import httpx

logger = logging.getLogger("followapp.push")

JPUSH_URL = "https://api.jpush.cn/v3/push"
MAX_ALIASES_PER_PUSH = 1000
MAX_TTL_SECONDS = 10 * 86400


def alias_for(user_id):
    return "u%d" % user_id


class JPushClient:
    def __init__(self, app_key, master_secret, apns_production=False, http=None):
        self.enabled = bool(app_key and master_secret)
        self.apns_production = apns_production
        self._auth = (app_key, master_secret)
        self._http = http or httpx.Client(timeout=10)

    def notify(self, user_ids, title, body, extras, ttl_seconds=86400):
        """Returns the number of push requests JPush accepted.

        ttl_seconds: how long JPush keeps the message for a device that is offline.
        """
        if not self.enabled or not user_ids:
            return 0
        ttl_seconds = max(60, min(int(ttl_seconds), MAX_TTL_SECONDS))
        aliases = [alias_for(user_id) for user_id in sorted(set(user_ids))]
        accepted = 0
        for start in range(0, len(aliases), MAX_ALIASES_PER_PUSH):
            payload = {
                "platform": "all",
                "audience": {"alias": aliases[start:start + MAX_ALIASES_PER_PUSH]},
                "notification": {
                    "android": {"alert": body, "title": title, "extras": extras},
                    "ios": {"alert": {"title": title, "body": body}, "sound": "default",
                            "extras": extras},
                },
                # 1: a system message. Sent as operational messages, the vendor channels
                # would cap tickets at a few a day per phone (docs/delivery.md).
                "options": {"apns_production": self.apns_production,
                            "time_to_live": ttl_seconds, "classification": 1},
            }
            try:
                response = self._http.post(JPUSH_URL, json=payload, auth=self._auth)
            except httpx.HTTPError as exc:
                logger.warning("JPush request failed: %s", exc)
                continue
            if response.status_code == 200:
                accepted += 1
            else:
                # 1011 "cannot find user by this audience" just means nobody
                # with these aliases has installed the app yet.
                logger.warning("JPush rejected the push: %s %s", response.status_code,
                               response.text[:300])
        return accepted
