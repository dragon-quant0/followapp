"""The demo data fills every tab of the console and the revenue report, and goes again."""

from datetime import date

from followapp.admin import demo
from followapp.admin.client import AdminClient

from conftest import ADMIN_TOKEN


def test_demo_data_fills_the_console_and_is_removed(make_server):
    server = make_server(log_codes=True)
    client = AdminClient("http://testserver", ADMIN_TOKEN, http=server)
    made = demo.seed(client, plans=True, today=date(2026, 11, 4), run="t1", member_api=server)
    assert (made["members"], made["orders"]) == (len(demo.MEMBERS), 2)
    assert made["payments"] > made["members"]
    report = server.get("/admin/reports/revenue?months=6", headers={"Authorization": "Bearer " + ADMIN_TOKEN}).json()
    # payments are of the day they are recorded
    assert report["months"][0]["revenue"] > 0
    signals = client.list_signals()
    assert {s["action"] for s in signals} == {"watch", "follow", "add", "reduce", "clear"}
    assert all(s["client_id"].startswith("demo-t1-") for s in signals if s.get("client_id"))
    vip = next(p for p in client.call("GET", "/admin/plans") if p["tier"] == "vip")
    assert (vip["enabled"], vip["capacity"]) == (True, 20)
    removed = demo.clear(client)
    assert removed["members"] == len(demo.MEMBERS) + len(demo.TRIALS_WITH_ORDERS)
    assert client.list_users() == [] and client.list_signals() == []
