"""The console of this computer (followapp-admin web: make admin, make cloud-admin) in a
browser: the server's page, through this process and the admin token; API keys only here."""

import re
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import expect

from conftest import free_port, keep_screenshot

START_SECONDS = 10


@pytest.fixture
def mirror():
    """No local backup (the test of one sets up its own)."""
    return None


@pytest.fixture
def local_console(page, target, request, mirror):
    from followapp.admin.client import AdminClient
    from followapp.admin.web import create_admin_ui
    client = AdminClient(target.base_url, target.token(), mirror=mirror, http=target.http())
    server = uvicorn.Server(uvicorn.Config(create_admin_ui(client), host="127.0.0.1", port=free_port(),
                                          log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + START_SECONDS
    while not server.started:
        assert time.time() < deadline, "the local console did not start"
        time.sleep(0.05)
    page.goto("http://127.0.0.1:%d/" % server.config.port)
    page.evaluate("localStorage.setItem('followapp.console.lang', 'en')")
    page.reload()
    yield page
    keep_screenshot(request, page)
    server.should_exit = True
    thread.join(10)


def test_every_tab_loads_and_the_api_keys_are_here(local_console):
    page = local_console
    # one resource the process does not pass on fails the whole first load
    expect(page.locator("#about-facts")).to_contain_text("Data revision")
    expect(page.locator("#logout")).to_be_hidden()
    tabs = page.locator("header nav button:visible")
    names = [tab.get_attribute("data-tab") for tab in tabs.all()]
    assert "keys" in names and "shares" in names, names
    for name in names:
        page.click("header nav button[data-tab=%s]" % name)
        expect(page.locator("section#%s" % name)).to_have_class(re.compile(r"\bactive\b"))
    page.click("header nav button[data-tab=keys]")
    expect(page.locator("#key-rows tr").first).to_be_visible()
    expect(page.locator("#toast")).not_to_contain_text("not available")


def test_the_keys_tab_shows_what_the_web_console_made(local_console, target):
    """A leaked console's doings, looked over here: the keys and members it made, by whom."""
    api = target.console_api()
    account = "demo-e2e-%s-made-online@example.org" % target.run
    member = api.post("/admin/users", json={"email": account, "tier": "reseller"}).json()["user"]
    made = api.post("/admin/users/%d/keys" % member["id"], json={"bands": ["b3"]}).json()["api_key"]
    api.post("/admin/console/logout")
    page = local_console
    page.reload()
    page.click("header nav button[data-tab=keys]")
    row = page.locator("#key-rows tr", has_text=made["prefix"])
    expect(row).to_contain_text("the web console")
    expect(row).to_contain_text("200–500万")
    recent = page.locator("#recent-member-rows tr", has_text=account)
    expect(recent).to_contain_text("the web console")
    recent.locator("[data-manage-member]").click()
    expect(page.locator("#modal-title")).to_contain_text(account)
    page.locator("#modal-close").click()
    row.locator("[data-revoke]").click()
    page.locator("#dialog-ok").click()
    expect(row).to_contain_text("revoked")


@pytest.fixture
def old_mirror(tmp_path):
    """A local backup of another database than the server's (made before a reset)."""
    from followapp.admin.mirror import Mirror
    backup = Mirror(str(tmp_path / "backup"))
    backup.save({"format": 1, "revision": 999, "dataset": "before-the-reset", "users": [{"id": 1}, {"id": 2}]})
    return backup


def test_back_up_now_asks_when_the_server_holds_another_database(page, target, request, old_mirror):
    from followapp.admin.client import AdminClient
    from followapp.admin.web import create_admin_ui
    client = AdminClient(target.base_url, target.token(), mirror=old_mirror, http=target.http())
    server = uvicorn.Server(uvicorn.Config(create_admin_ui(client), host="127.0.0.1", port=free_port(),
                                          log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    try:
        page.goto("http://127.0.0.1:%d/" % server.config.port)
        page.evaluate("localStorage.setItem('followapp.console.lang', 'en')")
        page.reload()
        expect(page.locator("#status")).to_contain_text("local backup of another database")
        page.click("header nav button[data-tab=about]")
        expect(page.locator("#backup-info")).to_contain_text("another database")
        page.click("#backup-now")
        dialog = page.locator("#dialog")
        expect(dialog).to_contain_text("revision 999, 2 members")
        # not on purpose: nothing happens
        page.click("#dialog-cancel")
        assert old_mirror.latest_revision() == 999
        page.click("#backup-now")
        page.click("#dialog-ok")
        expect(page.locator("#toast")).to_contain_text("Backed up")
        expect(page.locator("#backup-info")).to_contain_text("revision 999, 2 members")
        expect(page.locator("#status")).not_to_contain_text("another database")
        assert old_mirror.load_latest()["dataset"] != "before-the-reset"
        assert old_mirror.set_aside()["revision"] == 999
    finally:
        keep_screenshot(request, page)
        server.should_exit = True
        thread.join(10)
