#!/usr/bin/env python3
"""The followapp server's cloud VM, its DNS records and the backup storage,
from the build machine (docs/04_cloud.md). Tencent Cloud's CLI (tccli), and
Aliyun's (aliyun) for the SMS codes, do the work with their own credentials;
nothing here reads them.

  infra.py [--env NAME] plan     what up makes, checked by the cloud (dry run), and its price
  infra.py [--env NAME] up       firewall, VM (billed by the hour), DNS records, ssh config;
                                 waits for the VM's TAT agent (or SSH) and cloud-init
  infra.py [--env NAME] status   the VM, how long it has run, the DNS records
  infra.py [--env NAME] pause    the VM stopped without charging: only its disk bills; its address
                                 goes back to the pool, so its DNS records go first (a spot VM, an
                                 adopted server or Lighthouse instance, a tenant: refused)
  infra.py [--env NAME] resume   the VM running again (a new address, the DNS records at it); one
                                 running: as it is
  infra.py [--env NAME] dns      the DNS records at the VM's address again
  infra.py [--env NAME] down     the DNS records pointing at the VM deleted, then the VM; the
                                 transfer bucket emptied
  infra.py [--env NAME] zero     asked of the cloud: nothing of the environment bills any more
                                 (its VMs, disks, snapshots, addresses, DNS records, transfer bucket)
  infra.py [--env NAME] env      CLOUD_TRANSPORT, CLOUD_INSTANCE, CLOUD_REGION, CLOUD_ADDRESS,
                                 CLOUD_HOST, CLOUD_SSH_OPTS, CLOUD_XFER_BUCKET, CLOUD_XFER_KEYS,
                                 CLOUD_DOMAIN for cloud.sh
  infra.py [--env NAME] mode     own or tenant ([host] mode): whose host the environment runs on
  infra.py storage plan|up|status
                                 the backup bucket (private, versioned, with a lifecycle) and
                                 the CAM users: followapp-server may add backups and send mail
                                 and SMS, followapp-ops configures and reads the bucket
  infra.py storage latest        the last backup, decrypted, as the body of /admin/restore
                                 on stdout (cloud.sh restore)
  infra.py mail plan|up|status   the verification mails through Tencent Cloud SES: the domain
                                 as a sending identity, its SPF / DKIM / DMARC records in
                                 DNSPod, the sender, the templates SES reviews; once they are
                                 approved, local/server-mail.env for cloud.sh deploy
  infra.py sms plan|up|status    the SMS codes through Aliyun's 号码认证服务 (the aliyun CLI,
                                 logged in as the owner): the RAM user followapp-sms that may
                                 only send them, its key, local/server-sms.env
  infra.py sms test PHONE        one registration code to PHONE with that key
  infra.py harmony-tools [--file PATH] [--sha256 HEX]
                                 Huawei's Command Line Tools for CI: without --sha256 how to
                                 prepare them, with it the zip into a release of the owner's
                                 private repository ([harmony] tools_repo) and where it is
                                 and its SHA-256 as GitHub secrets
  infra.py harmony-signing       the HarmonyOS key, certificate and profile in local/ as the
                                 CI secret HARMONY_SIGNING_BASE64 (after harmony-tools)

Settings: deploy/cloud/infra.toml, then deploy/cloud/local/infra.toml (not in
git) over it, table by table; an environment's [envs.<name>] tables over both. State in deploy/cloud/local/ (mode 700):
infra-<env>.json (the VM), infra-<env>.ssh (an ssh config with the Host
followapp-<env>), infra-<env>.known_hosts; the CAM users' keys and the
backup key (storage up; keep a copy of backup.key offline: without it no
backup can be read).

cloud.sh reaches the VM through kario_tcloud.remote as vm.transport says
(env gives it as CLOUD_TRANSPORT): TAT ("tat": a command run by the VM's
agent, an HTTPS API call from here; no inbound port, works behind a proxy
that lets only TLS through), SSH ("ssh", port 22 in vm.tcp) or "auto" (SSH
where it answers, else TAT). TAT's agent runs on CVM and Lighthouse
instances alike. vm.access, its old name, is still read from a local
infra.toml and a state file written before the rename. Through TAT every
command goes sealed (kario_tcloud.xfer): its stdin and stdout encrypted for
the other end, what is too large for TAT through the environment's transfer
bucket ([xfer] bucket, followapp-xfer-<env>-<APPID>: private, made when
missing, objects deleted once read and by a rule after a day), the VM's key
made on the VM, this machine's in local/xfer/.

A VM up made carries the tag followapp-cloud=<env>; down destroys only the
VM in the state file, and only if it carries that tag and is billed by the
hour. A server bought for months or a year is adopted instead: a CVM or a
Lighthouse instance tagged followapp-cloud=<env> (TAT or SSH), or any server
by its address (adopt --host user@address, SSH); down leaves those alone.

An environment that is a tenant ([host] mode = "tenant", [service]; kario_tcloud.tenant,
docs/04_cloud.md) runs on a host another project keeps: plan says what cloud-deploy adds there,
up, adopt, pause, resume, down, dns, bandwidth and ssh refuse (followapp makes, adopts, powers
off or on and destroys no VM of it and changes none of its DNS records or firewall; make
cloud-down takes followapp off the host with cloud.sh remove), zero asks only after what is
followapp's (its transfer bucket).

The Tencent Cloud operations (CVM, Lighthouse, DNSPod, CAM, TAT) are kario-tcloud's
(deploy/cloud/kario_tcloud, docs/04_cloud.md); what is here is followapp's.
"""

import argparse
import base64
import hashlib
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.request
import zipfile
from datetime import datetime, timezone
from functools import cached_property
from pathlib import Path

# deploy/cloud/kario_tcloud, pinned by kario-tcloud.lock (python3 -m kario_tcloud.vendored): a change goes into
# kario-tcloud, then vendored.
from kario_tcloud import Fail, zero
from kario_tcloud import settings as tsettings
from kario_tcloud import tenant as ttenant
from kario_tcloud.audit import Log
from kario_tcloud.cam import CAM
from kario_tcloud.cli import run_cli, run_plain, tccli
from kario_tcloud.cos import Buckets
from kario_tcloud.cvm import CVM, GONE, VM, Lighthouse
from kario_tcloud.dnspod import DNSPod, relative, txt
from kario_tcloud.settings import load, write_private
from kario_tcloud.tat import TAT

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
TAG = "followapp-cloud"


def run_ssh(cmd):
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True).returncode


def say(line):
    print(line, flush=True)


def settings(local):
    cfg = load(HERE / "infra.toml", local)
    # vm.access, vm.transport's old name, in a local infra.toml written before the rename: still its choice
    over = Path(local) / "infra.toml" if local is not None else None
    if over and over.exists():
        vm = tomllib.loads(over.read_text()).get("vm") or {}
        if "access" in vm and "transport" not in vm:
            cfg["vm"]["transport"] = vm["access"]
    return cfg


def bucket_resource(region, appid, bucket):
    return f"qcs::cos:{region}:uid/{appid}:{bucket}"


def server_policy(region, appid, bucket):
    """The server's key: add backups (no read, no delete, no listing), send mail and SMS."""
    res = bucket_resource(region, appid, bucket)
    return {"version": "2.0", "statement": [
        {"effect": "allow", "action": ["name/cos:PutObject"], "resource": [f"{res}/backups/*"]},
        {"effect": "allow", "action": ["name/ses:SendEmail", "name/sms:SendSms"], "resource": ["*"]}]}


def ops_policy(region, appid, bucket):
    """The owner's key for the bucket: its versioning and lifecycle, listing and reading
    backups; no delete."""
    res = bucket_resource(region, appid, bucket)
    return {"version": "2.0", "statement": [{"effect": "allow", "action": [
        "name/cos:PutBucketVersioning", "name/cos:GetBucketVersioning",
        "name/cos:PutBucketLifecycle", "name/cos:GetBucketLifecycle", "name/cos:GetBucket",
        "name/cos:GetBucketObjectVersions", "name/cos:GetObject", "name/cos:HeadObject"],
        "resource": [res, f"{res}/*"]}]}


class Infra:
    def __init__(self, env, local, run=run_cli, ssh=run_ssh, sleep=time.sleep, out=say, plain=run_plain, buckets=None):
        self.env, self.local, self.run, self.ssh, self.sleep, self.out = env, local, run, ssh, sleep, out
        self.plain, self._buckets = plain, buckets
        self.cfg = tsettings.env(settings(local), env)
        vm = self.cfg["vm"]
        self.host = vm["name"].format(env=env)
        self.state_file = local / f"infra-{env}.json"
        self.ssh_file = local / f"infra-{env}.ssh"
        self.known_hosts = local / f"infra-{env}.known_hosts"

    @cached_property
    def compute(self):
        h = self.host_cfg()
        return CVM(self.cfg["tencent"], self.run, TAG, "followapp server (deploy/cloud/infra.py)", sleep=self.sleep,
                   tenant=f"{self.env} is a tenant on {h.where()}" if h.tenant else "")

    def host_cfg(self):
        """[host] and [service] with their defaults (kario_tcloud.tenant.Config), checked: own, or a tenant with its
        front, its host, its site's name and what followapp runs there."""
        return ttenant.config(self.cfg, self.env)

    def tenant(self):
        return self.host_cfg().tenant

    def refuse_tenant(self, what):
        ttenant.refuse(self.host_cfg(), what, "followapp")

    @cached_property
    def lighthouse(self):
        return Lighthouse(self.cfg["tencent"], self.run, TAG)

    @cached_property
    def dns(self):
        return DNSPod(self.run)

    @cached_property
    def buckets(self):
        """The account's buckets in the VM's region (the transfer bucket's), through an STS key for them."""
        return self._buckets or Buckets(self.run, self.local, self.cfg["tencent"]["region"], "followapp-xfer",
                                        sleep=self.sleep)

    def xfer_bucket(self):
        """The environment's transfer bucket (its name without the APPID): kario_tcloud.xfer's, through which
        cloud.sh's commands go sealed over TAT."""
        return (self.cfg.get("xfer") or {}).get("bucket", "followapp-xfer-{env}").format(env=self.env)

    def state(self):
        return json.loads(self.state_file.read_text()) if self.state_file.exists() else None

    def save(self, st):
        write_private(self.state_file, json.dumps(st, indent=2) + "\n")

    def forget(self):
        for p in (self.state_file, self.ssh_file, self.known_hosts):
            p.unlink(missing_ok=True)

    def key(self):
        return Path(os.path.expanduser(self.cfg["ssh"]["key"]))

    def transport(self, st=None):
        """How cloud.sh reaches the VM (kario_tcloud.remote's CLOUD_TRANSPORT): the state's (access, its old name,
        in a state file written before the rename), else vm.transport."""
        st = st or {}
        t = st.get("transport") or st.get("access") or self.cfg["vm"].get("transport", "tat")
        if t not in ("tat", "ssh", "auto"):
            raise Fail(f"vm.transport {t!r}: tat, ssh or auto")
        return t

    def user_data(self):
        pub = self.key().with_name(self.key().name + ".pub")
        if not pub.exists() and self.key().exists():
            # the public half is the private key's: made again from it
            made = subprocess.run(["ssh-keygen", "-y", "-f", str(self.key())], capture_output=True, text=True)
            if made.returncode == 0:
                pub.write_text(made.stdout)
        if not pub.exists():
            raise Fail(f"no {pub}: ssh-keygen -t ed25519 -N '' -f {self.key()} (its public half "
                       "goes into the VM)")
        conf = f"#cloud-config\nssh_authorized_keys:\n  - {pub.read_text().strip()}\n"
        return base64.b64encode(conf.encode()).decode()

    def write_ssh(self, ip, user=None):
        lines = [f"Host {self.host}", f"    HostName {ip}", f"    User {user or self.cfg['vm']['user']}",
                 f"    IdentityFile {self.key()}", "    IdentitiesOnly yes",
                 f"    HostKeyAlias {self.host}", f"    UserKnownHostsFile {self.known_hosts}",
                 "    StrictHostKeyChecking accept-new", "    ServerAliveInterval 30",
                 "    ControlMaster auto", "    ControlPersist 10m", "    ControlPath ~/.ssh/cm-%C"]
        if self.cfg["ssh"].get("proxy"):
            lines.append(f"    ProxyCommand {self.cfg['ssh']['proxy']}")
        write_private(self.ssh_file, "\n".join(lines) + "\n")

    def wait_vm(self, vid, timeout=600):
        return self.compute.wait_running(vid, timeout)

    def wait_gone(self, vid, timeout=300):
        self.compute.wait_gone(vid, timeout)

    def wait_agent(self, vid, timeout=600):
        """The VM's TAT agent online, then cloud-init done."""
        tat = TAT(self.run, self.cfg["tencent"]["region"], self.local, sleep=self.sleep)
        for _ in range(timeout // 10):
            if tat.agent_online(vid):
                break
            self.sleep(10)
        else:
            raise Fail(f"the TAT agent of {vid} not online after {timeout} s")
        code, out = tat.run(vid, "cloud-init status --wait >/dev/null 2>&1; true", timeout=timeout)
        if code != 0:
            raise Fail(f"cloud-init on {vid}: {out.strip()}")

    def wait_ssh(self, timeout=600):
        cmd = ["ssh", "-F", str(self.ssh_file), "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
               self.host, "cloud-init status --wait >/dev/null 2>&1; sudo -n true"]
        for _ in range(timeout // 10):
            if self.ssh(cmd) == 0:
                return
            self.sleep(10)
        raise Fail(f"no SSH to {self.host} after {timeout} s (ssh -F {self.ssh_file} {self.host})")

    def names(self):
        """The DNS names (relative to dns.domain) that point at this environment's VM; {vm}
        is the instance id without its ins- prefix."""
        st = self.state()
        vm = st["id"].removeprefix("ins-") if st else ""
        return [n.format(env=self.env, vm=vm) for n in self.cfg["dns"]["names"] if vm or "{vm}" not in n]

    def domain(self):
        return self.cfg["dns"].get("domain", "")

    def fqdns(self):
        return [f"{n}.{self.domain()}" for n in self.names()] if self.domain() else []

    def point_dns(self, ip):
        """The names at the VM; a record at it under a name no longer in the list (one the
        configuration dropped, e.g. test-api) goes."""
        if not self.domain():
            return
        recs = self.dns.records(self.domain())
        for name in self.names():
            rec = next((r for r in recs if r.name == name and r.type == "A"), None)
            self.dns.set_a(self.domain(), name, ip, self.cfg["dns"]["ttl"], rec)
            self.out(f"dns: {name}.{self.domain()} A {ip}")
        for r in recs:
            if r.type == "A" and r.value == ip and r.name not in self.names():
                self.dns.delete(self.domain(), r.id)
                self.out(f"dns: {r.name}.{self.domain()} A {r.value} deleted (no longer a name of this VM)")

    def unpoint_dns(self, ips):
        """Every A record at the VM's addresses: once the VM is gone its address goes to
        someone else, and a name left at it would serve their site."""
        if not self.domain():
            return
        for r in self.dns.records(self.domain()):
            if r.type == "A" and r.value in ips:
                self.dns.delete(self.domain(), r.id)
                self.out(f"dns: {r.name}.{self.domain()} A {r.value} deleted")

    def existing(self):
        """(the state, the VM as the cloud has it now, None when gone); a server of one's own
        (adopt --host) is as the state says."""
        st = self.state()
        if st and st.get("product") == "server":
            return st, VM(id=st["id"], name=self.host, state="running", ip=st["ip"], charge="server")
        cur = (self.lighthouse if st.get("product") == "lighthouse" else self.compute).get(st["id"]) if st else None
        return st, (cur if cur and cur.state not in GONE else None)

    def plan(self):
        if self.tenant():
            h = self.host_cfg()
            self.out(f"{self.env}: a tenant on {h.where()}: nothing to make in the cloud")
            for line in ttenant.plan_lines(h):
                self.out(f"cloud-{line}" if line.startswith("deploy adds") else line)
            return
        vm = self.cfg["vm"]
        sg = self.compute.firewall_id(vm["firewall"])
        spec = self.compute.spec(self.host, self.env, sg, self.user_data())
        self.compute.dry_run(spec)
        self.out(f"{self.host}: {self.compute.where()}, the cloud accepts it (dry run)")
        q = self.compute.quote(spec)
        self.out(f"price: {q.hourly} CNY an hour, traffic out {q.traffic} CNY per GB")
        self.out(f"firewall {vm['firewall']}: {sg or 'made by up'}, TCP {', '.join(map(str, vm['tcp']))}")
        if self.fqdns():
            self.out("dns: " + ", ".join(self.fqdns()))
        st, cur = self.existing()
        if cur:
            self.out(f"already there: {cur.id} ({cur.state}, {cur.ip})")

    def up(self):
        self.refuse_tenant("followapp makes no VM there (make cloud-deploy adds followapp to it)")
        st, cur = self.existing()
        if cur:
            raise Fail(f"{self.env}: {cur.id} is already there ({cur.state}, {cur.ip}): down first")
        # a server of the env bought elsewhere (a Lighthouse instance) keeps the names: adopt it
        stray = [v for v in self.compute.find(self.env) + self.lighthouse.find(self.env) if v.state not in GONE]
        if stray:
            raise Fail(f"{self.env}: tagged VMs not in {self.state_file.name}: "
                       f"{', '.join(v.id for v in stray)} (adopt it, or delete them in the console)")
        user_data = self.user_data()
        sg = self.compute.firewall(self.cfg["vm"]["firewall"], self.cfg["vm"]["tcp"])
        vid = self.compute.create(self.compute.spec(self.host, self.env, sg, user_data))
        st = {"id": vid, "name": self.host,
              "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        self.save(st)
        self.out(f"{self.host}: {vid} created ({self.compute.where()}, billed by the hour)")
        vm = self.wait_vm(vid)
        st["ip"] = vm.ip
        self.save(st)
        self.known_hosts.unlink(missing_ok=True)
        self.write_ssh(vm.ip)
        self.point_dns(vm.ip)
        if self.transport() != "ssh":
            self.wait_agent(vid)
            self.out(f"{self.host}: {vm.ip}, reached through TAT ({vid})")
        else:
            self.wait_ssh()
            self.out(f"{self.host}: {vm.ip}, ssh -F {self.ssh_file} {self.host}")

    def adopt(self, host=None):
        """The env's server made elsewhere, known here from then on (infra-<env>.json, the ssh
        config), so cloud.sh, dns and status reach it: a VM by make cloud-up on another machine,
        a CVM or a Lighthouse instance bought in the console (tagged followapp-cloud=<env>, found
        by the tag), or with host (user@address) any server, reached by SSH. Its secrets are not
        in the cloud: they come from the machine that deployed it (make local-backup /
        local-restore), or the first deploy makes them. down destroys only an hourly CVM."""
        self.refuse_tenant("its host is [host]'s, not one to adopt")
        st, cur = self.existing()
        if cur:
            self.out(f"{self.host}: {cur.id} known here already ({cur.state}, {cur.ip})")
            return
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if host:
            user, _, address = host.rpartition("@")
            if not user or not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", address):
                raise Fail(f"--host {host}: user@address, the address an IPv4 one (the DNS records point at it)")
            self.save({"id": "server", "product": "server", "name": self.host, "ip": address, "user": user,
                       "transport": "ssh", "created": now})
            self.known_hosts.unlink(missing_ok=True)
            self.write_ssh(address, user)
            self.out(f"{self.host}: {host}, a server of its own, known here now (SSH; cloud-down leaves it)")
            return
        found = [("cvm", v) for v in self.compute.find(self.env) if v.state not in GONE]
        found += [("lighthouse", v) for v in self.lighthouse.find(self.env) if v.state not in GONE]
        if not found:
            raise Fail(f"{self.env}: no CVM or Lighthouse instance tagged {TAG}={self.env} in "
                       f"{self.cfg['tencent']['region']}: make cloud-up, or tag the one bought in the console")
        if len(found) > 1:
            raise Fail(f"{self.env}: {len(found)} servers tagged {TAG}={self.env}: "
                       f"{', '.join(v.id for _, v in found)} (take the tag off the stray ones)")
        product, vm = found[0]
        self.save({"id": vm.id, "product": product, "name": self.host, "ip": vm.ip, "charge": vm.charge,
                   "created": vm.created or now})
        self.known_hosts.unlink(missing_ok=True)
        self.write_ssh(vm.ip)
        billed = ("billed by the hour" if product == "cvm" and vm.charge == "POSTPAID_BY_HOUR"
                  else f"{'Lighthouse, ' if product == 'lighthouse' else ''}billed {vm.charge}: cloud-down leaves it")
        self.out(f"{self.host}: {vm.id} ({vm.state}, {vm.ip}, {billed}) known here now")

    # ---- SSH into the VM on demand: TAT runs the deploys, so port 22 stays closed ----
    def ssh_rules(self):
        self.refuse_tenant("its firewall is the host's owner's")
        if self.state().get("product") in ("lighthouse", "server"):
            raise Fail("not a CVM: open port 22 in its own firewall (Lighthouse console) or not at all")
        sg = self.compute.firewall_id(self.cfg["vm"]["firewall"])
        if not sg:
            raise Fail(f"no security group {self.cfg['vm']['firewall']}")
        rules = self.compute.call("vpc", "DescribeSecurityGroupPolicies",
                                  SecurityGroupId=sg)["SecurityGroupPolicySet"]["Ingress"]
        return sg, [r for r in rules if r["Protocol"].upper() == "TCP" and r.get("Port") == "22"]

    def my_address(self):
        """This machine's public IPv4 address, as the VM will see it."""
        for url in ("https://api.ipify.org", "https://ifconfig.me/ip", "https://ip.3322.net"):
            try:
                ip = urllib.request.urlopen(url, timeout=10).read().decode().strip()
            except OSError:
                continue
            if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip):
                return ip
        raise Fail("this machine's public address is unknown: make cloud-ssh-open IP=a.b.c.d")

    def ssh_open(self, ip=None):
        """Port 22 from this machine's address (or ip) only; the VM takes keys only (cloud.sh)."""
        sg, rules = self.ssh_rules()
        ip = ip or self.my_address()
        cidr = f"{ip}/32"
        if not any(r.get("CidrBlock") == cidr for r in rules):
            self.compute.call("vpc", "CreateSecurityGroupPolicies", SecurityGroupId=sg, SecurityGroupPolicySet={
                "Ingress": [{"Protocol": "TCP", "Port": "22", "CidrBlock": cidr, "Action": "ACCEPT",
                             "PolicyDescription": "make cloud-ssh-open"}]})
        self.out(f"ssh: port 22 open from {ip} only; make cloud-ssh logs in with {self.key()}, "
                 "make cloud-ssh-close closes it again")

    def ssh_close(self):
        sg, rules = self.ssh_rules()
        if rules:
            self.compute.call("vpc", "DeleteSecurityGroupPolicies", SecurityGroupId=sg, SecurityGroupPolicySet={
                "Ingress": [{key: r[key] for key in ("Protocol", "Port", "CidrBlock", "Ipv6CidrBlock", "Action")
                             if r.get(key)} for r in rules]})
        self.out(f"ssh: port 22 closed ({len(rules)} rule{'s' if len(rules) != 1 else ''} removed); "
                 "the deploys go through TAT")

    def ssh_login(self):
        if not self.ssh_file.exists():
            raise Fail(f"no {self.ssh_file}: make cloud-adopt writes it")
        os.execvp("ssh", ["ssh", "-F", str(self.ssh_file), self.host])

    def status(self):
        if self.tenant():
            h = self.host_cfg()
            self.out(f"{self.env}: a tenant on {h.where()}; the site: https://{h.names[0]}")
            return
        st, cur = self.existing()
        if st and cur:
            hours = (datetime.now(timezone.utc) - datetime.fromisoformat(st["created"])).total_seconds() / 3600
            self.out(f"{self.host}: {cur.id} {cur.state} {cur.ip}, up {hours:.1f} h "
                     f"({st.get('product', 'cvm')}, {cur.charge})")
        elif st:
            self.out(f"{self.host}: {st['id']} in {self.state_file.name}, gone from the cloud")
        else:
            self.out(f"{self.host}: none")
        stray = [v for v in self.compute.find(self.env) + self.lighthouse.find(self.env)
                 if v.state not in GONE and (not st or v.id != st["id"])]
        for v in stray:
            self.out(f"tagged {TAG}={self.env} but not managed: {v.id} {v.state} {v.ip}")
        if self.domain():
            names = set(self.names())
            for r in self.dns.records(self.domain()):
                if r.name in names:
                    self.out(f"dns: {r.name}.{self.domain()} {r.type} {r.value}")

    def point(self):
        self.refuse_tenant("its DNS records are the host's")
        st, cur = self.existing()
        if not cur:
            raise Fail(f"{self.host}: no VM")
        self.point_dns(cur.ip)

    def bandwidth(self):
        """infra.toml's bandwidth_mbps on the running VM (a new one gets it at up)."""
        self.refuse_tenant("its bandwidth is the host's owner's")
        st, cur = self.existing()
        if not cur:
            raise Fail(f"{self.host}: no VM")
        if st.get("product", "cvm") != "cvm":
            raise Fail(f"{self.host}: the bandwidth of {cur.id} is its bundle's or its provider's")
        mbps = self.cfg["tencent"]["bandwidth_mbps"]
        self.compute.set_bandwidth(cur.id, mbps)
        self.out(f"{self.host}: {cur.id} at most {mbps} Mbps out")

    def pause(self):
        """Stopped without charging (kario_tcloud.cvm.stop): only the disk bills. The address goes back to the pool,
        so the DNS records at it go first. A spot instance: refused (Tencent's stop without charging is for
        pay-as-you-go instances); a server of one's own or a Lighthouse instance is not this tool's to stop, nor a
        tenant's host."""
        self.refuse_tenant("the host is another project's: followapp does not power it off")
        st, cur = self.existing()
        if not cur:
            raise Fail(f"{self.host}: no VM (make cloud-up)")
        if st.get("product") in ("server", "lighthouse"):
            raise Fail(f"{self.host}: {'a server of its own' if st['product'] == 'server' else 'a Lighthouse instance'} "
                       f"({st['id']}): not paused here (power it off where it was bought)")
        if cur.state == "stopped":
            self.out(f"{self.host}: {cur.id} is paused already; only its disk bills (make cloud-resume)")
            return
        if cur.charge == "SPOTPAID":
            raise Fail(f"{cur.id} is a spot instance: Tencent's stop without charging is for pay-as-you-go instances, "
                       "so a pause would save nothing; make cloud-down-auto ends it (a backup first)")
        self.unpoint_dns({cur.ip, st.get("ip")} - {"", None})
        self.compute.stop(cur)
        self.compute.wait_state(cur.id, "stopped")
        self.out(f"{self.host}: {cur.id} paused; only its disk bills (make cloud-resume, or make cloud-down-auto)")

    def resume(self):
        """Running again, on a new address: the ssh config and the DNS records follow it; one already running is
        left as it is. A tenant's host: refused."""
        self.refuse_tenant("the host is another project's: followapp does not power it on")
        st, cur = self.existing()
        if not cur and st:
            raise Fail(f"{self.host}: {st['id']} is gone from the cloud: make cloud-down forgets it, then make cloud-up")
        if not cur:
            raise Fail(f"{self.host}: no VM (make cloud-up)")
        if cur.state == "running":
            self.out(f"{self.host}: {cur.id} running at {cur.ip}")
            return
        if st.get("product") in ("server", "lighthouse"):
            raise Fail(f"{self.host}: {st['id']} is {cur.state}: not started here (start it where it was bought)")
        self.compute.start(cur.id)
        vm = self.wait_vm(cur.id)
        st["ip"] = vm.ip
        self.save(st)
        self.write_ssh(vm.ip)
        self.point_dns(vm.ip)
        if self.transport() != "ssh":
            self.wait_agent(vm.id)
        else:
            self.wait_ssh()
        self.out(f"{self.host}: {vm.id} running again at {vm.ip}")

    def down(self):
        self.refuse_tenant("nothing of the cloud to take down; make cloud-down takes followapp off the host "
                           "(cloud.sh remove), never the VM")
        st = self.state()
        if not st:
            raise Fail(f"{self.host}: no {self.state_file.name}")
        if st.get("product") in ("server", "lighthouse"):
            raise Fail(f"{self.host}: {'a server of its own' if st['product'] == 'server' else 'a Lighthouse instance'} "
                       f"({st['id']}): left alone, its DNS records too (end it where it was bought; to stop "
                       f"managing it here, delete {self.state_file.name})")
        vm = self.compute.get(st["id"])
        alive = vm is not None and vm.state not in GONE
        # nothing changes for a VM that is not one to destroy, its DNS records neither
        if alive and vm.tags.get(TAG) != self.env:
            raise Fail(f"{vm.id} does not carry the tag {TAG}={self.env}: left alone")
        if alive and vm.charge != "POSTPAID_BY_HOUR":
            raise Fail(f"{vm.id} is billed {vm.charge}, not by the hour: left alone, its DNS records too "
                       "(renew or end it in the console; to stop managing it here, delete "
                       f"{self.state_file.name})")
        ips = {st.get("ip", "")} | ({vm.ip} if vm else set())
        self.unpoint_dns(ips - {""})
        if alive:
            # what zero asks the cloud about once the state file is gone
            Log(self.local / "destroyed.log", by=False).write(env=self.env, id=vm.id, ip=vm.ip or st.get("ip", ""),
                                                              disks=vm.disks)
            self.compute.destroy(vm, self.env)
            self.wait_gone(vm.id)
            self.out(f"{self.host}: {vm.id} destroyed")
        else:
            self.out(f"{self.host}: {st['id']} was already gone")
        self.forget()
        # sealed transfers an interruption left in the transfer bucket (each is deleted once read)
        n = self.buckets(self.xfer_bucket()).empty()
        self.out(f"cos://{self.buckets.name(self.xfer_bucket())}: {n} objects left by transfers deleted")

    def zero(self, wait=300):
        """down's proof (kario_tcloud.zero, Describe calls only): whatever of the environment still bills, asked of
        the cloud: VMs by the tag and as down recorded them (local/destroyed.log), their disks, snapshots and
        addresses, DNS records at those addresses, objects left in its transfer bucket. Fail when something is."""
        st = self.state() or {}
        own_dns = self.domain() and not self.tenant()
        rec = Log(self.local / "destroyed.log", by=False).read(env=self.env)
        ids = {r["id"] for r in rec} | ({st["id"]} if st.get("product", "cvm") == "cvm" and st.get("id") else set())
        ips = {r.get("ip") for r in rec} | {st.get("ip")}
        disks = {d for r in rec for d in r.get("disks") or []}
        bucket = self.buckets.name(self.xfer_bucket())
        left, lines = zero.check(self.compute, self.env, ids, ips - {None, ""}, disks, self.sleep, wait,
                                 dns=self.dns if own_dns else None, domain=self.domain() if own_dns else None,
                                 buckets=[bucket], count=lambda b: self.buckets(b).count())
        for line in lines:
            self.out(line)
        if self.tenant():
            self.out(f"the host {self.host_cfg().where()}: not followapp's, left as it is (make cloud-down never "
                     "touches it)")
        if left:
            raise Fail(f"{self.env}: still billed: " + "; ".join(f"{kind} {what}" for kind, what in left))
        self.out(f"zero: nothing of {self.env} bills any more")

    def env_vars(self):
        q = shlex.quote
        st = self.state()
        h = self.host_cfg()
        if h.tenant:
            # the host is [host]'s alone: a CLOUD_HOST or CLOUD_INSTANCE of another server stops cloud.sh
            for line in ttenant.env_lines(h, self.env):
                self.out(line)
            self.out(f"CLOUD_TRANSPORT=${{CLOUD_TRANSPORT:-{q(self.transport())}}}; "
                     f"CLOUD_XFER_BUCKET=${{CLOUD_XFER_BUCKET:-{q(self.xfer_bucket())}}}; "
                     f"CLOUD_XFER_KEYS=${{CLOUD_XFER_KEYS:-{q(str(Path(self.local).resolve() / 'xfer'))}}}; "
                     f"CLOUD_SSH_OPTS=${{CLOUD_SSH_OPTS:-}}")
            # its site is every page (the members', the console, the tests'): the first name is the members'
            self.out(f"CLOUD_DOMAIN={q(', '.join(h.names))}; CLOUD_ADMIN_DOMAIN=; CLOUD_TEST_DOMAIN=")
            return
        if st:
            instance = "" if st.get("product") == "server" else st["id"]
            self.out(f'if [ -z "${{CLOUD_HOST:-}}" ]; then CLOUD_HOST={q(self.host)}; '
                     f"CLOUD_SSH_OPTS={q('-F ' + str(self.ssh_file))}; "
                     f"CLOUD_TRANSPORT=${{CLOUD_TRANSPORT:-{q(self.transport(st))}}}; "
                     f"CLOUD_XFER_BUCKET=${{CLOUD_XFER_BUCKET:-{q(self.xfer_bucket())}}}; "
                     f"CLOUD_XFER_KEYS=${{CLOUD_XFER_KEYS:-{q(str(Path(self.local).resolve() / 'xfer'))}}}; "
                     f"CLOUD_INSTANCE={q(instance)}; CLOUD_REGION={q(self.cfg['tencent']['region'])}; "
                     f"CLOUD_ADDRESS={q(st.get('ip', ''))}; fi")
        if self.fqdns():
            console = self.cfg["dns"].get("console", "")
            admin = f"{console}.{self.domain()}" if console in self.names() else ""
            site = [name for name in self.fqdns() if name != admin]
            self.out(f"CLOUD_DOMAIN=${{CLOUD_DOMAIN:-{q(', '.join(site))}}}")
            self.out(f"CLOUD_ADMIN_DOMAIN=${{CLOUD_ADMIN_DOMAIN:-{q(admin)}}}")
            self.out(f"CLOUD_TEST_DOMAIN=${{CLOUD_TEST_DOMAIN:-{q(self.fqdns()[-1])}}}")
        acme = self.cfg.get("acme", {}).get("email")
        if acme:
            self.out(f"CLOUD_EMAIL=${{CLOUD_EMAIL:-{q(acme)}}}")
        self.out("export CLOUD_HOST_MODE=own")


class Storage:
    """The backup bucket and the CAM users ([storage] in infra.toml)."""

    def __init__(self, infra, cos_client=None):
        self.i, self.c = infra, infra.cfg["storage"]
        self.cam = CAM(infra.run, infra.local)
        self._cos_client = cos_client

    @cached_property
    def account(self):
        return self.cam.account()

    def bucket(self):
        return f"{self.c['bucket']}-{self.account[1]}"

    def key_file(self, user):
        return self.i.local / f"{user}.key"

    def backup_key_file(self):
        return self.i.local / "backup.key"

    def cos(self):
        """The bucket through the ops user's key (followapp.server.backup.CosClient)."""
        keys = json.loads(self.key_file(self.c["ops_user"]).read_text())
        if str(REPO) not in sys.path:
            sys.path.insert(0, str(REPO))
        if self._cos_client:
            return self._cos_client(keys["id"], keys["secret"], self.bucket(), self.c["region"])
        from followapp.server.backup import CosClient
        return CosClient(keys["id"], keys["secret"], self.bucket(), self.c["region"])

    def bucket_there(self):
        listing = self.i.plain(["tccli", "cos", "list_buckets"])
        return any(line.split()[:2] == [self.bucket(), self.c["region"]] for line in listing.splitlines()
                   if line.strip())

    def users(self):
        r, a, b = self.c["region"], self.account[1], self.bucket()
        return [(self.c["server_user"], server_policy(r, a, b),
                 "followapp server: adds backups, sends verification mail and SMS"),
                (self.c["ops_user"], ops_policy(r, a, b),
                 "followapp owner: configures and reads the backup bucket")]

    def plan(self):
        self.i.out(f"bucket {self.bucket()} in {self.c['region']}: "
                   f"{'there' if self.bucket_there() else 'made by storage up'} (private, versioned; "
                   f"the backup stays, a replaced version {self.c['noncurrent_days']} days)")
        for name, document, _ in self.users():
            user = self.cam.user(name)
            self.i.out(f"CAM user {name}: {'there' if user else 'made by storage up'}; may "
                       + "; ".join(", ".join(s["action"]) for s in document["statement"]))
        self.i.out(f"backup key: {self.backup_key_file()} "
                   f"{'there' if self.backup_key_file().exists() else 'made by storage up'}")

    def ensure_user(self, name, document, remark):
        user = self.cam.user(name)
        if user is None:
            self.cam.add_user(name, remark)
            user = self.cam.user(name)
            self.i.out(f"CAM user {name}: made (no console login)")
        uin = user["Uin"]
        text = json.dumps(document, separators=(",", ":"))
        pid = self.cam.policy(name)
        if pid is None:
            pid = self.cam.create_policy(name, text, remark)
            self.i.out(f"policy {name}: made")
        elif json.loads(self.cam.policy_document(pid)) != document:
            self.cam.update_policy(pid, text)
            self.i.out(f"policy {name}: updated")
        if pid not in self.cam.attached(uin):
            self.cam.attach(pid, uin)
        if not self.key_file(name).exists():
            if len(self.cam.keys(uin)) >= 2:
                raise Fail(f"{name} has two keys and {self.key_file(name)} holds neither: delete one "
                           "in the console (CAM, users) and run storage up again")
            key = self.cam.create_key(uin, "deploy/cloud/infra.py storage up")
            write_private(self.key_file(name), json.dumps(
                {"id": key["AccessKeyId"], "secret": key["SecretAccessKey"]}) + "\n")
            self.i.out(f"key of {name}: {self.key_file(name)}")

    def up(self):
        if not self.bucket_there():
            self.i.plain(["tccli", "cos", "create_bucket", "--bucket", self.bucket(),
                          "--region", self.c["region"]])
            self.i.out(f"bucket {self.bucket()}: made (private)")
        for name, document, remark in self.users():
            self.ensure_user(name, document, remark)
        cos = self.cos()
        # A new key takes a little while to be accepted everywhere.
        for attempt in range(12):
            try:
                cos.put_versioning()
                break
            except Exception as e:
                if attempt == 11:
                    raise Fail(f"versioning of {self.bucket()}: {e}")
                self.i.sleep(5)
        cos.put_lifecycle(self.c["noncurrent_days"])
        self.i.out(f"bucket {self.bucket()}: versioning on, replaced backups kept "
                   f"{self.c['noncurrent_days']} days")
        if not self.backup_key_file().exists():
            write_private(self.backup_key_file(), base64.b64encode(os.urandom(32)).decode() + "\n")
            self.i.out(f"backup key: {self.backup_key_file()} made; keep a copy offline")
        server = json.loads(self.key_file(self.c["server_user"]).read_text())
        write_private(self.i.local / "server-cloud.env", "".join(f"{k}={v}\n" for k, v in (
            ("TENCENT_SECRET_ID", server["id"]), ("TENCENT_SECRET_KEY", server["secret"]),
            ("FOLLOWAPP_BACKUP_BUCKET", self.bucket()), ("FOLLOWAPP_BACKUP_REGION", self.c["region"]),
            ("FOLLOWAPP_BACKUP_KEY", self.backup_key_file().read_text().strip()))))
        self.i.out(f"server settings: {self.i.local / 'server-cloud.env'} (cloud.sh deploy sends them)")

    def status(self):
        if not self.bucket_there():
            self.i.out(f"bucket {self.bucket()} in {self.c['region']}: none (made by storage up)")
            return
        cos = self.cos()
        versioning = "Enabled" in cos.get_versioning()
        from followapp.server.backup import object_for
        name = object_for(self.i.env)
        listing = cos.list_objects(name)
        written = (listing.split("<LastModified>", 1)[1].split("</LastModified>")[0]
                   if "<LastModified>" in listing else "never")
        self.i.out(f"bucket {self.bucket()}: versioning {'on' if versioning else 'OFF'}, "
                   f"{name} written {written}, {len(cos.object_versions(name))} versions")

    LATEST_SCAN = 200

    def latest(self, out=None):
        """The newest version of the backup that holds members or tickets, decrypted with
        the backup key, as the body of POST /admin/restore on stdout (cloud.sh restore sends
        it to a new server); nothing on stdout when there is none. Empty versions are
        skipped: an empty server once uploaded its snapshot before its restore."""
        cos = self.cos()
        from followapp.server.backup import decrypt, emptied, has_data, object_for
        name = object_for(self.i.env)
        key = base64.b64decode(self.backup_key_file().read_text().strip())
        for version in cos.object_versions(name)[:self.LATEST_SCAN]:
            snapshot = decrypt(key, cos.get_object(name, version))
            if has_data(snapshot):
                print(f"backup of revision {snapshot['revision']}, made {snapshot['exported_at']}",
                      file=sys.stderr)
                (out or sys.stdout).write(json.dumps({"snapshot": snapshot}, ensure_ascii=False))
                return
            if emptied(snapshot):
                print(f"the newest backup ({snapshot['exported_at']}) is of a server emptied on purpose: "
                      "nothing to restore", file=sys.stderr)
                return
        print(f"no backup with data at cos://{self.bucket()}/{name}", file=sys.stderr)

    def prune(self):
        """Only the current backup of this environment stays: its replaced versions go.
        Deleted with tccli, the account's own key: the server's and the ops key may not
        delete (docs/05_security.md)."""
        from followapp.server.backup import decrypt, object_for
        cos = self.cos()
        name = object_for(self.i.env)
        versions = cos.object_versions(name)
        if not versions:
            raise Fail(f"no backup at {name} yet: nothing pruned (the server uploads within minutes)")
        # the one that stays must read: without it the history is the only copy
        key = base64.b64decode(self.backup_key_file().read_text().strip())
        kept = decrypt(key, cos.get_object(name, versions[0]))
        deleted, before = 0, None
        # 1000 versions per listing; the newest stays
        while True:
            doomed = cos.object_versions(name)[1:]
            if not doomed:
                break
            if doomed == before:
                raise Fail(f"tccli deleted none of the versions of {name}: stopped")
            before = doomed
            for version in doomed:
                self.i.plain(["tccli", "cos", "delete", "--bucket", self.bucket(), "--region",
                              self.c["region"], "--cos_key", name, "--version_id", version, "--force", "True"])
            deleted += len(doomed)
        self.i.out(f"{deleted} old versions deleted; {name} keeps revision {kept['revision']} "
                   f"({kept['exported_at']})")

    def download(self):
        """The newest backup with data into local/backups/, decrypted: the body of a restore
        (make cloud-up BACKUP=FILE), and what make local-backup takes offline."""
        body = io.StringIO()
        self.latest(out=body)
        if not body.getvalue():
            raise Fail("no backup with data to download")
        snapshot = json.loads(body.getvalue())["snapshot"]
        path = self.i.local / "backups" / f"{self.i.env}-{snapshot['exported_at'][:10]}-r{snapshot['revision']}.json"
        write_private(path, body.getvalue())
        self.i.out(f"backup of revision {snapshot['revision']}: {len(snapshot.get('users') or [])} members, "
                   f"{len(snapshot.get('signals') or [])} tickets, {path}")


class Mail:
    """Tencent Cloud SES for the verification codes ([mail] in infra.toml).

    A personal account sends through SES's API with templates SES reviewed
    (its SMTP relay is closed to personal accounts that opened SES after
    2026-03-02, kario-internal's notes). The server's CAM user
    followapp-server may call ses:SendEmail (storage up)."""

    REVIEW = {0: "approved", 1: "in review", 2: "rejected"}
    # The mails' texts: Chinese, the members read them; {{code}} and {{minutes}}
    # are what followapp/server/verify.py fills in.
    TEMPLATES = {
        "register": "您的跟仓助手注册验证码是 {{code}}，{{minutes}} 分钟内有效。如非本人操作，请忽略本邮件。",
        "reset": "您正在重置跟仓助手的登录密码，验证码是 {{code}}，{{minutes}} 分钟内有效。如非本人操作，请忽略本邮件并留意账号安全。",
        "login": "您的跟仓助手登录验证码是 {{code}}，{{minutes}} 分钟内有效。如非本人操作，请忽略本邮件。",
    }

    def __init__(self, infra):
        self.i, self.c = infra, infra.cfg["mail"]
        self.domain = infra.domain()
        if not self.domain:
            raise Fail("dns.domain is not set")
        self.sender = self.c["sender"].format(domain=self.domain)

    def call(self, action, **params):
        return tccli(self.i.run, self.i.local, "ses", action, params, self.c["region"])

    def identity(self):
        try:
            return self.call("GetEmailIdentity", EmailIdentity=self.domain)
        except Fail as e:
            if "NotExistDomain" in str(e) or "NotExist" in str(e):
                return None
            raise

    def wanted(self, ident):
        """(type, name relative to the zone, value) of every record SES asks for, and DMARC."""
        out = [(a["Type"].upper(), relative(a["SendDomain"], self.domain), a["ExpectedValue"])
               for a in (ident or {}).get("Attributes") or []]
        if not any(name == "_dmarc" for _, name, _ in out):
            out.append(("TXT", "_dmarc", f"v=DMARC1; p={self.c['dmarc']}"))
        return out

    def changes(self, ident):
        """(type, name, value, existing record or None, keep) for each wanted record."""
        recs = self.i.dns.records(self.domain)
        out = []
        for typ, name, value in self.wanted(ident):
            same = [r for r in recs if r.name == name and r.type == typ]
            if typ == "TXT" and value.startswith("v=spf1"):
                spf = [r for r in same if txt(r.value).startswith("v=spf1")]
                if spf and txt(spf[0].value) != value:
                    raise Fail(f"{name}.{self.domain} already has the SPF record {spf[0].value!r}: "
                               f"merge {value!r} into it by hand")
                out.append((typ, name, value, spf[0] if spf else None, bool(spf)))
            elif name == "_dmarc" or typ == "MX":
                out.append((typ, name, value, same[0] if same else None, bool(same)))
            else:
                hit = [r for r in same if txt(r.value).rstrip(".") == value.rstrip(".")]
                out.append((typ, name, value, (hit or same or [None])[0], bool(hit)))
        return out

    def templates(self):
        out = []
        while True:
            r = self.call("ListEmailTemplates", Limit=100, Offset=len(out))
            page = r.get("TemplatesMetadata") or []
            out += page
            if not page or len(out) >= r.get("TotalCount", 0):
                return {t["TemplateName"]: t for t in out}

    def fqdn(self, name):
        return self.domain if name == "@" else f"{name}.{self.domain}"

    def template_name(self, purpose):
        return f"{self.c['template_prefix']}-{purpose}"

    def senders(self):
        return {s["EmailAddress"].lower() for s in self.call("ListEmailAddress").get("EmailSenders") or []}

    def plan(self):
        ident = self.identity()
        self.i.out(f"mail: {self.domain} in SES {self.c['region']}: "
                   + ("not there (up adds it)" if ident is None else
                      "verified" if ident.get("VerifiedForSendingStatus") else "not verified yet"))
        for typ, name, value, rec, keep in self.changes(ident):
            self.i.out(f"dns: {self.fqdn(name)} {typ} {value} ({'there' if keep else 'to change' if rec else 'to add'})")
        if ident is not None:
            have = self.templates()
            self.i.out(f"mail: sender {self.sender} {'there' if self.sender in self.senders() else 'to add'}")
            for purpose in self.TEMPLATES:
                t = have.get(self.template_name(purpose))
                self.i.out(f"template {self.template_name(purpose)}: "
                           + (f"{t['TemplateID']} {self.REVIEW.get(t.get('TemplateStatus'), t.get('TemplateStatus'))}"
                              if t else "to add"))

    def up(self):
        ident = self.identity()
        if ident is None:
            ident = self.call("CreateEmailIdentity", EmailIdentity=self.domain,
                              DKIMOption={1024: 0, 2048: 1}[self.c["dkim_bits"]])
            self.i.out(f"mail: {self.domain} added to SES {self.c['region']}")
        ttl = self.i.cfg["dns"]["ttl"]
        for typ, name, value, rec, keep in self.changes(ident):
            if not keep:
                self.i.dns.set_record(self.domain, name, typ, value, ttl, rec, 5 if typ == "MX" else None)
            self.i.out(f"dns: {self.fqdn(name)} {typ} {value} ({'there' if keep else 'changed' if rec else 'added'})")
        for _ in range(10):
            ident = self.call("UpdateEmailIdentity", EmailIdentity=self.domain)
            if ident.get("VerifiedForSendingStatus"):
                break
            self.i.sleep(30)
        verified = bool(ident.get("VerifiedForSendingStatus"))
        self.i.out(f"mail: {self.domain} {'verified' if verified else 'not verified yet (DNS can take an hour): mail up again later'}")
        if verified and self.sender not in self.senders():
            self.call("CreateEmailAddress", EmailAddress=self.sender, EmailSenderName=self.c["name"])
            self.i.out(f"mail: sender {self.sender} added")
        have = self.templates()
        ids = {}
        for purpose, text in self.TEMPLATES.items():
            name = self.template_name(purpose)
            if name not in have:
                tid = self.call("CreateEmailTemplate", TemplateName=name, TemplateContent={
                    "Text": base64.b64encode(text.encode()).decode()})["TemplateID"]
                self.i.out(f"template {name}: {tid} sent to review")
                have[name] = {"TemplateID": tid, "TemplateStatus": 1}
            ids[purpose] = have[name]
        approved = verified and all(t.get("TemplateStatus") == 0 for t in ids.values())
        if not approved:
            self.i.out("mail: the templates are in review (SES answers within a day): mail up again afterwards "
                       "writes local/server-mail.env")
            return
        write_private(self.i.local / "server-mail.env", "".join(f"{k}={v}\n" for k, v in (
            ("FOLLOWAPP_SES_REGION", self.c["region"]),
            ("FOLLOWAPP_SES_FROM", f"{self.c['name']} <{self.sender}>"),
            ("FOLLOWAPP_SES_TEMPLATE_REGISTER", ids["register"]["TemplateID"]),
            ("FOLLOWAPP_SES_TEMPLATE_RESET", ids["reset"]["TemplateID"]),
            ("FOLLOWAPP_SES_TEMPLATE_LOGIN", ids["login"]["TemplateID"]),
        )))
        self.i.out(f"mail: {self.i.local / 'server-mail.env'} written (cloud.sh deploy sends it)")

    def status(self):
        self.plan()


def set_github_secret(name, value):
    """gh secret set reads the value from stdin: it never shows on a command line."""
    p = subprocess.run(["gh", "secret", "set", name], input=value, text=True, cwd=REPO,
                       capture_output=True)
    if p.returncode != 0:
        raise Fail(f"gh secret set {name}: {p.stderr.strip()}")


def run_gh(*args):
    p = subprocess.run(["gh", *args], cwd=REPO, capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


class HarmonyTools:
    """Huawei's Command Line Tools for the HarmonyOS build in CI (docs/09_ci.md).

    Huawei hands them out only after a login, and they may not be copied into
    this public repository. They go, unchanged, into a release of a private
    repository of the owner's ([harmony] tools_repo in infra.toml), in parts:
    GitHub takes at most 2 GiB a file, and one long upload through the build
    machine's proxy times out; a part already there is not sent again. CI
    downloads them with the secret
    HARMONY_TOOLS_TOKEN, a token that may only read that repository, and
    checks the joined file against the SHA-256 Huawei's download page shows."""

    PAGE = "https://developer.huawei.com/consumer/cn/download/command-line-tools-for-hmos"
    PART_BYTES = 256 * 2**20
    TRIES = 3
    MIN_BYTES = 500 * 2**20

    def __init__(self, infra, gh=run_gh, secret=set_github_secret, secrets=None):
        self.i, self._gh, self._secret = infra, gh, secret
        self._secrets = secrets or github_secrets
        self.repo = infra.cfg.get("harmony", {}).get("tools_repo", "")

    def gh(self, *args):
        code, out, err = self._gh(*args)
        if code != 0:
            raise Fail(f"gh {' '.join(args[:3])}: {(err or out).strip()}")
        return out

    def explain(self, path):
        name = Path(path).name
        for line in (
            "Huawei's Command Line Tools for CI's HarmonyOS build:",
            f"1. Download \"Command Line Tools for HarmonyOS\", Linux x64, from {self.PAGE}",
            f"   (your Huawei login) to {path} (another place or version: HARMONY_TOOLS_FILE=...).",
            "   Note the SHA-256 the page shows next to it.",
            f"2. make harmony-tools SHA256=<the SHA-256>, where the file and gh (logged in as you) are:",
            f"   checks the file, makes the private repository {self.repo} if needed, puts {name} into",
            "   its release of that name and gives CI where it is and the SHA-256 (secrets",
            "   HARMONY_TOOLS_REPO, HARMONY_TOOLS_TAG, HARMONY_TOOLS_SHA256).",
            "3. Once: a token CI reads it with (below, when it is missing).",
        ):
            self.i.out(line)

    def token_steps(self):
        owner = self.repo.split("/")[0]
        for line in (
            "CI still needs a token that may only read that repository (once):",
            "  github.com › Settings › Developer settings › Fine-grained tokens › Generate new token:",
            f"  resource owner {owner}, Only select repositories: {self.repo},",
            "  Repository permissions › Contents: Read-only; the longest expiry you accept.",
            "  Then here: gh secret set HARMONY_TOOLS_TOKEN (paste the token at the prompt).",
        ):
            self.i.out(line)

    def parts(self, file, size, workdir):
        if size < self.PART_BYTES:
            return [file]
        paths = []
        with open(file, "rb") as source:
            for n in range(1, size // self.PART_BYTES + 2):
                chunk = source.read(self.PART_BYTES)
                if not chunk:
                    break
                part = Path(workdir) / f"{file.name}.{n:03d}"
                part.write_bytes(chunk)
                paths.append(part)
        return paths

    def up(self, path, sha256):
        sha256 = sha256.strip().lower()
        if len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
            raise Fail(f"{sha256!r} is not a SHA-256 (64 hex digits)")
        if not self.repo:
            raise Fail("no [harmony] tools_repo in infra.toml")
        file = Path(path).expanduser()
        if not file.is_file():
            raise Fail(f"{file}: not found; download it first (make harmony-tools shows how)")
        size = file.stat().st_size
        if size < self.MIN_BYTES:
            raise Fail(f"{file} has only {size} bytes: the download stopped early? Huawei's zip is about 2 GB")
        digest = hashlib.sha256()
        with open(file, "rb") as source:
            for block in iter(lambda: source.read(2**20), b""):
                digest.update(block)
        if digest.hexdigest() != sha256:
            raise Fail(f"{file} has the SHA-256 {digest.hexdigest()}, not {sha256}: not Huawei's file")
        code, out, _ = self._gh("repo", "view", self.repo, "--json", "visibility", "--jq", ".visibility")
        if code != 0:
            self.gh("repo", "create", self.repo, "--private", "--description",
                    "Huawei's Command Line Tools for followapp's CI; private, not to be shared")
            self.i.out(f"repository {self.repo}: made, private")
        elif out.strip() != "PRIVATE":
            raise Fail(f"{self.repo} is {out.strip().lower()}: Huawei's tools may only go into a private repository")
        # a release needs a commit to tag
        if self._gh("api", f"repos/{self.repo}/readme")[0] != 0:
            readme = ("Huawei's Command Line Tools for the HarmonyOS build of dragon-quant0/followapp "
                      "(its docs/09_ci.md), unchanged, in this repository's releases. Private: not to be shared.\n")
            self.gh("api", "-X", "PUT", f"repos/{self.repo}/contents/README.md", "-f", "message=README",
                    "-f", "content=" + base64.b64encode(readme.encode()).decode())
        tag = file.name.removesuffix(".zip")
        code, out, _ = self._gh("release", "view", tag, "--repo", self.repo, "--json", "assets")
        if code != 0:
            self.gh("release", "create", tag, "--repo", self.repo, "--title", tag,
                    "--notes", f"Huawei's {file.name}, unchanged, in parts joined in name order. SHA-256 {sha256}")
            there = {}
        else:
            there = {a["name"]: a["size"] for a in json.loads(out or "{}").get("assets", [])
                     if a.get("state", "uploaded") == "uploaded"}
        with tempfile.TemporaryDirectory(dir=file.parent) as workdir:
            parts = self.parts(file, size, workdir)
            for part in parts:
                if there.get(part.name) == part.stat().st_size:
                    continue
                for attempt in range(1, self.TRIES + 1):
                    code, out, err = self._gh("release", "upload", tag, str(part), "--repo", self.repo, "--clobber")
                    if code == 0:
                        break
                    self.i.out(f"{part.name}: upload {attempt} of {self.TRIES} failed: {(err or out).strip()[:200]}")
                else:
                    raise Fail(f"{part.name} did not upload; run make harmony-tools again, it goes on from there")
                self.i.out(f"{part.name}: uploaded")
        names = {part.name for part in parts}
        _, out, _ = self._gh("release", "view", tag, "--repo", self.repo, "--json", "assets")
        for asset in json.loads(out or "{}").get("assets", []):
            if asset["name"] not in names:
                self.gh("release", "delete-asset", tag, asset["name"], "--repo", self.repo, "--yes")
        self._secret("HARMONY_TOOLS_REPO", self.repo)
        self._secret("HARMONY_TOOLS_TAG", tag)
        self._secret("HARMONY_TOOLS_SHA256", sha256)
        self.i.out(f"harmony tools: {file.name} ({size / 2**30:.2f} GiB, {len(parts)} file(s)) in the release "
                   f"{tag} of {self.repo}; CI checks the SHA-256")
        if "HARMONY_TOOLS_TOKEN" not in self._secrets():
            self.token_steps()


def github_secrets():
    p = subprocess.run(["gh", "secret", "list", "--json", "name"], cwd=REPO, capture_output=True, text=True)
    if p.returncode != 0:
        raise Fail(f"gh secret list: {p.stderr.strip()}")
    return {item["name"] for item in json.loads(p.stdout)}


class HarmonySigning:
    """The HarmonyOS signing material for CI: the key made here
    (local/harmony-release.p12, its passwords in harmony-release.env) and
    AppGallery Connect's certificate and profile (harmony-release.cer, .p7b),
    zipped with the signing.json expo-harmony reads (docs/09_ci.md), as the secret
    HARMONY_SIGNING_BASE64. Only once CI builds with Huawei's own tools: the
    key must not go through the third-party copy."""

    FILES = ("harmony-release.p12", "harmony-release.cer", "harmony-release.p7b")

    def __init__(self, infra, secrets=github_secrets, secret=set_github_secret):
        self.i, self._secrets, self._secret = infra, secrets, secret

    def up(self, force=False):
        local = self.i.local
        missing = [name for name in self.FILES + ("harmony-release.env",) if not (local / name).exists()]
        if missing:
            raise Fail(f"missing in {local}: {', '.join(missing)} (docs/09_ci.md, HarmonyOS signing)")
        if not force and not {"HARMONY_TOOLS_TOKEN", "HARMONY_TOOLS_SHA256"} <= self._secrets():
            raise Fail("CI still builds with the third-party copy of Huawei's tools: make harmony-tools first")
        env = dict(line.split("=", 1) for line in (local / "harmony-release.env").read_text().splitlines()
                   if "=" in line)
        config = {"name": "default", "type": "HarmonyOS", "material": {
            "storeFile": self.FILES[0], "certpath": self.FILES[1], "profile": self.FILES[2],
            "keyAlias": env["HARMONY_KEY_ALIAS"], "storePassword": env["HARMONY_STORE_PASSWORD"],
            "keyPassword": env["HARMONY_KEY_PASSWORD"], "signAlg": "SHA256withECDSA"}}
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name in self.FILES:
                archive.write(local / name, name)
            archive.writestr("signing.json", json.dumps(config, indent=2))
        self._secret("HARMONY_SIGNING_BASE64", base64.b64encode(buffer.getvalue()).decode())
        self.i.out(f"HarmonyOS signing: {', '.join(self.FILES)} and signing.json set as HARMONY_SIGNING_BASE64")


def aliyun_cli(run, service, action, **params):
    cmd = ["aliyun", service, action]
    for k, v in params.items():
        cmd += [f"--{k}", v]
    return run(cmd)


class Sms:
    """SMS codes through Aliyun 号码认证服务 › 短信认证 ([sms] in infra.toml).

    Open to an individually certified account (Tencent Cloud SMS is not, since
    2025-09-18): messages go out under one of Aliyun's own signatures with its
    own templates, nothing to review. The aliyun CLI works with the owner's
    login; the server gets the key of a RAM user that may only call
    dypns:SendSmsVerifyCode."""

    def __init__(self, infra):
        self.i, self.c = infra, infra.cfg["sms"]

    def call(self, action, **params):
        return aliyun_cli(self.i.run, "ram", action, **params)

    def key_file(self):
        return self.i.local / f"{self.c['user']}.key"

    def policy_name(self):
        return f"{self.c['user']}-send"

    def document(self):
        return {"Version": "1", "Statement": [
            {"Effect": "Allow", "Action": ["dypns:SendSmsVerifyCode"], "Resource": "*"}]}

    def user(self):
        try:
            return self.call("GetUser", UserName=self.c["user"])["User"]
        except Fail as e:
            if "EntityNotExist.User" in str(e):
                return None
            raise

    def policy(self):
        try:
            r = self.call("GetPolicy", PolicyType="Custom", PolicyName=self.policy_name())
        except Fail as e:
            if "EntityNotExist.Policy" in str(e):
                return None
            raise
        return json.loads(r["DefaultPolicyVersion"]["PolicyDocument"])

    def attached(self):
        r = self.call("ListPoliciesForUser", UserName=self.c["user"])
        return {(p["PolicyType"], p["PolicyName"]) for p in (r.get("Policies") or {}).get("Policy") or []}

    def keys(self):
        r = self.call("ListAccessKeys", UserName=self.c["user"])
        return (r.get("AccessKeys") or {}).get("AccessKey") or []

    def templates(self):
        return {p: self.c[f"template_{p}"] for p in ("register", "reset", "login")}

    def plan(self):
        user = self.user()
        policy = self.policy()
        self.i.out(f"RAM user {self.c['user']}: {'there' if user else 'made by sms up'}; may only "
                   "dypns:SendSmsVerifyCode"
                   + ("" if policy in (None, self.document()) else " (its policy differs: sms up updates it)"))
        self.i.out(f"key: {self.key_file()} {'there' if self.key_file().exists() else 'made by sms up'}")
        self.i.out(f"signature {self.c['sign']}, templates "
                   + ", ".join(f"{p} {t}" for p, t in self.templates().items())
                   + " (Aliyun's own; no API lists them, the console shows them)")

    def up(self):
        name = self.c["user"]
        if self.user() is None:
            self.call("CreateUser", UserName=name, DisplayName=name,
                      Comments="followapp server: sends SMS verification codes")
            self.i.out(f"RAM user {name}: made (no console login)")
        text = json.dumps(self.document(), separators=(",", ":"))
        policy = self.policy()
        if policy is None:
            self.call("CreatePolicy", PolicyName=self.policy_name(), PolicyDocument=text,
                      Description="followapp server: SMS verification codes only")
            self.i.out(f"policy {self.policy_name()}: made")
        elif policy != self.document():
            self.call("CreatePolicyVersion", PolicyName=self.policy_name(), PolicyDocument=text,
                      SetAsDefault="true", RotateStrategy="DeleteOldestNonDefaultVersionWhenLimitExceeded")
            self.i.out(f"policy {self.policy_name()}: updated")
        if ("Custom", self.policy_name()) not in self.attached():
            self.call("AttachPolicyToUser", PolicyType="Custom", PolicyName=self.policy_name(), UserName=name)
        if not self.key_file().exists():
            if len(self.keys()) >= 2:
                raise Fail(f"{name} has two keys and {self.key_file()} holds neither: delete one "
                           "in the RAM console and run sms up again")
            key = self.call("CreateAccessKey", UserName=name)["AccessKey"]
            write_private(self.key_file(), json.dumps(
                {"id": key["AccessKeyId"], "secret": key["AccessKeySecret"]}) + "\n")
            self.i.out(f"key of {name}: {self.key_file()}")
        key = json.loads(self.key_file().read_text())
        templates = self.templates()
        write_private(self.i.local / "server-sms.env", "".join(f"{k}={v}\n" for k, v in (
            ("ALIYUN_ACCESS_KEY_ID", key["id"]), ("ALIYUN_ACCESS_KEY_SECRET", key["secret"]),
            ("FOLLOWAPP_ALIYUN_SMS_SIGN", self.c["sign"]),
            ("FOLLOWAPP_ALIYUN_SMS_TEMPLATE_REGISTER", templates["register"]),
            ("FOLLOWAPP_ALIYUN_SMS_TEMPLATE_RESET", templates["reset"]),
            ("FOLLOWAPP_ALIYUN_SMS_TEMPLATE_LOGIN", templates["login"]))))
        self.i.out(f"server settings: {self.i.local / 'server-sms.env'} (cloud.sh deploy sends them)")

    def status(self):
        self.plan()

    def test(self, phone, sender=None):
        """One registration code to phone with the server's key: the key, the
        policy, the signature and the template, end to end."""
        if sender is None:
            sys.path.insert(0, str(REPO))
            from followapp.server.aliyun import Aliyun
            from followapp.server.verify import AliyunSmsSender
            key = json.loads(self.key_file().read_text())
            sender = AliyunSmsSender(Aliyun(key["id"], key["secret"]), self.c["sign"], self.templates())
        code = f"{int.from_bytes(os.urandom(4), 'big') % 1000000:06d}"
        for attempt in range(6):
            try:
                sender.send(phone, code, "register", 10)
                break
            except Exception as e:
                # a new RAM key takes a little while to be accepted
                if attempt == 5 or "InvalidAccessKeyId" not in str(e) and "NoPermission" not in str(e):
                    raise Fail(f"sms test: {e}")
                self.i.sleep(10)
        self.i.out(f"sms: a registration code went to {phone[:3]}****{phone[-4:]} "
                   f"under {self.c['sign']}, template {self.c['template_register']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env", default=os.environ.get("CLOUD_ENV", "test"))
    parser.add_argument("command", choices=["plan", "up", "adopt", "status", "pause", "resume", "dns", "bandwidth", "down",
                                            "zero", "env", "mode", "storage", "mail", "sms", "ssh", "harmony-tools",
                                            "harmony-signing"])
    parser.add_argument("action", nargs="?", choices=["plan", "up", "status", "test", "latest", "download", "prune",
                                                      "open", "close", "login"])
    parser.add_argument("phone", nargs="?", help="sms test: the mainland mobile number to send to")
    parser.add_argument("--file", default="~/harmony-tools/commandline-tools-linux-x64-6.1.1.460.zip",
                        help="harmony-tools: Huawei's zip")
    parser.add_argument("--sha256", default="", help="harmony-tools: the SHA-256 Huawei's page shows")
    parser.add_argument("--host", default="", help="adopt: a server of one's own, user@address, reached by SSH")
    parser.add_argument("--from", dest="source", default="", help="ssh open: the address to let in (default: this machine's)")
    parser.add_argument("--force", action="store_true",
                        help="harmony-signing: also while CI uses the third-party copy of the tools")
    args = parser.parse_args(argv)
    local = Path(os.environ.get("CLOUD_LOCAL", HERE / "local"))
    try:
        infra = Infra(args.env, local)
        if args.command == "harmony-signing":
            HarmonySigning(infra).up(args.force)
        elif args.command == "harmony-tools":
            tools = HarmonyTools(infra)
            if args.sha256:
                tools.up(args.file, args.sha256)
            else:
                tools.explain(args.file)
        elif args.command == "sms":
            sms = Sms(infra)
            if args.action == "test":
                if not args.phone:
                    raise Fail("sms test needs a phone number")
                sms.test(args.phone)
            else:
                {"plan": sms.plan, "up": sms.up, "status": sms.status}[args.action or "plan"]()
        elif args.command == "storage":
            storage = Storage(infra)
            {"plan": storage.plan, "up": storage.up, "status": storage.status,
             "latest": storage.latest, "download": storage.download, "prune": storage.prune}[args.action or "plan"]()
        elif args.command == "ssh":
            {"open": lambda: infra.ssh_open(args.source or None), "close": infra.ssh_close,
             "login": infra.ssh_login}[args.action or "login"]()
        elif args.command == "mail":
            mail = Mail(infra)
            {"plan": mail.plan, "up": mail.up, "status": mail.status}[args.action or "plan"]()
        else:
            {"plan": infra.plan, "up": infra.up, "adopt": lambda: infra.adopt(args.host or None),
             "status": infra.status, "pause": infra.pause, "resume": infra.resume, "dns": infra.point,
             "bandwidth": infra.bandwidth,
             "down": infra.down, "zero": infra.zero, "env": infra.env_vars,
             "mode": lambda: infra.out(infra.host_cfg().mode)}[args.command]()
    except Fail as e:
        print(f"infra: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
