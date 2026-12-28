# The server on Tencent Cloud and the network test

Chinese version: [zh/04_cloud.md](zh/04_cloud.md) (this English file is the source; both change together).

`deploy/cloud/` follows the design of kario-internal's `deploy/cloud/`: the
cloud's own CLI (tccli, logged in on the build machine with its own
credentials) does the work, a VM billed by the hour exists only while
something is tested, and a test reaches the server from outside the way
the clients do.

The Tencent Cloud operations under these tools are **kario-tcloud**'s (Python package `kario_tcloud`), a public
package (Apache-2.0) that other projects use too: CVM instances billed by the hour (a prepaid one only read, never
stopped or destroyed), DNSPod records, CAM users, policies and keys, COS with presigned URLs and STS keys scoped to
buckets, commands on the VM through TAT, the check of a backup archive, the zero check and prices. It is copied into
`deploy/cloud/kario_tcloud/` at the commit `deploy/cloud/kario-tcloud.lock` names (its URL, commit, version and the
SHA-256 of its files), so the tools, CI and the owner's PCs need no second checkout or package index;
`make test-cloud` and CI fail when the copy differs from the lock, and `make test-cloud` says in one line whether it
is kario-tcloud's main (`python3 -m kario_tcloud.vendored --latest`; behind or offline, never a failure). It is never
edited here: a change goes into
kario-tcloud, then `make cloud-kario-tcloud KARIO_TCLOUD=<a checkout of it>` copies that commit in and rewrites the
lock. What stays followapp's: `infra.py` (the environments, the names,
Lighthouse adoption, the backup bucket's users, mail, SMS, the HarmonyOS secrets), `cloud.sh` (Caddy, uv, the
service), `local_backup.py` (the 7z of `local/`) and the tests.

| File | What |
|---|---|
| `infra.toml` | settings (VM, firewall, DNS, storage); `local/infra.toml` (not in git) overrides them, e.g. the build machine's SSH proxy |
| `infra.py` | `plan` / `up` / `status` / `dns` / `down` / `zero` / `env` / `mode` of the VM; `storage plan` / `up` / `status` of the backup bucket and the CAM users |
| `infra_test.py` | infra.py against a fake tccli (`make test-cloud`) |
| `tenant_test.py` | what `cloud.sh` stages for a tenant's host, onto a stand-in host (a directory for `/`, kario-tcloud's `tenant.sh` there) and off it whole (`make test-cloud`) |
| `kario_tcloud/`, `kario-tcloud.lock` | kario-tcloud, pinned (above); `python3 -m kario_tcloud.remote run -- SCRIPT` runs a command on the VM as root through TAT or over SSH (`CLOUD_TRANSPORT`, below), with stdin |
| `cloud.sh` | `bootstrap` / `deploy` / `restore` / `test` (on GitHub Actions) / `test-here` / `admin` / `status` / `logs`; a tenant's `remove` and `site` (below) |
| `cloud_test.py` | the network test; `.github/workflows/cloud-test.yml` runs it on GitHub's machines |
| `local/` | state, keys and server secrets: mode 700, not in git, never print it |

## Commands

```bash
make cloud-plan              # dry run of the VM, its price, the DNS name
make cloud-up                # the machine: VM, firewall, app, admin and test-<id>.dragon-quant0.site (one known here: kept, resumed)
make cloud-deploy            # the server code, its secrets, the systemd unit and the Caddyfile; restart, /health
make cloud-restore           # the last backup from COS into the new server (cloud-up-auto does it; refused once it has data)
make cloud-test              # the network test on GitHub Actions, followed from here
make cloud-test-here         # the same from this machine (through its proxy)
make cloud-up-auto           # cloud-up, cloud-bootstrap, cloud-deploy, cloud-restore, cloud-test (EMPTY=1, BACKUP=FILE: below)
make cloud-admin             # the admin console on this machine, on the test VM (logs errors only; LOG=info: every request)
make cloud-console           # the console the VM serves itself (admin.dragon-quant0.site): the user, where the password is
make cloud-key KEY=joinquant # a publish key for the quant system, into local/joinquant-<env>.key (not printed)
make cloud-status            # systemd, health (the revision), the last backup's revision, memory, disk
make cloud-vm                # the VM and its DNS records (infra.py status)
make cloud-logs              # the server's journal, followed
make cloud-backup            # the server's backup to COS now, then the newest decrypted here into local/backups/ (verified)
make cloud-ssh-open          # SSH into the VM from this machine's public address only (IP=a.b.c.d: another one)
make cloud-ssh               # a shell on the VM, with infra.toml's key (passwords are refused)
make cloud-ssh-close         # port 22 closed again: the deploys go through TAT and need none
make cloud-down              # DNS records deleted, VM destroyed; refused without a backup decrypted here in the last hour (FORCE=1: without)
                             # (a tenant on another project's host: followapp off the host, never the VM; below)
make cloud-down-auto         # cloud-backup, cloud-down, cloud-zero (FORCE=1: no backup)
make cloud-pause             # the VM stopped without charging: only its disk bills; its DNS records go first
make cloud-resume            # the VM running again on a new address, the DNS records and the ssh config at it
make cloud-zero              # asked of the cloud: nothing of CLOUD_ENV bills any more
make cloud-costs             # none here: infra.py has no cost report (it says so; cloud-plan prints the price)
make cloud-adopt             # a VM made by cloud-up on another machine, known here too (found by its tag)
make cloud-cycle             # cloud-up-auto, then down without a backup and zero; down also after a failure
make cloud-storage-plan      # what storage up makes
make cloud-storage-up        # bucket (private, versioned, lifecycle), CAM users, keys, backup key
make cloud-storage-status    # versioning, when the backup was last written
make cloud-mail-plan         # what mail up does: the SES identity, DNS records, sender, templates
make cloud-mail-up           # sets them up; once SES approved the templates, writes local/server-mail.env
make cloud-mail-status
make cloud-sms-plan          # what sms up makes: the Aliyun RAM user that may only send SMS codes
make cloud-sms-up            # makes it and its key, writes local/server-sms.env
make cloud-sms-test PHONE=1xxxxxxxxxx   # one registration code to that phone with the server's key
# local/jpush.env (JPUSH_APP_KEY, JPUSH_MASTER_SECRET from the JPush console) goes with every deploy
make local-backup            # deploy/cloud/local/ and the VM's SSH key in a password-protected 7z (keys, secrets, signing): keep it offline
make local-restore           # that 7z into deploy/cloud/local/ on another machine (adds, never overwrites): the newest 7z in deploy/cloud/local/, else in ~; or LOCAL_BACKUP=file.7z
make web                     # the web app; the next cloud-deploy puts it at the server's address
# server-<env>.env gets FOLLOWAPP_DATA_KEY and FOLLOWAPP_VAPID_KEY on the first deploy that lacks them
```

`storage-*`, `mail-*` and `sms-*` are `cloud-storage-*`, `cloud-mail-*` and `cloud-sms-*` since 2026-12-26, the names
the other projects give their cloud targets; the old names still run (each says its new one first).

### The make targets

One command for every need, plus bundled commands that do the whole thing in one go; the bundles end in `-auto`.
vox, followapp, chesskid and Kario's services all deploy with kario-tcloud and give these targets the same names and
meanings; `make help` lists them in this order (the single steps, then pause and resume, then the two bundles, then
local-backup and local-restore) with these lines. A target that does not apply to a project is there too: it says
why and exits 0. A project's other cloud targets are `cloud-<thing>`.

| Target | Meaning |
|---|---|
| `cloud-plan` | what `cloud-up` would make, checked by the cloud (dry run), and its price |
| `cloud-up` | the machine only: the VM, its firewall and DNS records; one already there is kept (a paused one resumed) |
| `cloud-deploy` | this checkout's service onto the machine, then its health |
| `cloud-restore` | a backup into the service: `BACKUP=...`, or the newest; with none, called from a bundle, it says so and exits 0 |
| `cloud-test` | the running service tested from outside |
| `cloud-status` | what runs on the machine: the services, their health, memory, disk |
| `cloud-vm` | the VM itself: its state, how long it has run, its DNS records |
| `cloud-logs` | the service's journal |
| `cloud-ssh` | a shell on the VM over SSH |
| `cloud-backup` | a backup of the service's data, now, verified |
| `cloud-down` | destroys the VM and its DNS records (data buckets stay); refused without a verified backup of that VM from the last hour (`FORCE=1`: without) |
| `cloud-zero` | asked of the cloud: nothing of `CLOUD_ENV` left that bills; what is kept on purpose is listed as kept |
| `cloud-costs` | what runs and what it costs |
| `cloud-kario-tcloud` | kario-tcloud copied in at `KARIO_TCLOUD`'s commit and pinned in `kario-tcloud.lock` |
| `test-cloud` | `deploy/cloud`'s own tests, no cloud needed: a fake tccli, a stand-in tenant's host, the kario-tcloud copy against its lock, shellcheck |
| `cloud-pause` | the VM powered off, its disks kept: only they bill (a spot VM cannot: refused) |
| `cloud-resume` | the VM powered on again: a new address, its DNS records follow |
| `cloud-up-auto` | `cloud-up`, `cloud-deploy`, `cloud-restore` (the newest backup, if any), `cloud-test` |
| `cloud-down-auto` | `cloud-backup` (verified), `cloud-down`, `cloud-zero` |
| `local-backup` | this machine's cloud state (`deploy/cloud/local/`: secrets, keys, the VM's state) in one encrypted file |
| `local-restore` | that file back, on this machine or another |

`cloud-up` makes the machine and nothing else; `cloud-down` destroys and nothing else, and refuses without a verified
backup of that VM from the last hour. The bundles chain the single steps; `cloud-up-auto` calls `cloud-restore` with
`AUTO=1`, so that a new environment without any backup is said and no error. A renamed target's old name still works:
it prints "<old> is now <new>", then runs the new one.

In followapp: `cloud-up` with the VM known here (`local/infra-<env>.json`) is `infra.py resume`: a running VM is
kept, a paused one powered on. `cloud-up-auto` runs `cloud-bootstrap` (Caddy, uv, the user) between `cloud-up` and
`cloud-deploy`: a new VM needs it; `EMPTY=1` starts empty instead of restoring, `BACKUP=FILE` restores that file.
`cloud-restore` says so and exits 0 whenever there is no backup. The backup is the server's own object in COS, one
per environment: `cloud-backup` has the server write it now and decrypts the newest here into `local/backups/`
(`infra.py storage download`: that is the verification), and `cloud-down`'s guard is such a file from the last hour.
`cloud-test` runs on GitHub Actions. `cloud-costs` has nothing to run (infra.py has no cost report) and says so;
`cloud-ssh` needs `cloud-ssh-open` first. `cloud-pause` refuses a spot VM (Tencent's stop without charging is for
pay-as-you-go instances), an adopted server of one's own and a Lighthouse instance. A tenant on another project's
host (below) has no machine of its own: `cloud-up`, `cloud-pause` and `cloud-resume` refuse, `cloud-up-auto` skips
`cloud-up`, and its `cloud-down` takes followapp off the host. `storage-*`, `mail-*` and `sms-*` are
`cloud-storage-*`, `cloud-mail-*` and `cloud-sms-*`, their old names aliases.

## Shutting down, backups and the keys

**Off: `make cloud-down-auto`**, from the build machine (tccli logged in): the DNS
records go, the VM is destroyed, billing stops. Not a shutdown inside the VM: a
stopped hourly instance may still bill (its disk at least) and infra.py would
not know. It first has the server back up to COS (`make cloud-backup`: `cloud.sh backup`, `POST
/admin/backup`, then the newest decrypted here): logins and device changes bump no revision and would
otherwise go up only with the hourly backup. A failed backup stops it;
`FORCE=1` destroys the VM anyway. Then (`make cloud-down`, refused without such a backup from the last hour)
the environment's transfer bucket is
emptied (what an interrupted sealed transfer left) and `make cloud-zero`
(`infra.py zero`, Describe calls only) asks the cloud for anything of the
environment that still bills: its VMs by the tag and as down recorded them in
`local/destroyed.log`, their disks, snapshots and addresses, DNS records at
those addresses, objects in the transfer bucket; it fails while anything is
left. `make cloud-up-auto` later makes a new VM and restores that backup into it. `make cloud-pause` (only the
disk bills) and `make cloud-resume` keep the VM instead, for a few days. `make cloud-cycle` refuses while a VM of its
environment runs (its down after a failure would destroy it).

The build machine's tools need its proxy (`HTTPS_PROXY` and `HTTP_PROXY`, below):
without it `uv` cannot fetch its packages ("invalid peer certificate") and tccli
cannot reach Tencent Cloud. Set it in the shell before a `make cloud-*`.

**A copy at home: `make cloud-storage-download`** writes the newest backup with data,
decrypted (contact details stay sealed under `FOLLOWAPP_DATA_KEY`), to
`local/backups/<env>-<day>-r<revision>.json`; `make local-backup` takes it into the
offline 7z with the rest of `local/`.

**Starting again:**

| | |
|---|---|
| `make cloud-up-auto` | the newest backup with data in COS |
| `make cloud-up-auto BACKUP=deploy/cloud/local/backups/<file>.json` | that file (also `make cloud-restore BACKUP=...` into a server just up and still empty) |
| `make cloud-up-auto EMPTY=1` | an empty database: no members, tickets or settings beyond the defaults |

`EMPTY=1` downloads the newest backup first (`cloud-storage-download`), then the new
server restores its own empty snapshot (`cloud.sh start-empty`), so its backup
is one of a server emptied on purpose: a later `make cloud-up-auto` stops there and
starts empty again instead of going back to the data before (likewise after the
network test removed its data from an empty server; `followapp/server/backup.py`
`EMPTIED`). A new server's snapshot before its restore is never uploaded. The
versions before stay 30 days in COS, then expire: keep a download of what may be
wanted later (`BACKUP=` brings it back).

**The bucket** costs next to nothing: the backup is tens of kilobytes, its
versions of 30 days a few megabytes. Deleted (COS console: all versions first),
the running server's backups fail and `make cloud-up-auto` has nothing to restore:
`make cloud-storage-up` makes it again (empty, same keys), and the data comes back
only from a download (`BACKUP=`), not by itself.

**The history** is the backup's replaced versions, kept 30 days
(`noncurrent_days`): at most one version per 5 minutes with changes plus one an
hour, so its size is about the snapshot's times a few thousand. A snapshot is
gzip'd JSON, roughly 1 KB per member and 0.3 KB per ticket or audit entry
before compression: hundreds of members make tens of kilobytes, ten thousand
a few megabytes, and 30 days of versions then a few gigabytes (COS: about 0.12
CNY per GB a month). The audit trail grows the most; its routine entries (logins,
codes, devices, console sign-ins) go after 180 days, the business ones stay
(`statement_job.py` `tidy`).
**`make cloud-storage-prune`** deletes the history (after asking): only the current
version of `CLOUD_ENV`'s backup stays, once it decrypts. It deletes with
tccli, the account's own key; the server's and the ops key may not delete.

**JSON, not the SQLite file**: the snapshot is encrypted with AES-GCM, so a
damaged copy is refused at decryption rather than restored half; a restore
goes through the import (`followapp/server/store.py` `import_snapshot`), which
takes a snapshot of an older schema and refuses one sealed under another
`FOLLOWAPP_DATA_KEY`; the upload is one PUT of the whole object (a version appears complete or not at
all). A copy of the database file would be bound to the server's schema and
would carry the codes and receipts a restore drops.

## When the server breaks: rebuilding it

The VM holds nothing that is not somewhere else: a broken or deleted server is
made again in about 15 minutes, with the members' data and logins as they were.

**What survives it:**

| What | Where |
|---|---|
| members, devices (with their push registrations), tickets, plans, orders, settings, the revenue share, API keys (hashes) | the encrypted backup in COS, written within 5 minutes of a change and hourly (logins and device changes only hourly), its versions kept 30 days (`make cloud-storage-status` shows its revision); the local console's backup (`local/admin-backup-<env>/latest.json`: every change made from it, the others' at its last pull) |
| the server's secrets (FOLLOWAPP_SECRET, FOLLOWAPP_DATA_KEY, the admin token, the console's password, the VAPID key), the backup key, the cloud keys, `infra-<env>.json`, the signing keys | `deploy/cloud/local/` on the build machine and its offline 7z |
| the SSH key pair (`~/.ssh/followapp-cloud`, `.pub`) | on the build machine and in the 7z (`make local-backup`); the VM only gets a copy of the public half. The public half is the private key's: `ssh-keygen -y -f ~/.ssh/followapp-cloud > ~/.ssh/followapp-cloud.pub` makes it again, and `make cloud-up` does so by itself when it is missing. A lost private key is replaced by a new pair (`ssh-keygen -t ed25519 -N '' -f ~/.ssh/followapp-cloud`): the next VM gets the new public half; the deploys never needed it (TAT) |
| the code, the app (the APK of the GitHub release), the web app (built from the code) | the GitHub repository and its release |
| the security group, the DNS records, the bucket, the mail and SMS senders | the Tencent Cloud and Aliyun accounts; `make cloud-up` makes the group and the records again |

**The hourly VM (today's server):**

1. On the build machine, proxy set (`HTTPS_PROXY`, `HTTP_PROXY`). If that
   computer is gone too: on another one, `make local-restore` from the 7z (the
   SSH key comes back with it), then `make mobile-install web` (the web app
   deploy sends).
2. `make cloud-down FORCE=1`: the broken VM is destroyed (or found gone) and
   its DNS records removed; `FORCE=1` skips the backup a broken server cannot
   make.
3. Which backup: the newest in COS (`make cloud-storage-status`, its revision), or
   the local console's when its revision is higher (About › local backup; it
   holds changes made in the minutes before the break).
4. `make cloud-up-auto` (COS) or `make cloud-up-auto BACKUP=deploy/cloud/local/admin-backup-<env>/latest.json`
   (the local console's): a new VM in about 5 minutes with port 80 and 443
   open, the names on its address, a new Let's Encrypt certificate, the server
   with the same secrets, the web app, the download page with the newest APK,
   and the data.
5. `make cloud-test` checks it from outside; the console's password is the
   same (sign in again: sessions are not in backups).

What the members notice: their apps reconnect by themselves once the names
reach the new address (the records' TTL is 10 minutes), with the same logins
(FOLLOWAPP_SECRET), contact details (FOLLOWAPP_DATA_KEY), JPush and Web Push
(the registrations are in the backup, the VAPID key the same) and tickets,
fetching what was published meanwhile. The JoinQuant strategy's publish key
keeps working (its hash is in the backup). Lost: the changes after the
backup restored (at most a few minutes of them), the codes in flight and the
"I have seen it" receipts (not in backups).

**A server bought for a year** (Production, below): buy a new one in the
console with the same tag, `make cloud-adopt`, then `make cloud-dns
cloud-bootstrap cloud-deploy cloud-restore` (`BACKUP=` as above); end the
broken one where it was bought.

**Practise it** before it is needed, at a quiet hour: `make cloud-down-auto` (the
server backs up first) and `make cloud-up-auto` are the same rebuild, the members
offline for its 15 minutes. The restore of the real backup into an empty server
was checked on 2026-12-10 (Testing it yourself, below), the whole down and up on
2026-12-21 (Ending it all, below).

## Ending it all, keeping the data

The app, the web app and the console run on the VM alone; everything else
(the bucket, the mail and SMS senders, JPush, the domain) costs nothing or
cents while nothing runs. To stop for a while or for good, from the build
machine (proxy set, tccli logged in):

1. **`make cloud-down-auto`**: the server backs up to COS, then the DNS records go
   and the VM is destroyed; hourly billing ends. Members' apps then say the
   server is unreachable; the APK on GitHub stays downloadable but reaches
   nothing.
2. **`make cloud-storage-download`**: that backup, decrypted, in
   `local/backups/<env>-<day>-r<revision>.json` (the contact details in it
   stay sealed under `FOLLOWAPP_DATA_KEY`).
3. **`make local-backup`**: the 7z of `local/` with that file, the secrets
   (`server-<env>.env`: without `FOLLOWAPP_DATA_KEY` the backup's members
   cannot be read again, without `FOLLOWAPP_SECRET` every member logs in again),
   the backup key, the signing keys of the apps. Two copies apart, the password
   in a password manager.
4. **What is left** (each optional to remove, nothing else bills):

   | What | Costs | To remove it |
   |---|---|---|
   | COS bucket `followapp-backup-<APPID>` | cents a month | keep it (`make cloud-up-auto` restores from it); or, the 7z checked, delete every version and the bucket in the COS console |
   | the domain `dragon-quant0.site` | its yearly renewal at the registrar | let it lapse (the names, the mail sender and the console's address go with it) |
   | SES sender and templates, Aliyun SMS, JPush | per message sent: none | their consoles; their keys are in `local/` |
   | CAM users `followapp-*`, RAM user `followapp-sms` | nothing | CAM / RAM consoles (their keys stop) |
   | GitHub release with the APK | nothing | `gh release delete <tag> --cleanup-tag` |

**Coming back**: `make cloud-up-auto` makes a new VM and restores the newest backup
in the bucket; with the bucket gone, `make cloud-storage-up` first and then
`make cloud-up-auto BACKUP=deploy/cloud/local/backups/<file>.json`. On another
machine, `make local-restore` from the 7z first (A second machine, above). Wait
10 minutes after a down (the records' TTL, above); the console asks to sign in
again, the phones reconnect by themselves; a second machine runs `make cloud-adopt`
for the new VM, and `make local-backup` keeps the new `infra-<env>.json`.

**Checking that nothing bills**: `make cloud-vm` says `none`; the Tencent Cloud
console's 费用中心 › 账单 shows no `followapp-test` VM, disk or public IP after the
hour of the down. The bucket is the only line left: 0.5 MB on 2026-12-21, so the
storage rounds to nothing (a download from it costs 0.5 CNY per GB). What else the
account runs bills on its own.

**Practised 2026-12-21** on the server in use (then `cloud-down` and `cloud-up` did what `cloud-down-auto` and
`cloud-up-auto` do today): `make cloud-down` 25 seconds (the
backup of revision 18 first), `make cloud-storage-download` its file, 10 minutes for the
DNS caches, `make cloud-up` 6 minutes. Revision 18 came back with the same members,
devices, tickets, applications, plans, settings, revenue-share costs and keys (each
table compared by a digest before and after); gone, as above, the codes in flight
and the read receipts; the audit trail has one entry more (`restored`).

**Ended 2026-12-22**, the bucket too: `make cloud-down` (revision 18 backed up first),
`make cloud-storage-download`, the 7z of `local/` (checked: each of its files the same as
`local/`'s, the backup among them), then every version and delete marker of the
bucket deleted by its id and the bucket after them (a versioned bucket keeps the old
versions when an object is only deleted, and cannot be deleted while it has any;
kario-tcloud's `COS.empty()` deletes them so since, and `count()` and the zero check
count them).
kario-tcloud's zero check then found no VM, disk, snapshot, public IP, load balancer,
image, A record or bucket of followapp; the domain is paid until 2027-12-08 and renews
only by hand. Coming back: `make cloud-storage-up`, then `make cloud-up-auto
BACKUP=deploy/cloud/local/backups/test-2026-12-22-r18.json`.

## Environments (`CLOUD_ENV`)

`CLOUD_ENV` (default `test`) names a separate server with its own everything:
the VM `followapp-<env>` and its state `local/infra-<env>.json`, the secrets
`local/server-<env>.env` (its own `FOLLOWAPP_SECRET` and `FOLLOWAPP_DATA_KEY`:
one environment's backup does not restore into another), its own backup object
`backups/<env>/latest.json.gz.enc` and its names (`[dns]`, `{env}` in them). A
test deployment (any name but `prod`) logs the codes for example.com addresses
and offers `/admin/test/*` to the network test. `make cloud-up-auto CLOUD_ENV=x`
makes a second VM beside the first; the two DNS lists must not share a name
(set the second's `[dns] names` in `local/infra.toml`). Today `test` is the
environment the colleagues use. A production server bought for a year
(Production, below) is deployed with `CLOUD_ENV=prod` and `CLOUD_HOST` or the
TAT variables; its data starts empty or from a download of `test`'s
(`make cloud-storage-download`, then `cloud.sh restore FILE`, with `test`'s
`FOLLOWAPP_DATA_KEY` and `FOLLOWAPP_SECRET` copied into `server-prod.env`:
without the first the restore is refused, without the second every member
logs in again).

**What is where:**

| What | Where | Lost |
|---|---|---|
| members, devices, tickets, plans, orders, settings, statements | the encrypted backup in COS (`followapp-backup-<APPID>`, one object, earlier versions 30 days), written by the server | restored by `make cloud-up-auto` |
| the keys and secrets: `local/` (server-<env>.env with FOLLOWAPP_SECRET, FOLLOWAPP_DATA_KEY, the admin token, the console's password, the VAPID key; backup.key; the CAM / RAM keys; jpush.env; the Android and HarmonyOS signing material; infra-<env>.json; the publish keys made by `make cloud-key`; `xfer/`, this machine's sealing key and the VMs' public ones, made again by themselves when lost) | only on the build machine, and in the offline 7z of `make local-backup` (not in COS: the backup in COS is encrypted with backup.key) | below |

`make local-backup` writes the 7z (with the 7z command, offline; without it with
py7zr, which uv installs the first time, through the proxy), with a copy of
infra.toml's SSH key pair from `~/.ssh` kept in `local/ssh/` (the VM takes keys
only; `make local-restore` puts the pair back into `~/.ssh` when it is missing there); make one after every change in `local/`
and keep two copies apart (a USB drive, a second disk), the password in a password
manager.

**If `local/` and its 7z are lost:**

- While the VM runs, `/etc/followapp.secrets` on it holds the server's part
  (FOLLOWAPP_SECRET, FOLLOWAPP_DATA_KEY, the admin token, the console's password,
  the VAPID key, FOLLOWAPP_BACKUP_KEY, the CAM, SMS and JPush keys) and
  `/etc/followapp.env` the other settings: read both through TAT, sealed (`PYTHONPATH=deploy/cloud
  python3 -m kario_tcloud.remote --transport tat --instance ins-... --region ap-hongkong
  --xfer-bucket followapp-xfer-<env> --xfer-keys deploy/cloud/local/xfer run --
  'cat /etc/followapp.env /etc/followapp.secrets'`) into a new `local/server-<env>.env`. After `make cloud-down` they are gone with the VM.
- Made again with the accounts: the CAM keys (`make cloud-storage-up`), the SMS key
  (`make cloud-sms-up`), the JPush keys (JPush console), the HarmonyOS certificate and
  profile (AppGallery Connect), a publish key (`make cloud-key`), infra.toml.
- Not recoverable: the Android signing key (`android-release.jks` and its
  passwords; CI's copy is a GitHub secret that cannot be read back): a new key
  makes a new app that cannot update the installed one (members uninstall and
  install again). Without backup.key and FOLLOWAPP_DATA_KEY (and no VM) the
  backups in COS cannot be read; without FOLLOWAPP_SECRET members log in again.

## A tenant on another project's host

An environment need not have a VM of its own: it can run on a host another project keeps, beside that
project's services, as a **tenant** there, behind that host's front proxy (its Caddy, or k3s's Traefik) and
its DNS. It is configuration, not code of followapp's: kario-tcloud's tenant module (`kario_tcloud.tenant`
and the `tenant.sh` it sends to the host) does the host's side the same way for every project (chesskid
too); its README ("A tenant on another project's host") and `docs/design.md` ("Tenants") have the rules and
every key. An environment becomes a tenant in `local/infra.toml`:

```toml
[envs.shared.host]
mode = "tenant"                # "own" (the default): a VM of followapp's
front = "caddy"                # the host's Caddy; "traefik" (k3s): the API and the console only
instance = "ins-..."           # the host (TAT), in [tencent] region; or address = "user@address" (SSH)
name = "followapp.example.org" # the site's name, every page on it; its DNS is the host's
# memory_max = "320M", cpu_quota = "100%", cpu_weight = 50, min_available_mb = 768 (infra.toml's)
```

`infra.toml`'s `[service]` says what followapp runs there: the `followapp` unit and user, port 18090, `/health`,
256 MB for the server within the slice's 320 MB, Python 3.12, the env files `/etc/followapp.env` and
`/etc/followapp.secrets`, the data `/var/lib/followapp`. Then:

- `make cloud-deploy CLOUD_ENV=shared` (bootstrap included): the host is read first and nothing changes
  unless followapp may be a tenant there (its Caddy runs, the name is in nobody else's site, the port is free,
  python3 is 3.12 or newer, the host keeps 768 MB available besides the slice); the secrets are compared as
  on a VM of followapp's; the `followapp` user and its directories; uv in `/opt/followapp/bin` (its cache and
  temporary files in `/opt/followapp/.cache`: root's home and `/tmp` are the host's); the code, `uv sync`,
  the web app and the download page as usual; the env files (`FOLLOWAPP_APP_URL`, the members' address a
  reseller's guide names, is the site's first name), the unit, `followapp.slice` and a drop-in that puts the
  server in it on port 18090, on 127.0.0.1 behind Caddy (on the node's pod network address behind Traefik),
  taking a client's address from that front alone (`--forwarded-allow-ips`: 127.0.0.1, or the pod network;
  the rate limits and the audit trail see the members, not the proxy); each file checked to be followapp's,
  recorded on the host in `/etc/followapp/tenant.env`; its site, one block with what the snippets of its own Caddyfile say (no
  snippets, no global options: the host's), in the directory the host's Caddyfile imports (the import added
  when it has none), checked with the host's whole config and reloaded, never restarted; health on the host
  through its Caddy. No Caddy, sshd or firewall settings of followapp's; nothing of the host upgraded.
- `make cloud-status` (the slice's memory and CPU, the host's), `cloud-restore`, `cloud-key`, `cloud-admin`,
  `cloud-console` work as on a VM of followapp's (the scripts read the server's address on the host from
  `/etc/followapp/listen`).
- `make cloud-down CLOUD_ENV=shared`: the backup to COS (when the server has a bucket), a copy of
  `/var/lib/followapp` here (`local/backups/tenant-<env>/`, checked file by file; `FORCE=1` skips both), then
  followapp off the host by its record: its unit, slice, site (the import line too when it was the last site
  under it), files, directories and user; then the host is asked again and anything of followapp's left fails
  it. The VM, its front and its DNS stay. `make cloud-down-auto` runs `cloud-backup` before it and `cloud-zero`
  after (the transfer bucket; the host is not followapp's). `cloud-up` (which `cloud-up-auto` skips for a
  tenant), `cloud-adopt`, `cloud-pause`, `cloud-resume`, `cloud-dns`, `cloud-bandwidth` and `cloud-ssh-*` refuse
  for a tenant.
- `cloud.sh site` prints what deploy gives the front (a tenant's site, or the Caddyfile of followapp's own),
  `cloud.sh files DIR` stages the files deploy installs on the host. `tenant_test.py` (`make test-cloud`,
  CI) puts them onto a stand-in host (a directory for `/`, kario-tcloud's `tenant.sh` there, stand-ins for
  systemctl, caddy, curl) behind its Caddy and takes followapp off again: the host's Caddyfile as it was,
  nothing of followapp's left; and the files for a Traefik front.

**Tested 2026-12-26** on a spot SA2.MEDIUM2 (2 cores, 2 GB) in ap-hongkong-2 made for the test with a plain
Caddy 2.6.2 of its own (a site of its own on `host.<address>.sslip.io`), followapp and chesskid as tenants by
configuration only (a `local/infra.toml` each; followapp in its test mode with fresh secrets and no SMS, mail,
JPush or COS keys; sslip.io names, no DNS change): followapp's deploy took 2 minutes, both answered through the
one Caddy with their own Let's Encrypt certificates (`/health`, `/console/`, `/download/` with the release's
APK; HTTP 308 to HTTPS; HSTS, nosniff, no-referrer), the servers on 127.0.0.1:18080 and 18090 only, Caddy
reloaded and never restarted. Memory: `followapp.slice` 58 MB of 320 MB, `chesskid.slice` 160 MB of 384 MB after
Stockfish played, Caddy 13 MB; the host 1307 MB available of 1964 MB (1552 before the tenants). Both came off
by their records (followapp last: the import line and `/etc/caddy/sites/` it had shared with chesskid went
with it), each host check said nothing was left, and the host's state compared with its snapshot from before
(packages, users, `/etc` file by file, units, `/opt`, `/srv`, `/var/lib`, `/root`, `/tmp`, listeners) differed
only by the host's own daily jobs and the shadow tools' backup files (`/etc/passwd-` and the like) of the
users made and removed. The first round found three things the module now does: apt waits for the host's own
apt (its daily upgrade held the lock during a removal) and a failed purge keeps the record; pip and uv leave
nothing in root's home or `/tmp`; the second round, with those, left nothing. The VM was destroyed and the
zero check found nothing; about 0.04 CNY.

## How the build machine reaches the VM: TAT, not SSH

The build machine's proxy inspects CONNECT tunnels and
lets only TLS through: SSH to any host, even GitHub's on port 443, gets the
proxy's own `HTTP/1.1 400 Bad Request` (2026-12-08; kario's notes from
2026-11-25 still had SSH working). So `cloud.sh` runs its commands through
TencentCloud Automation Tools (`vm.transport = "tat"`): `kario_tcloud.remote`
sends the script to the VM's agent with `tccli tat RunCommand` (an HTTPS API
call), waits for the result and prints its output; stdin goes ahead in 24 KB
chunks (TAT takes 64 KB of base64 per command) and is checked by SHA-256. No
inbound port is needed for management, so the security group opens only 80
and 443. A machine that reaches SSH sets `vm.transport = "ssh"` (or `"auto"`:
SSH where it answers, else TAT) and adds 22 to `vm.tcp`; `CLOUD_TRANSPORT`
chooses for one run. `infra.py env` hands the choice to `cloud.sh` as
`CLOUD_TRANSPORT`, with `CLOUD_HOST`, `CLOUD_SSH_OPTS`, `CLOUD_INSTANCE` and
`CLOUD_REGION`: the names kario-tcloud's `remote` reads in every project.
`vm.access`, the old name of `vm.transport`, is still read from a
`local/infra.toml` and from the state files written before the rename.

Through TAT every command goes sealed: TAT keeps each command and the end of
its output in the account's records, and `cloud.sh` sends the server's secrets
(deploy, restore, rotate) and reads some back (`make cloud-key`, the codes in
the network test). `kario_tcloud.remote` hands each command to
`kario_tcloud.xfer` (`CLOUD_XFER_BUCKET`, `CLOUD_XFER_KEYS`, from `infra.py
env`): its stdin and stdout are encrypted for the other end, the VM's key is
made on the VM at the first command (`/var/lib/tcloud/xfer`), this machine's
is `local/xfer/local.pem`, and what is too large for a TAT command (the code,
uv) goes through the environment's transfer bucket `followapp-xfer-<env>-<APPID>`
in the VM's region (`[xfer] bucket`; private, made at the first large
transfer, each object deleted once read, a rule deletes what is left after a
day; empty it costs nothing) by presigned URLs. No secret goes in a script or
its arguments, which stay readable; without the bucket `cloud.sh` refuses
TAT (docs/05_security.md). On the VM: bash, openssl, curl, base64 and
sha256sum, which Ubuntu has.

TAT or SSH is a choice of the build machine's network, not of the server:
TAT's agent runs on CVM and Lighthouse instances alike (Tencent's public
images have it), and either answers SSH where port 22 is open. A server of
another provider has no TAT: SSH (`make cloud-adopt HOST=user@address`).

Each VM gets three names (`[dns]` in infra.toml): `app.dragon-quant0.site`,
the address of the web app, of the apps built by CI, of the API the quant
system calls and of the download page; `admin.dragon-quant0.site`, the admin
console alone (`/console/` on `app` is not found; the API is on every name, the
console's page only here and on the VM's own name); and
`test-<instance id>.dragon-quant0.site`, the VM's own, which serves everything
and which the network test and `make e2e-remote` use. `make cloud-dns` points
the names again and removes a record still at the VM under a name no longer
listed, and `make cloud-down` removes every record at the VM's address. DNSPod's free plan has a TTL of 10 minutes, so after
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
secrets are not in the process's environment (docs/05_security.md).
`make cloud-rotate` gives the admin token and the console's password new
values and deploys (`ROTATE="admin console secret"` also FOLLOWAPP_SECRET,
which logs every member out); the cloud keys: docs/06_account-security.md. With `CLOUD_DOMAIN` Caddy gets a Let's Encrypt certificate
(TLS-ALPN-01 on 443); without, it serves the VM's address with its own CA
and the test trusts that CA. Test deployments (`FOLLOWAPP_LOG_CODES=1`) write
the verification codes for the reserved test domains (example.com, which the
network test registers with) to the log and send the others like production.
The server backs up within `FOLLOWAPP_BACKUP_INTERVAL_SECONDS` (300) of a
change and hourly; the network test has it back up at once (`POST
/admin/backup`).

## Testing it yourself: up, try, down

```bash
make cloud-up-auto     # about 7 minutes: the VM, DNS, Caddy's certificate, the server, the web app, the last backup,
                       #   then the network test on GitHub Actions (about 2 minutes; make cloud-test again any time)
make cloud-console     # the admin's console: https://admin.dragon-quant0.site/console/, user admin
make cloud-admin       # the admin console at http://127.0.0.1:8765/ against the VM (needs a network that reaches it)
# phones: the APK of the latest release (it uses app.dragon-quant0.site),
# the web app at https://app.dragon-quant0.site/
make cloud-down-auto   # the backup to COS, decrypted here; the VM destroyed, its DNS records deleted; cloud-zero
```

The two consoles are the same page. The server's (`cloud-console`) is the admin's, signed in
with the console account. The one here (`cloud-admin`) uses the admin token of
`local/server-<env>.env` and adds what only that token may: the API keys tab, and the
backup on this computer. The tab lists every key made so far (publish: the quant system;
admin: everything the token does; member: a reseller's own systems, made in the reseller's
panel on either console; share: the revenue share's read-only links) with who made it, the
web console or the admin token, and the members added in the last 30 days with who added
them; it makes publish and admin keys. Neither console manages the console account: it is
one account in the server's settings, `FOLLOWAPP_CONSOLE_USER` (`admin`) and
`FOLLOWAPP_CONSOLE_PASSWORD` in `local/server-<env>.env`; there is no second one. A new
password: `make cloud-rotate ROTATE=console`, then give it to the admin. The session signed
in with the old one ends at once, so this is also how the console is taken away from
someone; then the API keys tab shows what the web console made, to revoke or delete what
is not known. A deploy writes `FOLLOWAPP_APP_URL` (the members' name), the address a
reseller's guide names, and lets SSH take keys only (docs/05_security.md, Attacks from the
internet).

A down takes the VM's database with it; the encrypted backup in COS keeps
the members, their devices, tickets, plans and settings (written within the
hour before the down; `make cloud-status` shows its revision against the
server's). `make cloud-up-auto` restores it into the new server: `infra.py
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
workflow with the VM's own name, follows the run and prints the checks, then
deletes the secret again (also when the run fails). The
workflow only accepts an `https://<name>.dragon-quant0.site` address. On
GitHub's machine the verification codes come from `/admin/test/code` (test
servers only, `FOLLOWAPP_LOG_CODES=1`) and the backup check takes the
server's report (`/admin/overview`); `make cloud-test-here` runs the same
test from this machine, reading the codes from the server's log through TAT
and decrypting the backup from COS with the ops key.

Like a phone on the internet; its ticket uses a real stock's name and live price,
and when it ends it removes its members, tickets and keys from the test server
(`POST /admin/test/cleanup`, also after a failure), so the members' apps do not
keep them. A ticket reaches every entitled member, so on a server with members
who are not the tests' (colleagues trying the app) it skips the live ticket
(`CLOUD_TEST_PUBLISH=1` publishes anyway). Its log is public: it names no member
and not the bucket (the bucket's name holds the account's APPID). Demo data for trying the app and the console: `followapp-admin demo`
(docs/10_testing.md). 2026-12-08, `test-api.dragon-quant0.site` on an
SA2.MEDIUM2 in ap-hongkong-2, all checks passed (`CLOUD-TEST: PASS`):

| Check | Result |
|---|---|
| TLS | TLS 1.3, Let's Encrypt certificate valid 89 more days, leaf pin printed |
| HTTP → HTTPS | 308 |
| health and headers | HSTS, nosniff, no Server header |
| app port | 8800 listens on 127.0.0.1 only (checked on the VM) |
| admin token | a wrong one 401, the right one 200 |
| trial application | on a server with the trial approval: the test's email applies, the admin token approves it |
| registration | a code for a new email (read from the server log through TAT), a second code within a minute 429, registration gives a 30-day trial |
| one phone per member | the same account on a second device: a new phone replaces the old one, and the old token gets 401 |
| login with a code | a login code (from the log) logs the member in on the bound phone |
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
| its outbound cap, 50 Mbps (`bandwidth_mbps`; `make cloud-bandwidth` sets it on the running VM) | nothing: billed by the GB; the 36 MB APK about 0.02 CNY a download, 6 s at the cap where the route to the mainland allows |
| probe VM in Guangzhou, a few minutes | 0.05 CNY an hour |
| COS backups | about 0.12 CNY per GB a month; one object of kilobytes, its replaced versions kept 30 days |
| DNSPod free plan, TAT | free |

## Production: a server bought for a year

**What it needs** (the test VM, 2026-12-19, a day up): the server 84 MB of
memory, Caddy 45 MB, the system and Tencent's agents the rest of 0.5 GB used
of 2 GB; load 0.00; 6 GB of 20 GB disk. One core and 1 GB would do; tens of
thousands of members would not change that much (the server holds a
connection per online member, a few kilobytes each).

**What can be bought in Hong Kong** (DescribeZoneInstanceConfigInfos,
DescribeBundles, InquirePriceCreateInstances, 2026-12-19; CNY):

| | a month | a year | traffic |
|---|---|---|---|
| CVM SA2.MEDIUM2 (2 cores, 2 GB), hourly, on all the time | about 65 (0.09 an hour) | about 790 | 0.67 per GB |
| CVM SA2.MEDIUM2, prepaid | 43.89 | 437.76 | 0.67 per GB (billed by traffic, 50 Mbps cap) |
| Lighthouse 2 cores, 2 GB, 40 GB SSD (`bundle_excl_hk_lin_med2_01`) | 38 | 456 | 512 GB a month included, 20 Mbps |

SA2.MEDIUM2 is the smallest CVM on sale in ap-hongkong-2 and -3: the only
1-core types there have 8 GB (M5.SMALL8, about 195 a month), so there is no
lower tier to step down to. Lighthouse costs about the same a year with the
traffic included (the 36 MB APK: 15 s at 20 Mbps). Either is adopted by its tag
and keeps every `make cloud-*` target (below).

**A prepaid CVM** (the way the tools know):

1. In the CVM console, buy: Hong Kong, zone ap-hongkong-2, SA2.MEDIUM2,
   Ubuntu Server 24.04 LTS, 20 GB SSD, a public IP billed by traffic with a
   50 Mbps cap, the security group `followapp` (made by `make cloud-up`: 80
   and 443 open), the tag `followapp-cloud` = `test` (the environment it
   serves: its names, secrets and backups), one year, renewal as wished. No
   login key is needed: the tools reach it through its TAT agent.
2. `make cloud-down-auto`: the hourly VM backs up and goes.
3. `make cloud-adopt`: the yearly VM, found by its tag, is known here.
4. `make cloud-dns cloud-bootstrap cloud-deploy cloud-restore`, then
   `make cloud-test`: the names point at it, the server is installed with the
   same secrets and gets the data back.

From then on `make cloud-deploy` updates it and `cloud-status`, `cloud-logs`,
`cloud-admin` work as before; `make cloud-down` leaves it and its names
alone (it destroys only hourly VMs) and `make cloud-up` keeps it as it is while it
is known (`cloud-pause` refuses it). Renewal and the end are in the console; to stop managing it here,
back it up and delete `local/infra-test.json`.

**CVM or Lighthouse.** Both are Tencent Cloud servers with a public address.
A CVM (云服务器) is the full product: any instance type, a disk and bandwidth of
one's choosing, traffic billed per GB, hourly or prepaid, its security groups,
the `cvm` API; `make cloud-up` makes hourly ones. Lighthouse (轻量应用服务器)
is a bundle bought for months or a year: CPU, memory, SSD and a monthly
traffic allowance at one price, its own simple firewall, the `lighthouse`
API, no hourly billing. For a server like this one, small and always on,
Lighthouse is the simpler bill; a CVM is what the hourly test cycles need.

**Lighthouse**: buy the bundle above with Ubuntu 24.04, open 80 and 443 in its
firewall, and give it the tag `followapp-cloud` = `test` (Tags in its console).
Then, as for a CVM: `make cloud-down-auto` (the hourly VM backs up and goes),
`make cloud-adopt` (found by its tag; reached through TAT like a CVM),
`make cloud-dns cloud-bootstrap cloud-deploy cloud-restore`, `make cloud-test`.
`cloud-down` leaves it and its names alone.

**Any other Ubuntu server** (another provider): add the build machine's SSH
key for a user with sudo, open 80 and 443, then
`make cloud-adopt HOST=ubuntu@<address>` (an IPv4 address: the DNS records
point at it) and the same targets; cloud.sh reaches it by SSH (port 22 from
where the build machine is, docs above).

Choices to make first:

- **Region.** Hong Kong needs no ICP filing for a website on the domain and
  is 36 ms from Guangzhou. A mainland region needs the ICP filing of
  `dragon-quant0.site` (weeks). Prices of both, and Aliyun's: docs/12_hosting.md.
- **Mail for the codes** (`make cloud-mail-up`, 2026-12-08): `dragon-quant0.site`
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
- **SMS codes** (`make cloud-sms-up`, 2026-12-09) go through Aliyun's 号码认证服务 ›
  短信认证, open to an individual account (Tencent Cloud SMS needs an
  enterprise-certified one: `FailedOperation.NotEnterpriseCertification`;
  docs/12_hosting.md). The RAM user `followapp-sms` may only call
  `dypns:SendSmsVerifyCode`; its key is in `local/server-sms.env`, which
  every deployment sends. Signature 速通互联验证码, templates 100001 / 100003.
  The account enabled the service; codes arrive (2026-12-18).
- The trial, prices and contact are set in the admin console (docs/03_payments.md); JPush keys in `local/jpush.env`.
