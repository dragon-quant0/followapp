"""What the API's route modules share: the settings, the store and the services,
the clock, the rows turned into API shapes, and the hooks every write calls
(snapshot, announcement). Route modules hold no state of their own."""

import hashlib
import json
import logging
import os
import tempfile
from collections import defaultdict, deque
from datetime import date, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from followapp import schemas
from followapp.accounts import AccountError, parse_account
from followapp.memberships import TIERS
from followapp.positions import replay

logger = logging.getLogger("followapp.server")


def hash_key(key):
    return hashlib.sha256(key.encode()).hexdigest()


def client_ip(request):
    return request.client.host if request.client else ""


class Context:
    def __init__(self, settings, store, push, market, senders, hub, clock, backup, statements,
                 web_push):
        self.settings, self.store, self.push, self.market = settings, store, push, market
        self.web_push = web_push
        self.senders, self.hub, self.clock, self.backup = senders, hub, clock, backup
        self.statements = statements
        self.tz = ZoneInfo(settings.timezone)
        self.ttl_seconds = settings.token_ttl_days * 86400
        # in-memory windows of failed logins (by account) and code / registration requests (by IP)
        self.login_failures = defaultdict(deque)
        self.code_ips = defaultdict(deque)
        self.register_ips = defaultdict(deque)

    # ---- time ----
    def today(self):
        return self.clock().astimezone(self.tz).date()

    def day_of(self, moment):
        return moment.astimezone(self.tz).date()

    def now_iso(self):
        return self.clock().astimezone(timezone.utc).isoformat(timespec="seconds")

    def within_limit(self, buckets, key, limit, window_seconds):
        """Counts one event for key; False when it is over limit in the window."""
        events, now = buckets[key], self.clock().timestamp()
        while events and now - events[0] > window_seconds:
            events.popleft()
        if len(events) >= limit:
            return False
        events.append(now)
        return True

    # ---- members ----
    def is_entitled(self, user):
        if user["status"] != "active":
            return False
        return user["paid_until"] is None or date.fromisoformat(user["paid_until"]) >= self.today()

    def entitled_user_ids(self):
        return [user["id"] for user in self.store.list_users() if self.is_entitled(user)]

    def account_of(self, text):
        try:
            return parse_account(text)
        except AccountError as exc:
            raise HTTPException(422, {"code": "account_invalid", "message": str(exc)})

    def require_user(self, user_id):
        user = self.store.get_user(user_id)
        if user is None:
            raise HTTPException(404, "user not found")
        return user

    def positions(self):
        return replay(self.store.trade_signals())

    # ---- API shapes ----
    def member_fields(self, user):
        return dict(id=user["id"], phone=user["phone"], email=user["email"], name=user["name"],
                    tier=user["tier"], tier_label=TIERS[user["tier"]].label,
                    status=user["status"], paid_until=user["paid_until"],
                    lifetime=user["paid_until"] is None, entitled=self.is_entitled(user),
                    device_limit=user["device_limit"], created_at=user["created_at"],
                    updated_at=user["updated_at"])

    def member_out(self, user):
        return schemas.MemberOut(**self.member_fields(user))

    def user_out(self, user):
        return schemas.UserOut(**self.member_fields(user), reseller=TIERS[user["tier"]].reseller,
                               address=user["address"], note=user["note"],
                               referred_by=user["referred_by"], onboarded_on=user["onboarded_on"],
                               registered_via=user["registered_via"])

    @staticmethod
    def signal_out(signal):
        return schemas.SignalOut(**dict(signal, retracted=bool(signal["retracted"])))

    @staticmethod
    def quote_out(quote):
        return schemas.QuoteOut(code=quote.code, name=quote.name, price=quote.price,
                                prev_close=quote.prev_close, change_pct=quote.change_pct,
                                time=quote.time)

    def notify_browsers(self, user_ids, title, body, signal_id, ttl_seconds):
        for user_id, device_id in self.web_push.notify(self.store.web_push_subscriptions(user_ids),
                                                       title, body, signal_id, ttl_seconds):
            self.store.set_web_push(user_id, device_id, None)

    # ---- hooks every write calls ----
    def save_snapshot(self):
        if self.backup is not None:
            self.backup.notify()
        directory = self.settings.snapshot_dir
        if not directory:
            return
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(self.store.export_snapshot(), handle, ensure_ascii=False)
        os.replace(tmp, os.path.join(directory, "latest.json"))

    async def announce(self, message, background, title, body, signal_id, kind, ttl_seconds):
        """A new ticket to every entitled member: live over the WebSocket, and a push."""
        user_ids = self.entitled_user_ids()
        delivered = await self.hub.broadcast(user_ids, message)
        background.add_task(self.push.notify, user_ids, title, body,
                            {"signal_id": signal_id, "type": kind}, ttl_seconds)
        if self.web_push.enabled:
            background.add_task(self.notify_browsers, user_ids, title, body, signal_id, ttl_seconds)
        logger.info("%s %s delivered live to %d of %d entitled users", kind, signal_id,
                    delivered, len(user_ids))
