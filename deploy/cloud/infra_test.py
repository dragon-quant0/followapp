#!/usr/bin/env python3
"""deploy/cloud/infra.py against a fake tccli (cvm, vpc, dnspod, cam, cos) and
a fake aliyun CLI (ram) in memory: python3 -m unittest -q infra_test (in
deploy/cloud)."""

import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import infra


class FakeCloud:
    def __init__(self):
        self.vms, self.sgs, self.records, self.users, self.policies = {}, {}, {}, {}, {}
        self.lighthouses, self.disks = {}, []
        self.buckets, self.calls, self.tat_runs = set(), [], []
        self.ram_users, self.ram_policies, self.ram_attached, self.ram_keys = {}, {}, set(), {}
        self.n = 0
        self.ips = (f"203.0.113.{i}" for i in range(10, 250))

    def __call__(self, cmd):
        assert cmd[0] in ("tccli", "aliyun"), cmd
        args, rest = {}, cmd[3:]
        if "--cli-input-json" in rest:
            path = rest[rest.index("--cli-input-json") + 1].removeprefix("file://")
            args = json.loads(Path(path).read_text())
        else:
            for k, v in zip(rest[::2], rest[1::2]):
                try:
                    args[k[2:]] = json.loads(v)
                except ValueError:
                    args[k[2:]] = v
        self.calls.append((cmd[1], cmd[2], args))
        return getattr(self, f"{cmd[1]}_{cmd[2]}")(args)

    def actions(self):
        return [a for _, a, _ in self.calls]

    def new_id(self, prefix):
        self.n += 1
        return f"{prefix}-{self.n:08d}"

    # ---- cvm ----
    def cvm_DescribeInstances(self, a):
        out = []
        for v in self.vms.values():
            if "InstanceIds" in a and v["InstanceId"] not in a["InstanceIds"]:
                continue
            if any(not any(t["Key"] == f["Name"].removeprefix("tag:") and t["Value"] in f["Values"]
                           for t in v["Tags"]) for f in a.get("Filters", [])):
                continue
            if v["InstanceState"] == "PENDING":
                v["InstanceState"], v["PublicIpAddresses"] = "RUNNING", [next(self.ips)]
            if v.get("listed_gone"):
                continue  # a destroyed VM is listed once more while it goes, then no longer
            if v["InstanceState"] == "SHUTDOWN":
                v["listed_gone"] = True
            out.append({k: x for k, x in v.items() if k != "listed_gone"})
        return {"InstanceSet": out}

    def cbs_DescribeDisks(self, a):
        f = a["Filters"][0]
        key = {"instance-id": "InstanceId", "disk-id": "DiskId"}[f["Name"]]
        return {"DiskSet": [d for d in self.disks if d[key] in f["Values"]]}

    def cbs_DescribeSnapshots(self, a):
        return {"SnapshotSet": []}

    def vpc_DescribeAddresses(self, a):
        return {"AddressSet": []}

    def clb_DescribeLoadBalancers(self, a):
        return {"LoadBalancerSet": []}

    def lighthouse_DescribeInstances(self, a):
        out = []
        for v in self.lighthouses.values():
            if "InstanceIds" in a and v["InstanceId"] not in a["InstanceIds"]:
                continue
            if any(not any(t["Key"] == f["Name"].removeprefix("tag:") and t["Value"] in f["Values"]
                           for t in v["Tags"]) for f in a.get("Filters", [])):
                continue
            out.append(dict(v))
        return {"InstanceSet": out, "TotalCount": len(out)}

    def cvm_RunInstances(self, a):
        if a.get("DryRun"):
            raise infra.Fail("tccli cvm RunInstances: code:DryRunOperation")
        vid = self.new_id("ins")
        self.vms[vid] = {"InstanceId": vid, "InstanceName": a["InstanceName"], "InstanceState": "PENDING",
                         "PublicIpAddresses": None, "InstanceChargeType": a["InstanceChargeType"],
                         "Tags": a["TagSpecification"][0]["Tags"], "CreatedTime": "2026-12-08T08:00:00Z",
                         "run": a}
        return {"InstanceIdSet": [vid]}

    def cvm_ResetInstancesInternetMaxBandwidth(self, a):
        for vid in a["InstanceIds"]:
            self.vms[vid]["run"]["InternetAccessible"]["InternetMaxBandwidthOut"] = a["InternetAccessible"]["InternetMaxBandwidthOut"]
        return {}

    def cvm_TerminateInstances(self, a):
        for vid in a["InstanceIds"]:
            self.vms[vid]["InstanceState"] = "SHUTDOWN"
        return {}

    def tat_DescribeAutomationAgentStatus(self, a):
        return {"AutomationAgentSet": [{"InstanceId": i, "AgentStatus": "Online"} for i in a["InstanceIds"]]}

    def tat_RunCommand(self, a):
        self.tat_runs.append((a["InstanceIds"][0], a["region"], base64.b64decode(a["Content"]).decode()))
        return {"InvocationId": f"inv-{len(self.tat_runs)}"}

    def tat_DescribeInvocationTasks(self, a):
        return {"InvocationTaskSet": [{"TaskStatus": "SUCCESS", "TaskResult": {"ExitCode": 0, "Output": ""}}]}

    def cvm_InquiryPriceRunInstances(self, a):
        return {"Price": {"InstancePrice": {"UnitPriceDiscount": 0.09},
                          "BandwidthPrice": {"UnitPriceDiscount": 1.0}}}

    # ---- vpc ----
    def vpc_DescribeSecurityGroups(self, a):
        name = a["Filters"][0]["Values"][0]
        return {"SecurityGroupSet": [{"SecurityGroupId": k} for k, v in self.sgs.items() if v["name"] == name]}

    def vpc_CreateSecurityGroup(self, a):
        sg = self.new_id("sg")
        self.sgs[sg] = {"name": a["GroupName"], "Ingress": [], "Egress": []}
        return {"SecurityGroup": {"SecurityGroupId": sg}}

    def vpc_DescribeSecurityGroupPolicies(self, a):
        sg = self.sgs[a["SecurityGroupId"]]
        return {"SecurityGroupPolicySet": {"Ingress": sg["Ingress"], "Egress": sg["Egress"]}}

    def vpc_CreateSecurityGroupPolicies(self, a):
        for k, v in a["SecurityGroupPolicySet"].items():
            self.sgs[a["SecurityGroupId"]][k] += v
        return {}

    def vpc_DeleteSecurityGroupPolicies(self, a):
        for k, gone in a["SecurityGroupPolicySet"].items():
            rules = self.sgs[a["SecurityGroupId"]][k]
            rules[:] = [r for r in rules if not any(all(r.get(f) == g[f] for f in g) for g in gone)]
        return {}

    # ---- dnspod ----
    def dnspod_DescribeRecordList(self, a):
        if not self.records:
            raise infra.Fail("tccli dnspod DescribeRecordList: code:ResourceNotFound.NoDataOfRecord")
        return {"RecordList": list(self.records.values())}

    def dnspod_CreateRecord(self, a):
        assert a["RecordLine"] == "默认"
        rid = 1000 + len(self.records) + self.n
        self.n += 1
        self.records[rid] = {"RecordId": rid, "Name": a["SubDomain"], "Type": a["RecordType"], "Value": a["Value"]}
        return {"RecordId": rid}

    def dnspod_ModifyRecord(self, a):
        self.records[a["RecordId"]].update(Value=a["Value"])
        return {}

    def dnspod_DeleteRecord(self, a):
        del self.records[a["RecordId"]]
        return {}

    # ---- cam ----
    def cam_GetUserAppId(self, a):
        return {"OwnerUin": "100000000001", "AppId": 1250000000}

    def cam_GetUser(self, a):
        if a["Name"] not in self.users:
            raise infra.Fail("tccli cam GetUser: code:ResourceNotFound.UserNotExist")
        return self.users[a["Name"]]

    def cam_AddUser(self, a):
        assert a["ConsoleLogin"] == 0
        uin = 200000000000 + len(self.users)
        self.users[a["Name"]] = {"Name": a["Name"], "Uin": uin, "keys": [], "attached": set()}
        return {"Uin": uin}

    def cam_ListPolicies(self, a):
        return {"List": [{"PolicyId": pid, "PolicyName": p["name"]} for pid, p in self.policies.items()
                         if a["Keyword"] in p["name"]]}

    def cam_CreatePolicy(self, a):
        pid = 300 + len(self.policies)
        self.policies[pid] = {"name": a["PolicyName"], "document": a["PolicyDocument"]}
        return {"PolicyId": pid}

    def cam_GetPolicy(self, a):
        return {"PolicyDocument": self.policies[a["PolicyId"]]["document"]}

    def cam_UpdatePolicy(self, a):
        self.policies[a["PolicyId"]]["document"] = a["PolicyDocument"]
        return {}

    def user_by_uin(self, uin):
        return next(u for u in self.users.values() if u["Uin"] == uin)

    def cam_ListAttachedUserPolicies(self, a):
        return {"List": [{"PolicyId": pid} for pid in self.user_by_uin(a["TargetUin"])["attached"]]}

    def cam_AttachUserPolicy(self, a):
        self.user_by_uin(a["AttachUin"])["attached"].add(a["PolicyId"])
        return {}

    def cam_ListAccessKeys(self, a):
        return {"AccessKeys": [{"AccessKeyId": k} for k in self.user_by_uin(a["TargetUin"])["keys"]]}

    def cam_CreateAccessKey(self, a):
        user = self.user_by_uin(a["TargetUin"])
        key = f"AKID{user['Name']}{len(user['keys'])}"
        user["keys"].append(key)
        return {"AccessKey": {"AccessKeyId": key, "SecretAccessKey": "secret-of-" + key}}

    # ---- ses ----
    ses_identity = None
    ses_senders = ()
    ses_templates = ()

    def ses_attributes(self):
        return [{"Type": "TXT", "SendDomain": "dragon-quant0.site", "ExpectedValue": "v=spf1 include:qcloudmail.com ~all"},
                {"Type": "TXT", "SendDomain": "qcloud._domainkey.dragon-quant0.site", "ExpectedValue": "v=DKIM1; k=rsa; p=MIIB"},
                {"Type": "MX", "SendDomain": "dragon-quant0.site", "ExpectedValue": "mxbiz1.qq.com"}]

    def ses_GetEmailIdentity(self, a):
        if self.ses_identity is None:
            raise infra.Fail("tccli ses GetEmailIdentity: code:FailedOperation.NotExistDomain")
        return self.ses_identity

    def ses_CreateEmailIdentity(self, a):
        self.ses_identity = {"VerifiedForSendingStatus": False, "Attributes": self.ses_attributes()}
        return self.ses_identity

    def ses_UpdateEmailIdentity(self, a):
        values = {(r["Name"], r["Type"], r["Value"]) for r in self.records.values()}
        ok = all((infra.relative(x["SendDomain"], "dragon-quant0.site"), x["Type"], x["ExpectedValue"]) in values
                 for x in self.ses_attributes())
        self.ses_identity["VerifiedForSendingStatus"] = ok
        return self.ses_identity

    def ses_ListEmailAddress(self, a):
        return {"EmailSenders": [{"EmailAddress": x} for x in self.ses_senders]}

    def ses_CreateEmailAddress(self, a):
        self.ses_senders = (*self.ses_senders, a["EmailAddress"])
        self.ses_sender_name = a["EmailSenderName"]
        return {}

    def ses_ListEmailTemplates(self, a):
        return {"TemplatesMetadata": list(self.ses_templates), "TotalCount": len(self.ses_templates)}

    def ses_CreateEmailTemplate(self, a):
        tid = 1000 + len(self.ses_templates)
        self.ses_templates = (*self.ses_templates, {"TemplateID": tid, "TemplateName": a["TemplateName"],
                                                    "TemplateStatus": 1, "text": base64.b64decode(a["TemplateContent"]["Text"]).decode()})
        return {"TemplateID": tid}

    # ---- aliyun ram ----
    def ram_GetUser(self, a):
        if a["UserName"] not in self.ram_users:
            raise infra.Fail("aliyun ram GetUser: ERROR: SDK.ServerError ErrorCode: EntityNotExist.User")
        return {"User": self.ram_users[a["UserName"]]}

    def ram_CreateUser(self, a):
        self.ram_users[a["UserName"]] = {"UserName": a["UserName"], "Comments": a["Comments"]}
        return {}

    def ram_GetPolicy(self, a):
        if a["PolicyName"] not in self.ram_policies:
            raise infra.Fail("aliyun ram GetPolicy: ErrorCode: EntityNotExist.Policy")
        return {"DefaultPolicyVersion": {"PolicyDocument": json.dumps(self.ram_policies[a["PolicyName"]])}}

    def ram_CreatePolicy(self, a):
        self.ram_policies[a["PolicyName"]] = a["PolicyDocument"]
        return {}

    def ram_CreatePolicyVersion(self, a):
        assert a["SetAsDefault"] is True
        self.ram_policies[a["PolicyName"]] = a["PolicyDocument"]
        return {}

    def ram_ListPoliciesForUser(self, a):
        return {"Policies": {"Policy": [{"PolicyType": t, "PolicyName": n}
                                        for u, t, n in self.ram_attached if u == a["UserName"]]}}

    def ram_AttachPolicyToUser(self, a):
        self.ram_attached.add((a["UserName"], a["PolicyType"], a["PolicyName"]))
        return {}

    def ram_ListAccessKeys(self, a):
        return {"AccessKeys": {"AccessKey": [{"AccessKeyId": k} for k in self.ram_keys.get(a["UserName"], [])]}}

    def ram_CreateAccessKey(self, a):
        key = self.new_id("LTAI")
        self.ram_keys.setdefault(a["UserName"], []).append(key)
        return {"AccessKey": {"AccessKeyId": key, "AccessKeySecret": "s-" + key}}

    # ---- cos: text, not JSON ----
    def plain(self, cmd):
        self.calls.append((cmd[1], cmd[2], cmd[3:]))
        if cmd[2] == "list_buckets":
            rows = "".join(f"{b:<52}{r:<17}2026-12-08T08:00:00Z\n" for b, r in sorted(self.buckets))
            return f"BucketName    Region    CreationDate\n----\n{rows}\n"
        assert cmd[2] == "create_bucket", cmd
        self.buckets.add((cmd[cmd.index("--bucket") + 1], cmd[cmd.index("--region") + 1]))
        return ""


class FakeCos:
    def __init__(self):
        self.versioning, self.lifecycle, self.keys = False, None, []
        self.objects, self.blobs = {}, {}

    def list_objects(self, prefix):
        return "".join(f"<Key>{key}</Key>" for key in self.blobs if key.startswith(prefix))

    def object_versions(self, key):
        blobs = self.blobs.get(key, [])
        return [str(n) for n in reversed(range(len(blobs))) if blobs[n] is not None]

    def get_object(self, key, version_id=None):
        return self.blobs[key][int(version_id)]

    def head_object(self, key):
        if key not in self.objects:
            raise Exception("COS HEAD /%s: 404" % key)
        return {"content-length": str(self.objects[key])}

    def presigned_url(self, key, seconds):
        return f"https://bucket.cos/{key}?q-sign-time={seconds}"

    def __call__(self, key_id, secret, bucket, region):
        self.keys.append((key_id, bucket, region))
        return self

    def put_versioning(self):
        self.versioning = True

    def put_lifecycle(self, noncurrent):
        self.lifecycle = noncurrent


class FakeBuckets:
    """kario_tcloud.cos.Buckets as down and zero use it: the transfer bucket's objects, counted and emptied."""

    def __init__(self):
        self.objects = {}

    def name(self, bucket):
        return bucket if bucket.endswith("-1250000000") else f"{bucket}-1250000000"

    def __call__(self, bucket):
        fake, name = self, self.name(bucket)

        class Bucket:
            def count(self):
                return None if name not in fake.objects else (fake.objects[name], 100 * fake.objects[name], 0)

            def empty(self):
                n = fake.objects.get(name, 0)
                if name in fake.objects:
                    fake.objects[name] = 0
                return n
        return Bucket()


class InfraTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.local = Path(self.tmp.name) / "local"
        self.local.mkdir()
        key = Path(self.tmp.name) / "id"
        key.with_name("id.pub").write_text("ssh-ed25519 AAAA test\n")
        (self.local / "infra.toml").write_text(
            f'[vm]\ntransport = "ssh"\ntcp = [22, 80, 443]\n'
            f'[ssh]\nkey = "{key}"\nproxy = "ncat --proxy 10.0.0.1:8080 --proxy-type http %h %p"\n')
        self.cloud = FakeCloud()
        self.transfer = FakeBuckets()
        self.ssh_calls = []
        self.lines = []
        self.infra = infra.Infra("test", self.local, run=self.cloud, ssh=self.ssh, sleep=lambda s: None,
                                 out=self.lines.append, plain=self.cloud.plain, buckets=self.transfer)

    def tearDown(self):
        self.tmp.cleanup()

    def ssh(self, cmd):
        self.ssh_calls.append(cmd)
        return 0

    def test_up_makes_the_vm_firewall_dns_and_ssh_config(self):
        self.infra.plan()
        self.assertIn("price: 0.09 CNY an hour, traffic out 1.0 CNY per GB", self.lines)
        self.infra.up()
        (vid, vm), = self.cloud.vms.items()
        run = vm["run"]
        self.assertEqual(run["InstanceChargeType"], "POSTPAID_BY_HOUR")
        self.assertEqual(run["TagSpecification"][0]["Tags"], [{"Key": "followapp-cloud", "Value": "test"}])
        self.assertIn("ssh-ed25519 AAAA test", base64.b64decode(run["UserData"]).decode())
        (sg,) = self.cloud.sgs.values()
        self.assertEqual(sorted(r.get("Port", "") for r in sg["Ingress"]), ["", "22", "443", "80"])
        ip = vm["PublicIpAddresses"][0]
        short = vid.removeprefix("ins-")
        self.assertEqual(sorted((r["Name"], r["Value"]) for r in self.cloud.records.values()),
                         [("admin", ip), ("app", ip), ("test-%s" % short, ip)])
        ssh = (self.local / "infra-test.ssh").read_text()
        self.assertIn(f"HostName {ip}", ssh)
        self.assertIn("ProxyCommand ncat --proxy 10.0.0.1:8080", ssh)
        self.assertEqual(oct((self.local / "infra-test.ssh").stat().st_mode & 0o777), "0o600")
        self.assertEqual(self.ssh_calls[0][-1], "cloud-init status --wait >/dev/null 2>&1; sudo -n true")
        with self.assertRaises(infra.Fail):
            self.infra.up()
        self.lines.clear()
        self.infra.env_vars()
        self.assertIn("CLOUD_DOMAIN=${CLOUD_DOMAIN:-'app.dragon-quant0.site, "
                      "test-%s.dragon-quant0.site'}" % short,
                      self.lines)
        self.assertIn("CLOUD_ADMIN_DOMAIN=${CLOUD_ADMIN_DOMAIN:-admin.dragon-quant0.site}", self.lines)
        self.assertIn("CLOUD_TEST_DOMAIN=${CLOUD_TEST_DOMAIN:-test-%s.dragon-quant0.site}" % short, self.lines)
        self.assertTrue(self.lines[0].startswith('if [ -z "${CLOUD_HOST:-}" ]; then CLOUD_HOST=followapp-test;'))
        self.assertIn(f"CLOUD_INSTANCE={vid}; CLOUD_REGION=ap-hongkong; CLOUD_ADDRESS={ip};", self.lines[0])
        self.assertIn("CLOUD_TRANSPORT=${CLOUD_TRANSPORT:-ssh};", self.lines[0])
        # through TAT, cloud.sh's commands go sealed through the environment's transfer bucket
        self.assertIn("CLOUD_XFER_BUCKET=${CLOUD_XFER_BUCKET:-followapp-xfer-test};", self.lines[0])
        self.assertIn(f"CLOUD_XFER_KEYS=${{CLOUD_XFER_KEYS:-{self.local.resolve()}/xfer}};", self.lines[0])

    @unittest.skipUnless(shutil.which("ssh-keygen"), "no ssh-keygen")
    def test_up_makes_the_public_key_again_from_the_private_one(self):
        key = Path(self.tmp.name) / "id"
        key.with_name("id.pub").unlink()
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
        public = key.with_name("id.pub").read_text().split()[:2]
        key.with_name("id.pub").unlink()
        self.infra.up()
        (vm,) = self.cloud.vms.values()
        self.assertIn(" ".join(public), base64.b64decode(vm["run"]["UserData"]).decode())
        self.assertEqual(key.with_name("id.pub").read_text().split()[:2], public)

    def test_up_waits_for_the_tat_agent_without_ssh(self):
        (self.local / "infra.toml").write_text(self.local.joinpath("infra.toml").read_text().replace(
            'transport = "ssh"', 'transport = "tat"'))
        self.infra = infra.Infra("test", self.local, run=self.cloud, ssh=self.ssh, sleep=lambda s: None,
                                 out=self.lines.append, plain=self.cloud.plain)
        self.infra.up()
        self.assertEqual(self.ssh_calls, [])
        (vid, _), = self.cloud.vms.items()
        self.assertEqual(self.cloud.tat_runs[0][:2], (vid, "ap-hongkong"))
        self.assertIn("cloud-init status --wait", self.cloud.tat_runs[0][2])

    def test_ssh_opens_to_one_address_and_closes(self):
        self.infra.up()
        (sg,) = self.cloud.sgs.values()

        def ssh_rules():
            return sorted(r["CidrBlock"] for r in sg["Ingress"] if r.get("Port") == "22")
        self.assertEqual(ssh_rules(), ["0.0.0.0/0"])
        self.infra.ssh_close()
        self.assertEqual(ssh_rules(), [])
        self.assertEqual(sorted(r.get("Port", "") for r in sg["Ingress"]), ["", "443", "80"])
        self.infra.ssh_open("203.0.113.7")
        self.infra.ssh_open("203.0.113.7")
        self.assertEqual(ssh_rules(), ["203.0.113.7/32"])
        self.assertIn("make cloud-ssh-close", self.lines[-1])
        self.infra.ssh_close()
        self.assertEqual(ssh_rules(), [])

    def test_down_deletes_the_records_then_the_vm(self):
        self.infra.up()
        (vm,) = self.cloud.vms.values()
        ip = vm["PublicIpAddresses"][0]
        self.cloud.dnspod_CreateRecord({"SubDomain": "www", "RecordType": "A", "RecordLine": "默认",
                                        "Value": "198.51.100.1"})
        # a name the configuration dropped, still at the VM: the next dns run removes it
        self.cloud.dnspod_CreateRecord({"SubDomain": "test-api", "RecordType": "A", "RecordLine": "默认",
                                        "Value": ip})
        self.infra.point()
        self.assertNotIn("test-api", [r["Name"] for r in self.cloud.records.values()])
        self.assertIn("www", [r["Name"] for r in self.cloud.records.values()])
        self.infra.down()
        (vm,) = self.cloud.vms.values()
        self.assertEqual(vm["InstanceState"], "SHUTDOWN")
        self.assertEqual([r["Name"] for r in self.cloud.records.values()], ["www"])
        self.assertFalse((self.local / "infra-test.json").exists())
        self.assertFalse((self.local / "infra-test.ssh").exists())

    def test_down_empties_the_transfer_bucket_and_zero_finds_nothing_left(self):
        self.infra.up()
        (vid, vm), = self.cloud.vms.items()
        bucket = "followapp-xfer-test-1250000000"
        self.transfer.objects[bucket] = 2  # what an interrupted sealed transfer left
        with self.assertRaisesRegex(infra.Fail,
                                    f"test: still billed: VM {vid} running; .*; bucket cos://{bucket} 200 bytes in 2 objects"):
            self.infra.zero(wait=15)
        self.infra.down()
        self.assertEqual(self.transfer.objects[bucket], 0)
        (rec,) = [json.loads(line) for line in (self.local / "destroyed.log").read_text().splitlines()]
        self.assertEqual((rec["env"], rec["id"], rec["ip"]), ("test", vid, vm["PublicIpAddresses"][0]))
        self.lines.clear()
        self.infra.zero()
        self.assertIn(f"cos://{bucket}: 0 objects, 0 bytes, 0 unfinished uploads", self.lines)
        self.assertEqual(self.lines[-1], "zero: nothing of test bills any more")
        self.cloud.disks.append({"DiskId": "disk-kept", "InstanceId": vid, "DiskState": "UNATTACHED"})
        with self.assertRaisesRegex(infra.Fail, "disk disk-kept UNATTACHED"):
            self.infra.zero(wait=15)

    def test_down_leaves_a_vm_that_is_not_ours_or_not_hourly(self):
        self.infra.up()
        (vm,) = self.cloud.vms.values()
        records = sorted(r["Name"] for r in self.cloud.records.values())
        vm["InstanceChargeType"] = "PREPAID"
        with self.assertRaises(infra.Fail):
            self.infra.down()
        # a yearly server keeps its names
        self.assertEqual(sorted(r["Name"] for r in self.cloud.records.values()), records)
        vm["InstanceChargeType"], vm["Tags"] = "POSTPAID_BY_HOUR", []
        with self.assertRaises(infra.Fail):
            self.infra.down()
        self.assertEqual(vm["InstanceState"], "RUNNING")

    def test_bandwidth_goes_to_the_running_vm(self):
        self.infra.up()
        (vm,) = self.cloud.vms.values()
        self.assertEqual(vm["run"]["InternetAccessible"]["InternetMaxBandwidthOut"], 50)
        vm["run"]["InternetAccessible"]["InternetMaxBandwidthOut"] = 10
        self.infra.bandwidth()
        self.assertEqual(vm["run"]["InternetAccessible"]["InternetMaxBandwidthOut"], 50)
        self.assertIn("at most 50 Mbps out", self.lines[-1])

    def test_up_refuses_tagged_vms_it_does_not_manage(self):
        self.infra.up()
        (self.local / "infra-test.json").unlink()
        with self.assertRaises(infra.Fail) as e:
            self.infra.up()
        self.assertIn("tagged VMs not in infra-test.json", str(e.exception))

    def test_adopt_knows_the_vm_another_machine_made(self):
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        (other / "infra.toml").write_text((self.local / "infra.toml").read_text())
        lines = []
        there = infra.Infra("test", other, run=self.cloud, ssh=self.ssh, sleep=lambda s: None,
                            out=lines.append, plain=self.cloud.plain, buckets=self.transfer)
        with self.assertRaises(infra.Fail) as e:
            there.adopt()
        self.assertIn("no CVM or Lighthouse instance tagged followapp-cloud=test", str(e.exception))
        self.infra.up()
        (vid, vm), = self.cloud.vms.items()
        there.adopt()
        self.assertIn(f"{vid} (running, {vm['PublicIpAddresses'][0]}, billed by the hour) known here now", lines[-1])
        lines.clear()
        there.env_vars()
        self.assertIn(f"CLOUD_INSTANCE={vid};", lines[0])
        self.assertIn(f"HostName {vm['PublicIpAddresses'][0]}", (other / "infra-test.ssh").read_text())
        there.adopt()
        self.assertIn("known here already", lines[-1])
        there.down()
        self.assertEqual(vm["InstanceState"], "SHUTDOWN")

    def test_adopt_takes_a_yearly_server_bought_in_the_console_and_down_leaves_it(self):
        self.infra.up()
        (vid, vm), = self.cloud.vms.items()
        vm["InstanceChargeType"] = "PREPAID"
        (self.local / "infra-test.json").unlink()
        self.infra.adopt()
        self.assertIn("billed PREPAID: cloud-down leaves it", self.lines[-1])
        self.lines.clear()
        self.infra.env_vars()
        self.assertIn(f"CLOUD_INSTANCE={vid};", self.lines[0])
        with self.assertRaises(infra.Fail) as e:
            self.infra.down()
        self.assertIn("renew or end it in the console", str(e.exception))
        self.assertEqual(vm["InstanceState"], "RUNNING")
        self.assertTrue((self.local / "infra-test.json").exists())

    def test_adopt_takes_a_lighthouse_instance_by_its_tag_and_down_leaves_it(self):
        self.cloud.lighthouses["lhins-0001"] = {
            "InstanceId": "lhins-0001", "InstanceName": "yearly", "InstanceState": "RUNNING",
            "PublicAddresses": ["198.51.100.7"], "InstanceChargeType": "PREPAID",
            "Tags": [{"Key": "followapp-cloud", "Value": "test"}], "CreatedTime": "2026-12-19T08:00:00Z"}
        with self.assertRaises(infra.Fail) as e:
            self.infra.up()
        self.assertIn("lhins-0001", str(e.exception))
        self.infra.adopt()
        self.assertIn("lhins-0001 (running, 198.51.100.7, Lighthouse, billed PREPAID", self.lines[-1])
        self.lines.clear()
        self.infra.env_vars()
        self.assertIn("CLOUD_INSTANCE=lhins-0001;", self.lines[0])
        self.assertIn("CLOUD_ADDRESS=198.51.100.7;", self.lines[0])
        self.infra.point()
        self.assertIn("198.51.100.7", [r["Value"] for r in self.cloud.records.values()])
        with self.assertRaises(infra.Fail) as e:
            self.infra.down()
        self.assertIn("a Lighthouse instance", str(e.exception))
        self.assertIn("198.51.100.7", [r["Value"] for r in self.cloud.records.values()])

    def test_access_the_old_name_of_transport_is_still_read(self):
        """vm.access in a local infra.toml and in a state file written before the rename (a live server's)."""
        def fresh():
            return infra.Infra("test", self.local, run=self.cloud, ssh=self.ssh, sleep=lambda s: None,
                               out=self.lines.append, plain=self.cloud.plain)
        toml = self.local.joinpath("infra.toml").read_text()
        (self.local / "infra.toml").write_text(toml.replace('transport = "ssh"', 'access = "ssh"'))
        self.assertEqual(fresh().transport(), "ssh")
        (self.local / "infra.toml").write_text(toml.replace('transport = "ssh"', 'access = "auto"\ntransport = "tat"'))
        self.assertEqual(fresh().transport(), "tat")
        (self.local / "infra.toml").write_text(toml.replace('transport = "ssh"\n', ''))
        i = fresh()
        self.assertEqual(i.transport(), "tat")  # the repository's infra.toml
        i.save({"id": "ins-0000live", "name": "followapp-test", "ip": "198.51.100.9", "access": "ssh",
                "created": "2026-12-01T00:00:00+00:00"})
        self.lines.clear()
        i.env_vars()
        self.assertIn("CLOUD_TRANSPORT=${CLOUD_TRANSPORT:-ssh};", self.lines[0])
        (self.local / "infra.toml").write_text(toml.replace('transport = "ssh"', 'transport = "telnet"'))
        with self.assertRaisesRegex(infra.Fail, "vm.transport 'telnet'"):
            fresh().up()

    def test_adopt_takes_a_server_of_its_own_by_address_over_ssh(self):
        with self.assertRaises(infra.Fail):
            self.infra.adopt("ubuntu@my-server")
        self.infra.adopt("root@198.51.100.9")
        ssh = (self.local / "infra-test.ssh").read_text()
        self.assertIn("HostName 198.51.100.9", ssh)
        self.assertIn("User root", ssh)
        self.lines.clear()
        self.infra.env_vars()
        self.assertIn("CLOUD_TRANSPORT=${CLOUD_TRANSPORT:-ssh};", self.lines[0])
        self.assertIn("CLOUD_INSTANCE='';", self.lines[0])
        self.infra.point()
        self.assertEqual({r["Value"] for r in self.cloud.records.values()}, {"198.51.100.9"})
        self.infra.adopt()
        self.assertIn("known here already", self.lines[-1])
        with self.assertRaises(infra.Fail) as e:
            self.infra.down()
        self.assertIn("a server of its own", str(e.exception))

    def test_storage_makes_the_bucket_users_keys_and_server_settings(self):
        cos = FakeCos()
        storage = infra.Storage(self.infra, cos_client=cos)
        storage.status()
        self.assertEqual(self.lines[-1], "bucket followapp-backup-1250000000 in ap-guangzhou: none (made by storage up)")
        storage.up()
        self.assertEqual(self.cloud.buckets, {("followapp-backup-1250000000", "ap-guangzhou")})
        self.assertTrue(cos.versioning)
        self.assertEqual(cos.lifecycle, 30)
        self.assertEqual(cos.keys[0][0], "AKIDfollowapp-ops0")
        server = json.loads(self.cloud.policies[300]["document"])
        self.assertEqual(server["statement"][0], {
            "effect": "allow", "action": ["name/cos:PutObject"],
            "resource": ["qcs::cos:ap-guangzhou:uid/1250000000:followapp-backup-1250000000/backups/*"]})
        ops = json.loads(self.cloud.policies[301]["document"])
        self.assertNotIn("name/cos:DeleteObject", ops["statement"][0]["action"])
        env = dict(line.split("=", 1) for line in (self.local / "server-cloud.env").read_text().splitlines())
        self.assertEqual(env["TENCENT_SECRET_ID"], "AKIDfollowapp-server0")
        self.assertEqual(env["FOLLOWAPP_BACKUP_BUCKET"], "followapp-backup-1250000000")
        self.assertEqual(len(base64.b64decode(env["FOLLOWAPP_BACKUP_KEY"])), 32)
        for name in ("followapp-server.key", "followapp-ops.key", "backup.key", "server-cloud.env"):
            self.assertEqual(oct((self.local / name).stat().st_mode & 0o777), "0o600", name)
        backup_key = (self.local / "backup.key").read_text()
        created = self.cloud.actions().count("CreateAccessKey")
        storage.up()
        self.assertEqual(self.cloud.actions().count("CreateAccessKey"), created)
        self.assertEqual((self.local / "backup.key").read_text(), backup_key)
        self.assertEqual(self.cloud.actions().count("create_bucket"), 1)


    def test_mail_sets_up_the_domain_sender_and_templates_then_the_server_settings(self):
        mail = infra.Mail(self.infra)
        mail.plan()
        self.assertIn("mail: dragon-quant0.site in SES ap-hongkong: not there (up adds it)", self.lines)
        mail.up()
        records = {(r["Name"], r["Type"]): r["Value"] for r in self.cloud.records.values()}
        self.assertEqual(records[("@", "TXT")], "v=spf1 include:qcloudmail.com ~all")
        self.assertEqual(records[("qcloud._domainkey", "TXT")], "v=DKIM1; k=rsa; p=MIIB")
        self.assertEqual(records[("_dmarc", "TXT")], "v=DMARC1; p=none")
        self.assertEqual(records[("@", "MX")], "mxbiz1.qq.com")
        self.assertEqual(self.cloud.ses_senders, ("noreply@dragon-quant0.site",))
        self.assertEqual(self.cloud.ses_sender_name, "跟仓助手")
        names = [t["TemplateName"] for t in self.cloud.ses_templates]
        self.assertEqual(names, ["followapp-register", "followapp-reset", "followapp-login"])
        self.assertTrue(all("{{code}}" in t["text"] and "{{minutes}}" in t["text"] for t in self.cloud.ses_templates))
        self.assertFalse((self.local / "server-mail.env").exists())
        for t in self.cloud.ses_templates:
            t["TemplateStatus"] = 0
        mail.up()
        self.assertEqual(self.cloud.actions().count("CreateEmailTemplate"), 3)
        self.assertEqual(self.cloud.actions().count("CreateEmailIdentity"), 1)
        env = dict(line.split("=", 1) for line in (self.local / "server-mail.env").read_text().splitlines())
        self.assertEqual(env, {"FOLLOWAPP_SES_REGION": "ap-hongkong",
                               "FOLLOWAPP_SES_FROM": "跟仓助手 <noreply@dragon-quant0.site>",
                               "FOLLOWAPP_SES_TEMPLATE_REGISTER": "1000", "FOLLOWAPP_SES_TEMPLATE_RESET": "1001",
                               "FOLLOWAPP_SES_TEMPLATE_LOGIN": "1002"})

    def test_mail_refuses_to_replace_another_spf_record(self):
        self.cloud.dnspod_CreateRecord({"SubDomain": "@", "RecordType": "TXT", "RecordLine": "默认",
                                        "Value": '"v=spf1 include:_spf.example.com ~all"'})
        with self.assertRaises(infra.Fail) as e:
            infra.Mail(self.infra).up()
        self.assertIn("merge", str(e.exception))

    def test_sms_makes_a_send_only_ram_user_its_key_and_the_server_settings(self):
        sms = infra.Sms(self.infra)
        sms.plan()
        self.assertIn("RAM user followapp-sms: made by sms up; may only dypns:SendSmsVerifyCode", self.lines)
        sms.up()
        sms.up()
        self.assertEqual(self.cloud.actions().count("CreateUser"), 1)
        self.assertEqual(self.cloud.actions().count("CreateAccessKey"), 1)
        self.assertEqual(self.cloud.ram_policies["followapp-sms-send"]["Statement"],
                         [{"Effect": "Allow", "Action": ["dypns:SendSmsVerifyCode"], "Resource": "*"}])
        self.assertEqual(self.cloud.ram_attached, {("followapp-sms", "Custom", "followapp-sms-send")})
        env = dict(line.split("=", 1) for line in (self.local / "server-sms.env").read_text().splitlines())
        self.assertEqual(env, {"ALIYUN_ACCESS_KEY_ID": "LTAI-00000001",
                               "ALIYUN_ACCESS_KEY_SECRET": "s-LTAI-00000001",
                               "FOLLOWAPP_ALIYUN_SMS_SIGN": "速通互联验证码",
                               "FOLLOWAPP_ALIYUN_SMS_TEMPLATE_REGISTER": "100001",
                               "FOLLOWAPP_ALIYUN_SMS_TEMPLATE_RESET": "100003",
                               "FOLLOWAPP_ALIYUN_SMS_TEMPLATE_LOGIN": "100001"})
        self.assertEqual((self.local / "server-sms.env").stat().st_mode & 0o777, 0o600)
        self.cloud.ram_policies["followapp-sms-send"] = {"Version": "1", "Statement": []}
        sms.up()
        self.assertEqual(self.cloud.actions().count("CreatePolicyVersion"), 1)

    def test_sms_test_retries_while_a_new_key_is_not_accepted_yet(self):
        sent = []

        class Sender:
            def send(self, phone, code, purpose, minutes):
                sent.append((phone, purpose, minutes))
                if len(sent) < 3:
                    raise Exception("InvalidAccessKeyId.NotFound: Specified access key is not found.")

        infra.Sms(self.infra).test("15200000001", Sender())
        self.assertEqual(sent, [("15200000001", "register", 10)] * 3)
        self.assertIn("sms: a registration code went to 152****0001 under 速通互联验证码, template 100001",
                      self.lines)

    def test_harmony_tools_go_into_a_private_release_then_the_ci_secrets(self):
        calls, secrets, names, repos = [], {}, set(), {}
        assets, released, failures = [{"name": "stale.zip", "size": 1, "state": "starter"}], [], [1]

        def gh(*args):
            calls.append(args)
            if args[:2] == ("repo", "view"):
                return (0, repos[args[2]] + "\n", "") if args[2] in repos else (1, "", "not found")
            if args[:2] == ("repo", "create"):
                repos[args[2]] = "PRIVATE"
            if args[:2] == ("release", "view"):
                return (0, json.dumps({"assets": assets}), "") if released else (1, "", "release not found")
            if args[:2] == ("release", "create"):
                released.append(True)
            if args[:2] == ("release", "upload"):
                if failures:
                    failures.pop()
                    return 1, "", "HTTP 408: Upload body timed out"
                assets.append({"name": Path(args[3]).name, "size": Path(args[3]).stat().st_size,
                               "state": "uploaded"})
            if args == ("api", "repos/dragon-quant0/harmony-tools/readme"):
                return 1, "", "Not Found"
            return 0, "", ""

        tools = infra.HarmonyTools(self.infra, gh, lambda name, value: secrets.update({name: value}),
                                   lambda: names)
        tools.MIN_BYTES, tools.PART_BYTES = 10, 64
        zip_path = self.local / "tools-6.1.zip"
        tools.explain(zip_path)
        self.assertTrue(any("dragon-quant0/harmony-tools" in line for line in self.lines))
        with self.assertRaises(infra.Fail) as e:
            tools.up(zip_path, "ab" * 32)
        self.assertIn("not found", str(e.exception))
        zip_path.write_bytes(b"PK" * 50)
        with self.assertRaises(infra.Fail):
            tools.up(zip_path, "not-a-hash")
        with self.assertRaises(infra.Fail) as e:
            tools.up(zip_path, "ab" * 32)
        self.assertIn("not Huawei's file", str(e.exception))
        sha = hashlib.sha256(b"PK" * 50).hexdigest()
        self.lines.clear()
        tools.up(zip_path, sha.upper())
        self.assertIn(("repo", "create", "dragon-quant0/harmony-tools", "--private", "--description",
                       "Huawei's Command Line Tools for followapp's CI; private, not to be shared"), calls)
        readme = next(c for c in calls if c[:3] == ("api", "-X", "PUT"))
        self.assertEqual(readme[3], "repos/dragon-quant0/harmony-tools/contents/README.md")
        uploads = [Path(c[3]).name for c in calls if c[:2] == ("release", "upload")]
        self.assertEqual(uploads, ["tools-6.1.zip.001", "tools-6.1.zip.001", "tools-6.1.zip.002"])
        self.assertIn(("release", "delete-asset", "tools-6.1", "stale.zip", "--repo",
                       "dragon-quant0/harmony-tools", "--yes"), calls)
        calls.clear()
        tools.up(zip_path, sha)
        self.assertFalse([c for c in calls if c[:2] == ("release", "upload")])
        self.assertEqual(secrets, {"HARMONY_TOOLS_REPO": "dragon-quant0/harmony-tools",
                                   "HARMONY_TOOLS_TAG": "tools-6.1", "HARMONY_TOOLS_SHA256": sha})
        self.assertTrue(any("Fine-grained tokens" in line for line in self.lines))
        repos["dragon-quant0/harmony-tools"] = "PUBLIC"
        with self.assertRaises(infra.Fail) as e:
            tools.up(zip_path, sha)
        self.assertIn("private repository", str(e.exception))

    def test_storage_latest_is_the_decrypted_backup_as_a_restore_body(self):
        (self.local / "followapp-ops.key").write_text(json.dumps({"id": "AKID", "secret": "s"}))
        key = bytes(range(32))
        (self.local / "backup.key").write_text(base64.b64encode(key).decode() + "\n")
        cos = FakeCos()
        storage = infra.Storage(self.infra, cos_client=cos)
        out = io.StringIO()
        storage.latest(out)
        self.assertEqual(out.getvalue(), "")
        from followapp.server.backup import encrypt, object_for
        OBJECT = object_for("test")
        cos.blobs[OBJECT] = [encrypt(key, {"format": 9, "revision": 30, "exported_at": "then",
                                           "users": [{"id": 1}], "signals": []}),
                             encrypt(key, {"format": 9, "revision": 0, "exported_at": "now",
                                           "users": [], "signals": []})]
        storage.latest(out)
        self.assertEqual(json.loads(out.getvalue())["snapshot"]["revision"], 30)
        # the same into local/backups/, private, named by the day and the revision
        storage.download()
        saved = self.local / "backups" / "test-then-r30.json"
        self.assertEqual(json.loads(saved.read_text())["snapshot"]["users"], [{"id": 1}])
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        # a server emptied on purpose since (an empty start, the tests' data removed): nothing
        cos.blobs[OBJECT].append(encrypt(key, {"format": 9, "revision": 31, "exported_at": "later",
                                               "users": [], "signals": [], "audit": [{"action": "restored"}]}))
        out = io.StringIO()
        storage.latest(out)
        self.assertEqual(out.getvalue(), "")
        cos.blobs[OBJECT] = []
        with self.assertRaises(infra.Fail):
            storage.download()

    def test_storage_prune_keeps_only_the_current_backup(self):
        (self.local / "followapp-ops.key").write_text(json.dumps({"id": "AKID", "secret": "s"}))
        key = bytes(range(32))
        (self.local / "backup.key").write_text(base64.b64encode(key).decode() + "\n")
        cos = FakeCos()
        storage = infra.Storage(self.infra, cos_client=cos)
        from followapp.server.backup import OBJECT, encrypt, object_for
        current = object_for("test")
        with self.assertRaises(infra.Fail):
            storage.prune()
        cos.blobs[current] = [encrypt(key, {"revision": n, "exported_at": str(n), "users": []}) for n in range(3)]
        cos.blobs[OBJECT] = [b"old test data", b"older"]
        deleted = []

        def tccli(cmd):
            # tccli cos delete --bucket B --region R --cos_key K --version_id V --force
            args = dict(zip(cmd[3::2], cmd[4::2]))
            deleted.append((args["--cos_key"], args["--version_id"]))
            cos.blobs[args["--cos_key"]][int(args["--version_id"])] = None
            return ""

        self.infra.plain = tccli
        storage.prune()
        # another environment's object (OBJECT: a server run outside cloud.sh) is not this one's
        self.assertEqual(sorted(deleted), [(current, "0"), (current, "1")])
        self.assertEqual(cos.object_versions(current), ["2"])
        self.assertEqual(len(cos.object_versions(OBJECT)), 2)
        self.assertIn("2 old versions deleted", self.lines[-1])
        self.assertIn("revision 2", self.lines[-1])

    # ---- a tenant on another project's host ([host] mode = "tenant") ----

    TENANT = ('[envs.co.host]\nmode = "tenant"\nfront = "caddy"\ninstance = "ins-host0001"\n'
              'name = "fa.example.org"\n[envs.co.xfer]\nbucket = "followapp-xfer-test"\n')

    def tenant(self):
        with open(self.local / "infra.toml", "a") as f:
            f.write(self.TENANT)
        return infra.Infra("co", self.local, run=self.cloud, ssh=self.ssh, sleep=lambda s: None, out=self.lines.append,
                           plain=self.cloud.plain, buckets=self.transfer)

    def test_a_tenant_makes_adopts_powers_and_destroys_no_vm_and_touches_no_dns(self):
        t = self.tenant()
        for f in (t.up, t.down, t.adopt, t.pause, t.resume, t.point, t.bandwidth, lambda: t.ssh_open("198.51.100.7"),
                  t.ssh_close):
            with self.assertRaisesRegex(infra.Fail, "co is a tenant on ins-host0001 in ap-hongkong, a host followapp "
                                                    "does not own"):
                f()
        with self.assertRaisesRegex(infra.Fail, "co is a tenant on ins-host0001 in ap-hongkong, a host of another "
                                                "project's: kario-tcloud does not make an instance for it"):
            t.compute.create({"InstanceChargeType": "POSTPAID_BY_HOUR"})
        self.assertEqual(self.cloud.calls, [])
        t.plan()
        self.assertEqual(self.lines[0], "co: a tenant on ins-host0001 in ap-hongkong: nothing to make in the cloud")
        self.assertIn("cloud-deploy adds: followapp.service on port 18090 under the user followapp in followapp.slice "
                      "(memory 320M, followapp.service 256M; CPU 100% of a core, weight 50), the host's Caddy", self.lines[1])
        self.lines.clear()
        t.zero(wait=15)
        self.assertIn("cos://followapp-xfer-test-1250000000: no such bucket", self.lines)  # its own, [envs.co.xfer]
        self.assertIn("DNS: not asked (no domain)", self.lines)  # the host's
        self.assertIn("the host ins-host0001 in ap-hongkong: not followapp's, left as it is (make cloud-down never "
                      "touches it)", self.lines)
        self.assertEqual(self.lines[-1], "zero: nothing of co bills any more")
        self.assertNotIn("dnspod", {s for s, _, _ in self.cloud.calls})
        self.lines.clear()
        t.status()
        self.assertEqual(self.lines, ["co: a tenant on ins-host0001 in ap-hongkong; the site: https://fa.example.org"])
        self.assertEqual(self.infra.host_cfg().mode, "own")

    def test_a_tenants_env_names_its_host_and_refuses_another(self):
        t = self.tenant()
        t.env_vars()
        script = "\n".join(self.lines) + ('\necho "$CLOUD_HOST_MODE|$CLOUD_INSTANCE|$CLOUD_REGION|$CLOUD_TRANSPORT|'
                                          '$CLOUD_XFER_BUCKET|$CLOUD_XFER_DIR|$CLOUD_DOMAIN|$CLOUD_TEST_DOMAIN|'
                                          '$CLOUD_FRONT|$CLOUD_TENANT_PORT"')
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLOUD_")}
        p = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, check=True)
        self.assertEqual(p.stdout.strip(), "tenant|ins-host0001|ap-hongkong|ssh|followapp-xfer-test|/etc/followapp/xfer|"
                                           "fa.example.org||caddy|18090")
        p = subprocess.run(["bash", "-c", script], env=dict(env, CLOUD_INSTANCE="ins-other"), capture_output=True,
                           text=True, check=False)
        self.assertEqual(p.returncode, 1)
        self.assertIn("CLOUD_INSTANCE=ins-other is set, but co is a tenant on ins-host0001", p.stderr)
        self.lines.clear()
        self.infra.env_vars()
        self.assertEqual(self.lines[-1], "export CLOUD_HOST_MODE=own")
        self.assertFalse(any("CLOUD_XFER_DIR" in line for line in self.lines))
        out = io.StringIO()
        with unittest.mock.patch("sys.stdout", out):
            self.assertEqual(infra.main(["--env", "co", "mode"]), 0)

    def test_harmony_signing_waits_for_huawei_s_own_tools_then_zips_the_material(self):
        for name in infra.HarmonySigning.FILES:
            (self.local / name).write_bytes(b"x" + name.encode())
        (self.local / "harmony-release.env").write_text(
            "HARMONY_KEY_ALIAS=followapp\nHARMONY_STORE_PASSWORD=pw1\nHARMONY_KEY_PASSWORD=pw1\n")
        secrets, names = {}, set()
        signing = infra.HarmonySigning(self.infra, lambda: names, lambda name, value: secrets.update({name: value}))
        with self.assertRaises(infra.Fail) as e:
            signing.up()
        self.assertIn("harmony-tools first", str(e.exception))
        names.update({"HARMONY_TOOLS_SHA256", "HARMONY_TOOLS_TOKEN"})
        signing.up()
        import zipfile
        archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(secrets["HARMONY_SIGNING_BASE64"])))
        self.assertEqual(sorted(archive.namelist()), sorted(infra.HarmonySigning.FILES + ("signing.json",)))
        config = json.loads(archive.read("signing.json"))
        self.assertEqual(config["material"]["storeFile"], "harmony-release.p12")
        self.assertEqual((config["material"]["keyAlias"], config["material"]["signAlg"]),
                         ("followapp", "SHA256withECDSA"))


class CloudShTest(unittest.TestCase):
    """cloud.sh never sends through plain TAT (it keeps a plain stdin and the output in the account's records):
    without the transfer bucket it refuses before any call; with it the command goes through kario_tcloud.xfer.
    tccli here is a stand-in that logs its command lines and fails."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "bin").mkdir()
        self.log = self.tmp / "tccli.log"
        (self.tmp / "bin" / "tccli").write_text(f'#!/bin/bash\nprintf "%s\\n" "$*" >> {self.log}\n'
                                                'echo "tccli: no cloud here" >&2\nexit 1\n')
        (self.tmp / "bin" / "tccli").chmod(0o755)

    def cloud(self, *args, **env):
        e = dict(os.environ, PATH=f"{self.tmp / 'bin'}:{os.environ['PATH']}", HOME=str(self.tmp),
                 CLOUD_LOCAL=str(self.tmp / "local"), CLOUD_HOST="followapp-test", CLOUD_TRANSPORT="tat",
                 CLOUD_INSTANCE="ins-00000001", CLOUD_REGION="ap-hongkong", CLOUD_XFER_KEYS=str(self.tmp / "keys"))
        e.update(env)
        return subprocess.run(["bash", str(Path(infra.HERE) / "cloud.sh"), *args], capture_output=True, text=True,
                              env=e, stdin=subprocess.DEVNULL, timeout=120)

    def test_plain_tat_is_refused(self):
        p = self.cloud("status", CLOUD_XFER_BUCKET="")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("plain TAT would keep the server's secrets in its records", p.stderr)
        self.assertFalse(self.log.exists())

    def tenant(self):
        local = self.tmp / "local"
        local.mkdir(exist_ok=True)
        (local / "infra.toml").write_text('[envs.co.host]\nmode = "tenant"\nfront = "caddy"\ninstance = "ins-host0001"\n'
                                          'name = "fa.example.org"\n')
        return {"CLOUD_ENV": "co", "CLOUD_HOST": "", "CLOUD_INSTANCE": "", "CLOUD_XFER_BUCKET": ""}

    def test_a_tenants_host_is_its_settings_and_its_deploy_reads_the_host_first_unsealed(self):
        p = self.cloud("status", **{**self.tenant(), "CLOUD_INSTANCE": "ins-other"})
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("CLOUD_INSTANCE=ins-other is set, but co is a tenant on ins-host0001", p.stderr)
        self.assertFalse(self.log.exists())
        p = self.cloud("deploy", **self.tenant())
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("followapp may not be a tenant on ins-host0001", p.stderr)
        calls = self.log.read_text().splitlines()
        self.assertEqual(len(calls), 1)  # the facts, then nothing
        words = calls[0].split()
        content = base64.b64decode(words[words.index("--Content") + 1]).decode()
        self.assertNotIn("TCLOUD-XFER", content)  # plain: nothing secret either way, before the first sealed call
        self.assertIn("tenant.sh \"$@\"", content)
        self.assertIn("facts", content)

    def test_a_tenants_site_is_one_block_with_the_snippets_in_it(self):
        site = self.cloud("site", **{**self.tenant(), "CLOUD_INSTANCE": "ins-host0001"}).stdout
        self.assertTrue(site.splitlines()[1] == "fa.example.org {", site)
        self.assertTrue(site.endswith("\n}\n"))
        self.assertNotIn("import ", site)
        self.assertNotIn("(common)", site)
        self.assertEqual(site.count("reverse_proxy 127.0.0.1:18090"), 2)
        self.assertNotIn("8800", site)
        self.assertIn("root * /opt/followapp/web", site)
        own = self.cloud("site", CLOUD_DOMAIN="app.example.org", CLOUD_XFER_BUCKET="followapp-xfer-test").stdout
        self.assertIn("(common) {", own)
        self.assertIn("reverse_proxy 127.0.0.1:8800", own)

    @unittest.skipUnless(shutil.which("openssl"), "openssl")
    def test_through_tat_the_commands_go_sealed(self):
        p = self.cloud("status", CLOUD_XFER_BUCKET="followapp-xfer-test")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("tccli: no cloud here", p.stderr)
        calls = self.log.read_text().splitlines()
        self.assertTrue(calls and all(c.startswith("tat RunCommand ") for c in calls), calls)
        words = calls[0].split()
        content = base64.b64decode(words[words.index("--Content") + 1]).decode()
        self.assertIn("TCLOUD-XFER", content)  # kario_tcloud.xfer's script on the VM: its key first
        self.assertNotIn("systemctl", content)
        self.assertEqual(oct((self.tmp / "keys" / "local.pem").stat().st_mode & 0o777), "0o600")


class PausingCloud(FakeCloud):
    """FakeCloud with StopInstances and StartInstances: stopped, a VM has no address; started, a new one."""

    def cvm_StopInstances(self, a):
        for vid in a["InstanceIds"]:
            self.vms[vid].update(InstanceState="STOPPED", PublicIpAddresses=None, StoppedMode=a["StoppedMode"])
        return {}

    def cvm_StartInstances(self, a):
        for vid in a["InstanceIds"]:
            self.vms[vid]["InstanceState"] = "PENDING"
        return {}


class PauseTest(unittest.TestCase):
    """infra.py pause and resume (make cloud-pause, cloud-resume): powered off without charging, then on again."""

    ssh = InfraTest.ssh

    def setUp(self):
        InfraTest.setUp(self)
        self.cloud = PausingCloud()
        self.infra = infra.Infra("test", self.local, run=self.cloud, ssh=self.ssh, sleep=lambda s: None,
                                 out=self.lines.append, plain=self.cloud.plain, buckets=self.transfer)

    def tearDown(self):
        self.tmp.cleanup()

    def a_records(self):
        return sorted((r["Name"], r["Value"]) for r in self.cloud.records.values() if r["Type"] == "A")

    def test_pause_stops_it_without_charging_and_resume_points_the_names_and_ssh_at_its_new_address(self):
        self.infra.up()
        (vid, vm), = self.cloud.vms.items()
        first, short = vm["PublicIpAddresses"][0], vid.removeprefix("ins-")
        names = ["admin", "app", f"test-{short}"]
        self.assertEqual(self.a_records(), [(n, first) for n in names])
        self.infra.pause()
        self.assertEqual((vm["InstanceState"], vm["StoppedMode"]), ("STOPPED", "STOP_CHARGING"))
        self.assertEqual(self.a_records(), [])
        self.infra.pause()
        self.assertIn(f"followapp-test: {vid} is paused already; only its disk bills (make cloud-resume)", self.lines)
        self.infra.resume()
        second = vm["PublicIpAddresses"][0]
        self.assertNotEqual(second, first)
        self.assertEqual(self.a_records(), [(n, second) for n in names])
        self.assertEqual(json.loads((self.local / "infra-test.json").read_text())["ip"], second)
        self.assertIn(f"HostName {second}", (self.local / "infra-test.ssh").read_text())
        calls = len(self.cloud.calls)
        self.infra.resume()
        self.assertIn(f"followapp-test: {vid} running at {second}", self.lines)
        self.assertNotIn("StartInstances", self.cloud.actions()[calls:])

    def test_a_spot_vm_is_not_paused(self):
        self.infra.up()
        (vm,) = self.cloud.vms.values()
        vm["InstanceChargeType"] = "SPOTPAID"
        with self.assertRaisesRegex(infra.Fail, "is a spot instance: Tencent's stop without charging is for pay-as-you-go"):
            self.infra.pause()
        self.assertEqual(vm["InstanceState"], "RUNNING")
        self.assertNotIn("StopInstances", self.cloud.actions())

    def test_without_a_vm_there_is_nothing_to_pause_or_resume(self):
        for step in (self.infra.pause, self.infra.resume):
            with self.assertRaisesRegex(infra.Fail, r"no VM \(make cloud-up\)"):
                step()

    def test_a_server_of_ones_own_is_not_paused(self):
        (self.local / "infra-test.json").write_text(json.dumps(
            {"id": "server", "product": "server", "name": "followapp-test", "ip": "198.51.100.9", "user": "ubuntu"}))
        with self.assertRaisesRegex(infra.Fail, r"a server of its own \(server\): not paused here"):
            self.infra.pause()
        self.infra.resume()
        self.assertIn("followapp-test: server running at 198.51.100.9", self.lines)
        self.assertFalse({"StopInstances", "StartInstances"} & set(self.cloud.actions()))


if __name__ == "__main__":
    unittest.main()
