#!/usr/bin/env python3
"""A command on the VM as root through TencentCloud Automation Tools (TAT),
for a build machine that cannot reach the VM's SSH (a proxy that only lets
TLS through), with cloud.sh's remote() semantics:

  tat.py INSTANCE REGION SCRIPT [ARG...] < STDIN

SCRIPT runs under bash -c with the ARGs as $1..., and with this process's
stdin as its stdin (sent ahead in chunks, checked by SHA-256); its output is
printed and its exit code returned. TAT is an API call over HTTPS through
tccli and its own credentials; the VM's agent runs the command, no inbound
port is needed. TAT returns at most 24 KB of output and runs a command at
most TIMEOUT seconds (600).
"""

import base64
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time

# TAT takes 64 KB of base64 command; a chunk is base64 twice over in it.
CHUNK = 24 * 1024
TIMEOUT = int(os.environ.get("TAT_TIMEOUT", "600"))
DONE = ("SUCCESS", "FAILED", "TIMEOUT", "CANCELLED", "ERROR")


def tccli(region, action, **params):
    cmd = ["tccli", "tat", action, "--region", region]
    for k, v in params.items():
        cmd += [f"--{k}", v if isinstance(v, str) else json.dumps(v)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit(f"tat: {action}: {(p.stderr.strip() or p.stdout.strip())[:400]}")
    return json.loads(p.stdout)


def run(instance, region, script, timeout=TIMEOUT):
    """(exit code, output) of script as root on the instance."""
    inv = tccli(region, "RunCommand", InstanceIds=[instance], CommandType="SHELL", Timeout=timeout,
                Content=base64.b64encode(script.encode()).decode(), WorkingDirectory="/root",
                SaveCommand=False)["InvocationId"]
    filters = [{"Name": "invocation-id", "Values": [inv]}]
    delay = 1
    deadline = time.time() + timeout + 120
    while time.time() < deadline:
        time.sleep(delay)
        delay = min(delay + 1, 5)
        tasks = tccli(region, "DescribeInvocationTasks", Filters=filters, HideOutput=False)["InvocationTaskSet"]
        if tasks and tasks[0]["TaskStatus"] in DONE:
            result = tasks[0].get("TaskResult") or {}
            output = base64.b64decode(result.get("Output") or "").decode(errors="replace")
            code = result.get("ExitCode")
            if tasks[0]["TaskStatus"] == "TIMEOUT":
                return 124, output + f"\ntat: timed out after {timeout} s\n"
            return (code if code is not None else 1), output
    return 1, f"tat: {inv} not done after {timeout + 120} s\n"


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    instance, region, script, args = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    data = b"" if sys.stdin.isatty() else sys.stdin.buffer.read()
    stdin = "/dev/null"
    if data:
        stdin = f"/root/.tat-stdin-{os.getpid()}-{int(time.time())}"
        for i in range(0, len(data), CHUNK):
            part = base64.b64encode(data[i:i + CHUNK]).decode()
            code, out = run(instance, region, f"umask 077; printf %s {part} | base64 -d >> {stdin}", 120)
            if code != 0:
                sys.stderr.write(out)
                return 1
        digest = hashlib.sha256(data).hexdigest()
        check = f'[ "$(sha256sum < {stdin} | cut -d" " -f1)" = {digest} ] || {{ rm -f {stdin}; echo "tat: stdin did not arrive whole" >&2; exit 1; }}'
    else:
        check = "true"
    wrapped = (f"{check}\nbash -c {shlex.quote(script)} bash {' '.join(shlex.quote(a) for a in args)} < {stdin}\n"
               f"code=$?\n[ {stdin} = /dev/null ] || rm -f {stdin}\nexit $code\n")
    code, out = run(instance, region, wrapped)
    sys.stdout.write(out)
    return code


if __name__ == "__main__":
    sys.exit(main())
