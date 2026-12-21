"""Admin API client.

Also the entry point for automation: quant strategy code publishes
signals with a publish API key (FOLLOWAPP_API_KEY, made with
`followapp-admin keys add quant --scope publish`):

    client = AdminClient.from_env()
    client.publish_watch([{"code": "600519.XSHG"}], ["b2"], days=5)
    client.publish_signal("follow", "600519.XSHG", 20, ["b2"])
    client.publish_signal("clear", "600519.XSHG", 0, ["b2"], price_ref=1650.0)

bands: the capital bands the ticket goes to (followapp/bands.py), a ticket each.

A price or name left out is filled by the server from the real-time quote.
With the admin token every successful write is followed by a snapshot pull
into the mirror (one the mirror refuses leaves the write done: mirror_problem
says why); a publish key cannot read snapshots and keeps no mirror.
"""

import logging
import os

import httpx

from followapp.admin.mirror import OLDER, OTHER, Mirror

logger = logging.getLogger("followapp.admin")


class AdminError(Exception):
    pass


class StaleServer(AdminError):
    """The server does not match the local backup: the same database at an older revision
    (it lost data), or OtherDatabase."""


class OtherDatabase(StaleServer):
    """The server holds another database than the local backup (it was reset, or it is a new
    one): backup(adopt=True) takes it, the backup moving aside first."""

    def __init__(self, message, server, backup):
        super().__init__(message)
        # {revision, users} of each
        self.server, self.backup = server, backup


class AdminClient:
    def __init__(self, base_url, token, mirror=None, http=None, timeout=10):
        self.base_url = base_url.rstrip("/")
        self.mirror = mirror
        # why the mirror refused the last pull after a write ("": it took it)
        self.mirror_problem = ""
        self._http = http or httpx.Client(base_url=self.base_url, timeout=timeout)
        # no token: the http client authenticates itself (the console's cookie in e2e/)
        self._headers = {"Authorization": "Bearer %s" % token} if token else {}

    @classmethod
    def from_env(cls):
        """FOLLOWAPP_API_KEY (a publish key, no mirror) or FOLLOWAPP_ADMIN_TOKEN."""
        key = os.environ.get("FOLLOWAPP_API_KEY")
        if key:
            return cls(os.environ["FOLLOWAPP_SERVER_URL"], key)
        backup_dir = os.environ.get("FOLLOWAPP_BACKUP_DIR",
                                    os.path.join(os.path.expanduser("~"), ".followapp", "backup"))
        return cls(os.environ["FOLLOWAPP_SERVER_URL"], os.environ["FOLLOWAPP_ADMIN_TOKEN"],
                   mirror=Mirror(backup_dir))

    def _request(self, method, path, **kwargs):
        try:
            response = self._http.request(method, path, headers=self._headers, **kwargs)
        except httpx.HTTPError as exc:
            raise AdminError("server unreachable: %s" % exc)
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail")
            except ValueError:
                # Not our server answering (e.g. an HTTP proxy page): keep it short.
                detail = " ".join(response.text.split())[:200]
            raise AdminError("%s %s -> %s: %s" % (method, path, response.status_code, detail))
        return response.json()

    def call(self, method, path, json=None, params=None):
        """Generic admin call; writes are mirrored like the typed methods below."""
        if method == "GET":
            return self._request("GET", path, params=params)
        result = self._request(method, path, json=json, params=params)
        self._mirror_write()
        return result

    def _write(self, method, path, **kwargs):
        result = self._request(method, path, **kwargs)
        self._mirror_write()
        return result

    def _mirror_write(self):
        """The pull after a write: the write is done whatever the mirror says."""
        try:
            self.backup()
            self.mirror_problem = ""
        except StaleServer as exc:
            self.mirror_problem = str(exc)
            logger.warning("not mirrored: %s", exc)

    # ---- reads ----
    def health(self):
        return self._request("GET", "/health")

    def overview(self):
        return self._request("GET", "/admin/overview")

    def list_users(self):
        return self._request("GET", "/admin/users")

    def devices(self, user_id):
        return self._request("GET", "/admin/users/%d/devices" % user_id)

    def payments(self, user_id=None):
        return self._request("GET", "/admin/payments",
                             params={"user_id": user_id} if user_id else None)

    def audit(self, user_id=None, limit=200):
        params = {"limit": limit}
        if user_id:
            params["user_id"] = user_id
        return self._request("GET", "/admin/audit", params=params)

    def partners(self):
        return self._request("GET", "/admin/partners")

    def partner_report(self, partner_id, start=None, end=None):
        params = {key: str(value) for key, value in (("start", start), ("end", end)) if value}
        return self._request("GET", "/admin/partners/%d/report" % partner_id, params=params)

    def list_signals(self, limit=200):
        return self._request("GET", "/admin/signals", params={"limit": limit})

    def positions(self):
        return self._request("GET", "/admin/positions")

    def acks(self, signal_id):
        return self._request("GET", "/admin/signals/%d/acks" % signal_id)

    def search_stocks(self, query, limit=10):
        """Code, pinyin initials (gzmt) or name -> [{"code", "name", "pinyin", "price", ...}]."""
        return self._request("GET", "/admin/stocks", params={"q": query, "limit": limit})

    def quotes(self, codes):
        return self._request("GET", "/admin/quotes", params={"codes": ",".join(codes)})

    def snapshot(self):
        return self._request("GET", "/admin/snapshot")

    def api_keys(self):
        return self._request("GET", "/admin/keys")

    # ---- users ----
    def create_user(self, account, password, tier, months=None, paid=False, start_on=None, name="",
                    address="", note="", referred_by=None, device_limit=None, status="active",
                    paid_until=None, email=None):
        """account: a phone number or an email address (email= adds an email to a phone
        account); paid: the member paid the tier's plan (its price and term; no months or
        paid_until then); device_limit None takes the tier's (0: no limit); password None:
        the member sets one by registering in the app."""
        phone = None if "@" in account else account
        email = account if "@" in account else email
        return self._write("POST", "/admin/users", json={
            "phone": phone, "email": email, "password": password, "tier": tier,
            "months": months, "paid_until": str(paid_until) if paid_until else None,
            "paid": paid, "start_on": str(start_on) if start_on else None, "name": name,
            "address": address, "note": note, "referred_by": referred_by,
            "device_limit": device_limit, "status": status})["user"]

    def update_user(self, user_id, fields):
        """fields are sent as given; use None to clear referred_by / onboarded_on."""
        fields = {key: (str(value) if hasattr(value, "isoformat") else value)
                  for key, value in fields.items()}
        return self._write("PATCH", "/admin/users/%d" % user_id, json=fields)["user"]

    def renew(self, user_id, periods=0, months=None, note=""):
        """periods: terms of the member's plan paid, each at its price; or months with no
        money."""
        return self._write("POST", "/admin/users/%d/renew" % user_id, json={
            "periods": periods, "months": months, "note": note})["user"]

    def unbind(self, user_id, device_id=None):
        params = {"device_id": device_id} if device_id else None
        return self._write("DELETE", "/admin/users/%d/devices" % user_id, params=params)

    # ---- API keys ----
    def create_key(self, name, scope, user_id=None, bands=()):
        """{"key": the key, shown only now, "api_key": its record}; a reseller's (scope member)
        reads bands (none: its own) and replaces its key before."""
        return self._write("POST", "/admin/keys", json={"name": name, "scope": scope,
                                                        "user_id": user_id, "bands": list(bands)})

    def revoke_key(self, key_id):
        return self._write("DELETE", "/admin/keys/%d" % key_id)["api_key"]

    # ---- partners ----
    def create_partner(self, name, kind, commission_pct=0, user_id=None, contact="", note=""):
        return self._write("POST", "/admin/partners", json={
            "name": name, "kind": kind, "commission_pct": commission_pct, "user_id": user_id,
            "contact": contact, "note": note})["partner"]

    def update_partner(self, partner_id, fields):
        return self._write("PATCH", "/admin/partners/%d" % partner_id, json=fields)["partner"]

    # ---- signals ----
    def publish_signal(self, action, code, position_pct, bands, price_ref=None, name="", note="",
                       strategy="", client_id=None):
        """Follow / add / reduce / clear to the bands (a strategy: its one band).  client_id
        makes retries safe; price_ref=None uses the real-time price."""
        return self._write("POST", "/admin/signals", json={
            "action": action, "code": code, "position_pct": position_pct, "name": name,
            "price_ref": price_ref, "note": note, "strategy": strategy,
            "client_id": client_id, "bands": list(bands)})["signal"]

    def publish_watch(self, items, bands, days=5, strategy="", note="", client_id=None):
        """items: [{"code", "name", "note", "price_ref"}], only code is required; they leave
        the pool of each band after `days`."""
        return self._write("POST", "/admin/watch", json={
            "items": items, "days": days, "strategy": strategy, "note": note,
            "client_id": client_id, "bands": list(bands)})["signals"]

    def retract_signal(self, signal_id, reason=""):
        return self._write("POST", "/admin/signals/%d/retract" % signal_id,
                           json={"reason": reason})["signal"]

    # ---- backup ----
    def backup(self, adopt=False):
        """Pull a snapshot into the mirror; returns its revision (None without a mirror).
        OtherDatabase: the server holds another database (adopt takes it); StaleServer: the
        same one at an older revision."""
        if self.mirror is None:
            return None
        snapshot = self.snapshot()
        outcome = self.mirror.save(snapshot, adopt)
        local = self.mirror.load_latest()
        if outcome == OTHER:
            raise OtherDatabase(
                "the server holds another database than the local backup (server revision %s, %d "
                "members; backup revision %s, %d members). Reset on purpose: back up with adopt "
                "(followapp-admin backup --adopt; the console's Back up now asks), the backup moves "
                "aside into previous/; lost: run `followapp-admin restore` to put the backup back"
                % (snapshot["revision"], len(snapshot.get("users") or []), local["revision"],
                   len(local.get("users") or [])),
                {"revision": snapshot["revision"], "users": len(snapshot.get("users") or [])},
                {"revision": local["revision"], "users": len(local.get("users") or [])})
        if outcome == OLDER:
            raise StaleServer(
                "server revision %s is older than the local backup %s of the same database: the "
                "server lost data; run `followapp-admin restore` to put the backup back"
                % (snapshot["revision"], local["revision"]))
        return snapshot["revision"]

    def backup_matches(self, overview):
        """Whether the local backup is of the server's database (None: no backup yet)."""
        local = self.mirror.load_latest() if self.mirror else None
        return None if local is None else local.get("dataset", "") == overview.get("dataset", "")

    def restore(self, snapshot=None, force=False):
        snapshot = snapshot or (self.mirror.load_latest() if self.mirror else None)
        if snapshot is None:
            raise AdminError("no snapshot to restore")
        snapshot = {key: value for key, value in snapshot.items() if key != "mirrored_at"}
        result = self._request("POST", "/admin/restore", json={"snapshot": snapshot,
                                                                "force": force})
        return result["revision"]
