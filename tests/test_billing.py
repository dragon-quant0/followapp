from datetime import timedelta

import httpx

from followapp.server.hub import LIVE_SECONDS, SignalHub
from followapp.server.push import JPushClient
from followapp.server.verify import LogSender
from test_accounts import registered
from test_server import DEVICE, add_user, bearer, login, push_member, token_of

QR = "data:image/png;base64,iVBORw0KGgo="


def file_order(server, token, tier="high", **extra):
    """A member's order at the price the app shows it (the plan's now)."""
    prices = {plan["tier"]: plan["price"] for plan in
              server.get("/api/plans", headers=bearer(token)).json()["plans"]}
    return server.post("/api/orders", headers=bearer(token),
                       json=dict({"tier": tier, "amount": prices.get(tier, 0)}, **extra))


def enable(server, headers, tier="high", price=399.0, months=3, **extra):
    response = server.patch("/admin/plans/%s" % tier, headers=headers,
                            json=dict({"enabled": True, "price": price, "months": months}, **extra))
    assert response.status_code == 200, response.text
    return response.json()


# ---- run-time settings ----
def test_the_trial_and_contact_are_set_in_the_console(server, admin_headers, mail):
    assert server.get("/admin/settings", headers=admin_headers).json() == {
        "trial_days": 30, "contact": "", "payment_note": "", "payment_qr": "",
        "device_swaps_per_month": 0, "order_grace_hours": 24, "plans_in_app": False, "plans_devices": []}
    changed = server.patch("/admin/settings", headers=admin_headers,
                           json={"trial_days": 7, "contact": "WeChat: trader01"})
    assert changed.status_code == 200 and changed.json()["trial_days"] == 7
    config = server.get("/api/config").json()
    assert (config["trial_days"], config["contact"]) == (7, "WeChat: trader01")
    user = registered(server, mail, "a@example.com")["user"]
    assert user["paid_until"] == "2026-11-11"


def test_settings_are_checked(server, admin_headers):
    for body in ({"trial_days": 0}, {"device_swaps_per_month": 31},
                 {"payment_qr": "https://example.com/qr.png"}, {"payment_qr": "data:image/gif;base64,R0"}):
        assert server.patch("/admin/settings", headers=admin_headers, json=body).status_code == 422
    assert server.patch("/admin/settings", headers=admin_headers,
                        json={"payment_qr": QR}).json()["payment_qr"] == QR
    audit = server.get("/admin/audit", headers=admin_headers).json()
    assert audit[0]["action"] == "settings_changed" and audit[0]["detail"]["payment_qr"] == "<image>"


# ---- plans and orders ----
def test_plans_are_for_sale_once_the_trader_enables_them(server, admin_headers, clock):
    plans = server.get("/admin/plans", headers=admin_headers).json()
    assert [plan["tier"] for plan in plans] == ["trial", "mid", "high", "vip", "vvip", "reseller"]
    assert not any(plan["enabled"] for plan in plans)
    assert next(plan for plan in plans if plan["tier"] == "vvip")["months"] is None
    enable(server, admin_headers, price=399, note="3 个月")
    enable(server, admin_headers, "trial")
    server.patch("/admin/settings", headers=admin_headers,
                 json={"payment_note": "扫码付款后提交订单", "payment_qr": QR})
    add_user(server, admin_headers, start_on="2026-01-01")
    token = token_of(server)
    assert server.get("/api/signals", headers=bearer(token)).status_code == 403
    offer = server.get("/api/plans", headers=bearer(token)).json()
    assert [plan["tier"] for plan in offer["plans"]] == ["high"]
    assert offer["plans"][0]["price"] == 399 and offer["payment_qr"] == QR
    assert server.get("/api/plans").status_code == 401


def test_a_confirmed_order_renews_the_membership(server, admin_headers, clock):
    enable(server, admin_headers, price=399, months=3)
    user = add_user(server, admin_headers, paid_until="2026-12-01")["user"]
    token = token_of(server)
    refused = file_order(server, token, "vip")
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "not_for_sale"
    order = file_order(server, token, "high", note="张三 尾号 1234").json()
    assert (order["status"], order["price"], order["months"]) == ("pending", 399, 3)
    again = file_order(server, token, "high")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "pending_order"
    # a later price change does not touch the order
    enable(server, admin_headers, price=499, months=3)
    pending = server.get("/admin/orders?status=pending", headers=admin_headers).json()
    assert [o["id"] for o in pending] == [order["id"]]
    done = server.post("/admin/orders/%d/confirm" % order["id"], headers=admin_headers,
                       json={"note": "已收款"}).json()
    assert done["order"]["status"] == "confirmed"
    member = server.get("/api/me", headers=bearer(token)).json()
    assert member["paid_until"] == "2027-03-01"
    payment = server.get("/admin/payments?user_id=%d" % user["id"], headers=admin_headers).json()[-1]
    assert (payment["kind"], payment["amount"], payment["months"]) == ("renewal", 399, 3)
    assert payment["note"] == "order %d 已收款" % order["id"]
    twice = server.post("/admin/orders/%d/confirm" % order["id"], headers=admin_headers, json={})
    assert twice.status_code == 409
    assert server.get("/api/orders", headers=bearer(token)).json()[0]["status"] == "confirmed"


def test_an_upgrade_starts_today_and_brings_the_tier_device_limit(server, admin_headers):
    enable(server, admin_headers, "reseller", price=2000, months=12)
    enable(server, admin_headers, "vvip", price=9999)
    add_user(server, admin_headers, paid_until="2027-06-01")
    token = token_of(server)
    order = file_order(server, token, "reseller").json()
    # the order's amount is the payment's: an amount is no field of the confirmation
    assert server.post("/admin/orders/%d/confirm" % order["id"], headers=admin_headers,
                       json={"amount": 1800}).status_code == 422
    server.post("/admin/orders/%d/confirm" % order["id"], headers=admin_headers, json={})
    assert server.get("/admin/payments", headers=admin_headers).json()[-1]["amount"] == 2000
    me = server.get("/api/me", headers=bearer(token)).json()
    assert (me["tier"], me["paid_until"], me["device_limit"]) == ("reseller", "2027-11-04", 0)
    order = file_order(server, token, "vvip").json()
    server.post("/admin/orders/%d/confirm" % order["id"], headers=admin_headers, json={})
    me = server.get("/api/me", headers=bearer(token)).json()
    assert (me["tier"], me["paid_until"], me["device_limit"]) == ("vvip", None, 1)


def test_members_cancel_and_the_admin_rejects(server, admin_headers):
    enable(server, admin_headers)
    add_user(server, admin_headers)
    token = token_of(server)
    first = file_order(server, token, "high").json()
    cancelled = server.delete("/api/orders/%d" % first["id"], headers=bearer(token))
    assert cancelled.json()["status"] == "cancelled"
    second = file_order(server, token, "high").json()
    other = add_user(server, admin_headers, phone="13800000002")
    other_token = token_of(server, account="13800000002")
    assert server.delete("/api/orders/%d" % second["id"],
                         headers=bearer(other_token)).status_code == 404
    rejected = server.post("/admin/orders/%d/reject" % second["id"], headers=admin_headers,
                           json={"note": "未收到款"}).json()["order"]
    assert (rejected["status"], rejected["admin_note"]) == ("rejected", "未收到款")
    assert other["user"]["tier"] == "high"


# ---- a new phone takes the old one's place ----
def test_a_new_phone_replaces_the_old_one_a_few_times_a_month(make_server, admin_headers, jpush):
    server = make_server(device_swaps_per_month=1)
    _, old_token = push_member(server, admin_headers, rid="rid-old")
    new = login(server, device_id="device-0002")
    assert new.status_code == 200
    assert server.get("/api/me", headers=bearer(old_token)).status_code == 401
    devices = server.get("/admin/users/1/devices", headers=admin_headers).json()
    assert [device["device_id"] for device in devices] == ["device-0002"]
    audit = server.get("/admin/audit?user_id=1", headers=admin_headers).json()
    replaced = next(row for row in audit if row["action"] == "device_replaced")
    assert replaced["detail"]["replaced"] == [DEVICE]
    third = login(server, device_id="device-0003")
    assert third.status_code == 409 and third.json()["detail"]["code"] == "device_limit"
    server.patch("/admin/settings", headers=admin_headers, json={"device_swaps_per_month": 2})
    assert login(server, device_id="device-0003").status_code == 200


def test_resellers_are_never_replaced(make_server, admin_headers):
    server = make_server(device_swaps_per_month=1)
    add_user(server, admin_headers, tier="reseller")
    tokens = [token_of(server, device_id="device-%04d" % n) for n in range(1, 6)]
    assert all(server.get("/api/me", headers=bearer(t)).status_code == 200 for t in tokens)


# ---- push ----
def test_a_socket_is_live_while_the_app_pings():
    now = [1000.0]
    hub = SignalHub(clock=lambda: now[0])
    socket = object()
    hub.connect(1, socket, "phone-a")
    hub.connect(2, object(), None)
    assert hub.live_devices() == {(1, "phone-a")}
    now[0] += LIVE_SECONDS + 1
    assert hub.live_devices() == set()
    hub.seen(1, socket)
    assert hub.live_devices() == {(1, "phone-a")}


def test_jpush_retries_over_the_rate_limit_and_keeps_the_status():
    answers = [httpx.Response(429, headers={"X-Rate-Limit-Limit": "600", "X-Rate-Limit-Remaining": "0",
                                            "X-Rate-Limit-Reset": "3"},
                              json={"error": {"code": 2002, "message": "rate limited"}}),
               httpx.Response(200, headers={"X-Rate-Limit-Limit": "600", "X-Rate-Limit-Remaining": "599",
                                            "X-Rate-Limit-Reset": "60"}, json={"msg_id": "1"})]
    sleeps = []
    client = JPushClient("key", "master", sleep=sleeps.append,
                         http=httpx.Client(transport=httpx.MockTransport(lambda request: answers.pop(0))))
    assert client.notify(["rid-1", "", "rid-1"], "t", "b", {}) == 1
    status = client.status()
    assert sleeps == [3] and status["last_ok"] and status["last_error"]["code"] == 2002
    assert status["rate_limit"] == {"limit": 600, "remaining": 599, "reset": 60}
    assert client.notify([], "t", "b", {}) == 0


def test_the_overview_shows_the_push_status(server, admin_headers):
    overview = server.get("/admin/overview", headers=admin_headers).json()
    assert overview["push"]["enabled"] is True and overview["push"]["last_error"] is None


# ---- the network test reads logged codes ----
def test_logged_codes_are_readable_by_the_admin_on_test_servers(make_server, admin_headers):
    logged = make_server("logged", senders={"email": LogSender("email")}, log_codes=True)
    assert logged.post("/api/codes", json={"account": "A@example.com",
                                           "purpose": "register"}).status_code == 202
    code = logged.get("/admin/test/code?account=a@example.com&purpose=register",
                      headers=admin_headers)
    assert code.status_code == 200 and len(code.json()["code"]) == 6
    assert logged.get("/admin/test/code?account=a@example.com&purpose=register").status_code == 401
    plain = make_server("plain")
    assert plain.get("/admin/test/code?account=a@example.com&purpose=register",
                     headers=admin_headers).status_code == 404


# ---- backups ----
def test_plans_and_orders_travel_in_the_snapshot(server, make_server, admin_headers):
    enable(server, admin_headers, price=123)
    add_user(server, admin_headers)
    token = token_of(server)
    file_order(server, token, "high")
    server.patch("/admin/settings", headers=admin_headers, json={"trial_days": 9})
    snapshot = server.get("/admin/snapshot", headers=admin_headers).json()
    replacement = make_server("replacement")
    assert replacement.post("/admin/restore", headers=admin_headers,
                            json={"snapshot": snapshot}).status_code == 200
    assert replacement.get("/admin/settings", headers=admin_headers).json()["trial_days"] == 9
    assert len(replacement.get("/admin/orders", headers=admin_headers).json()) == 1
    high = next(p for p in replacement.get("/admin/plans", headers=admin_headers).json()
                if p["tier"] == "high")
    assert (high["price"], high["enabled"]) == (123, True)
    older = dict(snapshot, plans=[], settings=[], orders=[], format=8)
    again = make_server("again")
    again.post("/admin/restore", headers=admin_headers, json={"snapshot": older})
    assert len(again.get("/admin/plans", headers=admin_headers).json()) == 6


# ---- capacity per tier ----
def offer_of(server, token, tier):
    return next(p for p in server.get("/api/plans", headers=bearer(token)).json()["plans"] if p["tier"] == tier)


def test_new_buyers_stop_at_the_tiers_capacity_but_members_still_renew(server, admin_headers):
    enable(server, admin_headers, capacity=2)
    enable(server, admin_headers, tier="vip", price=999.0, months=12, capacity=1)
    enable(server, admin_headers, tier="mid", price=99.0)
    add_user(server, admin_headers)
    add_user(server, admin_headers, phone="13800000002", tier="trial")
    add_user(server, admin_headers, phone="13800000003", tier="trial")
    paying, first, second = (token_of(server, account=phone, device_id="device-%s" % phone)
                             for phone in ("13800000001", "13800000002", "13800000003"))
    high = offer_of(server, first, "high")
    assert (high["capacity"], high["seats_left"], high["sold_out"]) == (2, 1, False)
    assert offer_of(server, first, "mid")["seats_left"] is None
    assert file_order(server, first, "high").status_code == 200
    assert offer_of(server, second, "high")["sold_out"] is True
    full = file_order(server, second, "high")
    assert full.status_code == 409 and full.json()["detail"]["code"] == "sold_out"
    # another tier has its own seats; a tier without a capacity has no limit
    assert offer_of(server, second, "vip")["seats_left"] == 1
    assert file_order(server, second, "vip").status_code == 200
    assert offer_of(server, paying, "vip")["sold_out"] is True
    # its own members renew a full tier
    assert offer_of(server, paying, "high")["sold_out"] is False
    assert file_order(server, paying, "high").status_code == 200
    seats = server.get("/admin/overview", headers=admin_headers).json()["seats"]
    assert seats["high"] == {"capacity": 2, "paying": 1, "pending": 1, "left": 0}
    assert seats["vip"] == {"capacity": 1, "paying": 0, "pending": 1, "left": 0}
    assert seats["mid"]["left"] is None


# ---- the tickets while an order waits ----
def test_a_pending_order_gives_the_tickets_until_the_trader_decides(server, admin_headers):
    enable(server, admin_headers)
    add_user(server, admin_headers, start_on="2026-01-01")
    token = token_of(server)
    assert server.get("/api/signals", headers=bearer(token)).status_code == 403
    order = file_order(server, token, "high").json()
    me = server.get("/api/me", headers=bearer(token)).json()
    assert me["entitled"] is True and me["provisional_until"]
    assert server.get("/api/signals", headers=bearer(token)).status_code == 200
    server.post("/admin/orders/%d/reject" % order["id"], headers=admin_headers, json={"note": "no"})
    assert server.get("/api/signals", headers=bearer(token)).status_code == 403
    # a rejected order: no more tickets on orders for 30 days
    file_order(server, token, "high")
    assert server.get("/api/me", headers=bearer(token)).json()["entitled"] is False


def test_the_grace_ends_after_its_hours_or_when_turned_off(server, admin_headers):
    enable(server, admin_headers)
    add_user(server, admin_headers, start_on="2026-01-01")
    token = token_of(server)
    file_order(server, token, "high")
    store = server.app.state.ctx.store
    assert len(store.provisional_orders(24)) == 1
    from datetime import datetime, timedelta, timezone
    assert store.provisional_orders(24, now=datetime.now(timezone.utc) + timedelta(hours=25)) == {}
    server.patch("/admin/settings", headers=admin_headers, json={"order_grace_hours": 0})
    assert server.get("/api/me", headers=bearer(token)).json()["entitled"] is False


# ---- the revenue report ----
def test_revenue_per_month_by_kind_and_tier(server, admin_headers, clock):
    # a payment is of the day it is recorded
    november = clock.now
    clock.now = november - timedelta(days=20)
    enable(server, admin_headers, price=1000)
    user = add_user(server, admin_headers, paid=True)["user"]
    clock.now = november
    add_user(server, admin_headers, phone="13800000002", tier="trial")
    add_user(server, admin_headers, phone="13800000003", start_on="2026-11-01")
    enable(server, admin_headers, price=500)
    server.post("/admin/users/%d/renew" % user["id"], headers=admin_headers, json={"periods": 1})
    enable(server, admin_headers, price=399)
    token = token_of(server, account="13800000002")
    order = file_order(server, token, "high").json()
    server.post("/admin/orders/%d/confirm" % order["id"], headers=admin_headers, json={})
    report = server.get("/admin/reports/revenue?months=3", headers=admin_headers).json()
    assert [m["month"] for m in report["months"]] == ["2026-11", "2026-10", "2026-09"]
    november, october = report["months"][0], report["months"][1]
    assert (november["revenue"], november["payments"], november["new_members"]) == (899, 2, 1)
    assert november["by_kind"] == {"renewal": 500, "subscription": 399}
    assert november["by_tier"] == {"high": 899}
    assert (october["revenue"], october["new_members"]) == (1000, 1)
    assert report["total"] == 1899


def test_the_app_shows_its_plans_only_where_the_console_says(server, admin_headers):
    add_user(server, admin_headers, phone="13800000001")
    add_user(server, admin_headers, phone="13800000002")
    first = login(server, device_id="phone-of-the-first")
    assert first.json()["user"]["show_plans"] is False
    other = token_of(server, account="13800000002", device_id="phone-of-the-other")

    def shown(token):
        return server.get("/api/me", headers=bearer(token)).json()["show_plans"]
    # off by default; one device listed; then every device
    assert server.patch("/admin/settings", headers=admin_headers,
                        json={"plans_devices": ["phone-of-the-first"]}).json()["plans_devices"] == ["phone-of-the-first"]
    assert (shown(first.json()["token"]), shown(other)) == (True, False)
    server.patch("/admin/settings", headers=admin_headers, json={"plans_in_app": True, "plans_devices": []})
    assert (shown(first.json()["token"]), shown(other)) == (True, True)
    for wrong in ({"plans_in_app": "maybe"}, {"plans_devices": "phone"}, {"plans_devices": ["x" * 65]}):
        assert server.patch("/admin/settings", headers=admin_headers, json=wrong).status_code == 422
