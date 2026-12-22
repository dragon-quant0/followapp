"""The revenue share: splits from a month on, a month's figures and what makes them up, and
the read-only page of the people who share the revenue."""

from datetime import datetime, timedelta, timezone

import pytest

from followapp.schemas import Snapshot
from followapp.server.store import SNAPSHOT_TABLES
from followapp.shares import SplitError, check_holders, divide, recovery, split_for
from test_billing import enable, file_order
from test_server import add_user, bearer, token_of

SPLIT = [{"name": "管理者", "pct": 55}, {"name": "甲", "pct": 20}, {"name": "乙", "pct": 25}]


def save(server, headers, holders=SPLIT, note=""):
    return server.post("/admin/shares", headers=headers, json={"holders": holders, "note": note})


def report(server, headers, month=None):
    response = server.get("/admin/shares/report" + ("?month=%s" % month if month else ""), headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_split_names_everyone_once_and_adds_up_to_100():
    assert check_holders(SPLIT)[0] == {"name": "管理者", "pct": 55.0}
    for holders in ([], [{"name": "a", "pct": 60}, {"name": "b", "pct": 30}],
                    [{"name": "a", "pct": 50}, {"name": "a", "pct": 50}],
                    [{"name": " ", "pct": 100}], [{"name": "a", "pct": 33.333}, {"name": "b", "pct": 66.667}]):
        with pytest.raises(SplitError):
            check_holders(holders)
    # every cent goes to someone
    thirds = [{"pct": 33.33}, {"pct": 33.33}, {"pct": 33.34}]
    assert divide(10000, thirds) == [3333, 3333, 3334] and sum(divide(101, thirds)) == 101
    splits = [{"id": 1, "since": "2026-10"}, {"id": 2, "since": "2026-11"}, {"id": 3, "since": "2026-11"}]
    assert [split_for(splits, month) and split_for(splits, month)["id"]
            for month in ("2026-09", "2026-10", "2026-12")] == [None, 1, 3]


def test_the_month_s_payments_less_commissions_are_shared(server, admin_headers):
    assert save(server, admin_headers, [{"name": "a", "pct": 90}]).status_code == 422
    assert save(server, admin_headers, note="三人合伙").status_code == 200
    partner = server.post("/admin/partners", headers=admin_headers, json={
        "name": "团队", "kind": "team", "commission_pct": 10}).json()["partner"]
    enable(server, admin_headers, price=1000)
    # a member's order and a payment recorded in the console at the plan's price
    add_user(server, admin_headers, phone="13800000001", tier="trial", referred_by=partner["id"])
    order = file_order(server, token_of(server), "high").json()
    server.post("/admin/orders/%d/confirm" % order["id"], headers=admin_headers, json={})
    add_user(server, admin_headers, phone="13800000002", tier="high", paid=True)
    figures = report(server, admin_headers)["figures"]
    assert (figures["gross"], figures["commission"], figures["net"], figures["payments"]) == (2000, 100, 1900, 2)
    assert [(h["name"], h["amount"]) for h in figures["holders"]] == [("管理者", 1045), ("甲", 380), ("乙", 475)]
    rows = report(server, admin_headers)["payments"]
    assert [(r["amount"], r["commission"], r["partner"], r["order_id"] is not None) for r in rows] == [
        (1000, 100, "团队", True), (1000, 0, "", False)]
    assert rows[1]["member"] == "#2 138****0002"


def test_a_new_split_holds_from_its_month_and_the_months_before_keep_theirs(server, admin_headers, clock):
    enable(server, admin_headers, price=1000)
    november = clock.now
    clock.now = november - timedelta(days=20)
    save(server, admin_headers, [{"name": "管理者", "pct": 100}])
    add_user(server, admin_headers, phone="13800000001", paid=True)
    clock.now = november
    save(server, admin_headers)
    add_user(server, admin_headers, phone="13800000002", paid=True)
    october = report(server, admin_headers, "2026-10")
    assert [(h["name"], h["amount"]) for h in october["figures"]["holders"]] == [("管理者", 1000)]
    current = report(server, admin_headers)
    assert current["month"] == "2026-11" and len(current["figures"]["holders"]) == 3
    assert [m["month"] for m in current["summary"][:2]] == ["2026-11", "2026-10"]
    assert [s["since"] for s in current["splits"]] == ["2026-10", "2026-11"]
    assert server.get("/admin/shares/report?month=2026-13", headers=admin_headers).status_code == 422


def test_running_costs_come_out_first_and_a_prepaid_year_until_it_is_paid():
    def paid(month, amount):
        return {"paid_on": month + "-05", "kind": "renewal", "amount": amount, "commission": 0}
    costs = [{"id": 1, "name": "存储桶", "kind": "monthly", "amount": 50, "since": "2026-12", "until": ""},
             {"id": 2, "name": "服务器（包年）", "kind": "prepaid", "amount": 500, "since": "2026-12", "until": ""}]
    payments = [paid("2026-12", 300), paid("2027-01", 200), paid("2027-02", 1000)]
    months = recovery(payments, costs, "2027-03")
    # in the order they fell due. December: 300 pays the bucket and 250 of the year; January:
    # 200 more of the year, its bucket waits; February: the year's last 50 and two buckets,
    # then 850 is shared; March: only the bucket, unpaid
    assert [(m, months[m]["deducted"], months[m]["outstanding"]) for m in sorted(months)] == [
        ("2026-12", 300, 250), ("2027-01", 200, 100), ("2027-02", 150, 0), ("2027-03", 0, 50)]
    assert [(line["name"], line["due"], line["deducted"], line["left"]) for line in months["2027-02"]["lines"]] == [
        ("服务器（包年）", "2026-12", 50, 0), ("存储桶", "2027-01", 50, 0), ("存储桶", "2027-02", 50, 0)]
    # a monthly cost ended is due no more after its last month
    costs[0]["until"] = "2027-01"
    assert recovery(payments, costs, "2027-03")["2027-02"]["deducted"] == 100


def test_the_console_adds_costs_from_this_month_and_they_are_shared_after(server, admin_headers, clock):
    save(server, admin_headers)
    enable(server, admin_headers, price=1000)
    add = server.post("/admin/shares/costs", headers=admin_headers,
                      json={"name": "服务器（包年）", "kind": "prepaid", "amount": 500})
    assert add.status_code == 200
    server.post("/admin/shares/costs", headers=admin_headers, json={"name": "存储桶", "kind": "monthly", "amount": 50})
    assert server.post("/admin/shares/costs", headers=admin_headers,
                       json={"name": "x", "kind": "yearly", "amount": 5}).status_code == 422
    add_user(server, admin_headers, phone="13800000001", paid=True)
    current = report(server, admin_headers)
    figures = current["figures"]
    assert (figures["net"], figures["costs"], figures["outstanding"], figures["shared"]) == (1000, 550, 0, 450)
    assert sum(h["amount"] for h in figures["holders"]) == 450
    assert [(c["name"], c["recovered"], c["left"]) for c in current["costs"]] == [("服务器（包年）", 500, 0), ("存储桶", 50, 0)]
    costs = server.get("/admin/shares", headers=admin_headers).json()["costs"]
    bucket, year = costs[1]["id"], costs[0]["id"]
    assert costs[0]["since"] == current["month"] == "2026-11"
    assert server.post("/admin/shares/costs/%d/end" % year, headers=admin_headers).status_code == 409
    assert server.post("/admin/shares/costs/%d/end" % bucket, headers=admin_headers).status_code == 200
    # a cost that counted in a finished month stays; one of this month goes
    clock.now = clock.now + timedelta(days=40)
    assert server.delete("/admin/shares/costs/%d" % year, headers=admin_headers).status_code == 409
    clock.now = clock.now - timedelta(days=40)
    assert server.delete("/admin/shares/costs/%d" % year, headers=admin_headers).status_code == 200
    viewer = server.post("/admin/shares/viewers", headers=admin_headers, json={"name": "甲"}).json()["key"]
    shared = server.get("/api/share/report", headers=bearer(viewer)).json()
    assert [line["name"] for line in shared["cost_lines"]] == ["存储桶"]


def test_memberships_without_money_and_plan_changes_show_in_the_month(server, admin_headers, clock):
    # the audit trail's times are the real ones
    clock.now = datetime.now(timezone.utc)
    user = add_user(server, admin_headers, tier="mid")["user"]
    server.post("/admin/users/%d/renew" % user["id"], headers=admin_headers, json={"months": 2})
    server.patch("/admin/users/%d" % user["id"], headers=admin_headers, json={"paid_until": "2029-01-01"})
    server.patch("/admin/users/%d" % user["id"], headers=admin_headers, json={"note": "朋友"})
    enable(server, admin_headers, price=800)
    month = report(server, admin_headers)
    assert [(r["kind"], r["months"]) for r in month["unpaid"]] == [("subscription", 3), ("renewal", 2)]
    assert [e["changes"] for e in month["edits"]] == [{"paid_until": "2029-01-01"}]
    assert month["plan_changes"][-1] == {"at": month["plan_changes"][-1]["at"], "tier": "high",
                                         "changes": {"enabled": True, "price": 800, "months": 3}}


def test_the_people_who_share_read_the_report_with_their_link(server, admin_headers):
    save(server, admin_headers)
    created = server.post("/admin/shares/viewers", headers=admin_headers, json={"name": "甲"}).json()
    key, key_id = created["key"], created["api_key"]["id"]
    assert key.startswith("fk_s_") and created["api_key"]["scope"] == "share"
    seen = server.get("/api/share/report", headers=bearer(key))
    assert seen.status_code == 200 and len(seen.json()["figures"]["holders"]) == 3
    # read only: nothing of the admin's, the members' or the publisher's
    for path in ("/admin/shares", "/admin/users", "/api/signals", "/api/me"):
        assert server.get(path, headers=bearer(key)).status_code == 401, path
    assert server.post("/admin/signals", headers=bearer(key), json={}).status_code in (401, 422)
    add_user(server, admin_headers)
    assert server.get("/api/share/report", headers=bearer(token_of(server))).status_code == 401
    assert [v["name"] for v in server.get("/admin/shares", headers=admin_headers).json()["viewers"]] == ["甲"]
    assert server.delete("/admin/shares/viewers/%d" % key_id, headers=admin_headers).status_code == 200
    assert server.get("/api/share/report", headers=bearer(key)).status_code == 401
    assert server.delete("/admin/shares/viewers/999", headers=admin_headers).status_code == 404


def test_a_member_sees_its_own_payments_and_orders_at_the_price_shown(server, admin_headers):
    enable(server, admin_headers, price=399)
    add_user(server, admin_headers, tier="mid")
    add_user(server, admin_headers, phone="13800000002", tier="high", paid=True)
    token = token_of(server)
    stale = server.post("/api/orders", headers=bearer(token), json={"tier": "high", "amount": 299})
    assert stale.status_code == 409 and stale.json()["detail"] == {"code": "price_changed", "price": 399}
    order = file_order(server, token, "high").json()
    server.post("/admin/orders/%d/confirm" % order["id"], headers=admin_headers, json={})
    mine = server.get("/api/payments", headers=bearer(token)).json()
    assert [(p["kind"], p["amount"], p["order_id"]) for p in mine] == [
        ("subscription", 399, order["id"]), ("subscription", 0, None)]


def test_the_snapshot_keeps_every_table(server, admin_headers, make_server):
    assert set(SNAPSHOT_TABLES) <= set(Snapshot.model_fields)
    save(server, admin_headers)
    server.post("/admin/shares/costs", headers=admin_headers, json={"name": "存储桶", "kind": "monthly", "amount": 50})
    server.patch("/admin/bands/b1", headers=admin_headers, json={"label": "小资金", "capacity": 5})
    server.post("/admin/blocklist", headers=admin_headers, json={"account": "13900000009", "note": "x"})
    snapshot = server.get("/admin/snapshot", headers=admin_headers).json()
    fresh = make_server("fresh")
    assert fresh.post("/admin/restore", headers=admin_headers, json={"snapshot": snapshot}).status_code == 200
    assert len(fresh.get("/admin/shares", headers=admin_headers).json()["splits"]) == 1
    assert [c["name"] for c in fresh.get("/admin/shares", headers=admin_headers).json()["costs"]] == ["存储桶"]
    band = fresh.get("/admin/bands", headers=admin_headers).json()[0]
    assert (band["label"], band["capacity"]) == ("小资金", 5)
    assert len(fresh.get("/admin/blocklist", headers=admin_headers).json()) == 1
