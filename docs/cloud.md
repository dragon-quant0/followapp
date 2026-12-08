# The server on Tencent Cloud and the network test

`deploy/cloud/` follows the design of kario-internal's `deploy/cloud/`: the
cloud's own CLI (tccli, logged in on the build machine with its own
credentials) does the work, a VM billed by the hour exists only while
something is tested, and a test reaches the server from outside the way
the clients do.

| File | What |
|---|---|
| `infra.toml` | settings (VM, firewall, DNS, storage); `local/infra.toml` (not in git) overrides them, e.g. the build machine's SSH proxy |
| `infra.py` | `plan` / `up` / `status` / `dns` / `down` / `env` of the VM; `storage plan` / `up` / `status` of the backup bucket and the CAM users |
| `infra_test.py` | infra.py against a fake tccli (`make test-cloud`) |
| `tat.py` | a command on the VM as root through TAT, with stdin |
| `cloud.sh` | `bootstrap` / `deploy` / `restore` / `test` (on GitHub Actions) / `test-here` / `admin` / `status` / `logs` |
| `cloud_test.py` | the network test; `.github/workflows/cloud-test.yml` runs it on GitHub's machines |
| `local/` | state, keys and server secrets: mode 700, not in git, never print it |

## Commands

```bash
make cloud-plan        # dry run of the VM, its price, the DNS name
make cloud-up          # VM, firewall, test-api, app and test-<id>.dragon-quant0.site, bootstrap, deploy, restore
make cloud-restore     # the last backup from COS into the new server (cloud-up does it; refused once it has data)
make cloud-test        # the network test on GitHub Actions, followed from here
make cloud-test-here   # the same from this machine (through its proxy)
make cloud-admin       # the admin console on this machine, on the test VM
make cloud-console     # the console the VM serves itself (/console/): its address, the user, where the password is
make cloud-key KEY=joinquant   # a publish key for the quant system, into local/joinquant-<env>.key (not printed)
make cloud-status      # systemd, health (the revision), the last backup's revision, memory, disk
make cloud-down        # DNS record deleted, VM destroyed
make cloud-cycle       # up, test, down; down also after a failure
make storage-plan      # what storage up makes
make storage-up        # bucket (private, versioned, lifecycle), CAM users, keys, backup key
make storage-status    # versioning, when the backup was last written
make mail-plan         # what mail up does: the SES identity, DNS records, sender, templates
make mail-up           # sets them up; once SES approved the templates, writes local/server-mail.env
make mail-status
make sms-plan          # what sms up makes: the Aliyun RAM user that may only send SMS codes
make sms-up            # makes it and its key, writes local/server-sms.env
make sms-test PHONE=1xxxxxxxxxx   # one registration code to that phone with the server's key
# local/jpush.env (JPUSH_APP_KEY, JPUSH_MASTER_SECRET from the JPush console) goes with every deploy
make local-backup      # deploy/cloud/local/ in a password-protected 7z (keys, secrets, signing): keep it offline
make web               # the web app; the next cloud-deploy puts it at the server's address
# server-<env>.env gets FOLLOWAPP_DATA_KEY and FOLLOWAPP_VAPID_KEY on the first deploy that lacks them
```

## Shutting down, backups and the keys

**Off: `make cloud-down`**, from the build machine (tccli logged in): the DNS
records go, the VM is destroyed, billing stops. Not a shutdown inside the VM: a
stopped hourly instance may still bill (its disk at least) and infra.py would
not know. Before it, `make cloud-status` should show the last backup's revision
equal to the server's (a test server backs up within 30 s of a change).
`make cloud-up` later makes a new VM and restores that backup into it.

**What is where:**

| What | Where | Lost |
|---|---|---|
| members, devices, tickets, plans, orders, settings, statements | the encrypted backup in COS (`followapp-backup-<APPID>`, one object, earlier versions 30 days), written by the server | restored by `make cloud-up` |
| the keys and secrets: `local/` (server-<env>.env with FOLLOWAPP_SECRET, FOLLOWAPP_DATA_KEY, the admin token, the console's password, the VAPID key; backup.key; the CAM / RAM keys; jpush.env; the Android and HarmonyOS signing material; infra-<env>.json; the publish keys made by `make cloud-key`) | only on the build machine, and in the offline 7z of `make local-backup` (not in COS: the backup in COS is encrypted with backup.key) | below |

`make local-backup` writes the 7z (with 7z, or py7zr through uv when 7z is
missing); make one after every change in `local/` and keep two copies apart (a
USB drive, a second disk), the password in a password manager.

**If `local/` and its 7z are lost:**

- While the VM runs, `/etc/followapp.secrets` on it holds the server's part
  (FOLLOWAPP_SECRET, FOLLOWAPP_DATA_KEY, the admin token, the console's password,
  the VAPID key, FOLLOWAPP_BACKUP_KEY, the CAM, SMS and JPush keys) and
  `/etc/followapp.env` the other settings: read both through TAT (`tat.py ...
  'cat /etc/followapp.env /etc/followapp.secrets'`) into a new
  `local/server-<env>.env`. After `make cloud-down` they are gone with the VM.
- Made again with the accounts: the CAM keys (`make storage-up`), the SMS key
  (`make sms-up`), the JPush keys (JPush console), the HarmonyOS certificate and
  profile (AppGallery Connect), a publish key (`make cloud-key`), infra.toml.
- Not recoverable: the Android signing key (`android-release.jks` and its
  passwords; CI's copy is a GitHub secret that cannot be read back): a new key
  makes a new app that cannot update the installed one (members uninstall and
  install again). Without backup.key and FOLLOWAPP_DATA_KEY (and no VM) the
  backups in COS cannot be read; without FOLLOWAPP_SECRET members log in again.

## How the build machine reaches the VM: TAT, not SSH

The build machine's proxy (10.144.1.10:8080) inspects CONNECT tunnels and
lets only TLS through: SSH to any host, even GitHub's on port 443, gets the
proxy's own `HTTP/1.1 400 Bad Request` (2026-12-08; kario's notes from
2026-11-25 still had SSH working). So `cloud.sh` runs its commands through
TencentCloud Automation Tools: `tat.py` sends the script to the VM's agent
with `tccli tat RunCommand` (an HTTPS API call), waits for the result and
prints its output; stdin goes ahead in 24 KB chunks (TAT takes 64 KB of
base64 per command) and is checked by SHA-256. No inbound port is needed
for management, so the security group opens only 80 and 443. A machine
that reaches SSH sets `vm.access = "ssh"` and adds 22 to `vm.tcp`.

Each VM gets three names: `app.dragon-quant0.site`, the address of the
web app and of the apps built by CI since 2026-12-10 (it moves to the
production server once there is one); `test-api.dragon-quant0.site`, which
the APKs up to v0.3.0-test.5 use; and
`test-<instance id>.dragon-quant0.site`, its own, which the network test
uses. DNSPod's free plan has a TTL of 10 minutes, so after
a down and an up within that time resolvers (the build machine's proxy,
Let's Encrypt) may still give the stable name the destroyed VM's address;
the VM's own name is in nobody's cache.

## What runs on the VM

Ubuntu 24.04; `bootstrap` installs Caddy (Ubuntu's package), uv (the same
version as here, from GitHub, or streamed from this machine), the
`followapp` user and `/var/lib/followapp` (0700). `deploy` sends the code
(`followapp/`, `pyproject.toml`, `uv.lock` when it changed), runs `uv sync
--frozen`, writes the settings from `local/server-<env>.env` and the other
`local/*.env` into two files, both root's and 0600: the secrets (names with
SECRET, `_KEY`, TOKEN or PASSWORD) into `/etc/followapp.secrets`, the rest
into `/etc/followapp.env`; then the hardened systemd unit
(`deploy/followapp.service`) and the Caddyfile; restarts and waits for
`/health`. systemd reads the env file into the server's environment and hands
the secrets file over as a credential (`LoadCredential=`): a copy in
`/run/credentials/followapp.service/` that only the service can read, so the
secrets are not in the process's environment (docs/security.md).
`make cloud-rotate` gives the admin token and the console's password new
values and deploys (`ROTATE="admin console secret"` also FOLLOWAPP_SECRET,
which logs every member out); the cloud keys: docs/account-security.md. With `CLOUD_DOMAIN` Caddy gets a Let's Encrypt certificate
(TLS-ALPN-01 on 443); without, it serves the VM's address with its own CA
and the test trusts that CA. Test deployments (`FOLLOWAPP_LOG_CODES=1`) write
the verification codes for the reserved test domains (example.com, which the
network test registers with) to the log, send the others like production, and
back up every 30 s.

## Testing it yourself: up, try, down

```bash
make cloud-up          # about 5 minutes: the VM, DNS, Caddy's certificate, the server, the web app, the last backup
make cloud-test        # the network test on GitHub Actions (about 2 minutes)
make cloud-console     # the admin's console: https://app.dragon-quant0.site/console/, user admin
make cloud-admin       # the admin console at http://127.0.0.1:8765/ against the VM (needs a network that reaches it)
# phones: the APK of the latest release (it uses app.dragon-quant0.site),
# the web app at https://app.dragon-quant0.site/
make cloud-down        # the VM destroyed, its DNS records deleted
```

A down takes the VM's database with it; the encrypted backup in COS keeps
the members, their devices, tickets, plans and settings (written within the
hour before the down; `make cloud-status` shows its revision against the
server's). `make cloud-up` restores it into the new server: `infra.py
storage latest` downloads and decrypts it here, the VM posts it to
`/admin/restore`. The server keeps `FOLLOWAPP_SECRET` and
`FOLLOWAPP_DATA_KEY` (`local/server-test.env`), so the phones stay logged in
and bound, and the contact details open. The network test's throwaway
members and tickets stay in it too. Checked on 2026-12-10 with the real
backup: revision 30, 9 members, the owner's bound phone, 6 plans, 10
tickets restored into an empty server; the running server refused it (409). An up
within 10 minutes of a down may reach the old address through cached DNS
(above). The VM costs 0.11 CNY an hour while it exists.

## The network test (`make cloud-test`)

Since 2026-12-09 (about 20:30 China time) the build machine's proxy accepts
the CONNECT to any `*.dragon-quant0.site` name and then resets the TLS
handshake (`SSL_ERROR_SYSCALL` right after the ClientHello), while other
sites pass; the server answers normally from the VM itself and from the
public internet. On 2026-12-10 the reason showed: without the proxy the
company's Zscaler answers for the name with its own certificate and the page
"Not allowed to browse Newly Registered and Observed Domains". So nothing on
the company network reaches the server, `make cloud-admin` here included
(`server unreachable: EOF occurred in violation of protocol`), and an SSH
port forward does not change it; the admin uses the console the server
serves (`make cloud-console`) from another network. So `make cloud-test` runs the test on GitHub Actions
(`.github/workflows/cloud-test.yml`): `cloud.sh test` puts the server's admin
token into the repository secret `CLOUD_TEST_ADMIN_TOKEN`, dispatches the
workflow with the VM's own name, follows the run and prints the checks. The
workflow only accepts an `https://<name>.dragon-quant0.site` address. On
GitHub's machine the verification codes come from `/admin/test/code` (test
servers only, `FOLLOWAPP_LOG_CODES=1`) and the backup check takes the
server's report (`/admin/overview`); `make cloud-test-here` runs the same
test from this machine, reading the codes from the server's log through TAT
and decrypting the backup from COS with the ops key.

Like a phone on the internet; its ticket uses a real stock's name and live price,
and when it ends it removes its members, tickets and keys from the test server
(`POST /admin/test/cleanup`, also after a failure), so the members' apps do not
keep them. Demo data for trying the app and the console: `followapp-admin demo`
(docs/testing.md). 2026-12-08, `test-api.dragon-quant0.site` on an
SA2.MEDIUM2 in ap-hongkong-2, all checks passed (`CLOUD-TEST: PASS`):

| Check | Result |
|---|---|
| TLS | TLS 1.3, Let's Encrypt certificate valid 89 more days, leaf pin printed |
| HTTP → HTTPS | 308 |
| health and headers | HSTS, nosniff, no Server header |
| app port | 8800 listens on 127.0.0.1 only (checked on the VM) |
| admin token | a wrong one 401, the right one 200 |
| registration | a code for a new email (read from the server log through TAT), a second code within a minute 429, registration gives a 30-day trial |
| one phone per member | the same account on a second device: 409 `device_limit` (since 2026-12-09 a new phone replaces the old one instead, and the old token gets 401) |
| login with a code | a login code (from the log) logs the member in on the bound phone (added with code login; passed in the `make cloud-cycle` of 2026-12-08 11:31, `test-2zu6x60y.dragon-quant0.site`) |
| reseller | the same account on three devices |
| live delivery | a ticket published with a publish key reaches the member's `wss://` connection and a reseller's member-key connection; 530 ms from the publish request to both messages (dominated by this machine's proxy) |
| key scope | the publish key cannot read members; a revoked key 401 |
| latency | `/health` kept-alive through the proxy: p50 522 ms, p95 526 ms (the proxy, not the server) |
| backup | the snapshot of the test's last revision, read back from COS with the ops key and decrypted, holds the new member |

From a throwaway VM in ap-guangzhou-6 (China Telecom, Guangzhou), what a
phone in South China sees: ping 36 ms, 0 % loss; a new HTTPS connection
(DNS, TCP, TLS, request) 93 ms.

## Costs (2026-12-08, InquiryPriceRunInstances and the console)

| | |
|---|---|
| test VM SA2.MEDIUM2 (2 cores, 2 GB, 20 GB SSD), hourly | 0.11 CNY an hour, traffic out 0.67 CNY per GB |
| probe VM in Guangzhou, a few minutes | 0.05 CNY an hour |
| COS backups | about 0.12 CNY per GB a month; one object of kilobytes, its replaced versions kept 30 days |
| DNSPod free plan, TAT | free |

## Production

Not done yet: the owner buys the production VM (a yearly prepaid instance is
far cheaper than hourly) in the console; `cloud.sh` deploys it with
`CLOUD_HOST` (SSH) or `CLOUD_TRANSPORT=tat CLOUD_INSTANCE=ins-... CLOUD_REGION=...`,
and `infra.py` never destroys it (it only manages hourly, tagged VMs).
Choices to make first:

- **Region.** Hong Kong needs no ICP filing for a website on the domain and
  is 36 ms from Guangzhou. A mainland region needs the ICP filing of
  `dragon-quant0.site` (weeks). Prices of both, and Aliyun's: docs/hosting.md.
- **Mail for the codes** (`make mail-up`, 2026-12-08): `dragon-quant0.site`
  is a verified sending identity in SES ap-hongkong (SPF `v=spf1
  include:qcloudmail.com ~all`, DKIM `qcloudhk2048._domainkey`, MX, DMARC
  `p=none` in DNSPod), the sender `跟仓助手 <noreply@dragon-quant0.site>`
  exists, and the templates `followapp-register` (242164), `followapp-reset`
  (242165) and `followapp-login` (242166) were approved by SES within the
  hour. With the server's own key, `SendEmail` with the registration template
  was accepted (one mail with the code 000000 to the sender's own address,
  which has no mailbox) and every other SES action is refused
  (`ListEmailTemplates`: `UnauthorizedOperation`). `local/server-mail.env` is
  written, so every deployment from this machine sends code mails, except
  test deployments, where `FOLLOWAPP_LOG_CODES=1` logs the codes instead (the
  network test reads them there).
- **SMS codes** (`make sms-up`, 2026-12-09) go through Aliyun's 号码认证服务 ›
  短信认证, open to an individual account (Tencent Cloud SMS needs an
  enterprise-certified one: `FailedOperation.NotEnterpriseCertification`;
  docs/hosting.md). The RAM user `followapp-sms` may only call
  `dypns:SendSmsVerifyCode`; its key is in `local/server-sms.env`, which
  every deployment sends. Signature 速通互联验证码, templates 100001 / 100003.
  `make sms-test` got Aliyun's answer `isv.PRODUCT_UN_SUBSCRIPT`: the
  signed request is accepted, the account has not enabled the service yet.
- The trial, prices and contact are set in the admin console (docs/payments.md); JPush keys in `local/jpush.env`.
