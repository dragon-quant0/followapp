"""End-to-end tests in a real browser (Playwright): the admin console and the web
app, the way the trader and the members use them (docs/10_testing.md).

Local (default): a server of this checkout (e2e/server.py) with the fake market,
the web app if `make web` built it, and demo data; random secrets; gone after the run.

Remote: E2E_BASE_URL=https://test-<instance id>.dragon-quant0.site (the VM's own name, which serves
the console and the web app) E2E_CONSOLE_PASSWORD=...
against a test server, with the console's password only. Its members are marked
demo-e2e-... and removed at the end (POST /admin/test/cleanup); tests that publish
tickets (every member's phone gets them) run only with E2E_PUBLISH=1.
"""

import os
import secrets
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
# a failed test's screenshot (git-ignored; the test task's result commits it)
RESULTS = HERE / "results"
CONSOLE = {"X-Followapp-Console": "1"}
START_SECONDS = 30
# a test server over a slow or proxied line: longer waits, retried connections
REMOTE_EXPECT_MS = 20_000
REMOTE_ACTION_MS = 60_000
HTTP_SECONDS = 60
HTTP_RETRIES = 3


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    setattr(item, "rep_" + report.when, report)


def keep_screenshot(request, page):
    report = getattr(request.node, "rep_call", None)
    if report is not None and report.failed:
        RESULTS.mkdir(exist_ok=True)
        page.screenshot(path=str(RESULTS / ("%s.png" % request.node.name.replace("/", "_"))), full_page=True)


@dataclass
class Target:
    base_url: str
    # not in repr: a failed test prints its arguments, and results go into a public repository
    console_password: str = field(repr=False)
    remote: bool = False
    publish: bool = False
    # local only: the admin token (followapp.admin.client.AdminClient)
    admin_token: str = field(default="", repr=False)
    run: str = field(default_factory=lambda: secrets.token_hex(3))
    # tickets published through the console (no client_id): removed by id at the end
    published: list = field(default_factory=list)

    def http(self, headers=None):
        """An HTTP client to the server that, like the browser, ignores proxy variables
        (a socks:// one breaks httpx) and retries a failed connection."""
        return httpx.Client(base_url=self.base_url, timeout=HTTP_SECONDS, trust_env=False, headers=headers,
                            transport=httpx.HTTPTransport(retries=HTTP_RETRIES))

    def console_api(self):
        """An HTTP client signed in to the console (as a browser would be)."""
        client = self.http(CONSOLE)
        response = client.post("/admin/console/login", json={"user": "admin", "password": self.console_password})
        assert response.status_code == 200, response.text
        return client

    def token(self):
        """The admin token: the local server's, or E2E_ADMIN_TOKEN for a test server; the
        console sets no member's password."""
        token = self.admin_token or os.environ.get("E2E_ADMIN_TOKEN", "")
        if not token:
            pytest.skip("a member with a password needs the admin token: E2E_ADMIN_TOKEN")
        return token

    def member(self, tier="high"):
        """A new member of the tier with a random password: (account, password, id)."""
        account = "demo-e2e-%s-%s@example.org" % (self.run, secrets.token_hex(2))
        password = secrets.token_urlsafe(12)
        body = {"email": account, "password": password, "tier": tier, "name": "E2E 会员"}
        response = self.http({"Authorization": "Bearer " + self.token()}).post("/admin/users", json=body)
        assert response.status_code == 200, response.text
        return account, password, response.json()["user"]["id"]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def target(tmp_path_factory):
    base = os.environ.get("E2E_BASE_URL", "").rstrip("/")
    if base:
        password = os.environ.get("E2E_CONSOLE_PASSWORD", "")
        if not password:
            pytest.exit("E2E_CONSOLE_PASSWORD is needed with E2E_BASE_URL", returncode=2)
        remote = Target(base, password, remote=True, publish=os.environ.get("E2E_PUBLISH") == "1")
        expect.set_options(timeout=REMOTE_EXPECT_MS)
        yield remote
        api = remote.console_api()
        api.post("/admin/test/cleanup", json={"what": "e2e", "signal_ids": remote.published})
        api.post("/admin/console/logout")
        return
    port, token, password = free_port(), secrets.token_hex(24), secrets.token_urlsafe(16)
    db = tmp_path_factory.mktemp("e2e") / "e2e.db"
    process = subprocess.Popen([sys.executable, str(HERE / "server.py"), "--port", str(port), "--db", str(db),
                                "--admin-token", token, "--console-password", password],
                               env=dict(os.environ, NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost"))
    url = "http://127.0.0.1:%d" % port
    deadline = time.time() + START_SECONDS
    while True:
        try:
            if httpx.get(url + "/health", timeout=2, trust_env=False).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        if time.time() > deadline or process.poll() is not None:
            process.kill()
            pytest.exit("the e2e server did not start", returncode=2)
        time.sleep(0.3)
    local = Target(url, password, remote=False, publish=True, admin_token=token)
    yield local
    process.terminate()
    process.wait(10)


@pytest.fixture
def publishes(target):
    if not target.publish:
        pytest.skip("publishes tickets to every member: E2E_PUBLISH=1 on a test server")


@pytest.fixture(scope="session")
def demo_data(target):
    """Demo members, payments, orders and tickets on real stocks (followapp/admin/demo.py), once:
    locally with the demo plans; on a test server through the console, only with E2E_PUBLISH=1
    (the tickets reach every member's phone)."""
    from followapp.admin import demo
    from followapp.admin.client import AdminClient
    if target.remote and not target.publish:
        pytest.skip("demo data publishes tickets to every member: E2E_PUBLISH=1 on a test server")
    client = AdminClient(target.base_url, target.token(), http=target.http())
    return demo.seed(client, plans=not target.remote, run="e2e%s" % target.run, member_api=target.http())


@pytest.fixture
def web_app(target, demo_data):
    if not target.remote and not (ROOT / "mobile" / "dist-web" / "index.html").exists():
        pytest.skip("no web app: make web")
    return target.base_url + "/"


@pytest.fixture
def context(context, target):
    if target.remote:
        context.set_default_timeout(REMOTE_ACTION_MS)
    return context


def answer(page, ok=True, **fields):
    """The console's own dialog (js/ui.js ask): fills the fields named, then OK or Cancel."""
    dialog = page.locator("#dialog")
    expect(dialog).to_be_visible()
    for name, value in fields.items():
        dialog.locator("[name=%s]" % name).fill(str(value))
    dialog.locator("#dialog-ok" if ok else "#dialog-cancel").click()
    expect(dialog).to_be_hidden()


def console_request(page, target, method, path, body=None):
    """An admin API call with the console page's own session (signing in again would sign
    the page out): the JSON answer."""
    response = page.request.fetch(target.base_url + path, method=method, data=body, headers=CONSOLE)
    assert response.ok, "%s %s: %s" % (method, path, response.text())
    return response.json()


@pytest.fixture
def browser_context_args(browser_context_args):
    # the console and the app are made for Chinese-speaking people on phones too
    return dict(browser_context_args, locale="zh-CN", timezone_id="Asia/Shanghai", accept_downloads=True)


@pytest.fixture
def console(page, target, request):
    """The console page, signed in, in English."""
    yield _signed_in(page, target)
    keep_screenshot(request, page)


def _signed_in(page, target):
    page.goto(target.base_url + "/console/")
    page.evaluate("localStorage.setItem('followapp.console.lang', 'en')")
    page.reload()
    page.fill("input[name=user]", "admin")
    page.fill("input[name=password]", target.console_password)
    page.click("#login-form button[type=submit]")
    page.wait_for_selector("#login-screen", state="hidden")
    # locators, not wait_for_function: the console's CSP refuses evaluated strings; the
    # About tab's facts are drawn from the data
    expect(page.locator("#about-facts")).to_contain_text("Data revision")
    return page
