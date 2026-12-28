#!/usr/bin/env python3
"""The network test of a deployed followapp server, reaching it as a phone does:
on GitHub Actions (.github/workflows/cloud-test.yml, make cloud-test) or from
the build machine (cloud.sh test-here, docs/04_cloud.md). It writes throwaway
members, keys and tickets: run it against a test deployment, never against
production.

Environment:
  CLOUD_TEST_URL      https://test-<vm>.dragon-quant0.site
  CLOUD_TEST_ADMIN    the server's admin token
  CLOUD_TEST_REMOTE   what runs a command string as root on the VM (kario_tcloud.remote run --): the
                      verification codes come from its log, and the test checks the
                      server's port is local only; unset, the codes come from
                      /admin/test/code (FOLLOWAPP_LOG_CODES=1)
  CLOUD_TEST_CA       a CA file to trust instead of the system's (Caddy's own CA on an address)
  CLOUD_TEST_LISTEN   where the server listens on the VM, address:port (127.0.0.1:8800; a tenant's on
                      another project's host: its port, on 127.0.0.1 behind Caddy, on the node's pod
                      network address behind k3s's Traefik)
  CLOUD_TEST_BACKUP   bucket,region,ops key file,backup key file: read and decrypt the backup;
                      unset, the test takes the server's word for it (/admin/overview)
  HTTPS_PROXY         used for every connection, as on the build machine
"""

import asyncio
import base64
import hashlib
import json
import os
import re
import shlex
import socket
import ssl
import statistics
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from websockets.asyncio.client import connect

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from followapp.server.backup import CosClient, decrypt  # noqa: E402
from followapp.server.routes.admin_test import TEST_DATA  # noqa: E402

URL = os.environ["CLOUD_TEST_URL"].rstrip("/")
HOST = urlsplit(URL).hostname
ADMIN = {"Authorization": "Bearer %s" % os.environ["CLOUD_TEST_ADMIN"]}
REMOTE = shlex.split(os.environ.get("CLOUD_TEST_REMOTE", ""))
CA = os.environ.get("CLOUD_TEST_CA") or None
LISTEN = os.environ.get("CLOUD_TEST_LISTEN") or "127.0.0.1:8800"
RUN = uuid.uuid4().hex[:8]
PASSWORD = "cloud-test-%s" % RUN


class Failed(Exception):
    pass


def check(condition, message):
    if not condition:
        raise Failed(message)


def say(name, detail=""):
    print("ok  %-34s %s" % (name, detail), flush=True)


def tls_context():
    context = ssl.create_default_context(cafile=CA)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def tunnel(host, port):
    """A TCP connection to host:port, through HTTPS_PROXY when there is one."""
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if not proxy:
        return socket.create_connection((host, port), timeout=15)
    p = urlsplit(proxy)
    sock = socket.create_connection((p.hostname, p.port or 8080), timeout=15)
    sock.sendall(("CONNECT %s:%d HTTP/1.1\r\nHost: %s:%d\r\n\r\n" % (host, port, host, port)).encode())
    answer = b""
    while b"\r\n\r\n" not in answer:
        chunk = sock.recv(4096)
        if not chunk:
            break
        answer += chunk
    status = answer.split(b"\r\n", 1)[0]
    if b" 200" not in status:
        sock.close()
        raise OSError("proxy refused CONNECT %s:%d: %s" % (host, port, status.decode(errors="replace")))
    return sock


def check_tls():
    with tunnel(HOST, 443) as raw, tls_context().wrap_socket(raw, server_hostname=HOST) as tls:
        version, der = tls.version(), tls.getpeercert(binary_form=True)
        info = tls.getpeercert()
    cert = x509.load_der_x509_certificate(der)
    spki = cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    days = (cert.not_valid_after_utc - datetime.now(timezone.utc)).days
    issuer = dict(item[0] for item in info["issuer"]).get("organizationName", "?")
    check(version in ("TLSv1.2", "TLSv1.3"), "TLS %s" % version)
    say("tls", "%s, certificate of %s valid %d more days, leaf pin sha256/%s" % (
        version, issuer, days, base64.b64encode(hashlib.sha256(spki).digest()).decode()))


def remote(command):
    check(REMOTE, "CLOUD_TEST_REMOTE is not set")
    p = subprocess.run(REMOTE + [command], capture_output=True, text=True, timeout=180,
                       stdin=subprocess.DEVNULL)
    check(p.returncode == 0, "on the VM, %s: %s" % (command, (p.stderr or p.stdout).strip()))
    return p.stdout


def code_from_log(account, since, purpose="register"):
    pattern = re.compile(r"verification code (\d{6}) for %s \(%s," % (re.escape(account), purpose))
    for _ in range(5):
        found = pattern.findall(remote("journalctl -u followapp --since '@%d' -o cat" % since))
        if found:
            return found[-1]
        time.sleep(1)
    raise Failed("no verification code for %s in the server log (FOLLOWAPP_LOG_CODES=1?)" % account)


def code_for(http, account, since, purpose="register"):
    if REMOTE:
        return code_from_log(account, since, purpose)
    for _ in range(5):
        answer = http.get("/admin/test/code", headers=ADMIN, params={"account": account,
                                                                     "purpose": purpose})
        if answer.status_code == 200:
            return answer.json()["code"]
        time.sleep(1)
    raise Failed("no verification code for %s from /admin/test/code (FOLLOWAPP_LOG_CODES=1?): %s"
                 % (account, answer.status_code))


def device(n):
    return {"device_id": "cloud-test-%s-%d" % (RUN, n), "device_name": "cloud test %d" % n,
            "platform": "android"}


def wait_for_certificate(seconds=180):
    """A new server orders its certificate when Caddy starts: wait for it."""
    deadline = time.time() + seconds
    while True:
        try:
            return check_tls()
        except (ssl.SSLError, OSError) as exc:
            if time.time() > deadline:
                raise Failed("no TLS with a trusted certificate after %d s: %s" % (seconds, exc))
            time.sleep(5)


def main():
    http = httpx.Client(base_url=URL, verify=tls_context(), timeout=20)
    wait_for_certificate()

    plain = httpx.get("http://%s/health" % HOST, follow_redirects=False, timeout=20)
    check(plain.status_code in (301, 308) and plain.headers["location"].startswith("https://"),
          "http:// answered %s, not a redirect to https://" % plain.status_code)
    say("http redirects to https", str(plain.status_code))

    health = http.get("/health")
    check(health.status_code == 200 and health.json()["status"] == "ok", "health: %s" % health.text)
    for header in ("strict-transport-security", "x-content-type-options"):
        check(header in health.headers, "no %s header" % header)
    check("caddy" not in health.headers.get("server", "").lower(), "the Server header names Caddy")
    say("health and security headers", "revision %s" % health.json()["revision"])

    if REMOTE:
        listening = remote("ss -ltnH")
        port = LISTEN.rsplit(":", 1)[1]
        check(LISTEN in listening and "0.0.0.0:%s" % port not in listening and "*:%s" % port not in listening,
              "the server does not listen on %s only" % LISTEN)
        say("server on %s only" % LISTEN)

    check(http.get("/admin/overview", headers={"Authorization": "Bearer wrong"}).status_code == 401,
          "a wrong admin token was accepted")
    overview = http.get("/admin/overview", headers=ADMIN)
    check(overview.status_code == 200, "admin overview: %s" % overview.text)
    # the log is public (GitHub Actions): nothing about the members, not even how many
    say("admin token")
    # a ticket reaches every entitled member: on a server people use, only when asked
    others = [user for user in http.get("/admin/users", headers=ADMIN).json() if not test_account(user)]
    publishes = not others or os.environ.get("CLOUD_TEST_PUBLISH") == "1"

    # registration with a code, one device; on a server with the trial approval, after the
    # application the admin approved (no code before)
    email = "cloud-test-%s@example.com" % RUN
    config = http.get("/api/config").json()
    # the test's members and tickets are in the smallest capital band, where a ticket moves the least money
    band = config["bands"][0]["key"]
    if config.get("trial_approval"):
        applied = http.post("/api/applications", json={"account": email, "name": "cloud test", "band": band})
        check(applied.status_code == 202, "application: %s" % applied.text)
        (application,) = [a for a in http.get("/admin/applications?status=pending", headers=ADMIN).json()
                          if a["account"] == email]
        approved = http.patch("/admin/applications/%d" % application["id"], headers=ADMIN,
                              json={"status": "approved"})
        check(approved.status_code == 200, "approval: %s" % approved.text)
        say("trial application approved")
    since = int(time.time()) - 5
    sent = http.post("/api/codes", json={"account": email, "purpose": "register"})
    check(sent.status_code == 202, "code request: %s" % sent.text)
    again = http.post("/api/codes", json={"account": email, "purpose": "register"})
    check(again.status_code == 429, "a second code within a minute: %s" % again.status_code)
    code = code_for(http, email, since)
    registered = http.post("/api/register", json=dict(device(1), account=email, code=code,
                                                      password=PASSWORD, band=band))
    check(registered.status_code == 200, "register: %s" % registered.text)
    member = registered.json()
    check(member["user"]["tier"] == "trial" and member["user"]["entitled"], "not a trial")
    say("registration by code", "trial until %s" % member["user"]["paid_until"])
    other = http.post("/api/login", json=dict(device(2), account=email, password=PASSWORD))
    check(other.status_code == 200, "a new phone: %s" % other.text)
    old = http.get("/api/me", headers={"Authorization": "Bearer %s" % member["token"]})
    check(old.status_code == 401, "the replaced phone is still logged in: %s" % old.status_code)
    say("a new phone replaces the old one")
    plans = http.get("/api/plans", headers={"Authorization": "Bearer %s" % other.json()["token"]})
    check(plans.status_code == 200, "plans: %s" % plans.text)
    say("plans for members", "%d on sale" % len(plans.json()["plans"]))
    since = int(time.time()) - 5
    sent = http.post("/api/codes", json={"account": email, "purpose": "login"})
    check(sent.status_code == 202, "login code request: %s" % sent.text)
    by_code = http.post("/api/login/code", json=dict(device(1), account=email,
                                                     code=code_for(http, email, since, "login")))
    check(by_code.status_code == 200, "login with the code: %s" % by_code.text)
    member = by_code.json()
    say("login with a code")

    # a reseller on several devices, with its own key
    reseller_email = "cloud-reseller-%s@example.com" % RUN
    created = http.post("/admin/users", headers=ADMIN, json={
        "email": reseller_email, "password": PASSWORD, "tier": "reseller", "months": 1})
    check(created.status_code == 200, "reseller: %s" % created.text)
    reseller = created.json()["user"]
    for n in range(3, 6):
        login = http.post("/api/login", json=dict(device(n), account=reseller_email, password=PASSWORD))
        check(login.status_code == 200, "reseller device %d: %s" % (n, login.text))
    say("reseller on three devices")
    member_key = http.post("/admin/keys", headers=ADMIN, json={
        "name": "cloud-test-%s" % RUN, "scope": "member", "user_id": reseller["id"]}).json()["key"]
    publish = http.post("/admin/keys", headers=ADMIN, json={
        "name": "cloud-test-quant-%s" % RUN, "scope": "publish"}).json()
    quant = {"Authorization": "Bearer %s" % publish["key"]}

    # live delivery of a ticket published with the publish key, on a stock the server
    # does not hold now (a test server keeps the tickets of earlier tests and demos)
    held = {position["code"] for position in http.get("/admin/positions", headers=ADMIN).json()}
    code = next(c for c in ("600519.XSHG", "000001.XSHE", "601318.XSHG", "600036.XSHG", "000858.XSHE")
                if c not in held)
    # the real name and price, so the ticket reads like any other while it exists
    quote = next(iter(http.get("/admin/quotes", headers=ADMIN, params={"codes": code}).json()), None)
    name, price = (quote["name"], quote["price"]) if quote and quote["price"] else ("", 100.0)
    ws_url = URL.replace("https://", "wss://") + "/ws?token="
    timing = {}

    async def live():
        async with connect(ws_url + member["token"], ssl=tls_context(), open_timeout=20) as phone, \
                connect(ws_url + member_key, ssl=tls_context(), open_timeout=20) as shop:
            for socket_ in (phone, shop):
                check(json.loads(await asyncio.wait_for(socket_.recv(), 20))["type"] == "hello", "no hello")
            started = time.perf_counter()
            response = await asyncio.to_thread(http.post, "/admin/signals", headers=quant, json={
                "action": "follow", "code": code, "name": name, "position_pct": 10,
                "price_ref": price, "client_id": "cloud-test-%s-follow" % RUN, "bands": [band]})
            check(response.status_code == 200, "publish: %s" % response.text)
            timing["publish"] = (time.perf_counter() - started) * 1000
            for who, socket_ in (("phone", phone), ("shop", shop)):
                message = json.loads(await asyncio.wait_for(socket_.recv(), 20))
                check(message["type"] == "signal" and message["signal"]["id"] == response.json()["signal"]["id"],
                      "%s got %s" % (who, message))
                timing[who] = (time.perf_counter() - started) * 1000
            await phone.send("ping")
            check(json.loads(await asyncio.wait_for(phone.recv(), 20)) == {"type": "pong"}, "no pong")
            return response.json()["signal"]

    if publishes:
        signal = asyncio.run(live())
        say("ticket live over wss", "publish %.0f ms, phone %.0f ms, reseller key %.0f ms" % (
            timing["publish"], timing["phone"], timing["shop"]))
        listed = http.get("/api/signals", headers={"Authorization": "Bearer %s" % member_key})
        check(listed.status_code == 200 and signal["id"] in [s["id"] for s in listed.json()],
              "the member key does not list the ticket")
        cleared = http.post("/admin/signals", headers=quant, json={
            "action": "clear", "code": code, "position_pct": 0, "price_ref": round(price * 1.01, 4),
            "client_id": "cloud-test-%s-clear" % RUN, "bands": [band]})
        check(cleared.status_code == 200 and cleared.json()["signal"]["change_pct"] == 1.0,
              "clear: %s" % cleared.text)
    else:
        say("ticket live over wss", "skipped: the server has members who are not the tests' "
            "(CLOUD_TEST_PUBLISH=1 publishes anyway)")
    check(http.get("/admin/users", headers=quant).status_code == 401, "the publish key read the members")
    http.delete("/admin/keys/%d" % publish["api_key"]["id"], headers=ADMIN)
    refused = http.post("/admin/watch", headers=quant, json={"items": [{"code": "300750"}], "bands": [band]})
    check(refused.status_code == 401, "a revoked key published: %s" % refused.status_code)
    say("publish key scope and revocation")

    times = []
    for _ in range(20):
        started = time.perf_counter()
        check(http.get("/health").status_code == 200, "health failed")
        times.append((time.perf_counter() - started) * 1000)
    proxy = " through the proxy" if os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") else ""
    say("latency /health x20", "p50 %.0f ms, p95 %.0f ms (kept-alive HTTPS%s)" % (
        statistics.median(times), sorted(times)[18], proxy))

    wanted = http.get("/health").json()["revision"]
    # the backup now, not at the server's next interval (five minutes)
    forced = http.post("/admin/backup", headers=ADMIN)
    check(forced.status_code in (200, 404), "backup now: %s" % forced.text)
    state = http.get("/admin/overview", headers=ADMIN).json()["backup"]
    backup = os.environ.get("CLOUD_TEST_BACKUP")
    if state is None:
        say("backup", "not configured on this server")
    elif not backup:
        # the bucket's name holds the account's APPID: not in the public log
        check(state["last_revision"] >= wanted and not state["last_error"],
              "no backup of revision %s: revision %s, error %r" % (wanted, state["last_revision"],
                                                                   state["last_error"]))
        say("encrypted backup in COS", "revision %s at %s (the server's report)" % (
            state["last_revision"], state["last_upload"]))
    else:
        bucket, region, ops_file, key_file = backup.split(",")
        ops = json.loads(Path(ops_file).read_text())
        cos = CosClient(ops["id"], ops["secret"], bucket, region)
        key = base64.b64decode(Path(key_file).read_text().strip())
        check(state["last_revision"] is not None and state["last_revision"] >= wanted,
              "no backup of revision %s: revision %s" % (wanted, state["last_revision"]))
        snapshot = decrypt(key, cos.get_object(state["last_object"]))
        check(snapshot["revision"] >= wanted
              and any(u["id"] == member["user"]["id"] for u in snapshot["users"]),
              "the backup does not hold the new member")
        say("encrypted backup in COS", "revision %s, read and decrypted" % snapshot["revision"])

    removed = cleanup(http)
    check(removed.get("members", 0) >= 2, "the test's members not removed: %s" % removed)
    say("test data removed", "%(members)d members, %(tickets)d tickets, %(keys)d keys" % removed)
    print("CLOUD-TEST: PASS")


def test_account(user):
    """A member the tests made (TEST_DATA's email marks), not a person."""
    email = user.get("email") or ""
    return any(email.startswith(mark["email_prefix"]) and email.endswith(mark["email_domain"])
               for mark in TEST_DATA.values())


def cleanup(http):
    """The test's members, tickets and keys off the server (test servers only), so the
    members' apps do not show them."""
    return http.post("/admin/test/cleanup", headers=ADMIN, json={"what": "network"}).json()


if __name__ == "__main__":
    try:
        main()
    except (Failed, httpx.HTTPError, OSError, asyncio.TimeoutError) as exc:
        print("CLOUD-TEST: FAIL: %s" % exc, file=sys.stderr)
        try:
            cleanup(httpx.Client(base_url=URL, verify=tls_context(), timeout=30))
        except (httpx.HTTPError, OSError, ValueError):
            pass
        sys.exit(1)
