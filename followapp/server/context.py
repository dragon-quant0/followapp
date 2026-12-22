"""What the API's route modules share: the settings, the store and the services,
the clock, the rows turned into API shapes, and the hooks every write calls
(snapshot, announcement). Route modules hold no state of their own."""

import hashlib
import json
import logging
import os
import tempfile
import threading
from collections import defaultdict, deque
from datetime import date, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from followapp import schemas
from followapp.accounts import AccountError, parse_account
from followapp.bands import DEFAULT_BAND, band_seats
from followapp.memberships import TIERS
from followapp.plans import DEFAULT_SETTINGS, tier_seats
from followapp.positions import replay

logger = logging.getLogger("followapp.server")

# how codes reach an account of each kind (followapp/accounts.py parse_account)
CHANNELS = {"phone": "sms", "email": "email"}
# the settings entry (in the snapshots, changes audited) that lists the paused strategies
PAUSED_STRATEGIES = "paused_strategies"
# an approved application not registered within this many days holds no seat any more
APPROVAL_DAYS = 14
# a limiter's table past this many keys drops those with no event left in its window
TRIM_KEYS = 10000


def trim(buckets, since):
    """Drops the keys of buckets whose last event is before since (a timestamp)."""
    for key in [key for key, events in buckets.items() if not events or events[-1] < since]:
        del buckets[key]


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
        self.login_ips = defaultdict(deque)
        self.code_ips = defaultdict(deque)
        self.register_ips = defaultdict(deque)
        self.application_ips = defaultdict(deque)
        self._snapshot_lock, self._snapshot_timer = threading.Lock(), None

    def paused_strategies(self):
        """The strategies the admin paused (routes/strategies.py): their tickets are refused."""
        return set(self.store.get_settings().get(PAUSED_STRATEGIES, []))

    # ---- capital bands ----
    def require_band(self, key, new_member=False):
        """The band, or 422; new_member: one the admin still offers (enabled)."""
        band = self.store.get_band(key)
        if band is None or (new_member and not band["enabled"]):
            raise HTTPException(422, {"code": "band_invalid", "band": key})
        return band

    def band_seats(self):
        """{band: its seats}: the members it holds now (active, paid up, not blacklisted) and
        the applications approved in the last APPROVAL_DAYS and not registered yet, against its
        capacity."""
        blocked = self.store.blocked_user_ids()
        taken = defaultdict(int)
        for user in self.store.list_users():
            if self.is_paid(user) and user["id"] not in blocked:
                taken[user["band"]] += 1
        since = (self.clock() - timedelta(days=APPROVAL_DAYS)).astimezone(timezone.utc).isoformat(timespec="seconds")
        for application in self.store.list_applications("approved", limit=100000):
            if (application["decided_at"] or "") >= since:
                taken[application["band"] or DEFAULT_BAND] += 1
        return {band["key"]: band_seats(band["capacity"], taken[band["key"]]) for band in self.store.list_bands()}

    def require_seat(self, band, user=None):
        """409 band_full when the band has no seat left for a member moving in (user: one who
        holds a seat in it already never needs another)."""
        if user is not None and user["band"] == band and self.is_paid(user):
            return
        if self.band_seats()[band]["left"] == 0:
            raise HTTPException(409, {"code": "band_full", "band": band})

    # ---- time ----
    def runtime(self):
        """The settings the trader changes in the admin console; FOLLOWAPP_TRIAL_DAYS,
        FOLLOWAPP_CONTACT and FOLLOWAPP_DEVICE_SWAPS are the defaults until then."""
        return {**DEFAULT_SETTINGS, "trial_days": self.settings.trial_days,
                "contact": self.settings.contact,
                "device_swaps_per_month": self.settings.device_swaps_per_month,
                **self.store.get_settings()}

    def today(self):
        return self.clock().astimezone(self.tz).date()

    def day_of(self, moment):
        return moment.astimezone(self.tz).date()

    def now_iso(self):
        return self.clock().astimezone(timezone.utc).isoformat(timespec="seconds")

    def within_limit(self, buckets, key, limit, window_seconds, count=True):
        """Counts one event for key (count=False: only looks); False when it is over limit in
        the window."""
        now = self.clock().timestamp()
        if len(buckets) > TRIM_KEYS:
            trim(buckets, now - window_seconds)
        events = buckets[key]
        while events and now - events[0] > window_seconds:
            events.popleft()
        if len(events) >= limit:
            return False
        if count:
            events.append(now)
        elif not events:
            del buckets[key]
        return True

    # ---- members ----
    def is_paid(self, user):
        if user["status"] != "active":
            return False
        return user["paid_until"] is None or date.fromisoformat(user["paid_until"]) >= self.today()

    def provisional(self):
        """{user id: until} of the members with the tickets on a pending order (order_grace_hours)."""
        hours = self.runtime()["order_grace_hours"]
        return self.store.provisional_orders(hours) if hours else {}

    def is_entitled(self, user, provisional=None):
        if self.is_paid(user):
            return True
        if user["status"] != "active":
            return False
        return user["id"] in (self.provisional() if provisional is None else provisional)

    def entitled_user_ids(self, band=None):
        """band None: every band's."""
        provisional = self.provisional()
        return [user["id"] for user in self.store.list_users()
                if (band is None or user["band"] == band) and self.is_entitled(user, provisional)]

    def is_paying(self, user):
        return user["tier"] != "trial" and self.is_paid(user)

    def seats(self):
        """{tier: its seats} (followapp/plans.py tier_seats): the paying members of the tier
        and the pending orders of members not paying for it yet, against its capacity."""
        paying = defaultdict(set)
        for user in self.store.list_users():
            if self.is_paying(user):
                paying[user["tier"]].add(user["id"])
        waiting = defaultdict(set)
        for order in self.store.list_orders(status="pending", limit=100000):
            if order["user_id"] not in paying[order["tier"]]:
                waiting[order["tier"]].add(order["user_id"])
        return {plan["tier"]: tier_seats(plan["capacity"], len(paying[plan["tier"]]),
                                         len(waiting[plan["tier"]]))
                for plan in self.store.list_plans()}

    def sold_out(self, user, tier, seats=None):
        """No seat left in the tier for this member; its own members always renew."""
        seat = (seats or self.seats())[tier]
        return seat["left"] == 0 and not (self.is_paying(user) and user["tier"] == tier)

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

    def positions(self, band):
        """The open positions of a band's portfolio by code."""
        return replay(self.store.trade_signals(band))

    @staticmethod
    def bands_of(user):
        """The bands whose tickets a session reads: a reseller's key those chosen for it, a
        member its own."""
        return user.get("key_bands") or [user["band"]]

    # ---- API shapes ----
    def member_fields(self, user, provisional=None, labels=None):
        """provisional (self.provisional()) and labels ({band: label}): at hand for a list."""
        provisional = self.provisional() if provisional is None else provisional
        until = None if self.is_paid(user) or user["status"] != "active" else provisional.get(user["id"])
        return dict(id=user["id"], phone=user["phone"], email=user["email"], name=user["name"],
                    tier=user["tier"], tier_label=TIERS[user["tier"]].label,
                    status=user["status"], paid_until=user["paid_until"],
                    lifetime=user["paid_until"] is None,
                    entitled=self.is_entitled(user, provisional), provisional_until=until,
                    device_limit=user["device_limit"], created_at=user["created_at"],
                    updated_at=user["updated_at"], band=user["band"],
                    band_label=labels.get(user["band"], user["band"]) if labels is not None
                    else self.band_label(user["band"]),
                    band_request=user["band_request"])

    def band_label(self, key):
        band = self.store.get_band(key) if key else None
        return band["label"] if band else key

    def member_out(self, user, device_id=""):
        """device_id: the session's, which decides whether the app shows 开通 / 续费."""
        return schemas.MemberOut(**self.member_fields(user), bands=self.bands_of(user),
                                 show_plans=self.shows_plans(device_id))

    def shows_plans(self, device_id):
        runtime = self.runtime()
        return bool(runtime["plans_in_app"] or device_id and device_id in runtime["plans_devices"])

    def user_out(self, user, blocked_ids=None, provisional=None, labels=None):
        """blocked_ids (store.blocked_user_ids()), provisional, labels: at hand for a list."""
        blocked = self.store.blocked_user_ids() if blocked_ids is None else blocked_ids
        expired = user["paid_until"] is not None and date.fromisoformat(user["paid_until"]) < self.today()
        return schemas.UserOut(**self.member_fields(user, provisional, labels), reseller=TIERS[user["tier"]].reseller,
                               address=user["address"], note=user["note"],
                               referred_by=user["referred_by"], onboarded_on=user["onboarded_on"],
                               registered_via=user["registered_via"], expired=expired,
                               blocked=user["id"] in blocked, password_set=bool(user["password_hash"]))

    @staticmethod
    def signal_out(signal):
        return schemas.SignalOut(**dict(signal, retracted=bool(signal["retracted"])))

    @staticmethod
    def quote_out(quote):
        return schemas.QuoteOut(code=quote.code, name=quote.name, price=quote.price,
                                prev_close=quote.prev_close, change_pct=quote.change_pct,
                                time=quote.time)

    def notify_browsers(self, user_ids, live, title, body, signal_id, ttl_seconds):
        away = [sub for sub in self.store.web_push_subscriptions(user_ids)
                if (sub[0], sub[1]) not in live]
        for user_id, device_id in self.web_push.notify(away, title, body, signal_id, ttl_seconds):
            self.store.set_web_push(user_id, device_id, None)

    # ---- hooks every write calls ----
    def save_snapshot(self):
        """The backup told, and the snapshot on disk written soon (snapshot_delay_seconds): a
        burst of writes (a publish, members' picks) exports the database once, not each time."""
        if self.backup is not None:
            self.backup.notify()
        if not self.settings.snapshot_dir:
            return
        if self.settings.snapshot_delay_seconds <= 0:
            self.write_snapshot()
            return
        with self._snapshot_lock:
            if self._snapshot_timer is None:
                self._snapshot_timer = threading.Timer(self.settings.snapshot_delay_seconds, self.write_snapshot)
                self._snapshot_timer.start()

    def write_snapshot(self):
        with self._snapshot_lock:
            self._snapshot_timer = None
        directory = self.settings.snapshot_dir
        os.makedirs(directory, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(self.store.export_snapshot(), handle, ensure_ascii=False)
        os.replace(tmp, os.path.join(directory, "latest.json"))

    async def announce(self, message, background, title, body, signal_id, kind, ttl_seconds, band):
        """A new ticket to every entitled member of its band: live over the WebSocket to the
        apps on screen, and a push (JPush, Web Push) to their other bound devices; live to
        the entitled resellers' keys that read the band."""
        provisional = self.provisional()
        entitled = [user for user in self.store.list_users() if self.is_entitled(user, provisional)]
        user_ids = [user["id"] for user in entitled if user["band"] == band]
        live = self.hub.live_devices()
        delivered = await self.hub.broadcast(user_ids, message, band, {user["id"] for user in entitled})
        phones = [rid for user_id, device_id, rid in self.store.push_registrations(user_ids)
                  if (user_id, device_id) not in live]
        background.add_task(self.push.notify, phones, title, body,
                            {"signal_id": signal_id, "type": kind}, ttl_seconds)
        if self.web_push.enabled:
            background.add_task(self.notify_browsers, user_ids, live, title, body, signal_id,
                                ttl_seconds)
        logger.info("%s %s (band %s) delivered live to %d of %d entitled users, %d pushed", kind,
                    signal_id, band, delivered, len(user_ids), len(phones))
