"""SQLite storage.

Every admin write increments the data revision in the same transaction.
A snapshot (all tables but the verification codes) is the unit of backup
and restore; app-written rows (device last-seen, acks, login audit) can be
slightly newer than the last snapshot, which does not matter for a restore.
"""

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from followapp.picks import DEFAULT_PICK_POSITION
from followapp.plans import default_plans
from followapp.server.fields import PREFIX, FieldCrypto, FieldKeyError, mask_detail

SCHEMA_VERSION = 11
# version -> statements that bring a database of that version to the next
MIGRATIONS = {
    4: ["ALTER TABLE devices ADD COLUMN login_key_hash TEXT NOT NULL DEFAULT ''"],
    # picks and statements are new tables: SCHEMA makes them
    5: [],
    # contact details encrypted, looked up by an HMAC index (followapp/server/fields.py)
    6: [lambda conn, store: _add_column(conn, "users", "phone_idx TEXT"),
        lambda conn, store: _add_column(conn, "users", "email_idx TEXT"),
        lambda conn, store: store._seal_plaintext(conn)],
    7: [lambda conn, store: _add_column(conn, "devices", "web_push TEXT NOT NULL DEFAULT ''")],
    # settings, plans and orders are new tables: SCHEMA makes them
    8: [],
    # the tier a payment bought, for the revenue report; earlier payments get the member's tier
    9: [lambda conn, store: _add_column(conn, "payments", "tier TEXT NOT NULL DEFAULT ''"),
        "UPDATE payments SET tier = COALESCE((SELECT tier FROM users WHERE users.id = payments.user_id), '') "
        "WHERE tier = ''"],
    # a pick's position; a capacity per tier instead of one for all paying members
    10: [lambda conn, store: _add_column(
             conn, "picks", "position_pct REAL NOT NULL DEFAULT %r" % DEFAULT_PICK_POSITION),
         lambda conn, store: _add_column(conn, "plans", "capacity INTEGER NOT NULL DEFAULT 0")],
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    phone TEXT UNIQUE,
    email TEXT UNIQUE,
    name TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    tier TEXT NOT NULL,
    status TEXT NOT NULL,
    paid_until TEXT,
    address TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    referred_by INTEGER,
    device_limit INTEGER NOT NULL DEFAULT 1,
    onboarded_on TEXT,
    registered_via TEXT NOT NULL DEFAULT 'admin',
    token_version INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    -- phone, email and address hold ciphertext; the *_idx columns the lookup index
    phone_idx TEXT,
    email_idx TEXT,
    CHECK (phone IS NOT NULL OR email IS NOT NULL)
);
CREATE TABLE IF NOT EXISTS devices (
    user_id INTEGER NOT NULL,
    device_id TEXT NOT NULL,
    device_name TEXT NOT NULL DEFAULT '',
    platform TEXT NOT NULL DEFAULT 'other',
    registration_id TEXT NOT NULL DEFAULT '',
    bound_at TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    -- the app's login key on this device (fingerprint login), an HMAC; '' when off
    login_key_hash TEXT NOT NULL DEFAULT '',
    -- the web app's Web Push subscription (JSON: endpoint, p256dh, auth, origin); '' when none
    web_push TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (user_id, device_id)
);
CREATE TABLE IF NOT EXISTS trial_devices (
    device_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    amount REAL NOT NULL DEFAULT 0,
    months INTEGER,
    paid_on TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    tier TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS partners (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    user_id INTEGER,
    commission_pct REAL NOT NULL DEFAULT 0,
    contact TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    action TEXT NOT NULL,
    code TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    position_pct REAL NOT NULL DEFAULT 0,
    price_ref REAL,
    note TEXT NOT NULL DEFAULT '',
    strategy TEXT NOT NULL DEFAULT '',
    client_id TEXT UNIQUE,
    retracted INTEGER NOT NULL DEFAULT 0,
    retract_reason TEXT NOT NULL DEFAULT '',
    expires_at TEXT,
    batch_id TEXT,
    converted_signal_id INTEGER,
    entry_price REAL,
    change_pct REAL,
    held_days INTEGER,
    entry_signal_id INTEGER
);
CREATE INDEX IF NOT EXISTS signals_code ON signals (code, id);
CREATE TABLE IF NOT EXISTS acks (
    signal_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    acked_at TEXT NOT NULL,
    PRIMARY KEY (signal_id, user_id)
);
CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    scope TEXT NOT NULL,
    user_id INTEGER,
    key_hash TEXT NOT NULL UNIQUE,
    prefix TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS codes (
    account TEXT NOT NULL,
    purpose TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    sent_at TEXT NOT NULL,
    day TEXT NOT NULL,
    sent_today INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (account, purpose)
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    user_id INTEGER,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '{}',
    ip TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS audit_user ON audit (user_id, id);
-- a member's own selection of tickets (a watch item or the follow ticket of a trade)
-- with the share of the account put in, to compare returns; a simulation, not the
-- member's broker account (followapp/picks.py)
CREATE TABLE IF NOT EXISTS picks (
    user_id INTEGER NOT NULL,
    signal_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    position_pct REAL NOT NULL DEFAULT {DEFAULT_PICK_POSITION},
    PRIMARY KEY (user_id, signal_id)
);
-- what the trader sets at run time (followapp/plans.py DEFAULT_SETTINGS), values as JSON
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
-- each tier's price and terms; months NULL: lifetime; capacity: paying members of the
-- tier at most, 0 no limit
CREATE TABLE IF NOT EXISTS plans (
    tier TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    price REAL NOT NULL DEFAULT 0,
    months INTEGER,
    device_limit INTEGER NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 0,
    capacity INTEGER NOT NULL DEFAULT 0
);
-- a member's request to buy a plan after paying; the admin confirms or rejects it
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    tier TEXT NOT NULL,
    label TEXT NOT NULL,
    months INTEGER,
    price REAL NOT NULL,
    status TEXT NOT NULL,
    member_note TEXT NOT NULL DEFAULT '',
    admin_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    decided_at TEXT,
    decided_by TEXT NOT NULL DEFAULT ''
);
-- the virtual monthly statement (followapp/statements.py), as JSON; month is YYYY-MM
CREATE TABLE IF NOT EXISTS statements (
    month TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    body TEXT NOT NULL
);
""".replace("{DEFAULT_PICK_POSITION}", repr(DEFAULT_PICK_POSITION))

# made after the migrations: the columns they index may be new
INDEXES = """
CREATE UNIQUE INDEX IF NOT EXISTS users_phone_idx ON users (phone_idx);
CREATE UNIQUE INDEX IF NOT EXISTS users_email_idx ON users (email_idx);
"""
# table -> encrypted columns
SEALED = {"users": ("phone", "email", "address"), "partners": ("contact",)}
INDEXED = ("phone", "email")

SNAPSHOT_TABLES = ("users", "devices", "trial_devices", "payments", "partners", "signals",
                   "api_keys", "audit", "picks", "statements", "settings", "plans", "orders")
USER_FIELDS = {"phone", "email", "name", "password_hash", "tier", "status", "paid_until",
               "address", "note", "referred_by", "device_limit", "onboarded_on"}
PARTNER_FIELDS = {"name", "commission_pct", "contact", "note"}


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Conflict(Exception):
    pass


class NotFound(Exception):
    pass


def _add_column(conn, table, definition):
    name = definition.split()[0]
    if name not in {row[1] for row in conn.execute("PRAGMA table_info(%s)" % table)}:
        conn.execute("ALTER TABLE %s ADD COLUMN %s" % (table, definition))


def _conflict(exc, fields):
    text = str(exc)
    for column in ("phone", "email"):
        if "users.%s" % column in text or "users_%s_idx" % column in text:
            return Conflict("%s %s already belongs to another member" % (column, fields.get(column)))
    return Conflict(text)


class Store:
    def __init__(self, path, data_key):
        self.crypto = FieldCrypto(data_key)
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        # One connection shared by the request threads; writes are tiny, so a
        # lock is simpler than a pool.
        self._lock = threading.RLock()
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            # overwritten and deleted rows are zeroed, not left in free pages
            self._conn.execute("PRAGMA secure_delete=ON")
            existing = self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'").fetchone()
            version = None
            if existing:
                row = self._conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
                version = int(row[0]) if row else None
            if version is not None and version != SCHEMA_VERSION and version not in MIGRATIONS:
                raise RuntimeError("database schema %s, code expects %s" % (version,
                                                                           SCHEMA_VERSION))
            self._conn.executescript(SCHEMA)
            self._conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('revision', '0')")
            self._conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('schema', ?)",
                               (str(SCHEMA_VERSION),))
            version = int(self._conn.execute(
                "SELECT value FROM meta WHERE key = 'schema'").fetchone()[0])
            self.migrated = False
            while version in MIGRATIONS:
                self.migrated = True
                with self._write() as conn:
                    for step in MIGRATIONS[version]:
                        if callable(step):
                            step(conn, self)
                        else:
                            conn.execute(step)
                    version += 1
                    conn.execute("UPDATE meta SET value = ? WHERE key = 'schema'", (str(version),))
            self._conn.executescript(INDEXES)
            self._seed_plans(self._conn)
            if self.migrated:
                # what a migration replaced (contact details before encryption) out of the
                # file and the write-ahead log
                self._conn.execute("VACUUM")
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    @staticmethod
    def _seed_plans(conn):
        """A row for every tier, so a new tier shows up in the admin console (not for sale
        until the trader enables it)."""
        conn.executemany("INSERT OR IGNORE INTO plans (tier, label, price, months, device_limit, "
                         "enabled, note, sort) VALUES (:tier, :label, :price, :months, "
                         ":device_limit, :enabled, :note, :sort)", default_plans())

    def close(self):
        self._conn.close()

    @contextmanager
    def _write(self):
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def _query(self, sql, params=()):
        with self._lock:
            return [dict(row) for row in self._conn.execute(sql, params).fetchall()]

    def _one(self, sql, params=()):
        rows = self._query(sql, params)
        return rows[0] if rows else None

    @staticmethod
    def _bump(conn):
        conn.execute("UPDATE meta SET value = CAST(value AS INTEGER) + 1 WHERE key = 'revision'")
        return int(conn.execute("SELECT value FROM meta WHERE key = 'revision'").fetchone()[0])

    @staticmethod
    def _audit(conn, actor, user_id, action, detail=None, ip=""):
        """Contact details in detail are masked: the trail is not a second copy of them."""
        conn.execute("INSERT INTO audit (at, actor, user_id, action, detail, ip) "
                     "VALUES (?, ?, ?, ?, ?, ?)",
                     (utc_now(), actor, user_id, action,
                      json.dumps(mask_detail(detail or {}), ensure_ascii=False, default=str),
                      ip or ""))

    # ---- encrypted contact details ----
    def _sealed(self, table, fields):
        """fields with the table's contact details encrypted and, for users, indexed."""
        out = dict(fields)
        for column in SEALED[table]:
            if column in out:
                if table == "users" and column in INDEXED:
                    out[column + "_idx"] = self.crypto.index(column, out[column])
                out[column] = self.crypto.seal(out[column], "%s.%s" % (table, column))
        return out

    def _opened(self, table, row):
        if row is None:
            return None
        row = dict(row)
        for column in SEALED[table]:
            if column in row:
                row[column] = self.crypto.open(row[column], "%s.%s" % (table, column))
        for column in INDEXED:
            row.pop(column + "_idx", None)
        return row

    def _seal_plaintext(self, conn):
        """Encrypts what was stored before encryption (a migrated database, a restored
        older snapshot), fills missing indexes, masks old audit details, drops codes kept
        by plain account; opening every value refuses those of another key."""
        for table, columns in SEALED.items():
            names = list(columns) + ([column + "_idx" for column in INDEXED] if table == "users" else [])
            for row in conn.execute("SELECT id, %s FROM %s" % (", ".join(names), table)).fetchall():
                current = dict(zip(names, row[1:]))
                wanted = {}
                for column in columns:
                    where = "%s.%s" % (table, column)
                    plain = self.crypto.open(current[column], where)
                    if current[column] and not str(current[column]).startswith(PREFIX):
                        wanted[column] = self.crypto.seal(plain, where)
                    if table == "users" and column in INDEXED and plain and not current[column + "_idx"]:
                        wanted[column + "_idx"] = self.crypto.index(column, plain)
                if wanted:
                    conn.execute("UPDATE %s SET %s WHERE id = ?" % (table, ", ".join(
                        "%s = ?" % key for key in wanted)), list(wanted.values()) + [row[0]])
        for row_id, detail in conn.execute("SELECT id, detail FROM audit").fetchall():
            masked = json.dumps(mask_detail(json.loads(detail or "{}")), ensure_ascii=False)
            if masked != detail:
                conn.execute("UPDATE audit SET detail = ? WHERE id = ?", (masked, row_id))
        conn.execute("DELETE FROM codes")

    def revision(self):
        return int(self._one("SELECT value FROM meta WHERE key = 'revision'")["value"])

    # ---- server state outside the data (meta: not in snapshots, no revision) ----
    def get_state(self, key):
        row = self._one("SELECT value FROM meta WHERE key = ?", ("state." + key,))
        return json.loads(row["value"]) if row else None

    def put_state(self, key, value):
        """value: anything JSON, None deletes it."""
        with self._lock:
            if value is None:
                self._conn.execute("DELETE FROM meta WHERE key = ?", ("state." + key,))
            else:
                self._conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                                   ("state." + key, json.dumps(value)))

    def audit(self, actor, user_id, action, detail=None, ip=""):
        """App-side events (logins, device binding): recorded, no revision bump."""
        with self._write() as conn:
            self._audit(conn, actor, user_id, action, detail, ip)

    def list_audit(self, user_id=None, limit=200):
        if user_id is None:
            rows = self._query("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))
        else:
            rows = self._query("SELECT * FROM audit WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                               (user_id, limit))
        for row in rows:
            row["detail"] = json.loads(row["detail"] or "{}")
        return rows

    # ---- users and payments ----
    def create_user(self, fields, payment=None, ip="", actor="admin", trial_device=None):
        """A member, with its first payment (admin) or the device that starts its trial
        (registration in the app), in one transaction."""
        now = utc_now()
        try:
            with self._write() as conn:
                sealed = self._sealed("users", {"phone": fields.get("phone"),
                                                "email": fields.get("email"),
                                                "address": fields.get("address", "")})
                cursor = conn.execute(
                    "INSERT INTO users (phone, email, name, password_hash, tier, status, "
                    "paid_until, address, note, referred_by, device_limit, registered_via, "
                    "created_at, updated_at, phone_idx, email_idx) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (sealed["phone"], sealed["email"], fields["name"],
                     fields["password_hash"], fields["tier"], fields["status"],
                     fields["paid_until"], sealed["address"], fields.get("note", ""),
                     fields.get("referred_by"), fields["device_limit"],
                     fields.get("registered_via", "admin"), now, now, sealed["phone_idx"],
                     sealed["email_idx"]))
                user_id = cursor.lastrowid
                if payment is not None:
                    self._insert_payment(conn, user_id, payment)
                if trial_device is not None:
                    conn.execute("INSERT INTO trial_devices (device_id, user_id, at) "
                                 "VALUES (?, ?, ?)", (trial_device, user_id, now))
                self._audit(conn, actor, user_id, "user_created" if actor == "admin"
                            else "user_registered",
                            {"tier": fields["tier"], "paid_until": fields["paid_until"],
                             "payment": payment, "trial_device": trial_device}, ip)
                revision = self._bump(conn)
        except sqlite3.IntegrityError as exc:
            if "trial_devices" in str(exc):
                raise Conflict("trial_used")
            raise _conflict(exc, fields)
        return self.get_user(user_id), revision

    @staticmethod
    def _insert_payment(conn, user_id, payment):
        """After the member's row is written: the tier recorded is the one paid for."""
        tier = conn.execute("SELECT tier FROM users WHERE id = ?", (user_id,)).fetchone()[0]
        conn.execute("INSERT INTO payments (user_id, kind, amount, months, paid_on, note, "
                     "created_at, tier) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (user_id, payment["kind"], payment["amount"], payment["months"],
                      payment["paid_on"], payment.get("note", ""), utc_now(), tier))

    def update_user(self, user_id, fields, ip="", payment=None, action="user_updated",
                    actor="admin"):
        fields = {key: value for key, value in fields.items() if key in USER_FIELDS}
        try:
            with self._write() as conn:
                if conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is None:
                    raise NotFound("user %s" % user_id)
                if fields:
                    stored = self._sealed("users", fields)
                    assignments = ", ".join("%s = ?" % key for key in stored)
                    if "password_hash" in fields:
                        assignments += ", token_version = token_version + 1"
                    conn.execute("UPDATE users SET %s, updated_at = ? WHERE id = ?" % assignments,
                                 list(stored.values()) + [utc_now(), user_id])
                if payment is not None:
                    self._insert_payment(conn, user_id, payment)
                logged = {key: ("***" if key == "password_hash" else value)
                          for key, value in fields.items()}
                if payment is not None:
                    logged["payment"] = payment
                self._audit(conn, actor, user_id, action, logged, ip)
                revision = self._bump(conn)
        except sqlite3.IntegrityError as exc:
            raise _conflict(exc, fields)
        return self.get_user(user_id), revision

    def get_user(self, user_id):
        return self._opened("users", self._one("SELECT * FROM users WHERE id = ?", (user_id,)))

    def get_user_by_account(self, kind, value):
        """kind: phone or email (followapp.accounts.parse_account), value normalized."""
        if kind not in ("phone", "email"):
            raise ValueError(kind)
        return self._opened("users", self._one("SELECT * FROM users WHERE %s_idx = ?" % kind,
                                               (self.crypto.index(kind, value),)))

    def list_users(self):
        return [self._opened("users", row) for row in self._query("SELECT * FROM users ORDER BY id")]

    def list_payments(self, user_id=None):
        if user_id is None:
            return self._query("SELECT * FROM payments ORDER BY id")
        return self._query("SELECT * FROM payments WHERE user_id = ? ORDER BY id", (user_id,))

    # ---- devices ----
    def devices(self, user_id):
        return self._query("SELECT * FROM devices WHERE user_id = ? ORDER BY bound_at", (user_id,))

    def bind_device(self, user_id, device_id, device_name, platform, limit, ip="", swaps=0):
        """Returns True when the device is (now) bound, False when the limit is reached.
        limit 0: any number of devices. swaps: how many times in 30 days a new device may
        take the place of the least recently used one (it is unbound: logged out, its push
        registration and login key gone)."""
        now = utc_now()
        with self._write() as conn:
            row = conn.execute("SELECT 1 FROM devices WHERE user_id = ? AND device_id = ?",
                               (user_id, device_id)).fetchone()
            if row is not None:
                conn.execute("UPDATE devices SET last_seen = ?, device_name = ?, platform = ? "
                             "WHERE user_id = ? AND device_id = ?",
                             (now, device_name, platform, user_id, device_id))
                return True
            count = conn.execute("SELECT COUNT(*) FROM devices WHERE user_id = ?",
                                 (user_id,)).fetchone()[0]
            if limit and count >= limit:
                since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat(timespec="seconds")
                used = conn.execute("SELECT COUNT(*) FROM audit WHERE user_id = ? AND "
                                    "action = 'device_replaced' AND at >= ?",
                                    (user_id, since)).fetchone()[0]
                if used >= swaps:
                    self._audit(conn, "user", user_id, "login_rejected_device",
                                {"device_id": device_id, "device_name": device_name,
                                 "swaps_used": used}, ip)
                    return False
                old = [row[0] for row in conn.execute(
                    "SELECT device_id FROM devices WHERE user_id = ? ORDER BY last_seen, rowid "
                    "LIMIT ?", (user_id, count - limit + 1))]
                conn.executemany("DELETE FROM devices WHERE user_id = ? AND device_id = ?",
                                 [(user_id, old_id) for old_id in old])
                self._audit(conn, "user", user_id, "device_replaced",
                            {"device_id": device_id, "device_name": device_name,
                             "replaced": old}, ip)
            conn.execute("INSERT INTO devices (user_id, device_id, device_name, platform, "
                         "bound_at, last_seen) VALUES (?, ?, ?, ?, ?, ?)",
                         (user_id, device_id, device_name, platform, now, now))
            self._audit(conn, "user", user_id, "device_bound",
                        {"device_id": device_id, "device_name": device_name,
                         "platform": platform}, ip)
            return True

    def device_bound(self, user_id, device_id):
        return self._one("SELECT 1 AS ok FROM devices WHERE user_id = ? AND device_id = ?",
                         (user_id, device_id)) is not None

    def get_device(self, user_id, device_id):
        return self._one("SELECT * FROM devices WHERE user_id = ? AND device_id = ?",
                         (user_id, device_id))

    def set_login_key(self, user_id, device_id, key_hash):
        """Returns False when the device is not bound."""
        with self._write() as conn:
            changed = conn.execute("UPDATE devices SET login_key_hash = ? "
                                   "WHERE user_id = ? AND device_id = ?",
                                   (key_hash, user_id, device_id)).rowcount
            if changed:
                self._bump(conn)
            return bool(changed)

    def set_web_push(self, user_id, device_id, subscription):
        """subscription: a dict, or None to remove it; False when the device is not bound."""
        with self._lock:
            return bool(self._conn.execute(
                "UPDATE devices SET web_push = ? WHERE user_id = ? AND device_id = ?",
                (json.dumps(subscription) if subscription else "", user_id, device_id)).rowcount)

    def push_registrations(self, user_ids):
        """(user id, device id, JPush registration id) of the users' bound devices."""
        wanted = set(user_ids)
        return [(row["user_id"], row["device_id"], row["registration_id"])
                for row in self._query("SELECT user_id, device_id, registration_id FROM devices "
                                       "WHERE registration_id != ''") if row["user_id"] in wanted]

    def web_push_subscriptions(self, user_ids):
        """(user id, device id, subscription) of the users' browsers."""
        wanted = set(user_ids)
        return [(row["user_id"], row["device_id"], json.loads(row["web_push"]))
                for row in self._query("SELECT user_id, device_id, web_push FROM devices "
                                       "WHERE web_push != ''") if row["user_id"] in wanted]

    def trial_used(self, device_id):
        return self._one("SELECT 1 AS used FROM trial_devices WHERE device_id = ?",
                         (device_id,)) is not None

    def set_push_registration(self, user_id, device_id, registration_id):
        with self._lock:
            self._conn.execute("UPDATE devices SET registration_id = ?, last_seen = ? "
                               "WHERE user_id = ? AND device_id = ?",
                               (registration_id, utc_now(), user_id, device_id))

    def unbind_device(self, user_id, device_id, ip=""):
        with self._write() as conn:
            if device_id is None:
                removed = conn.execute("DELETE FROM devices WHERE user_id = ?", (user_id,)).rowcount
            else:
                removed = conn.execute("DELETE FROM devices WHERE user_id = ? AND device_id = ?",
                                       (user_id, device_id)).rowcount
            if not removed:
                raise NotFound("no such device")
            self._audit(conn, "admin", user_id, "device_unbound",
                        {"device_id": device_id or "all", "removed": removed}, ip)
            return self._bump(conn)

    def trim_devices(self, user_id, limit, ip=""):
        """Keeps the `limit` most recently used devices (limit 0: all); returns the ids of
        the devices unbound."""
        if not limit:
            return []
        with self._write() as conn:
            extra = [row[0] for row in conn.execute(
                "SELECT device_id FROM devices WHERE user_id = ? ORDER BY last_seen DESC, "
                "rowid DESC LIMIT -1 OFFSET ?", (user_id, limit))]
            if not extra:
                return []
            conn.executemany("DELETE FROM devices WHERE user_id = ? AND device_id = ?",
                             [(user_id, device_id) for device_id in extra])
            self._audit(conn, "admin", user_id, "devices_trimmed",
                        {"limit": limit, "unbound": extra}, ip)
            self._bump(conn)
        return extra

    # ---- verification codes (not in snapshots; kept by the account's index) ----
    def get_code(self, account, purpose):
        return self._one("SELECT * FROM codes WHERE account = ? AND purpose = ?",
                         (self.crypto.index("account", account), purpose))

    def put_code(self, account, purpose, code_hash, expires_at, sent_at, day, sent_today):
        account = self.crypto.index("account", account)
        with self._lock:
            self._conn.execute(
                "INSERT INTO codes (account, purpose, code_hash, expires_at, attempts, sent_at, "
                "day, sent_today) VALUES (?, ?, ?, ?, 0, ?, ?, ?) "
                "ON CONFLICT (account, purpose) DO UPDATE SET code_hash = excluded.code_hash, "
                "expires_at = excluded.expires_at, attempts = 0, sent_at = excluded.sent_at, "
                "day = excluded.day, sent_today = excluded.sent_today",
                (account, purpose, code_hash, expires_at, sent_at, day, sent_today))

    def take_code(self, account, purpose, code_hash, now_iso, max_attempts):
        """"ok" when the code matched and is now spent, "invalid" when a live code did not
        match (the attempt is counted), "expired" when there is no live code."""
        with self._write() as conn:
            live = ("account = ? AND purpose = ? AND code_hash != '' AND expires_at > ? "
                    "AND attempts < ?")
            args = (self.crypto.index("account", account), purpose, now_iso, max_attempts)
            if conn.execute("UPDATE codes SET code_hash = '', expires_at = '' WHERE " + live +
                            " AND code_hash = ?", args + (code_hash,)).rowcount:
                return "ok"
            if conn.execute("UPDATE codes SET attempts = attempts + 1 WHERE " + live,
                            args).rowcount:
                return "invalid"
            return "expired"

    def spend_code(self, account, purpose):
        """Invalidates the code but keeps the day's count of codes sent."""
        with self._lock:
            self._conn.execute("UPDATE codes SET code_hash = '', expires_at = '' "
                               "WHERE account = ? AND purpose = ?",
                               (self.crypto.index("account", account), purpose))

    # ---- API keys ----
    def create_api_key(self, fields, ip=""):
        with self._write() as conn:
            cursor = conn.execute(
                "INSERT INTO api_keys (name, scope, user_id, key_hash, prefix, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (fields["name"], fields["scope"], fields.get("user_id"), fields["key_hash"],
                 fields["prefix"], utc_now()))
            key_id = cursor.lastrowid
            self._audit(conn, "admin", fields.get("user_id"), "api_key_created",
                        {"id": key_id, "name": fields["name"], "scope": fields["scope"],
                         "prefix": fields["prefix"]}, ip)
            revision = self._bump(conn)
        return self.get_api_key(key_id), revision

    def get_api_key(self, key_id):
        return self._one("SELECT * FROM api_keys WHERE id = ?", (key_id,))

    def api_key_by_hash(self, key_hash):
        return self._one("SELECT * FROM api_keys WHERE key_hash = ?", (key_hash,))

    def list_api_keys(self):
        return self._query("SELECT * FROM api_keys ORDER BY id")

    def touch_api_key(self, key_id, at):
        with self._lock:
            self._conn.execute("UPDATE api_keys SET last_used_at = ? WHERE id = ?", (at, key_id))

    def revoke_api_key(self, key_id, ip=""):
        with self._write() as conn:
            changed = conn.execute("UPDATE api_keys SET revoked_at = ? WHERE id = ? AND "
                                   "revoked_at IS NULL", (utc_now(), key_id)).rowcount
            if not changed:
                if conn.execute("SELECT 1 FROM api_keys WHERE id = ?", (key_id,)).fetchone():
                    raise Conflict("api key %s is already revoked" % key_id)
                raise NotFound("api key %s" % key_id)
            self._audit(conn, "admin", None, "api_key_revoked", {"id": key_id}, ip)
            revision = self._bump(conn)
        return self.get_api_key(key_id), revision

    # ---- partners ----
    def create_partner(self, fields, ip=""):
        with self._write() as conn:
            cursor = conn.execute(
                "INSERT INTO partners (name, kind, user_id, commission_pct, contact, note, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (fields["name"], fields["kind"], fields["user_id"], fields["commission_pct"],
                 self._sealed("partners", {"contact": fields["contact"]})["contact"],
                 fields["note"], utc_now()))
            partner_id = cursor.lastrowid
            self._audit(conn, "admin", fields["user_id"], "partner_created",
                        dict(fields, partner_id=partner_id), ip)
            revision = self._bump(conn)
        return self.get_partner(partner_id), revision

    def update_partner(self, partner_id, fields, ip=""):
        fields = {key: value for key, value in fields.items() if key in PARTNER_FIELDS}
        with self._write() as conn:
            if conn.execute("SELECT 1 FROM partners WHERE id = ?", (partner_id,)).fetchone() is None:
                raise NotFound("partner %s" % partner_id)
            if fields:
                stored = self._sealed("partners", fields)
                conn.execute("UPDATE partners SET %s WHERE id = ?" % ", ".join(
                    "%s = ?" % key for key in stored), list(stored.values()) + [partner_id])
            self._audit(conn, "admin", None, "partner_updated", dict(fields, partner_id=partner_id),
                        ip)
            revision = self._bump(conn)
        return self.get_partner(partner_id), revision

    def get_partner(self, partner_id):
        return self._opened("partners", self._one("SELECT * FROM partners WHERE id = ?",
                                                  (partner_id,)))

    def list_partners(self):
        return [self._opened("partners", row)
                for row in self._query("SELECT * FROM partners ORDER BY id")]

    # ---- signals ----
    def find_signal_by_client_id(self, client_id):
        if not client_id:
            return None
        return self._one("SELECT * FROM signals WHERE client_id = ?", (client_id,))

    def signals_for_code(self, code):
        return self._query("SELECT * FROM signals WHERE code = ? ORDER BY id", (code,))

    def add_signals(self, rows, ip="", now_iso=None, convert_watch_code=None, actor="admin"):
        """Insert signals in one transaction; returns (signals, revision)."""
        columns = ("created_at", "action", "code", "name", "position_pct", "price_ref", "note",
                   "strategy", "client_id", "expires_at", "batch_id", "entry_price",
                   "change_pct", "held_days", "entry_signal_id")
        ids = []
        with self._write() as conn:
            for row in rows:
                row = dict(row, created_at=row.get("created_at") or now_iso or utc_now())
                cursor = conn.execute("INSERT INTO signals (%s) VALUES (%s)" % (
                    ", ".join(columns), ", ".join("?" * len(columns))),
                    [row.get(column) for column in columns])
                ids.append(cursor.lastrowid)
            if convert_watch_code:
                conn.execute("UPDATE signals SET converted_signal_id = ? WHERE action = 'watch' "
                             "AND code = ? AND retracted = 0 AND converted_signal_id IS NULL "
                             "AND expires_at > ?", (ids[0], convert_watch_code,
                                                    now_iso or utc_now()))
            self._audit(conn, actor, None, "signals_published",
                        {"ids": ids, "actions": sorted({row["action"] for row in rows}),
                         "codes": [row["code"] for row in rows]}, ip)
            revision = self._bump(conn)
        return [self.get_signal(signal_id) for signal_id in ids], revision

    def retract_signal(self, signal_id, reason, ip="", actor="admin"):
        with self._write() as conn:
            changed = conn.execute(
                "UPDATE signals SET retracted = 1, retract_reason = ? WHERE id = ?",
                (reason, signal_id)).rowcount
            if not changed:
                raise NotFound("signal %s" % signal_id)
            self._audit(conn, actor, None, "signal_retracted",
                        {"id": signal_id, "reason": reason}, ip)
            revision = self._bump(conn)
        return self.get_signal(signal_id), revision

    def get_signal(self, signal_id):
        return self._one("SELECT * FROM signals WHERE id = ?", (signal_id,))

    def list_signals(self, since_id=0, limit=200):
        return self._query("SELECT * FROM signals WHERE id > ? ORDER BY id DESC LIMIT ?",
                           (since_id, limit))

    def trade_signals(self):
        return self._query("SELECT * FROM signals WHERE action != 'watch' ORDER BY id")

    def active_watch(self, now_iso):
        return self._query("SELECT * FROM signals WHERE action = 'watch' AND retracted = 0 "
                           "AND converted_signal_id IS NULL AND expires_at > ? ORDER BY id DESC",
                           (now_iso,))

    def latest_signal_id(self):
        return self._one("SELECT COALESCE(MAX(id), 0) AS id FROM signals")["id"]

    # ---- acks ----
    def ack_signal(self, signal_id, user_id):
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO acks (signal_id, user_id, acked_at) VALUES (?, ?, ?)",
                (signal_id, user_id, utc_now()))

    def strategy_stats(self):
        """{strategy: {"tickets", "last_at"}} of the tickets with a strategy label."""
        return {row["strategy"]: row for row in self._query(
            "SELECT strategy, COUNT(*) AS tickets, MAX(created_at) AS last_at FROM signals "
            "WHERE strategy != '' GROUP BY strategy")}

    # ---- settings, plans, orders ----
    def get_settings(self):
        return {row["key"]: json.loads(row["value"]) for row in self._query("SELECT * FROM settings")}

    def put_settings(self, fields, ip="", actor="admin"):
        with self._write() as conn:
            for key, value in fields.items():
                conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                             (key, json.dumps(value, ensure_ascii=False)))
            self._audit(conn, actor, None, "settings_changed",
                        {key: ("<image>" if key == "payment_qr" and value else value)
                         for key, value in fields.items()}, ip)
            return self._bump(conn)

    @staticmethod
    def _plan(row):
        return dict(row, enabled=bool(row["enabled"])) if row else None

    def list_plans(self):
        return [self._plan(row) for row in self._query("SELECT * FROM plans ORDER BY sort, tier")]

    def get_plan(self, tier):
        return self._plan(self._one("SELECT * FROM plans WHERE tier = ?", (tier,)))

    def update_plan(self, tier, fields, ip="", actor="admin"):
        fields = {key: value for key, value in fields.items()
                  if key in ("label", "price", "months", "device_limit", "enabled", "note", "sort",
                             "capacity")}
        with self._write() as conn:
            if conn.execute("SELECT 1 FROM plans WHERE tier = ?", (tier,)).fetchone() is None:
                raise NotFound("plan %s" % tier)
            if fields:
                conn.execute("UPDATE plans SET %s WHERE tier = ?" % ", ".join(
                    "%s = ?" % key for key in fields), list(fields.values()) + [tier])
            self._audit(conn, actor, None, "plan_changed", dict(fields, tier=tier), ip)
            revision = self._bump(conn)
        return self.get_plan(tier), revision

    def create_order(self, user_id, plan, note, ip=""):
        """A pending order at the plan's price now; a member has at most one pending."""
        with self._write() as conn:
            if conn.execute("SELECT 1 FROM orders WHERE user_id = ? AND status = 'pending'",
                            (user_id,)).fetchone():
                raise Conflict("pending_order")
            cursor = conn.execute(
                "INSERT INTO orders (user_id, tier, label, months, price, status, member_note, "
                "created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)",
                (user_id, plan["tier"], plan["label"], plan["months"], plan["price"], note, utc_now()))
            self._audit(conn, "user", user_id, "order_created",
                        {"order": cursor.lastrowid, "tier": plan["tier"], "price": plan["price"]}, ip)
            self._bump(conn)
            return self.get_order(cursor.lastrowid)

    def provisional_orders(self, hours, now=None):
        """{user id: until} of the members whose pending order, filed in the last hours, gives
        them the tickets until the trader decides; not for a member with a rejected or
        cancelled order in the last 30 days."""
        now = now or datetime.now(timezone.utc)
        since = (now - timedelta(hours=hours)).isoformat(timespec="seconds")
        clean = (now - timedelta(days=30)).isoformat(timespec="seconds")
        rows = self._query(
            "SELECT user_id, created_at FROM orders o WHERE status = 'pending' AND created_at >= ? "
            "AND NOT EXISTS (SELECT 1 FROM orders p WHERE p.user_id = o.user_id "
            "AND p.status IN ('rejected', 'cancelled') AND p.created_at >= ?)", (since, clean))
        return {row["user_id"]: (datetime.fromisoformat(row["created_at"]) + timedelta(hours=hours))
                .isoformat(timespec="seconds") for row in rows}

    def get_order(self, order_id):
        return self._one("SELECT * FROM orders WHERE id = ?", (order_id,))

    def list_orders(self, user_id=None, status=None, limit=200):
        where, args = [], []
        if user_id is not None:
            where.append("user_id = ?")
            args.append(user_id)
        if status:
            where.append("status = ?")
            args.append(status)
        return self._query("SELECT * FROM orders %s ORDER BY id DESC LIMIT ?" % (
            "WHERE " + " AND ".join(where) if where else ""), args + [limit])

    def decide_order(self, order_id, status, admin_note="", actor="admin", ip="", user_id=None):
        """pending -> confirmed / rejected (the admin) or cancelled (its member, user_id)."""
        with self._write() as conn:
            row = conn.execute("SELECT user_id, status FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row is None or (user_id is not None and row[0] != user_id):
                raise NotFound("order %s" % order_id)
            if row[1] != "pending":
                raise Conflict("order %s is %s" % (order_id, row[1]))
            conn.execute("UPDATE orders SET status = ?, admin_note = ?, decided_at = ?, decided_by = ? "
                         "WHERE id = ?", (status, admin_note, utc_now(), actor, order_id))
            self._audit(conn, actor if user_id is None else "user", row[0], "order_" + status,
                        {"order": order_id}, ip)
            self._bump(conn)
        return self.get_order(order_id)

    # ---- picks ----
    def picks(self, user_id):
        return self._query("SELECT signal_id, created_at, position_pct FROM picks WHERE user_id = ? "
                           "ORDER BY created_at DESC, signal_id DESC", (user_id,))

    def put_pick(self, user_id, signal_id, position_pct):
        """Picks the ticket, or changes the position of a pick the member has."""
        with self._write() as conn:
            conn.execute("INSERT INTO picks (user_id, signal_id, created_at, position_pct) "
                         "VALUES (?, ?, ?, ?) ON CONFLICT (user_id, signal_id) "
                         "DO UPDATE SET position_pct = excluded.position_pct",
                         (user_id, signal_id, utc_now(), position_pct))
            self._bump(conn)

    def remove_picks(self, user_id, signal_ids):
        with self._write() as conn:
            removed = sum(conn.execute("DELETE FROM picks WHERE user_id = ? AND signal_id = ?",
                                       (user_id, signal_id)).rowcount for signal_id in signal_ids)
            if removed:
                self._bump(conn)
            return removed

    # ---- test data (test servers only, routes/admin_test.py) ----
    def purge_test_data(self, is_test_email, client_id_prefix, key_name_prefix, ip="", signal_ids=()):
        """Removes the members whose email is_test_email() accepts with their devices,
        payments, orders, picks, receipts and audit, the tickets whose client_id starts with
        client_id_prefix or whose id is in signal_ids (watch items they converted are
        unmarked), and the API keys whose name starts with key_name_prefix. Returns the
        counts and the revision."""
        user_ids = [user["id"] for user in self.list_users() if user["email"] and is_test_email(user["email"])]
        with self._write() as conn:
            for user_id in user_ids:
                for table in ("devices", "trial_devices", "payments", "orders", "picks", "acks", "audit"):
                    conn.execute("DELETE FROM %s WHERE user_id = ?" % table, (user_id,))
                conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            marked = [row[0] for row in conn.execute(
                "SELECT id FROM signals WHERE substr(client_id, 1, ?) = ?",
                (len(client_id_prefix), client_id_prefix))]
            named = [row[0] for signal_id in signal_ids for row in conn.execute(
                "SELECT id FROM signals WHERE id = ?", (signal_id,))]
            signal_ids = sorted(set(marked) | set(named))
            for signal_id in signal_ids:
                conn.execute("DELETE FROM acks WHERE signal_id = ?", (signal_id,))
                conn.execute("DELETE FROM picks WHERE signal_id = ?", (signal_id,))
                conn.execute("UPDATE signals SET converted_signal_id = NULL WHERE converted_signal_id = ?",
                             (signal_id,))
                conn.execute("DELETE FROM signals WHERE id = ?", (signal_id,))
            keys = conn.execute("DELETE FROM api_keys WHERE substr(name, 1, ?) = ?",
                                (len(key_name_prefix), key_name_prefix)).rowcount
            counts = {"members": len(user_ids), "tickets": len(signal_ids), "keys": keys}
            self._audit(conn, "admin", None, "test_data_removed", counts, ip)
            return counts, self._bump(conn)

    # ---- statements ----
    def put_statement(self, month, body, keep):
        """Stores (or replaces) a month's statement and keeps the `keep` latest months."""
        with self._write() as conn:
            conn.execute("INSERT OR REPLACE INTO statements (month, created_at, body) "
                         "VALUES (?, ?, ?)", (month, utc_now(), json.dumps(body, ensure_ascii=False)))
            conn.execute("DELETE FROM statements WHERE month NOT IN "
                         "(SELECT month FROM statements ORDER BY month DESC LIMIT ?)", (keep,))
            return self._bump(conn)

    def get_statement(self, month):
        row = self._one("SELECT body FROM statements WHERE month = ?", (month,))
        return json.loads(row["body"]) if row else None

    def list_statements(self):
        return [json.loads(row["body"]) for row in
                self._query("SELECT body FROM statements ORDER BY month DESC")]

    def acked_users(self, signal_id):
        return [row["user_id"] for row in self._query(
            "SELECT user_id FROM acks WHERE signal_id = ? ORDER BY user_id", (signal_id,))]

    # ---- snapshot ----
    def export_snapshot(self):
        with self._lock:
            snapshot = {"format": SCHEMA_VERSION, "revision": self.revision(),
                        "exported_at": utc_now()}
            for table in SNAPSHOT_TABLES:
                snapshot[table] = self._query("SELECT * FROM %s ORDER BY rowid" % table)
            return snapshot

    def is_empty(self):
        return self._one("SELECT (SELECT COUNT(*) FROM users) + (SELECT COUNT(*) FROM signals) "
                         "AS n")["n"] == 0

    def import_snapshot(self, snapshot, force=False, ip=""):
        if not force and not self.is_empty():
            raise Conflict("server already has data; restore with force to overwrite it")
        with self._write() as conn:
            known = {table: {info[1] for info in conn.execute("PRAGMA table_info(%s)" % table)}
                     for table in SNAPSHOT_TABLES}
            for table in SNAPSHOT_TABLES + ("acks", "codes"):
                conn.execute("DELETE FROM %s" % table)
            for table in SNAPSHOT_TABLES:
                for row in snapshot.get(table) or []:
                    columns = [column for column in row if column in known[table]]
                    conn.execute("INSERT INTO %s (%s) VALUES (%s)" % (
                        table, ", ".join(columns), ", ".join("?" * len(columns))),
                        [row[column] for column in columns])
            self._seed_plans(conn)
            try:
                self._seal_plaintext(conn)
            except FieldKeyError:
                raise Conflict("the snapshot was made with another FOLLOWAPP_DATA_KEY")
            self._audit(conn, "admin", None, "restored",
                        {"revision": snapshot["revision"]}, ip)
            conn.execute("UPDATE meta SET value = ? WHERE key = 'revision'",
                         (str(int(snapshot["revision"])),))
        return self.revision()
