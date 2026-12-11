#!/usr/bin/env python3
"""Test task 1: the admin console the server serves, from outside the company
network, plus the APK v0.3.0-test.7 on the phone (asked, not automatic).

    python run.py           checks, then the phone questions; result.md / result.json
    python run.py --push    the same, then commits them to test/result/1 and pushes

Only the standard library (Python 3.8+). The console's password is asked for
(or FOLLOWAPP_CONSOLE_PASSWORD); it, the cookies and IP addresses never go
into the results: the repository is public.
"""

import argparse
import getpass
import http.cookiejar
import json
import os
import platform
import re
import socket
import ssl
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

TASK = "1"
HOST = "app.dragon-quant0.site"
BASE = "https://" + HOST
APK = "https://github.com/dragon-quant0/followapp/releases/tag/v0.3.0-test.7"
CONSOLE = {"X-Followapp-Console": "1"}
IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
results = []


def record(name, ok, detail=""):
    detail = IP.sub("<ip>", str(detail))[:300]
    results.append({"check": name, "ok": ok, "detail": detail})
    print("%-5s %s%s" % ("PASS" if ok else ("SKIP" if ok is None else "FAIL"), name, "  (" + detail + ")" if detail else ""))


class Browser:
    """One cookie jar: one browser."""

    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(BASE + path, data=data, method=method, headers=dict(
            {"Content-Type": "application/json", "User-Agent": "followapp-test-1"}, **(headers or {})))
        started = time.monotonic()
        try:
            response = self.opener.open(request, timeout=20)
            status, head, raw = response.status, response.headers, response.read()
        except urllib.error.HTTPError as error:
            status, head, raw = error.code, error.headers, error.read()
        elapsed = (time.monotonic() - started) * 1000
        text = raw.decode("utf-8", "replace")
        try:
            payload = json.loads(text)
        except ValueError:
            payload = None
        return status, head, text, payload, elapsed


def step(name, function):
    try:
        function()
    except Exception as error:  # one broken check must not stop the others
        record(name, False, "%s: %s" % (type(error).__name__, error))


def automatic(password):
    one, two = Browser(), Browser()

    def tls():
        if not BASE.startswith("https://"):
            record("TLS certificate", None, "not HTTPS")
            return
        context = ssl.create_default_context()
        with socket.create_connection((HOST, 443), timeout=15) as raw:
            with context.wrap_socket(raw, server_hostname=HOST) as conn:
                cert, version = conn.getpeercert(), conn.version()
        issuer = dict(item[0] for item in cert["issuer"])
        left = (ssl.cert_time_to_seconds(cert["notAfter"]) - time.time()) / 86400
        name = issuer.get("organizationName", "") + " " + issuer.get("commonName", "")
        record("TLS certificate", "Let's Encrypt" in name and left > 7,
               "%s, %s, %d days left" % (version, name.strip(), left))
    step("TLS certificate", tls)

    def health():
        times = []
        for _ in range(5):
            status, _, _, payload, ms = one.call("GET", "/health")
            times.append(ms)
        record("health", status == 200 and payload and payload.get("status") == "ok",
               "revision %s, p50 %.0f ms" % (payload and payload.get("revision"), statistics.median(times)))
    step("health", health)

    def web_app():
        status, head, text, _, _ = one.call("GET", "/")
        record("web app page", status == 200 and "<html" in text.lower() and bool(head.get("Content-Security-Policy")),
               "HTTP %s" % status)
        status, _, _, payload, _ = one.call("GET", "/api/config")
        record("app config", status == 200 and isinstance(payload, dict), "HTTP %s" % status)
    step("web app page", web_app)

    def page():
        status, head, text, _, _ = one.call("GET", "/console/")
        csp = head.get("Content-Security-Policy") or ""
        record("console page", status == 200 and 'content="hosted"' in text, "HTTP %s" % status)
        record("console security headers", "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
               and bool(head.get("Strict-Transport-Security")), csp[:80])
        assets = re.findall(r'(?:href|src)="(static/[^"]+)"', text)
        status, _, script, _, _ = one.call("GET", "/console/static/js/main.js")
        modules = ["static/js/" + name for name in re.findall(r'from "\./([a-z0-9]+\.js)"', script)]
        bad = [a for a in assets + modules if one.call("GET", "/console/" + a)[0] != 200]
        record("console files", status == 200 and not bad and len(modules) >= 10,
               "%d files%s" % (len(assets) + len(modules), ", missing " + ", ".join(bad) if bad else ""))
        traversal = [p for p in ("index.html", "../web.py", "js/../../web.py") if one.call("GET", "/console/static/" + p)[0] != 404]
        record("console refuses other files", not traversal, ", ".join(traversal))
    step("console page", page)

    def sign_in():
        status, _, _, payload, _ = one.call("GET", "/admin/console/session", headers=CONSOLE)
        record("signed out before", status == 401, "HTTP %s %s" % (status, payload and payload.get("detail")))
        status, _, _, payload, _ = one.call("POST", "/admin/console/login", {"user": "admin", "password": "wrong-password-test"})
        code = payload and isinstance(payload.get("detail"), dict) and payload["detail"].get("code")
        record("wrong password refused", status == 401 and code == "console_login_failed", "HTTP %s %s" % (status, code))
        if not password:
            record("sign in", None, "no password given")
            return False
        status, head, _, payload, _ = one.call("POST", "/admin/console/login", {"user": "admin", "password": password})
        cookie = head.get("Set-Cookie") or ""
        flags = [flag for flag in ("HttpOnly", "Secure", "SameSite=strict", "Path=/admin") if flag.lower() in cookie.lower()]
        record("sign in", status == 200, "HTTP %s" % status)
        record("cookie flags", len(flags) == 4, ", ".join(flags))
        return status == 200
    signed = [False]
    step("sign in", lambda: signed.__setitem__(0, sign_in()))
    if not signed[0]:
        return

    def admin_api():
        status, _, _, payload, _ = one.call("GET", "/admin/console/session", headers=CONSOLE)
        record("session", status == 200 and payload.get("user") == "admin", "HTTP %s" % status)
        status, _, _, payload, _ = one.call("GET", "/admin/overview", headers=CONSOLE)
        record("overview", status == 200, "revision %s" % (payload or {}).get("revision"))
        for query, code in (("gzmt", "600519.XSHG"), ("600519", "600519.XSHG"), ("ndsd", "300750.XSHE")):
            status, _, _, payload, ms = one.call("GET", "/admin/stocks?q=" + query, headers=CONSOLE)
            hit = next((h for h in payload or [] if h.get("code") == code), None)
            record("stock search %s" % query, status == 200 and hit is not None,
                   "%s %s %s, %.0f ms" % (code, hit and hit.get("name"), hit and hit.get("price"), ms))
        status, _, _, payload, _ = one.call("GET", "/admin/stocks?q=zzzzqx", headers=CONSOLE)
        record("stock search without match", status == 200 and payload == [], "HTTP %s" % status)
        status = one.call("GET", "/admin/users")[0]
        record("cookie alone does nothing", status == 401, "HTTP %s" % status)
        status = one.call("GET", "/admin/snapshot", headers=CONSOLE)[0]
        record("no snapshot from the console", status == 401, "HTTP %s" % status)
    step("admin API", admin_api)

    def one_session():
        status, _, _, payload, _ = two.call("POST", "/admin/console/login", {"user": "admin", "password": password})
        record("second sign-in", status == 200 and bool(payload.get("ended")), "ended the first: %s" % bool(payload and payload.get("ended")))
        status, _, _, payload, _ = one.call("GET", "/admin/overview", headers=CONSOLE)
        code = payload and isinstance(payload.get("detail"), dict) and payload["detail"].get("code")
        record("first browser signed out", status == 401 and code == "console_replaced", "HTTP %s %s" % (status, code))
        status, _, _, payload, _ = two.call("POST", "/admin/console/logout", headers=CONSOLE)
        after = two.call("GET", "/admin/console/session", headers=CONSOLE)[0]
        record("sign out", status == 200 and after == 401, "logout HTTP %s, then %s" % (status, after))
    step("one session", one_session)


PHONE = [
    ("console in a browser", "用电脑浏览器打开 %s/console/ ，登录（用户 admin），右上角切到“中文”。界面是中文、各标签页都能打开吗？" % BASE),
    ("console device limit", "在“会员”页，把会员 10（你自己的账号）的设备数改成 2（点“设备”那一列的数字）。改成功了吗？这样手机和网页版可以同时登录。"),
    ("console stock picker", "在“信号”页“添加股票”框输入 gzmt，弹出的列表里能点选“贵州茅台”吗？（不用发布）"),
    ("apk installed", "手机安装 v0.3.0-test.7：%s （followapp-0.3.0-27.apk）。装好并能登录吗？" % APK),
    ("refresh button", "“我的账户”页底部的按钮写着“↻ 刷新会员状态”，下面有一行说明，点了能刷新吗？"),
    ("fingerprint login", "“我的账户”页开启指纹登录 → 退出登录 → 点指纹登录。能登录吗？不能的话把提示文字写在备注里。"),
    ("kline", "打开一只有票据的股票的 K 线（例如“跟仓”里的股票）：上方的“监/跟/加/减/清”不再叠在一起？左右拖动能看更早的日子？“放大/缩小/最新”有效？点 K 线显示当天价格？"),
    ("notifications", "“我的账户”页“通知”一行显示什么？（照抄文字到备注，答 y）"),
    ("push end to end", "（可选）在后台发一张监控票：添加 1 只股票，监控天数 1，发布。手机在 App 关闭时收到通知吗？"),
]


def manual():
    print("\n手机和浏览器上的人工检查：每题回答 y（是）/ n（否）/ s（跳过），回车后可写备注。")
    for name, question in PHONE:
        print("\n" + question)
        answer = ""
        while answer not in ("y", "n", "s"):
            answer = input("  [y/n/s] ").strip().lower()[:1]
        note = input("  备注（可空）: ").strip()
        record("manual: " + name, {"y": True, "n": False, "s": None}[answer], note)


def write():
    passed = sum(1 for r in results if r["ok"] is True)
    failed = [r for r in results if r["ok"] is False]
    meta = {"task": TASK, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "system": "%s %s" % (platform.system(), platform.release()), "python": platform.python_version(),
            "passed": passed, "failed": len(failed), "skipped": sum(1 for r in results if r["ok"] is None)}
    with open("result.json", "w", encoding="utf-8") as handle:
        json.dump({"meta": meta, "results": results}, handle, ensure_ascii=False, indent=2)
    lines = ["# Test %s result" % TASK, "", "%(at)s · %(system)s · Python %(python)s · %(passed)d passed, %(failed)d failed, %(skipped)d skipped" % meta, "",
             "| | Check | Detail |", "|---|---|---|"]
    for r in results:
        mark = "ok" if r["ok"] is True else ("skip" if r["ok"] is None else "**FAIL**")
        lines.append("| %s | %s | %s |" % (mark, r["check"], r["detail"].replace("|", "/")))
    with open("result.md", "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    print("\n%d passed, %d failed: result.md, result.json" % (passed, len(failed)))


def push():
    branch = "test/result/" + TASK
    identity = ["-c", "user.name=com0do", "-c", "user.email=24559099+com0do@users.noreply.github.com"]
    for command in (["git", "checkout", "-B", branch], ["git", "add", "result.md", "result.json"],
                    ["git"] + identity + ["commit", "-m", "Test %s result" % TASK],
                    ["git", "push", "--force", "origin", branch]):
        print("$ " + " ".join(command))
        subprocess.run(command, check=True)


def main():
    global BASE, HOST
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--push", action="store_true", help="commit the results to test/result/%s and push" % TASK)
    parser.add_argument("--no-manual", action="store_true", help="skip the questions")
    parser.add_argument("--base", default=BASE, help="another server (default %s)" % BASE)
    args = parser.parse_args()
    BASE = args.base.rstrip("/")
    HOST = BASE.split("://", 1)[1].split("/")[0].split(":")[0]
    password = os.environ.get("FOLLOWAPP_CONSOLE_PASSWORD") or getpass.getpass(
        "后台密码（admin 的，输入时不显示；回车跳过登录检查）: ")
    print("注意：测试会登录后台，别处已登录的后台会被退出（同一时间只能一处登录）。\n")
    automatic(password)
    if not args.no_manual and sys.stdin.isatty():
        manual()
    write()
    if args.push:
        push()


if __name__ == "__main__":
    main()
