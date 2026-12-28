"""The admin's hold on members: accounts opened without a password (the member sets it by
registering), the blacklist, and deleting a member."""

import pytest

from test_accounts import PASSWORD, register, registered, request_code
from test_applications import apply, decide
from test_billing import enable, file_order
from test_server import DEVICE, add_user, bearer, login, token_of


@pytest.fixture
def server(make_server):
    return make_server(trial_approval=True)


def users(server, headers):
    return {user["id"]: user for user in server.get("/admin/users", headers=headers).json()}


def block(server, headers, **body):
    return server.post("/admin/blocklist", headers=headers, json=body)


def test_the_member_sets_the_password_of_an_account_the_admin_opened(server, admin_headers, sms, mail):
    # a trial on this phone before: claiming an opened account is no trial
    apply(server, "t@example.com")
    decide(server, admin_headers, "t@example.com", "approved")
    registered(server, mail, "t@example.com")
    # an application of the phone, then the admin opens the account instead of approving it
    apply(server, "13800000001")
    created = server.post("/admin/users", headers=admin_headers, json={
        "phone": "13800000001", "email": "m@example.com", "tier": "high", "months": 3})
    assert created.status_code == 200, created.text
    user = created.json()["user"]
    assert user["password_set"] is False
    assert {a["account"]: a["status"] for a in server.get("/admin/applications", headers=admin_headers).json()}[
        "13800000001"] == "registered"
    assert login(server, "13800000001", "anything").status_code == 401
    # 注册 with a code (no application needed): the password, the membership as it was
    assert request_code(server, "13800000001").status_code == 202
    body = register(server, "13800000001", sms.last_code())
    assert body.status_code == 200, body.text
    assert (body.json()["user"]["id"], body.json()["user"]["tier"]) == (user["id"], "high")
    assert users(server, admin_headers)[user["id"]]["password_set"] is True
    # the email is the same member: it logs in with that password, registering says so
    assert login(server, "m@example.com", PASSWORD, device_id=DEVICE).json()["user"]["id"] == user["id"]
    for account in ("13800000001", "m@example.com"):
        assert request_code(server, account).json()["detail"]["code"] == "account_exists"
    actions = [row["action"] for row in server.get("/admin/audit?user_id=%d" % user["id"], headers=admin_headers).json()]
    assert "password_set" in actions


def test_a_member_on_the_blacklist_is_out_and_stays_out(server, admin_headers):
    enable(server, admin_headers)
    user = add_user(server, admin_headers, phone="13800000001", email="b@example.com")["user"]
    token = token_of(server)
    order = file_order(server, token, "high").json()
    blocked = block(server, admin_headers, user_id=user["id"], note="转卖信号")
    assert blocked.json()["user_id"] == user["id"]
    # logged out, no login, its pending order rejected, both its phone and email listed
    assert server.get("/api/me", headers=bearer(token)).status_code == 401
    assert login(server).status_code == 401
    listed = users(server, admin_headers)[user["id"]]
    assert (listed["blocked"], listed["status"], listed["entitled"]) == (True, "disabled", False)
    assert server.get("/admin/orders?status=rejected", headers=admin_headers).json()[0]["id"] == order["id"]
    entries = server.get("/admin/blocklist", headers=admin_headers).json()
    assert sorted((e["kind"], e["account"], e["user_id"], e["note"]) for e in entries) == [
        ("email", "b@example.com", user["id"], "转卖信号"), ("phone", "13800000001", user["id"], "转卖信号")]
    # its status stays disabled while it is on the list
    refused = server.patch("/admin/users/%d" % user["id"], headers=admin_headers, json={"status": "active"})
    assert refused.status_code == 409
    # deleted, its phone and email still may not apply, get a code or be added again
    assert server.delete("/admin/users/%d" % user["id"], headers=admin_headers).status_code == 200
    for account in ("13800000001", "b@example.com"):
        assert apply(server, account).json()["detail"]["code"] == "blocked"
        assert request_code(server, account).json()["detail"]["code"] == "blocked"
    again = server.post("/admin/users", headers=admin_headers, json={"email": "b@example.com", "tier": "high"})
    assert again.status_code == 409
    # off the list (one entry takes the member's others with it): they may apply again
    assert server.delete("/admin/blocklist/%d" % entries[0]["id"], headers=admin_headers).status_code == 200
    assert server.get("/admin/blocklist", headers=admin_headers).json() == []
    assert apply(server, "13800000001").json() == {"status": "pending"}


def test_unblocking_a_member_makes_it_active_again(server, admin_headers):
    user = add_user(server, admin_headers)["user"]
    block(server, admin_headers, user_id=user["id"])
    (entry,) = server.get("/admin/blocklist", headers=admin_headers).json()
    server.delete("/admin/blocklist/%d" % entry["id"], headers=admin_headers)
    assert users(server, admin_headers)[user["id"]]["status"] == "active"
    assert login(server).status_code == 200


def test_blacklisting_an_applicant(server, admin_headers):
    apply(server, "s@example.com")
    # an account that is a member's blocks the member
    add_user(server, admin_headers, phone="13800000001")
    assert block(server, admin_headers, account="+86 138 0000 0001").json()["user_id"] is not None
    assert block(server, admin_headers, account="s@example.com", note="广告").json()["user_id"] is None
    statuses = {a["account"]: a["status"] for a in server.get("/admin/applications", headers=admin_headers).json()}
    assert statuses["s@example.com"] == "rejected"
    assert apply(server, "s@example.com").json()["detail"]["code"] == "blocked"
    # one of an account or a member; only the admin
    assert block(server, admin_headers).status_code == 422
    assert block(server, admin_headers, account="x@example.com", user_id=1).status_code == 422
    assert server.post("/admin/blocklist", json={"account": "x@example.com"}).status_code == 401
    assert server.delete("/admin/blocklist/99", headers=admin_headers).status_code == 404


def test_deleting_a_member_keeps_the_books_and_frees_the_phone(server, admin_headers, mail, clock):
    enable(server, admin_headers)
    apply(server, "d@example.com")
    decide(server, admin_headers, "d@example.com", "approved")
    member = registered(server, mail, "d@example.com")
    user_id, token = member["user"]["id"], member["token"]
    server.patch("/admin/users/%d" % user_id, headers=admin_headers, json={"tier": "high"})
    server.post("/admin/users/%d/renew" % user_id, headers=admin_headers, json={"periods": 1})
    file_order(server, token, "high")
    assert server.delete("/admin/users/%d" % user_id, headers=admin_headers).status_code == 200
    assert user_id not in users(server, admin_headers)
    assert server.get("/api/me", headers=bearer(token)).status_code == 401
    # the payment stays for the revenue report, the pending order and the application go
    assert [p["amount"] for p in server.get("/admin/payments?user_id=%d" % user_id, headers=admin_headers).json()] == [399]
    assert server.get("/admin/orders?user_id=%d" % user_id, headers=admin_headers).json() == []
    assert server.get("/admin/applications", headers=admin_headers).json() == []
    actions = [row["action"] for row in server.get("/admin/audit?user_id=%d" % user_id, headers=admin_headers).json()]
    assert actions[0] == "user_deleted"
    # the same phone and account apply and register again, a trial again
    assert apply(server, "d@example.com").json() == {"status": "pending"}
    decide(server, admin_headers, "d@example.com", "approved")
    clock.advance(minutes=2)
    assert registered(server, mail, "d@example.com")["user"]["tier"] == "trial"
    assert server.delete("/admin/users/999", headers=admin_headers).status_code == 404


def test_the_console_sees_which_members_expired(server, admin_headers, clock):
    user = add_user(server, admin_headers, months=1)["user"]
    assert users(server, admin_headers)[user["id"]]["expired"] is False
    clock.advance(days=40)
    assert users(server, admin_headers)[user["id"]]["expired"] is True
