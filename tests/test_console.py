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
