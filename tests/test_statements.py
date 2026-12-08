import asyncio
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from followapp.server.market import MarketData
from followapp.server.statement_job import KEEP_MONTHS, StatementJob
from followapp.statements import build_statement, previous_month
from test_server import trade

TZ = ZoneInfo("Asia/Shanghai")


def ticket(id, action, pct, price, at, code="600519.XSHG", **extra):
    return dict(dict(id=id, action=action, code=code, name="茅台" if code.startswith("6") else "宁德",
                     position_pct=pct, price_ref=price, created_at=at, retracted=0), **extra)


TICKETS = [
    ticket(1, "follow", 20, 100.0, "2026-11-20T02:00:00+00:00"),
    ticket(2, "add", 30, 110.0, "2026-12-03T02:00:00+00:00"),
    ticket(3, "clear", 0, 121.0, "2026-12-10T02:00:00+00:00", entry_price=103.3333,
           change_pct=17.1, held_days=20, entry_signal_id=1),
    ticket(4, "follow", 10, 50.0, "2026-12-15T02:00:00+00:00", code="300750.XSHE"),
    ticket(5, "follow", 10, 10.0, "2027-01-02T02:00:00+00:00", code="000001.XSHE"),
    ticket(6, "add", 50, 60.0, "2026-12-16T02:00:00+00:00", code="300750.XSHE", retracted=1),
]
AT = datetime(2027, 1, 1, 0, 5, tzinfo=timezone.utc)


def test_a_month_adds_up_weight_times_change_between_the_tickets():
    body = build_statement(date(2026, 12, 1), TICKETS, {"600519.XSHG": {"price": 105.0}},
                           {"300750.XSHE": 55.0}, TZ, AT)
    contributions = {c["code"]: c["contribution_pct"] for c in body["contributions"]}
    # 20% from November's close 105 to 110, then 30% from 110 to 121; 10% from 50 to 55
    assert contributions == {"600519.XSHG": 3.95, "300750.XSHE": 1.0}
    assert body["return_pct"] == 4.95 and body["month"] == "2026-12" and not body["preview"]
    assert [f["id"] for f in body["fills"]] == [2, 3, 4]
    assert body["fills"][1]["position_pct"] == 0.0
    assert body["closed"] == [{"code": "600519.XSHG", "name": "茅台",
                               "opened_at": "2026-11-20T02:00:00+00:00",
                               "closed_at": "2026-12-10T02:00:00+00:00", "entry_price": 103.3333,
                               "exit_price": 121.0, "change_pct": 17.1, "held_days": 20}]
    assert body["holdings"][0]["code"] == "300750.XSHE"
    assert (body["holdings"][0]["close_price"], body["holdings"][0]["change_pct"]) == (55.0, 10.0)
    assert body["marks"] == {"300750.XSHE": {"price": 55.0, "name": "宁德"}}
    assert body["stale"] == []


def test_without_the_previous_marks_a_holding_starts_from_its_entry():
    body = build_statement(date(2026, 12, 1), TICKETS, {}, {"300750.XSHE": 55.0}, TZ, AT)
    assert body["contributions"][1] == {"code": "600519.XSHG", "name": "茅台",
                                        "contribution_pct": 5.0}


def test_a_holding_without_a_close_is_reported_stale():
    body = build_statement(date(2026, 12, 1), TICKETS, {}, {}, TZ, AT)
    assert body["stale"] == ["300750.XSHE"]
    assert body["marks"]["300750.XSHE"]["price"] == 50.0
    assert body["return_pct"] == 5.0


def test_month_arithmetic():
    assert previous_month(date(2027, 1, 15)) == date(2026, 12, 1)
    assert previous_month(date(2026, 3, 1)) == date(2026, 2, 1)


def run(job):
    return asyncio.run(job.run_once())


def test_the_job_makes_last_month_once_and_carries_its_marks(server, admin_headers, clock,
                                                              tencent):
    store = server.app.state.store
    job = StatementJob(store, MarketData(fetch=tencent), TZ, clock)
    trade(server, admin_headers, "follow", 20, 1400.0)
    clock.advance(days=16)
    trade(server, admin_headers, "add", 30, 1500.0)
    assert run(job) is None  # October: nothing yet
    clock.now = datetime(2026, 11, 30, 16, 10, tzinfo=timezone.utc)  # 1 December 00:10 China
    november = run(job)
    assert november["month"] == "2026-11"
    # 20% from 1400 to 1500, then 30% from 1500 to the last close 1448.04
    assert november["return_pct"] == round(20 * (1500 / 1400 - 1) + 30 * (1448.04 / 1500 - 1), 2)
    assert november["holdings"][0]["close_price"] == 1448.04
    assert run(job) is None
    clock.now = datetime(2026, 12, 10, 2, 0, tzinfo=timezone.utc)
    trade(server, admin_headers, "clear", 0, 1600.0)
    clock.now = datetime(2026, 12, 31, 16, 30, tzinfo=timezone.utc)
    december = run(job)
    assert december["return_pct"] == round(30 * (1600 / 1448.04 - 1), 2)
    assert december["closed"][0]["exit_price"] == 1600.0 and december["holdings"] == []
    assert [body["month"] for body in store.list_statements()] == ["2026-12", "2026-11"]


def test_the_server_keeps_the_last_twelve_months(server):
    store = server.app.state.store
    for month in range(1, 15):
        store.put_statement("2026-%02d" % month if month <= 12 else "2027-%02d" % (month - 12),
                            {"month": "m%d" % month}, KEEP_MONTHS)
    assert len(store.list_statements()) == 12
    assert store.get_statement("2026-02") is None and store.get_statement("2026-03") is not None


def test_members_read_the_statements_and_this_month_so_far(server, admin_headers, clock):
    from test_server import add_user, bearer, token_of
    add_user(server, admin_headers)
    token = token_of(server)
    trade(server, admin_headers, "follow", 20, 1400.0)
    current = server.get("/api/statements/current", headers=bearer(token)).json()
    assert current["preview"] is True and current["month"] == "2026-11"
    assert current["holdings"][0]["close_price"] == 1448.04
    assert server.get("/api/statements", headers=bearer(token)).json() == []
    assert server.get("/api/statements/2026-10", headers=bearer(token)).status_code == 404
    assert server.get("/api/statements/oct", headers=bearer(token)).status_code == 422
    assert server.post("/admin/statements/2026-11", headers=admin_headers).status_code == 422
    clock.now = datetime(2026, 11, 30, 16, 10, tzinfo=timezone.utc)
    made = server.post("/admin/statements/2026-11", headers=admin_headers)
    assert made.status_code == 200 and made.json()["month"] == "2026-11"
    listed = server.get("/api/statements", headers=bearer(token)).json()
    assert [(s["month"], s["fills"], s["holdings"]) for s in listed] == [("2026-11", 1, 1)]
    assert "marks" not in server.get("/api/statements/2026-11", headers=bearer(token)).json()
    assert server.post("/admin/statements/2026-11", headers=bearer(token)).status_code == 401
