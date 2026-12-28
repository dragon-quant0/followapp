# Security: transport, accounts, keys, storage

Chinese version: [zh/05_security.md](zh/05_security.md) (this English file is the source; both change together).

What is implemented and checked (tests, and the network test of
docs/04_cloud.md), and what is not.

## Transport between the phones and the server

- **TLS only.** Caddy terminates HTTPS with a Let's Encrypt certificate
  (TLS 1.2 and 1.3; the network test saw TLS 1.3), redirects HTTP to HTTPS
  (308) and sends HSTS (`max-age=31536000`), `X-Content-Type-Options:
  nosniff`, `Referrer-Policy: no-referrer`, no `Server` header, and refuses
  request bodies over 10 MB before they reach the server. The app
  server listens on 127.0.0.1:8800 only; the security group opens 80 and
  443 (and 22 only for `vm.transport = "ssh"`).
- **The app trusts only the expected CAs** (`mobile/plugins/withNetworkSecurity.js`):

  | Platform | What the app enforces |
  |---|---|
  | Android | `network_security_config.xml`: the server names in `FOLLOW_SERVERS` must chain to one of the pinned CA keys until `FOLLOW_PIN_EXPIRATION` (default 2028-12-31, after which Android stops enforcing them so a never-updated app keeps working); user-installed CAs are not trusted; plain HTTP is refused except to `http://` servers in the list (development) |
  | iOS 14+ | `NSPinnedDomains` with the same CA keys (`NSPinnedCAIdentities`); `NSAllowsArbitraryLoads` off; exceptions only for `http://` servers in the list |
  | HarmonyOS | `network_config.json`: no user-installed CA is trusted (`trust-global-user-ca`, `trust-current-user-ca` false); plain HTTP refused except to `http://` servers in the list. No pin-set: HarmonyOS matches pins against the server's own key, and Caddy makes a new key at every renewal (about every 60 days), so a pinned app would stop working |

  The pins are the SPKI SHA-256 of Let's Encrypt's roots, read from
  letsencrypt.org on 2026-12-08; the test server's chain (leaf ← YE2 ← Root
  YE ← ISRG Root X2 ← ISRG Root X1) contains them:

  | CA | SPKI SHA-256 (base64) |
  |---|---|
  | ISRG Root X1 | `C5+lpZ7tcVwmwQIMcRtPbsQtWLABXhQzejna0wHFr8M=` |
  | ISRG Root X2 | `diGVwiVYbubAI3RW4hB9xU8e/CH2GnkuvVFZE8zmgzI=` |
  | ISRG Root YE | `sCkq5UWXjg+7mKu9lMhhYF5bGLsy7VI/UNW3tccdR7w=` |
  | ISRG Root YR | `fk6IOKit1ild5647BH06ujSIq5XbCgqlbYl6ANhhi88=` |

  Pinning CAs rather than the server's key survives renewals; it fails only
  if the server moves to another CA, which then needs an app release with
  new `FOLLOW_PINS` first. `cloud_test.py` prints the server's leaf pin and
  `openssl s_client -showcerts` shows the chain.

  What this stops: reading or changing the traffic with a proxy and a
  user-installed CA (Charles, mitmproxy), and a certificate from a CA that
  is not Let's Encrypt. What it does not stop: a rooted or jailbroken phone
  whose app is hooked, or a copied token used from another place until it
  is revoked (below). Sensitive data is not encrypted a second time in the
  app layer; the signals reach every paying member anyway.
- **The WebSocket** is `wss://` on the same origin and certificate.
- **The web app** (iPhone home screen, browsers) is served by Caddy from
  the same origin as the API, with a Content-Security-Policy that allows
  only its own scripts, workers and connections (no third-party script, no
  framing). There is no pinning in a browser; it trusts the system's CAs.
  Its token lives in the browser's localStorage for the origin (a page has
  no keystore), the device id is per browser and binds like a phone, and it
  has no fingerprint login.
- **Web Push** (`followapp/server/webpush.py`): the server signs with its
  VAPID key (`FOLLOWAPP_VAPID_KEY`, never changed once browsers subscribed)
  and encrypts every message for the subscribing browser (RFC 8291), so
  Apple's or another push service carries it unread. A subscription is
  accepted only for the push services' own HTTPS hosts (Apple, Google,
  Mozilla, Microsoft): a member cannot make the server send requests to
  another address.

## Accounts and sessions

- Passwords: scrypt (N=2^14, r=8, p=1, 16-byte salt). A changed or reset
  password logs the account out everywhere (`token_version`).
- Tokens: HMAC-SHA256 over the user id, the token version, the device id and
  the issue time, valid `FOLLOWAPP_TOKEN_TTL_DAYS` (30). A token works only
  while its device is bound to the account: unbinding a device in the admin
  console (or lowering the device limit, which keeps the most recently used
  devices) logs that device out on its next request.
- Login keys (fingerprint login): 32 random bytes per device, stored on the
  server as HMAC-SHA256 under `FOLLOWAPP_SECRET` over the user, the device,
  the token version and the key. The app keeps the key in the secure store
  and uses it only after the phone's fingerprint or face check. It works
  only on its device while that device is bound; a password reset (new
  token version), unbinding the device, a new key or `DELETE
  /api/login-key` ends it, and failed tries count towards the lockout.
- One phone per member: every tier but `reseller` binds one device. A login
  on a new device takes the place of the least recently used one, at most
  the console's "phone changes / 30 days" times (default 3), counted from
  the audit trail's `device_replaced` entries; after that it is refused (409
  `device_limit`) until the trader unbinds. The replaced device's token, push
  registration, Web Push subscription and login key go with its binding, and
  its live connection ends at its next ping (the server checks the token,
  the binding and the entitlement again every 25 s); a client that sends no
  ping for 90 s is disconnected (4408), so none keeps the tickets by staying
  silent. A device id is no secret (the web app keeps it in the browser), so
  each login gives the binding a new random secret that its token carries
  (`devices.session`): a later login on the same device id, also from a
  browser that copied it, ends the token before. One login per binding.
- Login: five wrong passwords lock the account for 15 minutes, and 30 from one
  IP (any accounts) lock that IP as long; an unknown account is checked against a
  dummy hash, so the answer takes as long either way. A new password (registration,
  reset) has at least 8 characters.
- Verification codes (registration, login without the password, password reset): six digits from
  `secrets.randbelow`, stored as HMAC-SHA256 under `FOLLOWAPP_SECRET`,
  valid 10 minutes, burnt after five wrong tries, one per minute and ten a
  day per account, 60 an hour per IP, counted before the answer says whether
  the account exists; 100 registrations a day per IP, counting only those
  that went through (colleagues behind one office address); a registration
  checks the code before the account, so it tells nothing about who exists;
  one trial per device id. A reset for an unknown account answers like a
  known one and sends nothing. With the trial approval (on by default) a
  registration code goes only to an account whose application the admin
  approved: applying sends nothing (20 applications a day per address), so
  codes go only to members and approved applicants, and bots cannot spend
  them on strangers' numbers. All accounts together get at most 100 SMS
  and 500 email codes a day (`FOLLOWAPP_CODE_SMS_DAILY_CAP`,
  `FOLLOWAPP_CODE_EMAIL_DAILY_CAP`, China days; a reset for an unknown
  account counts nothing): what bots sending to many numbers from many
  addresses can cost; then 429 `codes_exhausted` and a warning in the log.
  The console's status line shows the day's count (red from 80 %).
- Blacklist and passwords: a phone number or email on the admin's
  blacklist gets no application, registration code or registration (403
  `blocked`); a member on it is disabled, its tokens and login keys end
  (token version), its pending order is rejected, and the entries stay
  when the member is deleted. The admin sets no member's password: an
  account the admin opens has none (no password login) until its member
  registers with a code to that phone or email, which proves it is theirs;
  a blacklisted or disabled one cannot.
- Logs: uvicorn logs each live connection's URL, which carries the token
  (`/ws?token=`); the server replaces the token with `…` before it reaches
  the journal (`followapp/server/main.py`).
- `/api/me` returns only what a member may see; the admin's notes, the
  address and the referral stay in `/admin/users`.
- All admin writes, logins, failed logins, bindings, replaced and refused
  devices, code sends, orders, settings and key changes go to the audit trail
  with time and IP (the payment QR code as `<image>`, contact details masked).
- `/admin/test/code` (the last verification code sent, for the network test)
  exists only on a server whose codes go to the log (`FOLLOWAPP_LOG_CODES=1`,
  test deployments) and needs the admin token.

## The admin console on the server

For an admin without a terminal the server serves the console itself at
`/console/` (`followapp/server/routes/console.py`, `console.py`), with one
built-in account: `FOLLOWAPP_CONSOLE_USER` (`admin`) and
`FOLLOWAPP_CONSOLE_PASSWORD` (at least 12 characters; `cloud.sh deploy`
makes 16 random ones once, in `server-<env>.env`). Without the password there
is no console (404).

- **One session at a time**: a sign-in replaces the session before it, whose
  browser gets 401 `console_replaced` on its next request and shows "signed in
  somewhere else at …"; the new sign-in is told where the ended one came from.
  The session ends after `FOLLOWAPP_CONSOLE_IDLE_HOURS` (12) without a request,
  on sign-out, and at once when the account's user or password changes (`make
  cloud-rotate ROTATE=console`: it keeps an HMAC of the account with
  `FOLLOWAPP_SECRET`, compared with the account the server runs with). It is kept as the SHA-256 of a random 32-byte token in the
  database's `meta` table: not in snapshots or backups, kept across restarts.
- **The cookie**: `followapp_console`, `HttpOnly`, `Secure`, `SameSite=Strict`,
  `Path=/admin`. It only counts on a request that also carries the header
  `X-Followapp-Console`, which another site's page can neither add (the server
  answers no CORS) nor make the browser send with the cookie (SameSite).
- **Wrong passwords**: five from one IP in 15 minutes lock that IP for 15
  minutes (429 `console_locked`); every sign-in, failure and sign-out is in the
  audit trail with the IP (actor `console`; a failure records whether the user
  was right, not what was typed). A session ends after
  `FOLLOWAPP_CONSOLE_IDLE_HOURS` without a request and 7 days after its login
  however busy.
- **What it may**: everything the admin token may through `/admin/*` except
  snapshot, restore, API keys (a key outlives the session: a stolen session
  must not mint one; the exceptions are the revenue share's read-only links, keys
  of scope `share` that read only that report, and a reseller's keys, of scope
  `member`, made in the reseller's panel, which read only what a member reads and
  stop when it is no longer an entitled reseller: a stolen session could make any
  member a lifetime reseller anyway), setting a member's password (the
  member sets it in the app) and the network test's codes (`auth.root`: the admin
  token or an admin key only). On a test server it may remove the network test's and
  the demo data (`/admin/test/cleanup`, for the end-to-end tests, docs/10_testing.md). The page's Content-Security-Policy allows only the
  server's own scripts and no framing.
- It shares its origin with the web app (`app.dragon-quant0.site`): a script
  injected into the web app could act with the console's cookie while the
  admin is signed in on that browser. The web app runs no third-party code and
  its own CSP allows only its own scripts; a production server can give the
  console its own name.

## API keys

`/admin/keys` makes keys of the scopes below (the console's Revenue share tab
those of scope `share`, its read-only links; a reseller's panel those of scope
`member`, `/admin/users/{id}/keys`); the key is shown once, the
server keeps its SHA-256 (in snapshots too) and when it was last used:

| Scope | For | May |
|---|---|---|
| `publish` | the quant system | publish and retract tickets, read tickets, positions, acks, the virtual statements, stock search and quotes; nothing about members; not the pause switch of its strategy |
| `member` | a reseller's own systems (the user must be a `reseller`) | the member API (`/api/signals`, `/api/watch`, `/api/positions`, `/api/quotes`, `/ws`) without a device, for the capital bands chosen when it is made; one live key a reseller (a new one revokes the one before); stops working when the user is no longer a reseller or is disabled |
| `share` | a person who shares the revenue (docs/03_payments.md) | `GET /api/share/report` alone: a month's revenue share, members by number and masked account |
| `admin` | automation that needs everything | what the admin token may |

Revoking a key (`followapp-admin keys revoke ID`, the web console) takes
effect on the next request. The audit trail names the key that published a
ticket (`key:1 quant`).

## Storage

- **The database** is SQLite (WAL) at `/var/lib/followapp/followapp.db` on
  the VM's cloud disk, in a directory only the `followapp` service user can
  read (0700; `UMask=0077`; the systemd unit has `ProtectSystem=strict`,
  `ProtectHome`, `PrivateTmp`, `NoNewPrivileges`, no capabilities, the
  `@system-service` system calls, IPv4 / IPv6 / Unix sockets only and the
  kernel, clock, namespaces and other processes out of reach). Enough for thousands of
  members; TencentDB would cost from about 100 CNY a month and add little at
  this size. What it holds: members (phone or email, name, tier, expiry,
  device limit, address, notes), their bound devices, payments, partners,
  tickets and receipts, the members' picks, the last 12 monthly statements,
  API keys and the audit trail (its routine entries, logins, codes, devices and
  console sign-ins, for 180 days; the business ones for good). Secrets only as hashes: passwords (scrypt),
  verification codes and login keys (HMAC-SHA256 under `FOLLOWAPP_SECRET`),
  API keys (SHA-256); tokens are not stored at all.
- **Contact details encrypted** (`followapp/server/fields.py`): members'
  phone numbers, emails and addresses and the partners' contacts are
  AES-256-GCM ciphertext under `FOLLOWAPP_DATA_KEY` (its own random 32
  bytes, not the token secret), a random nonce per value and the column as
  associated data. Login and uniqueness use an HMAC-SHA256 index of the
  normalized phone or email; verification codes are kept by an index of the
  account. The audit trail masks them (`138****0001`, `w***@example.com`),
  and so do the server's logs. The admin console and the members' own
  `/api/me` get them decrypted through the API. SQLite runs with
  `secure_delete`, so a copy of the database file, of its snapshot on disk or
  of a decrypted backup shows no contact detail. A restore needs the same
  `FOLLOWAPP_DATA_KEY`, and a snapshot with a contact detail in plain text is
  refused too.
- **Off-server backups**: the server encrypts every snapshot itself
  (AES-256-GCM over gzip, `FOLLOWAPP_BACKUP_KEY`, a random 32-byte key) and
  puts it in the private COS bucket `followapp-backup-<APPID>` in
  ap-guangzhou, another region than the server, after a change (at most
  once per `FOLLOWAPP_BACKUP_INTERVAL_SECONDS`) and hourly, as one object per
  environment, `backups/<env>/latest.json.gz.enc` (`FOLLOWAPP_ENV`, cloud.sh's
  `CLOUD_ENV`; `backups/latest.json.gz.enc` for a server run outside cloud.sh).
  The bucket only holds ciphertext; it is
  versioned, and each upload's replaced version is kept 30 days (the
  current one never expires: it is the only copy). The server's CAM user
  may only add objects under `backups/`: a stolen server can neither read
  nor delete a version, and what it writes over the backup leaves the
  versions before it for 30 days.
- **Restore**: download the backup, or an earlier version of it (the COS
  console's version list, `tccli cos`, or the `followapp-ops` key),
  `followapp-admin backup-decrypt FILE >
  snapshot.json`, then `followapp-admin restore --snapshot snapshot.json`
  on a new server started with the same `FOLLOWAPP_SECRET`.
- **Keys to keep offline**: `deploy/cloud/local/backup.key` (without it no
  backup can be read), `server-<env>.env` (`FOLLOWAPP_SECRET`, the admin
  token, `FOLLOWAPP_DATA_KEY` without which no contact detail can be read,
  `FOLLOWAPP_VAPID_KEY`, the console's password), the publish keys of
  `make cloud-key` (`<name>-<env>.key`), `android-release.jks` with `android-release.env` (without them no
  APK updates an installed one), `harmony-release.p12` with `.env`, `.cer`
  and `.p7b`. They are in the git-ignored `deploy/cloud/local/` (mode 600) on
  the build machine only; `make local-backup` puts the whole folder into a
  password-protected 7z for a USB drive or a second disk. The CAM / RAM keys
  and the VM state in it can be made again; what can be recovered when the
  folder and its 7z are lost, and what cannot (the Android signing key):
  docs/04_cloud.md › Shutting down, backups and the keys.
- **The admin console's mirror** (`~/.followapp/backup/` on the trader's PC)
  holds unencrypted snapshots: password hashes, devices, payments, orders and
  tickets in the clear, contact details sealed under `FOLLOWAPP_DATA_KEY`.
  Keep that PC and its disk encrypted.

## The server's secrets

- **Where**: `/etc/followapp.secrets` (root, 0600) holds the token secret,
  `FOLLOWAPP_DATA_KEY`, the admin token, the console's password, the VAPID
  key, the backup key and the CAM, RAM and JPush keys; `/etc/followapp.env`
  (root, 0600) the other settings. `cloud.sh deploy` splits them by name
  (SECRET, `_KEY`, TOKEN, PASSWORD). systemd hands the secrets file to the
  service as a credential (`LoadCredential=secrets:/etc/followapp.secrets`):
  the server reads it from `$CREDENTIALS_DIRECTORY` (`followapp/server/config.py`),
  so the secrets are not in its environment, where its other processes and
  any child could read them (`/proc/<pid>/environ`). Without a credential (a
  local run) the environment alone counts.
- **Who can read them**: root on the VM, and the service. The service runs
  as the unprivileged `followapp` user under the systemd hardening above; the
  security group opens only 80 and 443, there is no SSH, and the server
  listens on 127.0.0.1 behind Caddy. Root comes through TAT, that is through
  the Tencent Cloud account: whoever can sign in to it, or holds the build
  machine's tccli key, can run commands on the VM. A process that runs as
  root, or the server itself compromised, reads the secrets wherever they
  are (it must have them to work); spreading them over files or a KMS would
  not change that, so the account is what to protect (docs/06_account-security.md).
  TAT keeps every command's content and the end of its output in the
  account's invocation history, readable by whoever may read that history,
  and a plain stdin travels inside the commands. So through TAT every `cloud.sh` command goes sealed
  (`kario_tcloud.xfer`, through `kario_tcloud.remote` with `CLOUD_XFER_BUCKET`):
  its stdin (the secrets file at each deploy, a decrypted backup at a restore)
  and its stdout (a publish key the server makes, the codes the network test
  reads from the log) are encrypted for the other end with a fresh AES-256 key
  wrapped with that end's RSA key; the VM's key is made on the VM and never
  leaves it, this machine's is `local/xfer/local.pem`. What is too large for a
  command goes through the environment's transfer bucket
  (`followapp-xfer-<env>-<APPID>`: private, each object deleted once read, a
  rule deletes what is left after a day) by presigned URLs, which open one
  object for an hour. The history then holds the scripts (no secret is ever
  in a script or its arguments), the sealed blobs and the URLs. Without
  `CLOUD_XFER_BUCKET` `cloud.sh` refuses TAT rather than send anything plain.
- **What a leak allows**: the token secret, the admin token and the
  console's password: acting as any member or as the admin; the data key:
  reading the contact details (also readable from the database by the same
  attacker); the JPush Master Secret and the VAPID key: notifications to the
  members; the CAM and RAM keys: sending mail and SMS on the account's bill
  and adding objects to the backup bucket (not reading or deleting them).
  The account's own key, the Android signing key and the HarmonyOS
  certificate are never on the server.
- **Rotation**: `make cloud-rotate` (the admin token and the console's
  password; `ROTATE="admin console secret"` also the token secret, which logs
  every member out and ends fingerprint login), deployed at once. The data
  key and the VAPID key do not rotate this way (the stored contact details
  and the browsers' subscriptions depend on them). The cloud keys, the SMS
  key and the JPush Master Secret: docs/06_account-security.md.

## Attacks from the internet

Once the address is public the server gets scanned and may be flooded. What
protects it (checked 2026-12-21):

- **Tencent Cloud, free and on**: DDoS basic protection (DDoS 基础防护) cleans
  network-level floods (SYN, UDP) up to 2 Gbps for a CVM, Hong Kong included;
  above that Tencent blackholes the address for 2 hours (up to 24). It does
  nothing against floods of ordinary HTTPS requests (CC). Host security basic
  (主机安全基础版, the YunJing agent the image runs) reports abnormal logins and
  brute force on SSH and pushes urgent vulnerabilities; blocking comes with the
  paid editions (80 a month).
- **The server**: open to the internet are 80 and 443 only (Caddy); the app's
  port 8800 and Caddy's admin port listen on localhost. SSH takes keys only:
  every deploy writes `/etc/ssh/sshd_config.d/00-followapp.conf`
  (no passwords, root with a key only), since the image allows passwords and
  bots tried them 81 times in the week before; with `transport = "tat"` the
  security group needs no port 22 at all (the build machine uses TAT), so it is
  closed: `make cloud-ssh-open` lets in this machine's address alone for a look,
  `make cloud-ssh` logs in with the key, `make cloud-ssh-close` closes it again.
  Ubuntu's unattended upgrades are on; the service runs with systemd's sandbox
  (above).
- **The app**: logins lock after 5 failures, the console's per address; codes
  have a cooldown and caps per account, per address and per day;
  applications 20 a day per address; no CORS; a request body is 10 MB at most;
  a WebSocket silent for 90 s is closed. What is not there is a general cap on
  requests per address: members share addresses behind their carriers' NAT, so
  one would hit them first. A client's address is its own only through the
  front proxy: the server takes `X-Forwarded-For` from that proxy alone
  (`--forwarded-allow-ips`: 127.0.0.1 for Caddy on the same machine, the pod
  network behind a host's k3s Traefik, docs/04_cloud.md), anyone else's header
  is ignored.
- **If floods come** (or before going wide): EdgeOne in front of the server
  (免费版, a limited beta, or 个人版 29.9 a month) adds adaptive CC limits, a
  basic WAF and blocking by address or region, and hides the server's address
  (the security group then lets in EdgeOne's ranges only). Its edge presents
  its own certificate: the app pins Let's Encrypt's roots, so either the edge
  serves a Let's Encrypt certificate or a release with the new pins goes out
  first. DDoS 高防 starts at thousands a month.

## Cloud credentials

The build machine's tccli runs with the account's own key; nothing in this
repository reads it, and no server gets it. The server gets the key of the
CAM user `followapp-server` (no console login): `cos:PutObject` on
`backups/*`, `ses:SendEmail`, `sms:SendSms`. The owner's tools use
`followapp-ops`: the bucket's versioning and lifecycle, listing and reading
backups, no delete. `deploy/cloud/infra.py storage up` makes both (docs/04_cloud.md).
SMS codes go through Aliyun with the key of the RAM user `followapp-sms`
(no console login), whose only permission is `dypns:SendSmsVerifyCode`;
the build machine's aliyun CLI is logged in as the owner, `infra.py sms up`
makes the user.

## Not done yet

- Operator accounts: the local web console uses the one admin token (on the
  trader's PC, never in a browser), the console on the server one built-in
  account; no accounts per person, no second factor, no password change in
  the console (the owner changes `FOLLOWAPP_CONSOLE_PASSWORD` and deploys).
- Device attestation (Play Integrity, App Attest, HarmonyOS Device
  Certification) and request signing with a key in the phone's keystore.
- A human check (a captcha) before a code is sent: the daily caps bound what
  bots cost, but once they are reached nobody gets a code until the next day.
  Aliyun's and Tencent's captchas are paid services.
