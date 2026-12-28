#!/usr/bin/env python3
"""followapp as a tenant on another project's host ([host] mode = "tenant", docs/04_cloud.md, "A tenant on another
project's host") without a host: python3 -m unittest -q tenant_test (in deploy/cloud; make test-cloud).

The host's side is kario-tcloud's (kario_tcloud.tenant, its tenant.sh; kario-tcloud's own tests cover it). Here:
infra.toml's [service] is followapp's (its unit, user, files, data), and what cloud.sh stages for the host (cloud.sh
files, cloud.sh site) goes onto a stand-in host through the vendored library: tenant.sh against a temporary directory
standing in for / (TENANT_ROOT), as this user, with stand-ins for the commands that would change this machine or need
a host (systemctl, caddy, ss, ps, curl, journalctl) that log what they were asked. cloud.sh reaches no cloud: tccli
here is a stand-in that fails. The real thing is in docs/04_cloud.md (tested 2026-12-26)."""

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from kario_tcloud import settings as tsettings
from kario_tcloud import tenant

HERE = Path(__file__).resolve().parent
UNIT = (HERE.parent / "followapp.service").read_text()

FAKES = {
    "systemctl": r'''u=$TENANT_ROOT/etc/systemd/system
case $1 in
is-active) [ "${2:-}" = -q ] && exit 0; echo active ;;
show) echo 0 ;;
enable) mkdir -p "$u/multi-user.target.wants"; for x in "${@:2}"; do case $x in -*) ;; *) [[ $x == *.* ]] || x=$x.service
  ln -sf "/etc/systemd/system/$x" "$u/multi-user.target.wants/$x" ;; esac; done ;;
disable) for x in "${@:2}"; do case $x in -*) ;; *) [ -f "$u/$x" ] || { echo "Unit file $x does not exist." >&2; exit 1; } ;; esac; done
  for x in "${@:2}"; do rm -f "$u"/*.wants/"$x"; done ;;
esac''',
    "caddy": "exit 0",
    "dpkg": "exit 1",
    "dpkg-query": "true",
    "ss": "true",
    "ps": "true",
    "curl": """echo '{"status":"ok","revision":0,"latest_signal_id":0}'""",
    "journalctl": "true",
    "tccli": 'echo "tccli: no cloud here" >&2; exit 1',
}

SECRETS = ("# a stand-in's\nFOLLOWAPP_SECRET=" + "s" * 64 + "\nFOLLOWAPP_DATA_KEY=" + "A" * 43 + "=\n"
           "FOLLOWAPP_ADMIN_TOKEN=" + "a" * 48 + "\nFOLLOWAPP_CONSOLE_PASSWORD=" + "p" * 16 + "\nFOLLOWAPP_LOG_CODES=1\n")


class StandIn:
    """kario_tcloud.remote.Remote's run on a stand-in host: the script by bash here, TENANT_ROOT its /; its python3 is
    the one running this test (followapp's [service] python, 3.12, or newer)."""

    def __init__(self, tmp):
        self.root, self.bin, self.state, self.log = tmp / "root", tmp / "bin", tmp / "state", tmp / "fake.log"
        for d in (self.root / "etc/caddy", self.root / "proc", self.bin, self.state):
            d.mkdir(parents=True)
        (self.root / "etc/os-release").write_text('ID=ubuntu\nVERSION_ID="24.04"\n')
        (self.root / "proc/meminfo").write_text("MemTotal:  2011136 kB\nMemAvailable:  1589248 kB\n")
        for name, body in FAKES.items():
            p = self.bin / name
            p.write_text(f'#!/bin/bash\necho "{name} $*" >> "$FAKE_LOG"\n{body}\n')
            p.chmod(0o755)
        (self.bin / "python3").symlink_to(sys.executable)
        self.me = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
        self.xfer_bucket = ""

    def env(self):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("TENANT_", "T_", "CLOUD_"))}
        e.update(PATH=f"{self.bin}:{os.environ['PATH']}", FAKE_LOG=str(self.log), FAKE_STATE=str(self.state))
        return e

    def run(self, script, args=(), stdin=None, timeout=None, out=None, err=None):
        e = dict(self.env(), TENANT_ROOT=str(self.root), TENANT_OWNER=self.me)
        p = subprocess.run(["bash", "-c", script, "bash", *args], input=stdin or b"", capture_output=True, env=e)
        (out or sys.stdout.buffer).write(p.stdout)
        (err or sys.stderr).write(p.stderr.decode(errors="replace"))
        return p.returncode

    def calls(self, name):
        return [x for x in self.log.read_text().splitlines() if x.startswith(name + " ")] if self.log.exists() else []


class TenantTest(unittest.TestCase):
    HOST = "{\n\temail ops@example.org\n}\n\nother.example.org {\n\trespond \"the host's own\"\n}\n"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.local = self.tmp / "local"
        self.local.mkdir(mode=0o700)
        (self.local / "server-co.env").write_text(SECRETS)
        self.host = StandIn(self.tmp)
        self.as_tenant("caddy")

    def as_tenant(self, front):
        """co: a tenant behind the host's Caddy or k3s's Traefik, as local/infra.toml would say it."""
        (self.local / "infra.toml").write_text(f'[envs.co.host]\nmode = "tenant"\nfront = "{front}"\n'
                                               'instance = "ins-host0001"\nname = "fa.example.org"\n')
        self.c = tenant.config(tsettings.load(HERE / "infra.toml", self.local, env_name="co"), "co")

    def cloud(self, *args, **env):
        """cloud.sh ARGS for co, through TAT (which nothing here reaches)."""
        e = {**self.host.env(), "CLOUD_LOCAL": str(self.local), "CLOUD_ENV": "co", "CLOUD_TRANSPORT": "tat", **env}
        p = subprocess.run(["bash", str(HERE / "cloud.sh"), *args], capture_output=True, text=True, env=e,
                           stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(self.host.calls("tccli"), [])
        return p

    def stage(self, listen, proxies):
        """What cloud.sh deploy installs on the host (cloud.sh files), as a tar named from /."""
        d = self.tmp / f"stage-{listen}"
        p = self.cloud("files", str(d), TENANT_LISTEN=listen, TENANT_PROXIES=proxies)
        self.assertEqual(p.returncode, 0, p.stderr)
        return d, subprocess.run(["tar", "-C", str(d), "-cf", "-", "."], capture_output=True, check=True).stdout

    def test_service_is_followapps_own_unit_user_files_and_data(self):
        c = self.c
        self.assertEqual((c.name, c.unit, c.slice, c.user, c.port, c.namespace),
                         ("followapp", "followapp.service", "followapp.slice", "followapp", 18090, "followapp"))
        self.assertEqual(c.record, "/etc/followapp/tenant.env")  # what a host followapp is a tenant on keeps
        self.assertEqual(c.units, ["followapp.service"])
        # the unit as it is on followapp's own VM works on the host: everything it reads or writes is the tenant's
        self.assertIn(f"User={c.user}\n", UNIT)
        work = re.search(r"^WorkingDirectory=(.*)$", UNIT, re.MULTILINE)[1]
        self.assertTrue(any(work == d or work.startswith(d + "/") for d in c.dirs), work)
        for f in re.findall(r"^(?:EnvironmentFile=|LoadCredential=\w+:)(.*)$", UNIT, re.MULTILINE):
            self.assertIn(f, c.files)
        self.assertEqual(re.findall(r"^ReadWritePaths=(.*)$", UNIT, re.MULTILINE), c.data)
        own = tenant.config(tsettings.load(HERE / "infra.toml", None, env_name="test"), "test")
        self.assertEqual(own.mode, "own")

    def test_what_cloud_sh_stages_goes_onto_the_host_and_comes_off_it_whole(self):
        host = self.host
        (host.root / "etc/caddy/Caddyfile").write_text(self.HOST)
        lines = []
        t = tenant.Tenant(self.c, host, "followapp-cloud", self.local, out=lines.append, err=io.StringIO())
        p = t.check()
        self.assertEqual((p.listen, p.proxies), ("127.0.0.1", "127.0.0.1"))
        t.prepare()
        _, tar = self.stage(p.listen, p.proxies)
        t.install(tar, ["followapp.service"])
        units = host.root / "etc/systemd/system"
        self.assertEqual((units / "followapp.service").read_text(), UNIT)
        drop = (units / "followapp.service.d/tenant.conf").read_text()
        self.assertIn("[Service]\nSlice=followapp.slice\nMemoryMax=256M\n", drop)
        self.assertIn("ExecStart=\nExecStart=/opt/followapp/.venv/bin/followapp-server --host 127.0.0.1 --port 18090 "
                      "--forwarded-allow-ips 127.0.0.1\n", drop)
        self.assertIn("MemoryMax=320M\n", (units / "followapp.slice").read_text())
        env = (host.root / "etc/followapp.env").read_text()
        self.assertIn("FOLLOWAPP_ENV=co\n", env)
        self.assertIn("FOLLOWAPP_APP_URL=https://fa.example.org\n", env)
        self.assertNotIn("FOLLOWAPP_SECRET", env)
        secrets = host.root / "etc/followapp.secrets"
        self.assertEqual(secrets.stat().st_mode & 0o777, 0o600)
        self.assertIn("FOLLOWAPP_ADMIN_TOKEN=", secrets.read_text())
        self.assertEqual((host.root / "etc/followapp/listen").read_text(), "127.0.0.1:18090\n")
        site = self.cloud("site").stdout
        self.assertIn("reverse_proxy 127.0.0.1:18090", site)
        t.front(site=site)
        self.assertEqual((host.root / "etc/caddy/sites/followapp.caddy").read_text(), site)
        self.assertIn("import /etc/caddy/sites/*.caddy", (host.root / "etc/caddy/Caddyfile").read_text())
        self.assertIn("systemctl reload caddy", host.calls("systemctl"))
        self.assertNotIn("systemctl restart caddy", host.calls("systemctl"))
        t.health(p.listen, tries=1)
        t.remove()
        self.assertEqual((host.root / "etc/caddy/Caddyfile").read_text(), self.HOST)
        self.assertEqual(sorted(str(x.relative_to(units)) for x in units.rglob("*") if not x.is_dir()), [])
        for f in ("etc/followapp.env", "etc/followapp.secrets"):
            self.assertFalse((host.root / f).exists(), f)
        for d in ("opt/followapp", "etc/followapp", "srv/followapp", "var/lib/followapp", "var/backups/followapp"):
            self.assertFalse((host.root / d).exists(), d)
        self.assertEqual(t.leftovers(), [])
        self.assertFalse((self.local / "tenant-co.json").exists())

    def test_behind_traefik_the_server_listens_on_the_pod_network_and_takes_its_proxies_word(self):
        self.as_tenant("traefik")
        d, _ = self.stage("10.42.0.1", "10.42.0.0/24")
        drop = (d / "etc/systemd/system/followapp.service.d/tenant.conf").read_text()
        self.assertIn("After=k3s.service", drop)
        self.assertIn('grep -qF " inet 10.42.0.1/"', drop)
        self.assertIn("ExecStart=/opt/followapp/.venv/bin/followapp-server --host 10.42.0.1 --port 18090 "
                      "--forwarded-allow-ips 10.42.0.0/24\n", drop)
        self.assertEqual((d / "etc/followapp/listen").read_text(), "10.42.0.1:18090\n")
        objects = tenant.Tenant(self.c, None, "followapp-cloud").manifests("10.42.0.1", "letsencrypt-prod")
        self.assertIn('addresses: ["10.42.0.1"]', objects)
        self.assertIn("targetPort: 18090", objects)
        self.assertIn("- host: fa.example.org", objects)
        self.assertIn("app.kubernetes.io/managed-by: followapp-cloud", objects)

    def test_files_are_a_tenants_and_need_the_hosts_placement(self):
        p = self.cloud("files", str(self.tmp / "x"))
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("TENANT_LISTEN and TENANT_PROXIES", p.stderr)
        (self.local / "infra.toml").write_text("")
        (self.local / "server-test.env").write_text(SECRETS)
        p = self.cloud("files", str(self.tmp / "x"), CLOUD_ENV="test", CLOUD_HOST="followapp-test",
                       CLOUD_INSTANCE="ins-00000001", CLOUD_REGION="ap-hongkong",
                       TENANT_LISTEN="127.0.0.1", TENANT_PROXIES="127.0.0.1")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("files is a tenant's", p.stderr)
        self.assertFalse((self.tmp / "x").exists())


if __name__ == "__main__":
    unittest.main()
