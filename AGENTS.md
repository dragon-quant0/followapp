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
- **Secrets never in the repo** (it is public): `.env`, `deploy/cloud/local/`
  (VM state, CAM keys, the backup key, server secrets, the Android release
  key) and generated native projects (`mobile/android`, `mobile/ios`,
  `mobile/harmony`) are git-ignored. CI secrets are GitHub Actions secrets
  (docs/ci.md). Huawei's tools are not redistributed here.
- **Wire format**: a field changed in `followapp/schemas.py` changes in
  `mobile/src/core/types.ts`.
- **Database**: `followapp/server/store.py` `SCHEMA_VERSION`; a change to a
  deployed schema needs a `MIGRATIONS` entry, and snapshots must restore.
- **Tests before a commit**: `make test` (or the part you touched:
  `make test-server`, `test-mobile`, `test-cloud`). A change
  to the app's native setup: `npm run prebuild:android`, `prebuild:ios` and
  `prebuild:harmony` in `mobile/` still work, and the apps workflow passes.
- **Docs follow the code**: a changed endpoint, setting or tier changes
  docs/follow_app.md; security-relevant changes docs/security.md; cloud
  changes docs/cloud.md. Mark what is not done as "not implemented yet".
  The owner's decision documents have a Chinese companion
  (`docs/delivery.zh.md`, `docs/hosting.zh.md`); the English file is the
  source, both change together.
- **Commits**: author `com0do <24559099+com0do@users.noreply.github.com>`.
  Until the owner starts maintaining the repository, the history stays one
  commit per part (server, deployment, mobile app, CI, docs): fold a change
  into the commit of its part (`git commit --fixup` + `git rebase -i
  --autosquash`) and push with `git push --force-with-lease`.

## Cloud and money

- Ask before anything that costs money or changes the Tencent Cloud or
  Aliyun account beyond `make cloud-up` / `cloud-down` of the hourly test
  VM. `make cloud-cycle` always destroys what it made. `infra.py` only destroys VMs it
  made (tagged `followapp-cloud=<env>`) and billed by the hour; it never
  touches a prepaid production VM.
- The build machine reaches VMs through TAT (its proxy blocks SSH,
  docs/cloud.md). Never print the contents of `deploy/cloud/local/`.
- No server gets an account's own key: the server uses the CAM user
  `followapp-server` (add backups, send mail) and the Aliyun RAM user
  `followapp-sms` (send SMS codes).

## Where things are

| Need | Where |
|---|---|
| a tier or its defaults | `followapp/memberships.py`, labels also in `admin/static/index.html` |
| registration, codes, API keys, auth | `followapp/server/api.py`, `verify.py`, `tencentcloud.py`, `aliyun.py` |
| backups | `followapp/server/backup.py`, `deploy/cloud/infra.py storage` |
| the app's security settings per platform | `mobile/plugins/withNetworkSecurity.js`, pins in `mobile/app.config.ts` |
| the HarmonyOS build | `mobile/metro.config.js`, `react-native.config.js`, `.npmrc`, `app.config.ts` `harmony` |
| CI | `.github/workflows/`, docs/ci.md |
