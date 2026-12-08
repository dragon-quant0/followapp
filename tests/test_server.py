import sqlite3

import pytest

from conftest import DATA_KEY
from followapp.server.store import SCHEMA_VERSION, Store

DEVICE = "device-0001"


def add_user(server, headers, phone="13800000001", tier="high", **extra):
    body = {"phone": phone, "password": "secret123", "tier": tier,
            "name": "u" + (phone or extra.get("email", "x@"))[-2:]}
    body.update(extra)
    response = server.post("/admin/users", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def login(server, account="13800000001", password="secret123", device_id=DEVICE):
    return server.post("/api/login", json={"account": account, "password": password,
                                           "device_id": device_id, "device_name": "test phone",
                                           "platform": "android"})


def token_of(server, **kwargs):
    response = login(server, **kwargs)
    assert response.status_code == 200, response.text
    return response.json()["token"]


def bearer(token):
    return {"Authorization": "Bearer %s" % token}


def push_member(server, headers, rid="rid-1", phone="13800000001", **extra):
    """A member whose phone registered with JPush; returns the member and the token."""
    user = add_user(server, headers, phone=phone, **extra)["user"]
    token = token_of(server, account=phone)
    assert server.post("/api/devices", headers=bearer(token),
                       json={"registration_id": rid}).status_code == 200
    return user, token


def trade(server, headers, action="follow", pct=20, price=100.0, code="600519.XSHG", **extra):
    body = {"action": action, "code": code, "name": "maotai", "position_pct": pct,
            "price_ref": price}
    body.update(extra)
    return server.post("/admin/signals", headers=headers, json=body)


# ---- membership ----
def test_admin_requires_token(server):
    assert server.get("/admin/users").status_code == 401


@pytest.mark.parametrize("tier, months, paid_until, devices, label", [
    ("trial", None, "2026-12-04", 1, "尝鲜用户"),
    ("mid", None, "2027-02-04", 1, "中端用户"),
    ("high", None, "2027-11-04", 1, "高端用户"),
    ("high", 24, "2028-11-04", 1, "高端用户"),
    ("vip", None, "2027-11-04", 1, "尊享用户"),
    ("vvip", None, None, 1, "至尊用户"),
    ("reseller", None, "2027-11-04", 0, "中间商"),
])
def test_tier_defaults_on_creation(server, admin_headers, tier, months, paid_until, devices,
                                   label):
    user = add_user(server, admin_headers, tier=tier, months=months, amount=999)["user"]
    assert (user["paid_until"], user["device_limit"], user["tier_label"]) == (paid_until, devices,
                                                                              label)
    assert user["lifetime"] is (paid_until is None)
    assert user["reseller"] is (tier == "reseller") and user["registered_via"] == "admin"
    assert user["entitled"] is True
    payments = server.get("/admin/payments", headers=admin_headers).json()
    assert payments[0]["amount"] == 999
    assert payments[0]["kind"] == {"trial": "trial", "vvip": "lifetime"}.get(tier, "subscription")


def test_the_trader_sets_expiry_and_devices(server, admin_headers):
    user = add_user(server, admin_headers, tier="mid", paid_until="2026-12-31",
                    device_limit=2)["user"]
    assert (user["paid_until"], user["device_limit"]) == ("2026-12-31", 2)
    changed = server.patch("/admin/users/%d" % user["id"], headers=admin_headers,
                           json={"paid_until": "2027-06-30", "device_limit": 0}).json()["user"]
    assert (changed["paid_until"], changed["device_limit"]) == ("2027-06-30", 0)
    assert server.patch("/admin/users/%d" % user["id"], headers=admin_headers,
                        json={"device_limit": 21}).status_code == 422


def test_renewal_extends_from_expiry_and_records_payment(server, admin_headers):
    user = add_user(server, admin_headers, tier="mid")["user"]
    renewed = server.post("/admin/users/%d/renew" % user["id"], headers=admin_headers,
                          json={"months": 1, "amount": 300}).json()["user"]
    assert renewed["paid_until"] == "2027-03-04"
    kinds = [p["kind"] for p in server.get("/admin/payments?user_id=%d" % user["id"],
                                           headers=admin_headers).json()]
    assert kinds == ["subscription", "renewal"]


def test_upgrade_to_lifetime_and_back(server, admin_headers):
    user = add_user(server, admin_headers, tier="vip")["user"]
    vvip = server.patch("/admin/users/%d" % user["id"], headers=admin_headers,
                        json={"tier": "vvip"}).json()["user"]
    assert vvip["lifetime"] is True and vvip["tier_label"] == "至尊用户"
    assert server.post("/admin/users/%d/renew" % user["id"], headers=admin_headers,
                       json={"months": 12}).status_code == 422
    assert server.patch("/admin/users/%d" % user["id"], headers=admin_headers,
                        json={"tier": "vip"}).status_code == 422
    vip = server.patch("/admin/users/%d" % user["id"], headers=admin_headers,
                       json={"tier": "vip", "paid_until": "2027-12-31"}).json()["user"]
    assert vip["paid_until"] == "2027-12-31"


def test_email_accounts(server, admin_headers):
    user = add_user(server, admin_headers, phone=None, email="Li.Ming@Example.com")["user"]
    assert (user["phone"], user["email"]) == (None, "li.ming@example.com")
    assert login(server, account=" LI.MING@example.com").status_code == 200
    assert server.post("/admin/users", headers=admin_headers, json={
        "email": "li.ming@example.com", "password": "secret123", "tier": "mid"}).status_code == 409
    assert server.post("/admin/users", headers=admin_headers, json={
        "password": "secret123", "tier": "mid"}).status_code == 422
    other = add_user(server, admin_headers, phone="+86 138-0000-0002")["user"]
    assert other["phone"] == "13800000002"
    assert server.patch("/admin/users/%d" % other["id"], headers=admin_headers,
                        json={"email": "li.ming@example.com"}).status_code == 409
    assert server.patch("/admin/users/%d" % user["id"], headers=admin_headers,
                        json={"email": None}).status_code == 422
    assert login(server, account="not an account").status_code == 422


def test_members_do_not_see_the_admin_notes(server, admin_headers):
    add_user(server, admin_headers, note="pays late", address="Room 1")
    me = server.get("/api/me", headers=bearer(token_of(server))).json()
    assert me["tier"] == "high" and not {"note", "address", "referred_by"} & set(me)


@pytest.mark.parametrize("fields", [{"paid_until": "2026-11-03"}, {"status": "paused"}])
def test_expired_or_paused_members_get_no_signals(server, admin_headers, fields):
    user = add_user(server, admin_headers)["user"]
    token = token_of(server)
    server.patch("/admin/users/%d" % user["id"], headers=admin_headers, json=fields)
    response = server.get("/api/signals", headers=bearer(token))
    assert response.status_code == 403 and response.json()["detail"]["code"] == "not_entitled"
    assert server.get("/api/me", headers=bearer(token)).json()["entitled"] is False


def test_membership_expires_with_the_clock(server, admin_headers, clock):
    add_user(server, admin_headers, tier="mid")
    token = token_of(server)
    clock.advance(days=92)
    assert server.get("/api/me", headers=bearer(token)).json()["entitled"] is True
    clock.advance(days=1)
    assert server.get("/api/me", headers=bearer(token)).json()["entitled"] is False


# ---- one device per member, traceable; resellers have no limit ----
def test_one_device_per_member(server, admin_headers):
    user = add_user(server, admin_headers)["user"]
    token = token_of(server)
    assert login(server).status_code == 200
    second = login(server, device_id="device-0002")
    assert second.status_code == 409 and second.json()["detail"]["code"] == "device_limit"
    devices = server.get("/admin/users/%d/devices" % user["id"], headers=admin_headers).json()
    assert [d["device_id"] for d in devices] == [DEVICE]
    server.delete("/admin/users/%d/devices?device_id=%s" % (user["id"], DEVICE),
                  headers=admin_headers)
    assert server.get("/api/me", headers=bearer(token)).status_code == 401
    assert login(server, device_id="device-0002").status_code == 200
    actions = [row["action"] for row in server.get("/admin/audit?user_id=%d" % user["id"],
                                                   headers=admin_headers).json()]
    assert {"user_created", "device_bound", "login", "login_rejected_device",
            "device_unbound"} <= set(actions)


def test_device_limit_can_be_raised(server, admin_headers):
    add_user(server, admin_headers, device_limit=2)
    assert login(server).status_code == 200
    assert login(server, device_id="device-0002").status_code == 200
    assert login(server, device_id="device-0003").status_code == 409


def test_resellers_use_any_number_of_devices_until_they_are_members_again(server, admin_headers,
                                                                          clock):
    user = add_user(server, admin_headers, tier="reseller")["user"]
    tokens = []
    for i in range(6):
        clock.advance(minutes=1)
        tokens.append(token_of(server, device_id="device-%04d" % i))
    member = server.patch("/admin/users/%d" % user["id"], headers=admin_headers,
                          json={"tier": "high"}).json()
    assert member["user"]["device_limit"] == 1
    devices = server.get("/admin/users/%d/devices" % user["id"], headers=admin_headers).json()
    assert [d["device_id"] for d in devices] == ["device-0005"]
    assert server.get("/api/me", headers=bearer(tokens[0])).status_code == 401
    assert server.get("/api/me", headers=bearer(tokens[-1])).status_code == 200
    assert login(server, device_id="device-0001").status_code == 409


def test_password_change_and_disable_revoke_tokens(server, admin_headers):
    user = add_user(server, admin_headers)["user"]
    token = token_of(server)
    server.patch("/admin/users/%d" % user["id"], headers=admin_headers,
                 json={"password": "another456"})
    assert server.get("/api/me", headers=bearer(token)).status_code == 401
    token = token_of(server, password="another456")
    server.patch("/admin/users/%d" % user["id"], headers=admin_headers, json={"status": "disabled"})
    assert server.get("/api/me", headers=bearer(token)).status_code == 401
    assert login(server, password="another456").status_code == 401


def test_login_lockout(server, admin_headers):
    add_user(server, admin_headers)
    for _ in range(5):
        assert login(server, password="bad-pass").status_code == 401
    assert login(server).status_code == 429


# ---- partners and commissions ----
def test_partner_commission_report(server, admin_headers):
    referrer = add_user(server, admin_headers, phone="13800000009")["user"]
    customer = server.post("/admin/partners", headers=admin_headers, json={
        "name": "old customer", "kind": "customer", "user_id": referrer["id"],
        "commission_pct": 10}).json()["partner"]
    assert server.post("/admin/partners", headers=admin_headers, json={
        "name": "x", "kind": "customer"}).status_code == 422
    referred = add_user(server, admin_headers, phone="13800000002", tier="high", amount=10000,
                        referred_by=customer["id"])["user"]
    server.post("/admin/users/%d/renew" % referred["id"], headers=admin_headers,
                json={"months": 12, "amount": 8000})
    report = server.get("/admin/partners/%d/report" % customer["id"], headers=admin_headers).json()
    assert report["revenue"] == 18000 and report["commission"] == 1800
    assert [u["id"] for u in report["users"]] == [referred["id"]]
    assert server.post("/admin/users", headers=admin_headers, json={
        "phone": "13800000003", "password": "secret123", "tier": "mid",
        "referred_by": 99}).status_code == 422


# ---- signals ----
def test_trade_tickets_follow_the_position(server, admin_headers):
    assert trade(server, admin_headers, action="clear", pct=0).status_code == 409
    assert trade(server, admin_headers, code="gzmt").status_code == 422
    assert trade(server, admin_headers, pct=20, price=100).status_code == 200
    assert trade(server, admin_headers, pct=20, price=100).status_code == 409
    assert trade(server, admin_headers, action="add", pct=10, price=110).status_code == 409
    assert trade(server, admin_headers, action="add", pct=30, price=130).status_code == 200
    positions = server.get("/admin/positions", headers=admin_headers).json()
    assert positions[0]["position_pct"] == 30 and positions[0]["entry_price"] == pytest.approx(110)


def test_price_and_name_come_from_the_quote(server, admin_headers):
    opened = trade(server, admin_headers, code="sh600519", price=None, name="").json()["signal"]
    assert opened["code"] == "600519.XSHG"
    assert opened["price_ref"] == 1448.04 and opened["name"] == "贵州茅台"
    cleared = trade(server, admin_headers, action="clear", pct=0, code="600519",
                    price=None, name="").json()["signal"]
    assert cleared["name"] == "贵州茅台" and cleared["change_pct"] == 0.0


def test_quote_outage_needs_a_typed_price(server, admin_headers, tencent):
    tencent.down = True
    missing = trade(server, admin_headers, price=None)
    assert missing.status_code == 422 and "enter the price" in missing.text
    assert trade(server, admin_headers, code="000002", price=None).status_code == 422
    assert trade(server, admin_headers, price=100).status_code == 200


def test_watch_items_get_names_and_prices(server, admin_headers):
    signals = server.post("/admin/watch", headers=admin_headers, json={
        "items": [{"code": "300750"}, {"code": "159915"}, {"code": "000002"}]}).json()["signals"]
    got = {s["code"]: (s["name"], s["price_ref"]) for s in signals}
    assert got == {"300750.XSHE": ("宁德时代", 250.10), "159915.XSHE": ("创业板ETF易方达", 2.552),
                   "000002.XSHE": ("", None)}


def test_admin_stock_search_by_pinyin_or_code(server, admin_headers):
    hits = server.get("/admin/stocks?q=gzmt", headers=admin_headers).json()
    assert [(h["code"], h["name"], h["price"]) for h in hits] == [
        ("600519.XSHG", "贵州茅台", 1448.04)]
    assert [h["code"] for h in server.get("/admin/stocks?q=159915", headers=admin_headers).json()] \
        == ["159915.XSHE"]
    beijing = server.get("/admin/stocks?q=920019", headers=admin_headers).json()
    assert [(h["code"], h["name"], h["price"]) for h in beijing] == [("920019.BJ", "铜冠矿建", 14.2)]
    quotes = server.get("/admin/quotes?codes=600519,sz300750", headers=admin_headers).json()
    assert sorted(q["code"] for q in quotes) == ["300750.XSHE", "600519.XSHG"]
    assert server.get("/admin/quotes?codes=abc", headers=admin_headers).status_code == 422


def test_app_quotes_cover_watch_pool_and_positions(server, admin_headers, tencent):
    add_user(server, admin_headers)
    token = token_of(server)
    server.post("/admin/watch", headers=admin_headers, json={"items": [{"code": "300750"}]})
    trade(server, admin_headers, price=100)
    quotes = server.get("/api/quotes", headers=bearer(token)).json()
    assert sorted(q["code"] for q in quotes) == ["300750.XSHE", "600519.XSHG"]
    assert quotes[0]["change_pct"] is not None
    calls = len(tencent.requests)
    server.get("/api/quotes", headers=bearer(token))
    assert len(tencent.requests) == calls


def test_push_lifetime_and_publish_time(server, admin_headers, jpush):
    push_member(server, admin_headers)
    trade(server, admin_headers, price=100)
    server.post("/admin/watch", headers=admin_headers, json={"items": [{"code": "300750"}],
                                                             "days": 3})
    follow, watch = jpush.requests
    assert follow["options"]["time_to_live"] == 6 * 3600
    assert follow["options"]["classification"] == 1
    assert follow["notification"]["android"]["alert"].endswith("（11-04 14:00 发布）")
    assert watch["options"]["time_to_live"] == 86400


def test_exit_ticket_carries_the_change(server, admin_headers, clock, jpush):
    push_member(server, admin_headers, tier="vvip")
    trade(server, admin_headers, pct=20, price=100)
    clock.advance(days=12)
    reduce = trade(server, admin_headers, action="reduce", pct=10, price=115, name="").json()
    assert reduce["signal"]["name"] == "maotai"
    assert reduce["signal"]["change_pct"] == 15.0 and reduce["signal"]["held_days"] == 12
    clear = trade(server, admin_headers, action="clear", pct=0, price=90).json()["signal"]
    assert clear["change_pct"] == -10.0 and clear["entry_signal_id"] == 1
    assert server.get("/admin/positions", headers=admin_headers).json() == []
    exit_alert = jpush.requests[-1]["notification"]["android"]
    assert exit_alert["title"] == "出仓提醒" and "-10.00%" in exit_alert["alert"]


def test_watch_pool_expires_and_converts(server, admin_headers, clock, jpush):
    _, token = push_member(server, admin_headers)
    batch = server.post("/admin/watch", headers=admin_headers, json={
        "items": [{"code": "600519.XSHG", "name": "maotai"}, {"code": "300750.XSHE", "name": "catl"},
                  {"code": "000001.XSHE", "name": "pingan"}], "days": 3}).json()
    assert len(batch["signals"]) == 3 and len({s["batch_id"] for s in batch["signals"]}) == 1
    assert len(jpush.requests) == 1 and "3 只股票进入监控池" in jpush.requests[0]["notification"]["android"]["alert"]
    pool = server.get("/api/watch", headers=bearer(token)).json()
    assert len(pool) == 3
    trade(server, admin_headers, pct=10, price=100)
    pool = server.get("/api/watch", headers=bearer(token)).json()
    assert sorted(s["code"] for s in pool) == ["000001.XSHE", "300750.XSHE"]
    clock.advance(days=3, hours=2)
    assert server.get("/api/watch", headers=bearer(token)).json() == []


def test_watch_and_trade_publish_are_idempotent(server, admin_headers):
    first = server.post("/admin/watch", headers=admin_headers, json={
        "items": [{"code": "600519.XSHG"}, {"code": "300750.XSHE"}], "client_id": "w-1"}).json()
    again = server.post("/admin/watch", headers=admin_headers, json={
        "items": [{"code": "600519.XSHG"}, {"code": "300750.XSHE"}], "client_id": "w-1"}).json()
    assert again["created"] is False
    assert [s["id"] for s in again["signals"]] == [s["id"] for s in first["signals"]]
    one = trade(server, admin_headers, client_id="t-1").json()
    assert trade(server, admin_headers, client_id="t-1").json()["created"] is False
    assert one["created"] is True


def test_publish_reaches_live_apps_and_pushes_the_others(server, admin_headers, jpush):
    _, token = push_member(server, admin_headers, rid="rid-paying")
    push_member(server, admin_headers, rid="rid-expired", phone="13800000002", tier="mid",
                start_on="2026-01-01")
    with server.websocket_connect("/ws?token=%s" % token) as socket:
        assert socket.receive_json()["type"] == "hello"
        signal = trade(server, admin_headers).json()["signal"]
        message = socket.receive_json()
        assert message["type"] == "signal" and message["signal"]["id"] == signal["id"]
        server.post("/admin/watch", headers=admin_headers, json={"items": [{"code": "300750.XSHE"}]})
        assert socket.receive_json()["type"] == "signals"
        socket.send_text("ping")
        assert socket.receive_json() == {"type": "pong"}
    # the app on screen got both live; JPush was asked for nobody
    assert jpush.registration_ids() == []
    trade(server, admin_headers, code="300750.XSHE", name="catl", client_id="t-2")
    assert jpush.registration_ids() == ["rid-paying"]


def test_retract_and_acks(server, admin_headers):
    add_user(server, admin_headers)
    token = token_of(server)
    signal = trade(server, admin_headers).json()["signal"]
    retracted = server.post("/admin/signals/%d/retract" % signal["id"], headers=admin_headers,
                            json={"reason": "typo"}).json()["signal"]
    assert retracted["retracted"] is True
    assert server.get("/admin/positions", headers=admin_headers).json() == []
    assert server.post("/api/signals/%d/ack" % signal["id"], headers=bearer(token)).status_code == 200
    stats = server.get("/admin/signals/%d/acks" % signal["id"], headers=admin_headers).json()
    assert stats["acked_users"] == 1


def test_push_registration_returns_alias(server, admin_headers):
    user = add_user(server, admin_headers)["user"]
    token = token_of(server)
    response = server.post("/api/devices", headers=bearer(token), json={"registration_id": "r1"})
    assert response.json() == {"push_alias": "u%d" % user["id"]}
    devices = server.get("/admin/users/%d/devices" % user["id"], headers=admin_headers).json()
    assert devices[0]["push_registered"] is True


# ---- backup ----
def test_snapshot_restore_on_a_new_server(server, make_server, admin_headers):
    add_user(server, admin_headers)
    trade(server, admin_headers, client_id="t-1")
    token = token_of(server)
    snapshot = server.get("/admin/snapshot", headers=admin_headers).json()
    assert {"users", "devices", "trial_devices", "payments", "partners", "signals", "api_keys",
            "audit"} <= set(snapshot) and snapshot["format"] == SCHEMA_VERSION

    replacement = make_server("replacement")
    restored = replacement.post("/admin/restore", headers=admin_headers,
                                json={"snapshot": snapshot}).json()
    assert restored["revision"] == snapshot["revision"]
    assert replacement.get("/api/me", headers=bearer(token)).status_code == 200
    assert login(replacement, device_id="device-0002").status_code == 409
    assert replacement.get("/admin/positions", headers=admin_headers).json()[0]["code"] == "600519.XSHG"
    assert trade(replacement, admin_headers, client_id="t-1").json()["created"] is False
    assert replacement.post("/admin/restore", headers=admin_headers,
                            json={"snapshot": snapshot}).status_code == 409
    tampered = dict(snapshot, users=[dict(snapshot["users"][0], **{"x) VALUES (1); --": 1})])
    assert replacement.post("/admin/restore", headers=admin_headers,
                            json={"snapshot": tampered, "force": True}).status_code == 200


def test_server_keeps_its_own_latest_snapshot(server, admin_headers, tmp_path):
    add_user(server, admin_headers)
    assert (tmp_path / "server" / "latest.json").exists()


def test_a_database_of_an_older_schema_is_refused(tmp_path):
    path = str(tmp_path / "old.db")
    Store(path, DATA_KEY).close()
    conn = sqlite3.connect(path)
    conn.execute("UPDATE meta SET value = '3' WHERE key = 'schema'")
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError, match="schema 3"):
        Store(path, DATA_KEY)


def test_a_database_of_schema_4_gets_the_login_key_column(tmp_path):
    path = str(tmp_path / "v4.db")
    Store(path, DATA_KEY).close()
    conn = sqlite3.connect(path)
    conn.executescript("""DROP TABLE devices;
CREATE TABLE devices (user_id INTEGER NOT NULL, device_id TEXT NOT NULL,
    device_name TEXT NOT NULL DEFAULT '', platform TEXT NOT NULL DEFAULT 'other',
    registration_id TEXT NOT NULL DEFAULT '', bound_at TEXT NOT NULL, last_seen TEXT NOT NULL,
    PRIMARY KEY (user_id, device_id));""")
    conn.execute("UPDATE meta SET value = '4' WHERE key = 'schema'")
    conn.commit()
    conn.close()
    store = Store(path, DATA_KEY)
    columns = [row[1] for row in store._conn.execute("PRAGMA table_info(devices)")]
    assert "login_key_hash" in columns
    assert store._conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()[0] == \
        str(SCHEMA_VERSION)
    tables = {row[0] for row in store._conn.execute("SELECT name FROM sqlite_master")}
    assert {"picks", "statements"} <= tables


def test_health_answers_without_a_token(server, admin_headers):
    trade(server, admin_headers)
    assert server.get("/health").json() == {"status": "ok", "revision": 1, "latest_signal_id": 1}


def test_the_chart_of_a_ticket_stock_with_its_tickets(server, admin_headers):
    add_user(server, admin_headers)
    token = token_of(server)
    trade(server, admin_headers, price=100)
    chart = server.get("/api/kline?code=600519", headers=bearer(token)).json()
    assert chart["code"] == "600519.XSHG" and chart["name"] == "maotai"
    assert [bar["date"] for bar in chart["bars"]] == ["2026-11-02", "2026-11-03", "2026-11-04"]
    assert chart["bars"][-1] == {"date": "2026-11-04", "open": 100.0, "close": 104.0, "high": 107.0,
                                 "low": 99.0, "volume": 1000.0}
    assert chart["marks"] == [{"date": "2026-11-04", "action": "follow", "price": 100.0, "signal_id": 1}]
    other = server.get("/api/kline?code=300750", headers=bearer(token))
    assert other.status_code == 404 and other.json()["detail"]["code"] == "not_a_ticket_stock"


def test_a_replaced_phone_loses_the_live_tickets_at_its_next_ping(make_server, admin_headers):
    server = make_server(device_swaps_per_month=1)
    add_user(server, admin_headers)
    old = token_of(server)
    with server.websocket_connect("/ws?token=%s" % old) as socket:
        assert socket.receive_json()["type"] == "hello"
        socket.send_text("ping")
        assert socket.receive_json() == {"type": "pong"}
        assert login(server, device_id="device-0002").status_code == 200
        socket.send_text("ping")
        assert socket.receive_json()["type"] == "denied"
