from followapp.server.routes import picks as picks_routes
from test_server import add_user, bearer, token_of, trade


def watch(server, headers, code="300750.XSHE", days=1):
    response = server.post("/admin/watch", headers=headers,
                           json={"items": [{"code": code}], "days": days})
    assert response.status_code == 200, response.text
    return response.json()["signals"][0]


def test_members_pick_watch_items_and_trades(server, admin_headers):
    add_user(server, admin_headers)
    token = token_of(server)
    item = watch(server, admin_headers)
    follow = trade(server, admin_headers, "follow", 20, 1400.0).json()["signal"]
    add = trade(server, admin_headers, "add", 30, 1500.0).json()["signal"]
    assert server.put("/api/picks/%d" % item["id"], headers=bearer(token)).status_code == 200
    assert server.put("/api/picks/%d" % follow["id"], headers=bearer(token)).status_code == 200
    assert server.put("/api/picks/%d" % follow["id"], headers=bearer(token)).status_code == 200
    refused = server.put("/api/picks/%d" % add["id"], headers=bearer(token))
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "not_pickable"
    assert server.put("/api/picks/999", headers=bearer(token)).status_code == 422
    picked = server.get("/api/picks", headers=bearer(token)).json()
    assert sorted(p["signal_id"] for p in picked) == [item["id"], follow["id"]]
    assert server.delete("/api/picks/%d" % item["id"], headers=bearer(token)).json() == {"ok": True}
    assert [p["signal_id"] for p in server.get("/api/picks", headers=bearer(token)).json()] == [
        follow["id"]]
    snapshot = server.get("/admin/snapshot", headers=admin_headers).json()
    assert [row["signal_id"] for row in snapshot["picks"]] == [follow["id"]]


def test_picks_are_per_member_and_limited(server, admin_headers, monkeypatch):
    add_user(server, admin_headers)
    add_user(server, admin_headers, phone="13800000002")
    first, second = token_of(server), token_of(server, account="13800000002")
    items = [watch(server, admin_headers, code) for code in ("300750.XSHE", "600519.XSHG",
                                                             "159915.XSHE")]
    monkeypatch.setattr(picks_routes, "MAX_PICKS", 2)
    for item in items[:2]:
        server.put("/api/picks/%d" % item["id"], headers=bearer(first))
    full = server.put("/api/picks/%d" % items[2]["id"], headers=bearer(first))
    assert full.status_code == 409 and full.json()["detail"] == {"code": "too_many_picks",
                                                                 "limit": 2}
    assert server.get("/api/picks", headers=bearer(second)).json() == []


def test_quotes_cover_picks_after_the_watch_pool_moved_on(server, admin_headers, clock, tencent):
    add_user(server, admin_headers)
    token = token_of(server)
    item = watch(server, admin_headers, "300750.XSHE", days=1)
    server.put("/api/picks/%d" % item["id"], headers=bearer(token))
    clock.advance(days=3)
    codes = {q["code"] for q in server.get("/api/quotes", headers=bearer(token)).json()}
    assert codes == {"300750.XSHE"}
