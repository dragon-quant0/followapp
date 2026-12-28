"""The admin console's built-in account on the server (routes/console.py).

One account (FOLLOWAPP_CONSOLE_USER / _PASSWORD) and one session at a time: a
new login ends the previous one, whose browser is then told it was signed in
elsewhere. The session lives in the database's meta table (not in snapshots),
so a restart or a deployment keeps it, unless the account's user or password changed
(make cloud-rotate ROTATE=console): that ends it at once. It also ends after
FOLLOWAPP_CONSOLE_IDLE_HOURS without a request, and MAX_SESSION_DAYS after the login however
busy (an open tab's event stream counts as requests). Failed logins are counted per IP like
the app's logins."""

import hashlib
import hmac
import math
import secrets
from collections import defaultdict, deque
from datetime import datetime

from followapp.server.context import hash_key

COOKIE = "followapp_console"
STATE_KEY = "console_session"
# last_seen is written at most this often (every request reads the session)
TOUCH_SECONDS = 60
# a session ends this long after its login, the cookie's own lifetime
MAX_SESSION_DAYS = 7


class ConsoleLocked(Exception):
    def __init__(self, retry_after):
        super().__init__("too many failed console logins")
        self.retry_after = retry_after


def _same(given, expected):
    # digests first: compare_digest leaks the length of what it compares
    return hmac.compare_digest(hashlib.sha256(given.encode()).digest(),
                               hashlib.sha256(expected.encode()).digest())


class ConsoleSessions:
    def __init__(self, ctx):
        self.ctx, self.store, self.settings = ctx, ctx.store, ctx.settings
        self.failures = defaultdict(deque)

    @property
    def enabled(self):
        return bool(self.settings.console_password)

    def current(self):
        return self.store.get_state(STATE_KEY)

    def _account(self):
        """The account a session signed in to, keyed with the server's secret: the database
        holds nothing a password could be guessed from."""
        account = "%s\0%s" % (self.settings.console_user, self.settings.console_password)
        return hmac.new(self.settings.secret.encode(), account.encode(), hashlib.sha256).hexdigest()

    def _wait(self, ip):
        """Seconds until ip may try again; 0 when it may now."""
        window = self.settings.login_lock_minutes * 60
        events, now = self.failures[ip], self.ctx.clock().timestamp()
        while events and now - events[0] > window:
            events.popleft()
        if len(events) < self.settings.login_max_failures:
            return 0
        return max(1, math.ceil(window - (now - events[0])))

    def login(self, user, password, ip, agent=""):
        """(token, the session it ended or None); (None, None) for a wrong account or
        password. ConsoleLocked after too many failures from ip."""
        wait = self._wait(ip)
        if wait:
            raise ConsoleLocked(wait)
        right_user = _same(user, self.settings.console_user)
        right_password = _same(password, self.settings.console_password)
        if not (right_user and right_password):
            self.failures[ip].append(self.ctx.clock().timestamp())
            # not what was typed: a password typed into the user field would be kept
            self.store.audit("console", None, "console_login_failed", {"user_right": right_user}, ip)
            return None, None
        self.failures.pop(ip, None)
        previous = self.current()
        token, now = secrets.token_urlsafe(32), self.ctx.now_iso()
        self.store.put_state(STATE_KEY, {"hash": hash_key(token), "since": now, "last_seen": now,
                                         "ip": ip, "agent": agent[:200], "account": self._account()})
        ended = ({key: previous[key] for key in ("since", "last_seen", "ip")}
                 if previous else None)
        self.store.audit("console", None, "console_login", {"ended": ended}, ip)
        return token, ended

    def check(self, token):
        """(session, None) for the current session; (None, why) otherwise: "replaced"
        (a later login took its place), "expired" (idle too long) or "signed_out"."""
        current = self.current()
        if not token or current is None:
            return None, "signed_out"
        if not hmac.compare_digest(current["hash"], hash_key(token)):
            return None, "replaced"
        if not hmac.compare_digest(current.get("account", ""), self._account()):
            self.store.put_state(STATE_KEY, None)
            self.store.audit("console", None, "console_logout", {"why": "account_changed"})
            return None, "signed_out"
        idle = (self.ctx.clock() - datetime.fromisoformat(current["last_seen"])).total_seconds()
        age = (self.ctx.clock() - datetime.fromisoformat(current["since"])).total_seconds()
        if idle > self.settings.console_idle_hours * 3600 or age > MAX_SESSION_DAYS * 86400:
            self.store.put_state(STATE_KEY, None)
            return None, "expired"
        if idle > TOUCH_SECONDS:
            current = dict(current, last_seen=self.ctx.now_iso())
            self.store.put_state(STATE_KEY, current)
        return current, None

    def logout(self, token, ip):
        session, _ = self.check(token)
        if session is not None:
            self.store.put_state(STATE_KEY, None)
            self.store.audit("console", None, "console_logout", {}, ip)
        return session is not None
