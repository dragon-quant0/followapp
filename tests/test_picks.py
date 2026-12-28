from followapp.picks import DEFAULT_PICK_POSITION, MAX_ACTIVE_PICKS
from test_server import add_user, bearer, token_of, trade


def watch(server, headers, code="300750.XSHE", days=1):
    response = server.post("/admin/watch", headers=headers,
                           json={"items": [{"code": code}], "days": days, "bands": ["b1"]})
    assert response.status_code == 200, response.text
    return response.json()["signals"][0]


def follow(server, headers, code, pct=20):
    response = server.post("/admin/signals", headers=headers,
                           json={"action": "follow", "code": code, "position_pct": pct, "bands": ["b1"]})
    assert response.status_code == 200, response.text
    return response.json()["signal"]


def clear(server, headers, code):
    response = server.post("/admin/signals", headers=headers,
                           json={"action": "clear", "code": code, "position_pct": 0, "bands": ["b1"]})
    assert response.status_code == 200, response.text
    return response.json()["signal"]


def test_members_pick_watch_items_and_trades_with_a_position(server, admin_headers):
    add_user(server, admin_headers)
    token = token_of(server)
    item = watch(server, admin_headers)
    opened = trade(server, admin_headers, "follow", 20, 1400.0).json()["signal"]
    add = trade(server, admin_headers, "add", 30, 1500.0).json()["signal"]
    picked = server.put("/api/picks/%d" % item["id"], headers=bearer(token))
    assert picked.status_code == 200
    assert (picked.json()["position_pct"], picked.json()["state"]) == (DEFAULT_PICK_POSITION, "active")
    chosen = server.put("/api/picks/%d" % opened["id"], headers=bearer(token), json={"position_pct": 15})
    assert chosen.json()["position_pct"] == 15
    # picking it again changes the position
    again = server.put("/api/picks/%d" % opened["id"], headers=bearer(token), json={"position_pct": 25})
    assert again.json()["position_pct"] == 25
    assert server.put("/api/picks/%d" % opened["id"], headers=bearer(token),
                      json={"position_pct": 0}).status_code == 422
    refused = server.put("/api/picks/%d" % add["id"], headers=bearer(token))
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "not_pickable"
    assert server.put("/api/picks/999", headers=bearer(token)).status_code == 422
    listed = server.get("/api/picks", headers=bearer(token)).json()
    assert sorted((p["signal_id"], p["position_pct"]) for p in listed) == [
        (item["id"], DEFAULT_PICK_POSITION), (opened["id"], 25)]
    assert server.delete("/api/picks/%d" % item["id"], headers=bearer(token)).json() == {"ok": True}
    assert [p["signal_id"] for p in server.get("/api/picks", headers=bearer(token)).json()] == [opened["id"]]
    snapshot = server.get("/admin/snapshot", headers=admin_headers).json()
    assert [(row["signal_id"], row["position_pct"]) for row in snapshot["picks"]] == [(opened["id"], 25)]


def test_at_most_four_active_picks_per_member(server, admin_headers):
    add_user(server, admin_headers)
    add_user(server, admin_headers, phone="13800000002")
    first, second = token_of(server), token_of(server, account="13800000002")
    codes = ("300750.XSHE", "600519.XSHG", "159915.XSHE", "000001.XSHE", "000002.XSHE")
    items = [watch(server, admin_headers, code) for code in codes]
    assert MAX_ACTIVE_PICKS == 4
    for item in items[:MAX_ACTIVE_PICKS]:
        assert server.put("/api/picks/%d" % item["id"], headers=bearer(first)).status_code == 200
    full = server.put("/api/picks/%d" % items[4]["id"], headers=bearer(first))
    assert full.status_code == 409 and full.json()["detail"] == {"code": "too_many_picks", "limit": 4}
    # changing the position of a pick held is not a new one
    assert server.put("/api/picks/%d" % items[0]["id"], headers=bearer(first),
                      json={"position_pct": 10}).status_code == 200
    assert server.get("/api/picks", headers=bearer(second)).json() == []
    server.delete("/api/picks/%d" % items[0]["id"], headers=bearer(first))
    assert server.put("/api/picks/%d" % items[4]["id"], headers=bearer(first)).status_code == 200


def test_expired_watch_items_and_old_trades_leave_the_picks(server, admin_headers, clock):
    add_user(server, admin_headers)
    token = token_of(server)
    item = watch(server, admin_headers, "300750.XSHE", days=1)
    opened = follow(server, admin_headers, "600519.XSHG")
    for signal in (item, opened):
        server.put("/api/picks/%d" % signal["id"], headers=bearer(token))
    clear(server, admin_headers, "600519.XSHG")
    # the watch item expired; the trade closed this month stays without counting
    clock.advance(days=3)
    listed = server.get("/api/picks", headers=bearer(token)).json()
    assert [(p["signal_id"], p["state"]) for p in listed] == [(opened["id"], "kept")]
    assert server.put("/api/picks/%d" % item["id"], headers=bearer(token)).status_code == 422
    # next month the closed trade is in the statements, not the picks
    clock.advance(days=30)
    assert server.get("/api/picks", headers=bearer(token)).json() == []


def test_quotes_cover_the_picks(server, admin_headers):
    add_user(server, admin_headers)
    token = token_of(server)
    opened = follow(server, admin_headers, "300750.XSHE")
    server.post("/admin/watch", headers=admin_headers, json={"items": [{"code": "600519.XSHG"}], "days": 1, "bands": ["b1"]})
    server.put("/api/picks/%d" % opened["id"], headers=bearer(token))
    codes = {q["code"] for q in server.get("/api/quotes", headers=bearer(token)).json()}
    assert "300750.XSHE" in codes
