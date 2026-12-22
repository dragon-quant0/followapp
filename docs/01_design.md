# Design

The trader publishes which stocks enter the watch pool, when to follow and when to exit;
paying members get the tickets on their phones at once. This page is the map: what the parts
are, how they fit and why; the other documents have the details.

## The parts

| Part | What it is | Details |
|---|---|---|
| Server | `followapp/server/`: FastAPI and SQLite, one route module per feature over a shared context (`context.py`) and auth (`auth.py`) | docs/02_follow_app.md |
| Admin console | one web page (`followapp/admin/static/`, a module per tab, English or Chinese, drawn from one store): served by the server at `/console/` for the trader (one built-in account), and on the owner's computer by `followapp-admin web` with the admin token; also a CLI and a Python client | docs/02_follow_app.md |
| App | one Expo codebase for Android, iOS and HarmonyOS, and the same code as a web app: data and logic in `src/core`, behaviour in `src/state`, screens in `src/screens` and `src/ui`, device APIs in `src/platform` | docs/02_follow_app.md, docs/08_distribution.md |
| Quant system | `clients/followapp_joinquant.py`: a JoinQuant strategy publishes with a publish key, idempotent per day | docs/02_follow_app.md |
| Resellers | their own systems read their bands' tickets with a member key (WebSocket and HTTP); the console saves the guide they get | docs/07_reseller-api.md |
| Deployment | `deploy/`: systemd and Caddy; `deploy/cloud/`: `infra.py` (Tencent Cloud through tccli: the VM, its security group, DNS, the backup bucket, users), `cloud.sh` (bootstrap, deploy, restore over TAT), `cloud_test.py` (the network test); the Tencent Cloud operations under them: `kario_tcloud/`, kario-tcloud, a public package copied in and pinned by `kario-tcloud.lock` | docs/04_cloud.md |
| CI | `ci.yml` (tests, the web app, the browser tests), `apps.yml` (APK, iOS build, HarmonyOS HAP, releases), `cloud-test.yml` | docs/09_ci.md, docs/10_testing.md |

## How a ticket travels

The trader (the console) or the quant system (a publish key) publishes a ticket for one or more
capital bands; each band is a portfolio of its own, its positions replayed from its tickets.
The server stores it, sends it over the WebSocket to the apps on screen and to resellers' keys,
and pushes it (JPush on Android and iOS, Web Push in browsers) to the members' other bound
devices. A ticket is never lost to a member: the app fetches what it missed after every
reconnect. docs/02_follow_app.md, docs/11_delivery.md.

## Decisions

- **Members pay the trader directly, not in the app.** A member files an order stating the
  amount it paid; the console confirms or rejects it and cannot change the amount. Payments
  record the plan, the partner and its commission at the time paid. docs/03_payments.md.
- **The revenue share is open to the people who share it.** Splits and running costs only
  apply from the month they are added; costs come out of the revenue first (a prepaid year
  recovered over as many months as it takes); each sharer reads the same report through a
  read-only link. docs/03_payments.md.
- **One phone per member.** A login binds the device; a new phone replaces the old one a few
  times a month; resellers have any number of devices and one key. docs/05_security.md.
- **Accounts by phone or email**, codes by Aliyun SMS and Tencent SES mail, trials approved by
  the trader. docs/02_follow_app.md, docs/12_hosting.md.
- **Two consoles, one page.** The trader's needs no terminal; the owner's (local, admin token)
  adds what must not depend on a browser session: snapshots, restores, publish and admin keys,
  the review of what the web console made, the local backup. docs/04_cloud.md, docs/05_security.md.
- **Backups everywhere.** The server writes an encrypted backup to COS after changes; the local
  console mirrors every change; each database has an identity, so a reset is told from data
  lost; `deploy/cloud/local/` (the keys and secrets) and the SSH key go into an offline 7z.
  So the server holds nothing of its own: a broken one is rebuilt in about 15 minutes, the
  members' logins and data as they were (docs/04_cloud.md, When the server breaks).
- **Secrets stay off the repository**, which is public: they live in `deploy/cloud/local/` and,
  on the server, in a systemd credential. SSH takes keys only and its port stays closed (TAT
  runs the deploys). docs/05_security.md, docs/06_account-security.md.
- **Versions.** The app stays at 1.0.0 and the database schema at 1 until the app is shared;
  after that `make version` and database migrations. docs/09_ci.md.
- **Compliance.** Buy and sell timing for money needs the CSRC's licence; the project has none
  (README).
