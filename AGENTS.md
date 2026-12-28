# AGENTS.md — working in followapp

For the owner and for AI assistants. Read this, then README.md, then the
document of the part you change (docs/).

## Rules

- **Language**: code, comments, docs, logs and commit messages in English.
  Text that customers or the trader read is Chinese on purpose (the app's
  `mobile/src/core/i18n.ts`, tier labels in `followapp/memberships.py`, mail
  subjects); keep a short English comment next to
  such literals when the reason is not obvious. DNSPod's line name `默认`
  must be sent as is.
- **Comments** say what the code cannot: a constraint, a reason, an outside
  rule. Not what the next line does.
- **Separation of concerns** (the owner's rule): on every end, design, data
  and behaviour live apart, and each feature in its own module.
  - Server: domain rules without I/O in `followapp/` (`memberships.py`,
    `positions.py`, `statements.py`); storage in `server/store.py`; one route
    module per feature in `server/routes/`, sharing only `server/context.py`
    and `server/auth.py`; `server/api.py` only assembles them.
  - App: data and pure logic in `mobile/src/core/` (types, API client,
    calculations; unit-tested), behaviour in `mobile/src/state/` (one hook
    per feature: session, signals, picks, statements, navigation, push),
    design in `mobile/src/screens/` and `mobile/src/ui/` (display what they
    are given, report taps through callbacks), device APIs in
    `mobile/src/platform/`, native code of our own in `mobile/modules/`
    (local Expo modules); `App.tsx` only wires them.
  - Admin console: `followapp/admin/static/index.html` is still one file
    with every tab (not split yet).
  A new feature gets its own module on each end instead of growing an
  existing one.
- **Secrets never in the repo** (it is public): `.env`, `deploy/cloud/local/`
  (VM state, CAM keys, the backup key, server secrets, the Android release
  key) and generated native projects (`mobile/android`, `mobile/ios`,
  `mobile/harmony`) are git-ignored. CI secrets are GitHub Actions secrets
  (docs/09_ci.md). Huawei's tools are not redistributed here.
- **Wire format**: a field changed in `followapp/schemas.py` changes in
  `mobile/src/core/types.ts`.
- **Database**: `followapp/server/store.py` `SCHEMA_VERSION`; a change to a
  deployed schema needs a `MIGRATIONS` entry, and snapshots must restore.
- **Tests before a commit**: `make test` (or the part you touched:
  `make test-server`, `test-mobile`, `test-cloud`), and `make e2e` when the
  console or the app's screens change (docs/10_testing.md). A rule's number (a
  limit, a default) is a named constant defined once, not a literal where it is
  used: the server's in its domain module, the app's in
  `mobile/src/core/constants.ts`. A change
  to the app's native setup: `npm run prebuild:android`, `prebuild:ios` and
  `prebuild:harmony` in `mobile/` still work, and the apps workflow passes.
- **Docs follow the code**: a changed endpoint, setting or tier changes
  docs/02_follow_app.md; security-relevant changes docs/05_security.md; cloud
  changes docs/04_cloud.md. Mark what is not done as "not implemented yet".
  Documents are numbered by how much they are needed (`01_design.md` first; a
  new one takes its place in the order). Every document has a Chinese companion
  in `docs/zh/` (same file name); the
  English file is the source, both change together.
- **Commits**: author `com0do <24559099+com0do@users.noreply.github.com>`.
  Until the owner starts maintaining the repository, the history stays one
  commit with a one-line message: amend it (`git commit --amend`) and push
  with `git push --force-with-lease`. What a change means for the design goes
  into the docs (docs/01_design.md is the map), not into the commit message.

## Cloud and money

- Ask before anything that costs money or changes the Tencent Cloud or
  Aliyun account beyond `make cloud-up` / `cloud-down` (and their `-auto`
  bundles, `cloud-pause` / `cloud-resume`) of the hourly test VM. `make cloud-cycle` always destroys what it made. `infra.py` only destroys VMs it
  made (tagged `followapp-cloud=<env>`) and billed by the hour; it never
  touches a prepaid production VM.
- The build machine reaches VMs through TAT (its proxy blocks SSH,
  docs/04_cloud.md). Never print the contents of `deploy/cloud/local/`.
- The build machine reaches nothing on `dragon-quant0.site`: the company's
  Zscaler blocks the domain (docs/04_cloud.md). A test that needs the server
  from outside, a browser or a phone runs on the owner's Honor PC (Linux):
  push the task to a branch `test/key/<id>` (`README.md` in Chinese and a
  script: an orphan branch, or main plus `test-task/` when it runs the
  repository's tests, e.g. `make e2e-remote`); the owner runs it there and
  pushes `result.md` / `result.json` (and screenshots) to `test/result/<id>`.
  The repository is public: no password, cookie, token or IP address in a
  task or a result.
- No server gets an account's own key: the server uses the CAM user
  `followapp-server` (add backups, send mail) and the Aliyun RAM user
  `followapp-sms` (send SMS codes).

## Where things are

| Need | Where |
|---|---|
| a tier or its defaults | `followapp/memberships.py`; prices, terms and the trial at run time: `followapp/plans.py`, `routes/admin_billing.py` |
| plans, orders, payment (docs/03_payments.md) | `followapp/plans.py`, `routes/plans.py`, `routes/admin_billing.py`, `admin/static/js/plans.js`, `js/orders.js`, `mobile/src/screens/PlansScreen.tsx`, `src/state/usePlans.ts` |
| the K-line chart | `followapp/server/market.py` (`daily_bars`), `routes/charts.py`, `mobile/src/core/chart.ts`, `src/ui/KLineChart.tsx`, `src/screens/ChartScreen.tsx` |
| revenue share (收益分成: splits from a month on, a month's report, read-only links) | `followapp/shares.py`, `routes/shares.py`, `store.py` (`share_splits`, `payments.commission`), `admin/static/js/shares.js`, `js/sharereport.js`, `share.html` + `js/share.js` (the read-only page), `tests/test_shares.py`, docs/03_payments.md |
| revenue report, seats per tier | `followapp/reports.py`, `routes/admin_reports.py`, `admin/static/js/reports.js`; `followapp/plans.py` (`tier_seats`), `context.py` (`seats`, `sold_out`, `provisional`) |
| the quant system publishing (JoinQuant) | `clients/followapp_joinquant.py` (standalone, standard library), `tests/test_joinquant.py`; the key: `make cloud-key`; the pause switch: `followapp/server/routes/strategies.py`, `admin/static/js/strategies.js`, `tests/test_strategies.py` |
| the release version, publishing the app | `deploy/version.py` (`make version V=x.y.z`), `make release`, `.github/workflows/apps.yml`, docs/09_ci.md |
| end-to-end tests, demo data | `e2e/` (Playwright, `server.py`, `fake_market.py`), `followapp/admin/demo.py`, `routes/admin_test.py`, docs/10_testing.md |
| who gets a push | `followapp/server/context.py` (`announce`), `hub.py` (apps on screen), `push.py` (JPush, rate limit) |
| the admin console | `followapp/admin/web.py` (this computer's; `PROXIED`: a new `/admin/` route goes there, `tests/test_admin.py` checks), `admin/static/` (markup, `admin.css`, `js/` one module per tab, `i18n.js` English / Chinese); served by the server at `/console/`: `followapp/server/routes/console.py`, `server/console.py` (the built-in account, one session) |
| registration, codes, logins | `followapp/server/routes/accounts.py`, `verify.py`, `tencentcloud.py`, `aliyun.py` |
| capital bands (each a portfolio: tickets, positions, statements; members choose one and the admin confirms it, a strategy names its one in its code) | `followapp/bands.py`, `store.py` (`bands`, `band` columns), `server/context.py` (`band_seats`, `require_seat`), `routes/publish.py`, `admin_bands.py`, `strategies.py`, `admin/static/js/bands.js`, `signals.js`, `mobile/src/ui/BandPicker.tsx`, `tests/test_bands.py` |
| the console's data flow: one store drawn by every tab, the server's revision stream, folding cards, tables cut to 20 rows, the tab in the address | `admin/static/js/store.js`, `live.js`, `main.js`, `ui.js` (`limited`), `followapp/server/routes/admin_events.py`, `admin.css` |
| members in the console: filters, edit, blacklist, delete | `admin/static/js/users.js`, `ui.js` (`chips`, `matches`), `followapp/server/routes/admin_users.py`, `admin_blocklist.py`, `store.py` (`blocklist`, `delete_user`), `tests/test_members.py` |
| trial applications (the admin approves before an account may register) | `followapp/server/routes/applications.py`, `store.py` (`applications`), `admin/static/js/applications.js`, `mobile/src/screens/LoginScreen.tsx` (申请试用), `tests/test_applications.py` |
| who is calling (tokens, API keys, admin) | `followapp/server/auth.py` |
| the server's secrets on the VM, their rotation, the owner's accounts | `deploy/cloud/cloud.sh` (`SECRET_NAMES`, `rotate`), `deploy/followapp.service` (`LoadCredential`), `followapp/server/config.py` (`environment`); docs/05_security.md, docs/06_account-security.md |
| picks, monthly statements | `followapp/picks.py` (the limit, the default position), `server/routes/picks.py`, `routes/statements.py`, `statement_job.py`, `followapp/statements.py` |
| backups | `followapp/server/backup.py` (one object per environment: `object_for`), `deploy/cloud/infra.py storage` (`latest`, `download`, `prune`) |
| the Tencent Cloud operations under the cloud tools (CVM, DNSPod, CAM, COS, TAT) | `deploy/cloud/kario_tcloud/`: kario-tcloud, a public package copied in and pinned by `deploy/cloud/kario-tcloud.lock`; never edited here (a change goes into kario-tcloud, then `make cloud-kario-tcloud KARIO_TCLOUD=...`); docs/04_cloud.md |
| the server's names (app, admin, the VM's own) | `deploy/cloud/infra.toml` `[dns]`, `infra.py` `env_vars`, `cloud.sh` `caddyfile`; docs/04_cloud.md |
| contact details encrypted in the database | `followapp/server/fields.py`, `store.py` (`SEALED`) |
| the web app and its notifications | `mobile/src/platform/*.web.ts`, `mobile/public/`, `followapp/server/webpush.py`, `routes/web_push.py`, `make web` |
| Android's receiving in the background during the session | `mobile/modules/followapp-session/` (the foreground service), `src/platform/android.ts`, `session.ts`, `src/state/useBackground.ts`, `src/core/session.ts`, `src/screens/GuideScreen.tsx`; docs/11_delivery.md |
| what resellers integrate against (their member key for chosen bands, `/ws`, `/api/*`) | the guide they get: `followapp/admin/static/js/resellerguide.js` (no repository link in it), keep it in step with `routes/signals.py`, `statements.py`, `schemas.SignalOut`; `ctx.bands_of`, `hub.broadcast`; their keys in the console: `routes/admin_users.py` (`/admin/users/{id}/keys`), `admin/static/js/users.js`; docs/07_reseller-api.md |
| the revenue share's running costs (recovered from the revenue, oldest first, before it is shared) | `followapp/shares.py` (`recovery`), `server/routes/shares.py`, `store.py` (`share_costs`), `admin/static/js/shares.js`, `sharereport.js`; docs/03_payments.md |
| the local backup (the mirror): another database (a reset) taken only when asked, the old one into `previous/`; the same one at an older revision refused | `followapp/admin/mirror.py`, `admin/client.py` (`backup(adopt)`, `OtherDatabase`), `admin/web.py` (`/local/backup`), `js/status.js`, `store.py` (`dataset`) |
| a console page older than the server (an open tab across a deployment) | `followapp/admin/__init__.py` (`console_build`), `server/routes/console.py`, `js/status.js` |
| the console's usage guide for the admin, and the local review of what the web console made | `admin/static/index.html` (About › How to use the console, its text translated in `i18n.js`), `js/keys.js` (`created_by`, `registered_via`) |
| the app's screens between the phone's status bar and navigation bar (Android draws edge to edge) | `mobile/src/state/useSystemBars.ts`, `modules/followapp-session/` (`systemBars`), `App.tsx`, `public/index.html` (the web app's safe-area padding) |
| the app's security settings per platform | `mobile/plugins/withNetworkSecurity.js`, pins in `mobile/app.config.ts` |
| the HarmonyOS build | `mobile/metro.config.js`, `react-native.config.js`, `.npmrc`, `app.config.ts` `harmony` |
| CI, the network test | `.github/workflows/` (`cloud-test.yml`: the network test against a test VM), docs/09_ci.md, docs/04_cloud.md |
