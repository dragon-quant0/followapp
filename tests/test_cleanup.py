"""Test servers remove the network test's members, tickets and keys, and the demo data."""

from test_server import bearer


def member(server, admin_headers, email, tier="high"):
    response = server.post("/admin/users", headers=admin_headers, json={
        "email": email, "password": "secret123", "tier": tier, "paid": True})
    assert response.status_code == 200, response.text
    return response.json()["user"]["id"]


def ticket(server, headers, action, code, client_id, **extra):
    response = server.post("/admin/signals", headers=headers, json=dict(
        {"action": action, "code": code, "position_pct": 10 if action != "clear" else 0,
         "client_id": client_id, "bands": ["b1"]}, **extra))
    assert response.status_code == 200, response.text
    return response.json()["signal"]["id"]


def test_the_network_tests_data_goes_and_the_rest_stays(make_server, admin_headers):
    server = make_server(log_codes=True)
    real = member(server, admin_headers, "owner@qq.com")
    member(server, admin_headers, "cloud-test-1@example.com", tier="trial")
    member(server, admin_headers, "cloud-reseller-1@example.com", tier="reseller")
    demo = member(server, admin_headers, "demo-1@example.org")
    watch = server.post("/admin/watch", headers=admin_headers,
                        json={"items": [{"code": "600519.XSHG"}], "days": 3, "bands": ["b1"]}).json()["signals"][0]["id"]
    kept = ticket(server, admin_headers, "follow", "300750.XSHE", "owner-1")
    ticket(server, admin_headers, "follow", "600519.XSHG", "cloud-test-1-follow")
    ticket(server, admin_headers, "clear", "600519.XSHG", "cloud-test-1-clear")
    key = server.post("/admin/keys", headers=admin_headers, json={"name": "cloud-test-quant-1", "scope": "publish"})
    server.post("/admin/keys", headers=admin_headers, json={"name": "quant", "scope": "publish"})
    removed = server.post("/admin/test/cleanup", headers=admin_headers, json={"what": "network"})
    assert removed.status_code == 200
    assert {k: removed.json()[k] for k in ("members", "tickets", "keys")} == {"members": 2, "tickets": 2, "keys": 1}
    assert sorted(u["id"] for u in server.get("/admin/users", headers=admin_headers).json()) == [real, demo]
    signals = server.get("/admin/signals", headers=admin_headers).json()
    assert sorted(s["id"] for s in signals) == [watch, kept]
    # the watch item the test's follow ticket had converted is unmarked again
    assert next(s for s in signals if s["id"] == watch)["converted_signal_id"] is None
    assert [k["name"] for k in server.get("/admin/keys", headers=admin_headers).json()] == ["quant"]
    assert server.get("/api/signals", headers=bearer(key.json()["key"])).status_code == 401
    e2e = member(server, admin_headers, "demo-e2e-abc-1@example.org")
    # a ticket published through the console has no client_id: removed by its id
    console_ticket = ticket(server, admin_headers, "follow", "601318.XSHG", None, price_ref=50.0)
    removed = server.post("/admin/test/cleanup", headers=admin_headers,
                          json={"what": "e2e", "signal_ids": [console_ticket, 9999]}).json()
    assert (removed["members"], removed["tickets"]) == (1, 1)
    assert e2e not in [u["id"] for u in server.get("/admin/users", headers=admin_headers).json()]
    assert console_ticket not in [s["id"] for s in server.get("/admin/signals", headers=admin_headers).json()]
    demo_removed = server.post("/admin/test/cleanup", headers=admin_headers, json={"what": "demo"}).json()
    assert demo_removed["members"] == 1
    assert [u["id"] for u in server.get("/admin/users", headers=admin_headers).json()] == [real]


def test_only_test_servers_clean_up(server, admin_headers):
    assert server.post("/admin/test/cleanup", headers=admin_headers, json={"what": "network"}).status_code == 404
