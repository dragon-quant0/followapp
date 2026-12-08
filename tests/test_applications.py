"""The trial needs the admin's approval (FOLLOWAPP_TRIAL_APPROVAL): apply, approve, then register
with a code; no code before the approval."""

import pytest

from test_accounts import register, request_code
from test_server import add_user



@pytest.fixture
def server(make_server):
    return make_server(trial_approval=True)


def apply(server, account, name="王先生", note="张总介绍", band="b1"):
    return server.post("/api/applications", json={"account": account, "name": name, "note": note, "band": band})


def decide(server, headers, account, status):
    (row,) = [a for a in server.get("/admin/applications", headers=headers).json() if a["account"] == account]
    return server.patch("/admin/applications/%d" % row["id"], headers=headers, json={"status": status})


def test_an_approved_application_registers_with_a_code(server, admin_headers, sms):
    assert server.get("/api/config").json()["trial_approval"] is True
    # no application, or one not decided yet: no code is sent (no SMS paid for strangers)
    for expected in ("application_needed", "application_pending"):
        refused = request_code(server, "13900000001")
        assert refused.status_code == 403 and refused.json()["detail"]["code"] == expected
        if expected == "application_needed":
            assert apply(server, "+86 139 0000 0001").json() == {"status": "pending"}
    assert sms.sent == []
    listed = server.get("/admin/applications?status=pending", headers=admin_headers).json()
    assert [(a["account"], a["kind"], a["name"], a["note"]) for a in listed] == [
        ("13900000001", "phone", "王先生", "张总介绍")]
    assert decide(server, admin_headers, "13900000001", "approved").json()["status"] == "approved"
    assert request_code(server, "13900000001").status_code == 202
    body = register(server, "13900000001", sms.last_code()).json()
    assert body["user"]["tier"] == "trial" and body["user"]["entitled"]
    assert server.get("/admin/applications", headers=admin_headers).json()[0]["status"] == "registered"
    # registered: applying again says so, deciding again is refused
    assert apply(server, "13900000001").json()["detail"]["code"] == "account_exists"
    assert decide(server, admin_headers, "13900000001", "rejected").status_code == 409
    audit = [row["action"] for row in server.get("/admin/audit", headers=admin_headers).json()]
    assert {"application_submitted", "application_approved"} <= set(audit)


def test_a_rejected_application_gets_no_code_until_it_applies_again(server, admin_headers, mail):
    apply(server, "w@example.com")
    decide(server, admin_headers, "w@example.com", "rejected")
    refused = request_code(server, "w@example.com")
    assert refused.status_code == 403 and refused.json()["detail"]["code"] == "application_rejected"
    # a register call without a code it could have had changes nothing either
    assert register(server, "w@example.com", "123456").status_code == 400
    # applying again puts it back in the queue, with the new words
    assert apply(server, "w@example.com", note="再申请").json() == {"status": "pending"}
    pending = server.get("/admin/applications?status=pending", headers=admin_headers).json()
    assert [a["note"] for a in pending] == ["再申请"]
    assert mail.sent == []


def test_who_may_apply_and_decide(server, make_server, admin_headers):
    add_user(server, admin_headers, phone="13800000001")
    assert apply(server, "13800000001").json()["detail"]["code"] == "account_exists"
    assert apply(server, "85291234567").json()["detail"]["code"] == "account_invalid"
    # members and strangers do not see or decide applications
    apply(server, "x@example.com")
    assert server.get("/admin/applications").status_code == 401
    assert server.patch("/admin/applications/1", json={"status": "approved"}).status_code == 401
    assert server.patch("/admin/applications/99", headers=admin_headers,
                        json={"status": "approved"}).status_code == 404
    # an address gets FOLLOWAPP_APPLICATION_IP_DAILY_LIMIT a day
    limited = make_server("limited", trial_approval=True, application_ip_daily_limit=2)
    assert [apply(limited, "a%d@example.com" % n).status_code for n in range(3)] == [202, 202, 429]
    # without the approval (the setting off) a registration needs no application
    assert make_server("open").post("/api/codes", json={"account": "o@example.com",
                                                        "purpose": "register"}).status_code == 202


def test_the_network_test_s_applications_go_with_its_data(make_server, admin_headers):
    # a test deployment's cleanup (FOLLOWAPP_LOG_CODES)
    server = make_server(trial_approval=True, log_codes=True)
    apply(server, "cloud-test-1@example.com")
    apply(server, "real@example.org")
    assert server.post("/admin/test/cleanup", headers=admin_headers, json={"what": "network"}).status_code == 200
    assert [a["account"] for a in server.get("/admin/applications", headers=admin_headers).json()] == [
        "real@example.org"]


def test_the_console_sees_two_months_and_every_pending_one(server, admin_headers):
    for account in ("a@example.com", "b@example.com", "c@example.com"):
        assert apply(server, account).status_code == 202
    decide(server, admin_headers, "a@example.com", "approved")
    # a and b filed long ago: the approved one drops out of the recent view, the pending one stays
    server.app.state.store._conn.execute(
        "UPDATE applications SET created_at = '2026-01-01T00:00:00+00:00' WHERE id IN (1, 2)")
    recent = server.get("/admin/applications?days=61", headers=admin_headers).json()
    assert sorted(a["account"] for a in recent) == ["b@example.com", "c@example.com"]
    assert len(server.get("/admin/applications", headers=admin_headers).json()) == 3
