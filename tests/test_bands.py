"""Capital bands (followapp/bands.py): each band is a portfolio of its own, the console
publishes to the bands it picks, a strategy to its band, members choose theirs when they
apply and move with the admin's approval, and a band takes a number of members at most."""

import sqlite3

from conftest import DATA_KEY
from test_accounts import register, request_code
from test_applications import apply
from test_server import add_user, bearer, push_member, token_of, trade
from followapp.server.store import Store


def positions(server, headers, band=None, strategy=None):
    query = "?band=%s" % band if band else "?strategy=%s" % strategy if strategy else ""
    return {(p["band"], p["code"]): p["position_pct"] for p in server.get("/admin/positions" + query, headers=headers).json()}


def codes(rows):
    return [(row["action"], row["band"]) for row in rows]


def test_each_band_is_a_portfolio_of_its_own(server, admin_headers, jpush):
    small, small_token = push_member(server, admin_headers, "rid-small", phone="13800000001", band="b1")
    _, large_token = push_member(server, admin_headers, "rid-large", phone="13800000002", band="b2")
    both = trade(server, admin_headers, "follow", 30, bands=["b1", "b2"]).json()
    assert codes(both["signals"]) == [("follow", "b1"), ("follow", "b2")]
    trade(server, admin_headers, "add", 50, bands=["b1"])
    assert positions(server, admin_headers) == {("b1", "600519.XSHG"): 50, ("b2", "600519.XSHG"): 30}
    assert positions(server, admin_headers, band="b2") == {("b2", "600519.XSHG"): 30}
    # each band's position is checked; one band refusing publishes nothing anywhere
    refused = trade(server, admin_headers, "reduce", 10, bands=["b1", "b3"])
    assert refused.status_code == 409 and "200–500万" in refused.json()["detail"]
    assert trade(server, admin_headers, "follow", 20, bands=["b2"]).status_code == 409
    assert positions(server, admin_headers, band="b1") == {("b1", "600519.XSHG"): 50}
    assert trade(server, admin_headers, bands=["b9"]).status_code == 422
    # members see and get their band's tickets only
    assert codes(server.get("/api/signals", headers=bearer(small_token)).json()) == [("add", "b1"), ("follow", "b1")]
    assert codes(server.get("/api/signals", headers=bearer(large_token)).json()) == [("follow", "b2")]
    assert [p["position_pct"] for p in server.get("/api/positions", headers=bearer(large_token)).json()] == [30]
    assert jpush.registration_ids() == ["rid-small", "rid-large", "rid-small"]
    watch = server.post("/admin/watch", headers=admin_headers, json={
        "items": [{"code": "300750", "price_ref": 50.0}], "bands": ["b2"]}).json()["signals"]
    assert server.get("/api/watch", headers=bearer(small_token)).json() == []
    assert [s["id"] for s in server.get("/api/watch", headers=bearer(large_token)).json()] == [watch[0]["id"]]
    assert server.post("/api/signals/%d/ack" % watch[0]["id"], headers=bearer(small_token)).status_code == 404
    acks = server.get("/admin/signals/%d/acks" % both["signals"][1]["id"], headers=admin_headers).json()
    assert acks["entitled_users"] == 1
    # without bands, a ticket goes to the default band; the console lists a band's
    assert trade(server, admin_headers, "clear", 0).json()["signal"]["band"] == "b1"
    assert codes(server.get("/admin/signals?band=b2", headers=admin_headers).json()) == [("watch", "b2"), ("follow", "b2")]
    assert server.get("/api/statements/current", headers=bearer(small_token)).json()["holdings"] == []
    assert len(server.get("/api/statements/current", headers=bearer(large_token)).json()["holdings"]) == 1
    assert small["band"] == "b1"


def test_a_strategy_publishes_to_the_band_its_code_names(server, admin_headers):
    assert trade(server, admin_headers, strategy="s3", bands=["b1"]).json()["signal"]["band"] == "b1"
    (row,) = server.get("/admin/strategies", headers=admin_headers).json()
    assert (row["name"], row["band"]) == ("s3", "b1")
    # one band, and another only once it holds nothing in the one before
    assert trade(server, admin_headers, code="000001.XSHE", strategy="s3", bands=["b1", "b2"]).status_code == 422
    moved = trade(server, admin_headers, code="000001.XSHE", strategy="s3", bands=["b3"])
    assert moved.status_code == 409 and moved.json()["detail"]["codes"] == ["600519.XSHG"]
    assert server.post("/admin/watch", headers=admin_headers, json={
        "items": [{"code": "300750"}], "strategy": "s3", "bands": ["b3"]}).status_code == 409
    trade(server, admin_headers, "clear", 0, strategy="s3", bands=["b1"])
    assert trade(server, admin_headers, strategy="s3", bands=["b3"]).json()["signal"]["band"] == "b3"
    assert [s["band"] for s in server.get("/admin/strategies", headers=admin_headers).json()] == ["b3"]
    assert positions(server, admin_headers, band="b3") == {("b3", "600519.XSHG"): 20}
    assert server.get("/admin/statements?band=b3", headers=admin_headers).json() == []
    # a ticket names its bands
    assert server.post("/admin/signals", headers=admin_headers, json={
        "action": "follow", "code": "300750.XSHE", "position_pct": 10, "price_ref": 50}).status_code == 422


def test_members_choose_a_band_and_the_admin_confirms_it(make_server, admin_headers, sms):
    server = make_server(trial_approval=True)
    assert server.post("/api/applications", json={"account": "13900000001", "band": "b9"}).status_code == 422
    assert server.post("/api/applications", json={"account": "13900000001"}).status_code == 422
    assert server.post("/api/applications", json={"account": "13900000001", "band": "b2"}).status_code == 202
    (application,) = server.get("/admin/applications", headers=admin_headers).json()
    assert application["band"] == "b2"
    # approving confirms the band chosen
    server.patch("/admin/applications/%d" % application["id"], headers=admin_headers, json={"status": "approved"})
    assert request_code(server, "13900000001").status_code == 202
    member = register(server, "13900000001", sms.last_code()).json()
    assert (member["user"]["band"], member["user"]["band_label"]) == ("b2", "50–200万")
    token, user_id = member["token"], member["user"]["id"]
    # the member asks to move; the admin confirms, or rejects another time
    asked = server.put("/api/band-request", headers=bearer(token), json={"band": "b3"}).json()
    assert (asked["band"], asked["band_request"]) == ("b2", "b3")
    moved = server.post("/admin/users/%d/band-request" % user_id, headers=admin_headers, json={"approve": True}).json()
    assert (moved["user"]["band"], moved["user"]["band_request"]) == ("b3", "")
    server.put("/api/band-request", headers=bearer(token), json={"band": "b1"})
    kept = server.post("/admin/users/%d/band-request" % user_id, headers=admin_headers, json={"approve": False}).json()
    assert (kept["user"]["band"], kept["user"]["band_request"]) == ("b3", "")
    assert server.post("/admin/users/%d/band-request" % user_id, headers=admin_headers,
                       json={"approve": True}).status_code == 409
    # its own band withdraws a request; the admin does not choose a member's band for it
    server.put("/api/band-request", headers=bearer(token), json={"band": "b4"})
    assert server.put("/api/band-request", headers=bearer(token), json={"band": "b3"}).json()["band_request"] == ""
    server.patch("/admin/users/%d" % user_id, headers=admin_headers, json={"band": "b1"})
    assert server.get("/api/me", headers=bearer(token)).json()["band"] == "b3"
    actions = [row["action"] for row in server.get("/admin/audit?user_id=%d" % user_id, headers=admin_headers).json()]
    assert {"band_requested", "band_approved", "band_rejected"} <= set(actions)


def test_a_full_band_takes_no_new_member(server, make_server, admin_headers, mail):
    server.patch("/admin/bands/b4", headers=admin_headers, json={"capacity": 1})
    add_user(server, admin_headers, phone="13800000001", band="b4")
    full = server.post("/admin/users", headers=admin_headers, json={"phone": "13800000002", "tier": "high", "band": "b4"})
    assert full.status_code == 409 and full.json()["detail"]["code"] == "band_full"
    other = add_user(server, admin_headers, phone="13800000003", band="b1")["user"]
    server.put("/api/band-request", headers=bearer(token_of(server, account="13800000003")), json={"band": "b4"})
    assert server.post("/admin/users/%d/band-request" % other["id"], headers=admin_headers,
                       json={"approve": True}).json()["detail"]["code"] == "band_full"
    b4 = {b["key"]: b for b in server.get("/admin/bands", headers=admin_headers).json()}["b4"]
    assert (b4["capacity"], b4["taken"], b4["left"], b4["members"]) == (1, 1, 0, 1)
    # without the approval a registration chooses its band; a full one is refused, none too
    response = server.post("/api/codes", json={"account": "r@example.com", "purpose": "register"})
    assert response.status_code == 202
    unchosen = server.post("/api/register", json={
        "account": "r@example.com", "code": mail.last_code(), "password": "secret123",
        "device_id": "device-0009", "device_name": "phone", "platform": "android"})
    assert unchosen.status_code == 422 and unchosen.json()["detail"]["code"] == "band_invalid"
    refused = server.post("/api/register", json={
        "account": "r@example.com", "code": mail.last_code(), "password": "secret123", "band": "b4",
        "device_id": "device-0009", "device_name": "phone", "platform": "android"})
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "band_full"
    # neither spent the code
    assert server.post("/api/register", json={
        "account": "r@example.com", "code": mail.last_code(), "password": "secret123", "band": "b1",
        "device_id": "device-0009", "device_name": "phone", "platform": "android"}).status_code == 200
    # approving an application into a full band is refused too
    approval = make_server("approval", trial_approval=True)
    approval.patch("/admin/bands/b2", headers=admin_headers, json={"capacity": 1})
    for account in ("a@example.com", "b@example.com"):
        approval.post("/api/applications", json={"account": account, "band": "b2"})
    first, second = sorted(approval.get("/admin/applications", headers=admin_headers).json(), key=lambda a: a["id"])
    assert approval.patch("/admin/applications/%d" % first["id"], headers=admin_headers,
                          json={"status": "approved"}).status_code == 200
    assert approval.patch("/admin/applications/%d" % second["id"], headers=admin_headers,
                          json={"status": "approved"}).json()["detail"]["code"] == "band_full"


def test_the_admin_adds_and_closes_bands(server, admin_headers):
    added = server.post("/admin/bands", headers=admin_headers, json={"label": "1000万以上"}).json()
    assert (added["key"], added["sort"], added["enabled"]) == ("b5", 5, True)
    assert server.get("/api/config").json()["bands"][-1] == {"key": "b5", "label": "1000万以上"}
    server.patch("/admin/bands/b5", headers=admin_headers, json={"enabled": False, "label": "千万"})
    assert [b["key"] for b in server.get("/api/config").json()["bands"]] == ["b1", "b2", "b3", "b4"]
    assert server.post("/api/applications", json={"account": "c@example.com", "band": "b5"}).status_code == 422
    assert server.patch("/admin/bands/b9", headers=admin_headers, json={"label": "x"}).status_code == 404
    assert server.get("/admin/bands").status_code == 401


def test_a_reseller_s_key_reads_its_band(server, admin_headers):
    reseller = add_user(server, admin_headers, phone="13800000001", tier="reseller", band="b2")["user"]
    key = server.post("/admin/keys", headers=admin_headers, json={
        "name": "shop", "scope": "member", "user_id": reseller["id"]}).json()["key"]
    trade(server, admin_headers, bands=["b1"])
    trade(server, admin_headers, code="000001.XSHE", bands=["b2"])
    assert [s["code"] for s in server.get("/api/signals", headers=bearer(key)).json()] == ["000001.XSHE"]


def test_a_band_goes_only_when_nothing_uses_it(server, admin_headers):
    # the default band stays; an unused one goes; one in use says what uses it
    assert server.delete("/admin/bands/b1", headers=admin_headers).json()["detail"]["code"] == "band_default"
    added = server.post("/admin/bands", headers=admin_headers, json={"label": "1000万以上"}).json()
    assert server.delete("/admin/bands/%s" % added["key"], headers=admin_headers).status_code == 200
    assert [b["key"] for b in server.get("/admin/bands", headers=admin_headers).json()] == ["b1", "b2", "b3", "b4"]
    add_user(server, admin_headers, band="b2")
    trade(server, admin_headers, bands=["b3"])
    for key, uses in (("b2", {"members": 1}), ("b3", {"tickets": 1})):
        refused = server.delete("/admin/bands/%s" % key, headers=admin_headers)
        assert refused.status_code == 409 and refused.json()["detail"] == {"code": "band_in_use", "uses": uses}
    assert server.delete("/admin/bands/b9", headers=admin_headers).status_code == 404


def test_a_member_back_in_a_full_band_needs_a_seat(server, admin_headers):
    from test_billing import enable, file_order
    enable(server, admin_headers)
    lapsed = add_user(server, admin_headers, phone="13800000001", paid_until="2026-10-01")["user"]
    add_user(server, admin_headers, phone="13800000002")
    server.patch("/admin/bands/b1", headers=admin_headers, json={"capacity": 1})
    token = token_of(server)
    for refused in (file_order(server, token, "high"),
                    server.post("/admin/users/%d/renew" % lapsed["id"], headers=admin_headers, json={"months": 1}),
                    server.patch("/admin/users/%d" % lapsed["id"], headers=admin_headers, json={"paid_until": "2027-06-01"})):
        assert refused.status_code == 409 and refused.json()["detail"]["code"] == "band_full"
    server.patch("/admin/bands/b1", headers=admin_headers, json={"capacity": 2})
    assert file_order(server, token, "high").status_code == 200
