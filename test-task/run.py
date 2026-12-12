#!/usr/bin/env python3
"""Test task 2: the end-to-end tests (Playwright, e2e/, docs/testing.md) against the
test server, from the Honor PC (outside the company network). One command; the
only question is the console's password.

    python3 test-task/run.py                 runs them: test-task/result.md, result.json, screenshots/
    python3 test-task/run.py --push          the same, then commits them to test/result/2 and pushes
    python3 test-task/run.py --no-publish    without the tests that publish demo tickets (no phone pushes)

Needs uv (https://docs.astral.sh/uv/) and git. The password, cookies and IP
addresses never go into the results: the repository is public.
"""

import argparse
import getpass
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

TASK = "2"
BASE = "https://app.dragon-quant0.site"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
JUNIT = HERE / "junit.xml"
SHOTS = HERE / "screenshots"
OUTPUT_TAIL = 120
IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")


def scrub(text, secret):
    text = text.replace(secret, "<password>") if secret else text
    return IP.sub("<ip>", text)


def run(command, env=None):
    print("$ " + " ".join(command), flush=True)
    return subprocess.run(command, cwd=ROOT, env=env, text=True, capture_output=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--push", action="store_true", help="commit the results to test/result/%s and push" % TASK)
    parser.add_argument("--no-publish", action="store_true", help="skip the tests that publish demo tickets")
    parser.add_argument("--base", default=BASE, help="the server (default %s)" % BASE)
    args = parser.parse_args()
    if not shutil.which("uv"):
        sys.exit("uv is missing: curl -LsSf https://astral.sh/uv/install.sh | sh   (then open a new terminal)")
    password = os.environ.get("E2E_CONSOLE_PASSWORD") or getpass.getpass("后台密码（admin 的，输入时不显示）: ")
    publish = not args.no_publish
    print("注意：测试会登录后台（别处已登录的后台会被退出）%s。\n" % (
        "，并发布演示票（你的手机会收到推送），结束后自动删掉" if publish else ""), flush=True)

    for command in (["uv", "sync", "--group", "e2e"], ["uv", "run", "--group", "e2e", "playwright", "install", "chromium"]):
        done = run(command)
        if done.returncode:
            sys.exit(done.stdout[-2000:] + done.stderr[-2000:])
    # only this run's screenshots
    shutil.rmtree(ROOT / "e2e" / "results", ignore_errors=True)
    shutil.rmtree(SHOTS, ignore_errors=True)
    env = dict(os.environ, E2E_BASE_URL=args.base, E2E_CONSOLE_PASSWORD=password, E2E_PUBLISH="1" if publish else "0")
    tests = run(["uv", "run", "--group", "e2e", "pytest", "e2e", "-q", "--tb=short", "-p", "no:cacheprovider",
                 "--junitxml", str(JUNIT)], env=env)
    output = scrub(tests.stdout + tests.stderr, password)
    print(output[-6000:])
    if "missing dependencies" in output or "install-deps" in output:
        print("\nPlaywright 的浏览器缺系统库：运行一次  uv run --group e2e playwright install --with-deps chromium  （要 sudo），再重跑本脚本。")
    write(output, password)
    if args.push:
        push()


def write(output, password):
    output = scrub(output, password)
    cases = []
    if JUNIT.exists():
        for case in ET.parse(JUNIT).getroot().iter("testcase"):
            outcome, message = "passed", ""
            for kind in ("failure", "error", "skipped"):
                node = case.find(kind)
                if node is not None:
                    outcome = "skipped" if kind == "skipped" else "failed"
                    message = scrub((node.get("message") or "") + "\n" + (node.text or ""), password)[:1500]
            cases.append({"test": "%s::%s" % (case.get("classname", "").split(".")[-1], case.get("name")),
                          "outcome": outcome, "seconds": round(float(case.get("time") or 0), 1), "message": message})
        JUNIT.unlink()
    SHOTS.mkdir(exist_ok=True)
    for shot in (ROOT / "e2e" / "results").glob("*.png"):
        shutil.copy(shot, SHOTS / shot.name)
    counts = {kind: sum(1 for case in cases if case["outcome"] == kind) for kind in ("passed", "failed", "skipped")}
    meta = dict(counts, task=TASK, at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                system="%s %s" % (platform.system(), platform.release()), python=platform.python_version())
    (HERE / "result.json").write_text(json.dumps({"meta": meta, "tests": cases, "output_tail": output.splitlines()[-OUTPUT_TAIL:]},
                                                 ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Test %s result" % TASK, "",
             "%(at)s · %(system)s · Python %(python)s · %(passed)d passed, %(failed)d failed, %(skipped)d skipped" % meta, "",
             "| | Test | s | Message |", "|---|---|---|---|"]
    for case in cases:
        mark = {"passed": "ok", "skipped": "skip", "failed": "**FAIL**"}[case["outcome"]]
        first = case["message"].strip().splitlines()[0] if case["message"].strip() else ""
        lines.append("| %s | %s | %s | %s |" % (mark, case["test"], case["seconds"], first.replace("|", "/")[:200]))
    shots = sorted(p.name for p in SHOTS.glob("*.png"))
    if shots:
        lines += ["", "Screenshots of the failed tests: " + ", ".join("`screenshots/%s`" % name for name in shots)]
    (HERE / "result.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n%(passed)d passed, %(failed)d failed, %(skipped)d skipped: test-task/result.md" % counts)


def push():
    branch = "test/result/" + TASK
    identity = ["-c", "user.name=com0do", "-c", "user.email=24559099+com0do@users.noreply.github.com"]
    # -A: an earlier run's screenshots leave the branch too
    for command in (["git", "checkout", "-B", branch],
                    ["git", "add", "-A", "test-task"],
                    ["git"] + identity + ["commit", "--allow-empty", "-m", "Test %s result" % TASK],
                    ["git", "push", "--force", "origin", branch]):
        print("$ " + " ".join(command))
        subprocess.run(command, cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
