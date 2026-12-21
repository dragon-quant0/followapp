"""The quant strategies' pause switch, and the statements the publish key reads."""

import pytest


@pytest.fixture
def quant(server, admin_headers):
    key = server.post("/admin/keys", headers=admin_headers, json={"name": "quant", "scope": "publish"}).json()["key"]
    return {"Authorization": "Bearer %s" % key}


def test_a_paused_strategy_publishes_nothing_until_resumed(server, admin_headers, quant):
    ticket = {"action": "follow", "code": "600519.XSHG", "position_pct": 20, "strategy": "s3", "client_id": "a", "bands": ["b1"]}
    # only a strategy that has published can be paused (a typo is not)
    assert server.patch("/admin/strategies/s3", headers=admin_headers, json={"paused": True}).status_code == 404
    assert server.post("/admin/signals", headers=quant, json=ticket).status_code == 200
    listed = server.patch("/admin/strategies/s3", headers=admin_headers, json={"paused": True}).json()
    assert [(s["name"], s["paused"], s["tickets"]) for s in listed] == [("s3", True, 1)]
    assert server.get("/admin/strategies", headers=admin_headers).json() == listed

    # a ticket already published still answers (a retry); a new one is refused, a manual one is not
    assert server.post("/admin/signals", headers=quant, json=ticket).json()["created"] is False
    add = dict(ticket, action="add", position_pct=30, client_id="b")
    refused = server.post("/admin/signals", headers=quant, json=add)
    assert refused.status_code == 423 and refused.json()["detail"] == {"code": "strategy_paused", "strategy": "s3"}
    assert server.post("/admin/watch", headers=quant, json={
        "items": [{"code": "300750.XSHE"}], "strategy": "s3", "bands": ["b1"]}).status_code == 423
    assert server.post("/admin/signals", headers=admin_headers, json={
        "action": "follow", "code": "300750.XSHE", "position_pct": 10, "bands": ["b1"]}).status_code == 200

    # the admin's switch, not the publish key's; audited, and in the snapshot
    assert server.patch("/admin/strategies/s3", headers=quant, json={"paused": False}).status_code == 401
    changed = [a for a in server.get("/admin/audit", headers=admin_headers).json() if a["action"] == "settings_changed"]
    assert changed[0]["detail"] == {"paused_strategies": ["s3"]}
    snapshot = server.app.state.store.export_snapshot()
    assert {"key": "paused_strategies", "value": '["s3"]'} in snapshot["settings"]

    server.patch("/admin/strategies/s3", headers=admin_headers, json={"paused": False})
    assert server.post("/admin/signals", headers=quant, json=add).status_code == 200
    assert [s["paused"] for s in server.get("/admin/strategies", headers=admin_headers).json()] == [False]


def test_the_publish_key_reads_the_statements(server, quant):
    assert server.get("/admin/statements", headers=quant).json() == []
    current = server.get("/admin/statements/current", headers=quant)
    assert current.status_code == 200 and current.json()["return_pct"] == 0
    assert server.get("/admin/statements/2026-10", headers=quant).status_code == 404
    assert server.get("/admin/statements/2026-13", headers=quant).status_code == 422
    # making a month again stays the admin's
    assert server.post("/admin/statements/2026-10", headers=quant).status_code == 401
