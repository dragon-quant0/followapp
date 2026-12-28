"""The admin console on the server: the built-in account, one session at a time."""

import re

import pytest
from fastapi.testclient import TestClient

from conftest import ADMIN_TOKEN

PASSWORD = "p" * 16
CONSOLE = {"X-Followapp-Console": "1"}


@pytest.fixture
def hosted(make_server):
    return make_server(console_password=PASSWORD)


def sign_in(client, password=PASSWORD, user="admin"):
    return client.post("/admin/console/login", json={"user": user, "password": password})


def test_the_page_and_its_files_with_a_strict_policy(hosted):
    page = hosted.get("/console/")
    assert page.status_code == 200
    assert '<meta name="console" content="hosted">' in page.text and "__UI_TOKEN__" not in page.text
    # the page carries the build of its files; a page older than the server's asks to reload
    build = re.search(r'<meta name="build" content="([0-9a-f]{12})">', page.text).group(1)
    assert hosted.get("/admin/overview", headers={"Authorization": "Bearer " + ADMIN_TOKEN}).json()["console_build"] == build
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert hosted.get("/console", follow_redirects=False).headers["location"] == "/console/"
    for asset in re.findall(r'(?:href|src)="(static/[^"]+)"', page.text):
        assert hosted.get("/console/" + asset).status_code == 200, asset
    script = hosted.get("/console/static/js/main.js")
    assert script.headers["content-type"].startswith("text/javascript")
    for name in re.findall(r'from "\./([a-z0-9]+\.js)"', script.text):
        assert hosted.get("/console/static/js/" + name).status_code == 200, name
    for path in ("index.html", "../web.py", "..%2fweb.py", "js/../../web.py", "js"):
        assert hosted.get("/console/static/" + path).status_code == 404, path


def test_no_console_without_a_password(server):
    assert server.get("/console/").status_code == 404
    assert sign_in(server, "anything").status_code == 404
    assert server.get("/admin/users", headers=CONSOLE).status_code == 401


def test_sign_in_then_the_admin_api_with_the_cookie(hosted):
    assert hosted.get("/admin/users", headers=CONSOLE).json()["detail"]["code"] == "console_signed_out"
    signed = sign_in(hosted)
    assert signed.status_code == 200 and signed.json()["ended"] is None
    cookie = signed.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Path=/admin" in cookie and "SameSite=strict" in cookie
    assert hosted.get("/admin/console/session", headers=CONSOLE).json()["user"] == "admin"
    # the member sets its password in the app, not the console
    assert hosted.post("/admin/users", headers=CONSOLE, json={
        "phone": "13800000001", "password": "secret123", "tier": "mid"}).status_code == 403
    created = hosted.post("/admin/users", headers=CONSOLE, json={"phone": "13800000001", "tier": "mid"})
    assert created.status_code == 200
    hits = hosted.get("/admin/stocks?q=gzmt", headers=CONSOLE).json()
    assert [(h["code"], h["name"]) for h in hits] == [("600519.XSHG", "贵州茅台")]
    published = hosted.post("/admin/signals", headers=CONSOLE, json={
        "action": "follow", "code": "600519.XSHG", "position_pct": 30, "bands": ["b1"]})
    assert published.json()["signal"]["price_ref"] == 1448.04
    # without the header (another site's form, an image) the cookie alone does nothing
    assert hosted.get("/admin/users").status_code == 401
    # snapshot, restore and API keys stay with the admin token
    assert hosted.get("/admin/snapshot", headers=CONSOLE).status_code == 401
    assert hosted.post("/admin/restore", headers=CONSOLE, json={}).status_code == 401
    assert hosted.get("/admin/keys", headers=CONSOLE).status_code == 401
    assert hosted.post("/admin/keys", headers=CONSOLE, json={"name": "x", "scope": "admin"}).status_code == 401
    actions = [row["action"] for row in hosted.get("/admin/audit", headers=CONSOLE).json()]
    assert "console_login" in actions


def test_a_second_sign_in_ends_the_first(hosted):
    assert sign_in(hosted).status_code == 200
    elsewhere = TestClient(hosted.app)
    signed = sign_in(elsewhere)
    assert signed.json()["ended"]["ip"] == "testclient"
    gone = hosted.get("/admin/users", headers=CONSOLE)
    assert gone.status_code == 401 and gone.json()["detail"]["code"] == "console_replaced"
    assert gone.json()["detail"]["since"]
    assert elsewhere.get("/admin/users", headers=CONSOLE).status_code == 200
    assert elsewhere.post("/admin/console/logout", headers=CONSOLE).json() == {"ok": True}
    assert elsewhere.get("/admin/users", headers=CONSOLE).json()["detail"]["code"] == "console_signed_out"
    assert hosted.post("/admin/console/logout").status_code == 401


def test_wrong_passwords_lock_the_address(hosted, clock):
    for _ in range(5):
        failed = sign_in(hosted, "wrong" * 4)
        assert failed.status_code == 401 and failed.json()["detail"]["code"] == "console_login_failed"
    assert sign_in(hosted, "x", user="root").status_code == 429
    locked = sign_in(hosted)
    assert locked.status_code == 429 and locked.json()["detail"]["retry_after"] == 900
    clock.advance(minutes=16)
    assert sign_in(hosted).status_code == 200
    failures = [row for row in hosted.get("/admin/audit", headers={"Authorization": "Bearer " + ADMIN_TOKEN}).json()
                if row["action"] == "console_login_failed"]
    assert len(failures) == 5


def test_an_idle_session_ends(hosted, clock):
    assert sign_in(hosted).status_code == 200
    clock.advance(hours=11)
    assert hosted.get("/admin/overview", headers=CONSOLE).status_code == 200
    clock.advance(hours=11)
    assert hosted.get("/admin/overview", headers=CONSOLE).status_code == 200
    clock.advance(hours=12, minutes=1)
    expired = hosted.get("/admin/overview", headers=CONSOLE)
    assert expired.status_code == 401 and expired.json()["detail"]["code"] == "console_expired"


def test_a_busy_session_ends_a_week_after_its_login(hosted, clock):
    assert sign_in(hosted).status_code == 200
    for _ in range(27):
        clock.advance(hours=6)
        assert hosted.get("/admin/overview", headers=CONSOLE).status_code == 200
    clock.advance(hours=7)
    ended = hosted.get("/admin/overview", headers=CONSOLE)
    assert ended.status_code == 401 and ended.json()["detail"]["code"] == "console_expired"


def test_the_admin_token_still_works_with_a_console(hosted, admin_headers):
    assert hosted.get("/admin/snapshot", headers=admin_headers).status_code == 200
    assert hosted.get("/admin/users", headers=dict(admin_headers, **CONSOLE)).status_code == 200


def test_the_session_survives_a_restart(hosted, make_server):
    assert sign_in(hosted).status_code == 200
    restarted = make_server(console_password=PASSWORD)
    restarted.cookies.set("followapp_console", hosted.cookies.get("followapp_console"), path="/admin")
    assert restarted.get("/admin/console/session", headers=CONSOLE).status_code == 200


def test_the_console_makes_and_revokes_a_resellers_key(hosted):
    assert sign_in(hosted).status_code == 200
    reseller = hosted.post("/admin/users", headers=CONSOLE, json={"phone": "13800000001", "tier": "reseller"}).json()["user"]
    member = hosted.post("/admin/users", headers=CONSOLE, json={"phone": "13800000002", "tier": "high"}).json()["user"]
    assert reseller["registered_via"] == "console"
    keys = "/admin/users/%d/keys" % reseller["id"]
    refused = hosted.post("/admin/users/%d/keys" % member["id"], headers=CONSOLE, json={"bands": ["b1"]})
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "not_a_reseller"
    assert hosted.post(keys, headers=CONSOLE, json={"bands": []}).status_code == 422
    assert hosted.post(keys, headers=CONSOLE, json={"bands": ["b9"]}).json()["detail"]["code"] == "band_invalid"
    made = hosted.post(keys, headers=CONSOLE, json={"bands": ["b1", "b2"]}).json()
    key, key_id = made["key"], made["api_key"]["id"]
    assert key.startswith("fk_m_") and made["api_key"]["user_id"] == reseller["id"]
    assert (made["api_key"]["bands"], made["api_key"]["created_by"]) == (["b1", "b2"], "console")
    first = {"Authorization": "Bearer " + key}
    me = hosted.get("/api/me", headers=first).json()
    assert (me["tier"], me["bands"]) == ("reseller", ["b1", "b2"])
    # other bands: a new key, which replaces the one before
    again = hosted.post(keys, headers=CONSOLE, json={"bands": ["b3"]}).json()
    assert hosted.get("/api/me", headers=first).status_code == 401
    second = {"Authorization": "Bearer " + again["key"]}
    assert hosted.get("/api/me", headers=second).json()["bands"] == ["b3"]
    listed = hosted.get(keys, headers=CONSOLE).json()
    assert [(k["id"], k["bands"], k["revoked_at"] is None) for k in listed] == [
        (key_id, ["b1", "b2"], False), (again["api_key"]["id"], ["b3"], True)]
    assert hosted.get("/admin/users/%d/keys" % member["id"], headers=CONSOLE).json() == []
    # only the member's own keys, and still no other scope from the console
    gone = again["api_key"]["id"]
    assert hosted.delete("/admin/users/%d/keys/%d" % (member["id"], gone), headers=CONSOLE).status_code == 404
    assert hosted.post("/admin/keys", headers=CONSOLE, json={"name": "x", "scope": "member",
                                                             "user_id": reseller["id"]}).status_code == 401
    assert hosted.delete("%s/%d" % (keys, gone), headers=CONSOLE).status_code == 200
    assert hosted.get("/api/me", headers=second).status_code == 401
    assert hosted.delete("%s/%d" % (keys, gone), headers=CONSOLE).status_code == 409
    # the local console sees them all, and who made them
    admin = {"Authorization": "Bearer " + ADMIN_TOKEN}
    assert {k["created_by"] for k in hosted.get("/admin/keys", headers=admin).json()} == {"console"}


def test_a_new_password_ends_the_session_at_once(hosted, make_server):
    # make cloud-rotate ROTATE=console: the server restarts with the new password
    assert sign_in(hosted).status_code == 200
    rotated = make_server(console_password="q" * 16)
    rotated.cookies.set("followapp_console", hosted.cookies.get("followapp_console"), path="/admin")
    gone = rotated.get("/admin/overview", headers=CONSOLE)
    assert gone.status_code == 401 and gone.json()["detail"]["code"] == "console_signed_out"
    assert sign_in(rotated).status_code == 401
    signed = sign_in(rotated, "q" * 16)
    assert signed.status_code == 200
    renamed = make_server(console_password="q" * 16, console_user="boss")
    renamed.cookies.set("followapp_console", signed.cookies.get("followapp_console"), path="/admin")
    assert renamed.get("/admin/overview", headers=CONSOLE).json()["detail"]["code"] == "console_signed_out"


def test_the_console_follows_the_data_revision(server, admin_headers):
    from test_server import trade
    assert server.get("/admin/revision", headers=admin_headers).json() == {"revision": 0}
    assert server.get("/admin/events").status_code == 401
    # the revision now, then each new one as it comes; the stream ends after `seconds`
    with server.stream("GET", "/admin/events?seconds=2", headers=admin_headers) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        lines = response.iter_lines()
        assert next(lines) == 'data: {"revision": 0}'
        trade(server, admin_headers)
        events = [line for line in lines if line.startswith("data:")]
    assert events == ['data: {"revision": 1}']
