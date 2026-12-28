# Test, run, deploy and release the follow-trade app (docs/02_follow_app.md,
# docs/04_cloud.md). Secrets never go in here: the server reads /etc/followapp.env
# on the host, local runs read .env, the cloud tools keep theirs in
# deploy/cloud/local/, mobile builds read CI secrets or the shell, the mini
# program build reads FOLLOW_SERVERS from the shell.

SHELL := /bin/bash
UV ?= uv
NPM ?= npm
DEPLOY_HOST ?=
DEPLOY_DIR ?= /opt/followapp
SERVICE ?= followapp
EAS_PROFILE ?= production
LOAD_ENV = set -a; [ -f .env ] && . ./.env; set +a;

.PHONY: help test test-server test-mobile test-cloud cloud-kario-tcloud e2e e2e-remote server admin backup \
        deploy-server install-service server-status server-logs \
        cloud-plan cloud-up cloud-deploy cloud-restore cloud-test cloud-status cloud-vm cloud-logs cloud-ssh cloud-backup \
        cloud-down cloud-zero cloud-costs cloud-pause cloud-resume cloud-up-auto cloud-down-auto \
        cloud-bootstrap cloud-test-here cloud-admin cloud-console cloud-key cloud-rotate cloud-ssh-open cloud-ssh-close \
        cloud-cycle cloud-adopt cloud-dns cloud-bandwidth \
        cloud-storage-plan cloud-storage-up cloud-storage-status cloud-storage-download cloud-storage-prune \
        cloud-mail-plan cloud-mail-up cloud-mail-status cloud-sms-plan cloud-sms-up cloud-sms-status cloud-sms-test \
        storage-plan storage-up storage-status storage-download storage-prune \
        mail-plan mail-up mail-status sms-plan sms-up sms-status sms-test harmony-tools \
        harmony-signing local-backup local-restore web version release \
        mobile-install mobile-dev android-apk eas-preview eas-android eas-ios submit-android submit-ios

help: ## list the targets
	@echo "Cloud on Tencent Cloud (docs/04_cloud.md; CLOUD_ENV=test by default; tccli logged in, HTTPS_PROXY set behind a"
	@echo "proxy). The same targets, in this order and with these meanings, in vox, followapp, chesskid and Kario"
	@echo "(docs/04_cloud.md › The make targets): one step each, then the -auto bundles:"
	@echo "  make cloud-plan          what cloud-up would make, checked by the cloud (dry run), and its price"
	@echo "  make cloud-up            the machine only: the VM, its firewall and DNS records; one there is kept (paused: resumed)"
	@echo "  make cloud-deploy        this checkout's service onto the machine, then its health"
	@echo "  make cloud-restore       a backup into the service: BACKUP=... or the newest (none, from a bundle: said, exit 0)"
	@echo "  make cloud-test          the running service tested from outside"
	@echo "  make cloud-status        what runs on the machine: the services, their health, memory, disk"
	@echo "  make cloud-vm            the VM itself: its state, how long it has run, its DNS records"
	@echo "  make cloud-logs          the service's journal"
	@echo "  make cloud-ssh           a shell on the VM over SSH"
	@echo "  make cloud-backup        a backup of the service's data, now, verified"
	@echo "  make cloud-down          destroys the VM, its DNS records; needs a verified backup from the last hour (FORCE=1: none)"
	@echo "  make cloud-zero          asked of the cloud: nothing of CLOUD_ENV left that bills (what is kept on purpose listed)"
	@echo "  make cloud-costs         what runs and what it costs"
	@echo "  make cloud-kario-tcloud  kario-tcloud copied in at KARIO_TCLOUD's commit and pinned in kario-tcloud.lock"
	@echo "  make test-cloud          deploy/cloud's own tests, no cloud needed: a fake tccli, the kario-tcloud copy, shellcheck"
	@echo "  make cloud-pause         the VM powered off, its disks kept: only they bill (a spot VM cannot)"
	@echo "  make cloud-resume        the VM powered on again: a new address, its DNS records follow"
	@echo "  make cloud-up-auto       cloud-up, cloud-deploy, cloud-restore (the newest backup, if any), cloud-test"
	@echo "  make cloud-down-auto     cloud-backup (verified), cloud-down, cloud-zero"
	@echo "  make local-backup        this machine's cloud state (deploy/cloud/local/: secrets, keys, the VM's), one encrypted file"
	@echo "  make local-restore       that file back, on this machine or another"
	@echo "  In followapp:"
	@echo "    cloud-up               a tenant ([host] mode = tenant) has no machine of its own: refused, and cloud-up-auto skips it"
	@echo "    cloud-deploy           the server, its secrets, systemd, Caddy; on a new VM after cloud-bootstrap (Caddy, uv,"
	@echo "                           the user), which cloud-up-auto runs between cloud-up and cloud-deploy. A tenant on"
	@echo "                           another project's host: in followapp.slice, behind the host's Caddy or k3s Traefik"
	@echo "                           (docs/04_cloud.md › A tenant on another project's host)"
	@echo "    cloud-restore          the last backup from COS into an empty server (BACKUP=FILE: cloud-storage-download's);"
	@echo "                           none: it says so, always"
	@echo "    cloud-test             the network test on GitHub Actions, followed from here (cloud-test-here: from here)"
	@echo "    cloud-status           systemd, health (the revision), the last backup's revision, memory, disk"
	@echo "    cloud-logs             the server's, followed"
	@echo "    cloud-ssh              after cloud-ssh-open, with infra.toml's key (cloud-ssh-close: 22 closed again)"
	@echo "    cloud-backup           the server's own, into COS now, then the newest decrypted here (deploy/cloud/local/backups/)"
	@echo "    cloud-down             its guard: such a decrypted backup from the last hour; an adopted server is left alone."
	@echo "                           A tenant: cloud.sh remove, which backs up itself (not with FORCE=1), then takes"
	@echo "                           followapp off the host, never the VM"
	@echo "    cloud-costs            none: followapp's infra.py has no cost report; cloud-plan prints the VM's price"
	@echo "    cloud-pause            an adopted server or Lighthouse instance, a tenant: refused"
	@echo "    cloud-up-auto          EMPTY=1: an empty start (the newest backup downloaded first), no restore"
	@echo "    cloud-down-auto        FORCE=1: no backup"
	@echo "    local-backup           a password-protected 7z, the VM's SSH key too (LOCAL_BACKUP=FILE)"
	@echo "    local-restore          from that 7z (the newest in deploy/cloud/local/ or ~, or LOCAL_BACKUP=FILE): new"
	@echo "                           files added, one here already left alone; the SSH key into ~/.ssh"
	@echo "    storage-*, mail-*, sms-*  now cloud-storage-*, cloud-mail-*, cloud-sms-*; the old names still run"
	@echo "The rest:"
	@grep -E '^[a-z][a-z -]*:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

# ---- tests ----
test: test-server test-mobile test-cloud ## all tests

test-server: ## server + admin tests
	$(UV) sync --group test
	$(UV) run --group test pytest -q

test-mobile: ## mobile type check + core unit tests
	cd mobile && $(NPM) ci && $(NPM) run typecheck && $(NPM) test

e2e: ## the end-to-end tests in a browser: console and web app against a local server (docs/10_testing.md)
	cd mobile && $(NPM) ci && CI=1 npx expo export --platform web --output-dir dist-web
	$(UV) sync --group e2e
	$(UV) run --group e2e playwright install chromium
	$(UV) run --group e2e pytest e2e -q

e2e-remote: ## the same against a test server: E2E_BASE_URL=https://... E2E_CONSOLE_PASSWORD=... [E2E_ADMIN_TOKEN=...] [E2E_PUBLISH=1]
	@[ -n "$$E2E_BASE_URL" ] && [ -n "$$E2E_CONSOLE_PASSWORD" ] || { echo "set E2E_BASE_URL and E2E_CONSOLE_PASSWORD"; exit 1; }
	$(UV) sync --group e2e
	$(UV) run --group e2e playwright install chromium
	$(UV) run --group e2e pytest e2e -q

# the copy of kario-tcloud against its lock, infra.py against a fake tccli, shellcheck of the cloud scripts; one line:
# whether the copy is kario-tcloud's main (behind, or offline: said, never a failure)
test-cloud:
	cd deploy/cloud && $(UV) run --no-progress python -m kario_tcloud.vendored
	cd deploy/cloud && $(UV) run --no-progress python -m kario_tcloud.vendored --latest
	cd deploy/cloud && $(UV) run --no-progress python -m unittest -q infra_test tenant_test
	shellcheck deploy/cloud/cloud.sh

# kario-tcloud (deploy/cloud/kario_tcloud, docs/04_cloud.md) at KARIO_TCLOUD's commit, pinned in
# deploy/cloud/kario-tcloud.lock; KARIO_TCLOUD=a checkout of it without local changes
cloud-kario-tcloud:
	@[ -n "$(KARIO_TCLOUD)" ] || { echo "make cloud-kario-tcloud KARIO_TCLOUD=<a checkout of kario-tcloud>"; exit 1; }
	python3 $(KARIO_TCLOUD)/vendor.py deploy/cloud

# ---- local ----
server: ## run the server locally with .env
	$(LOAD_ENV) $(UV) run followapp-server --host 0.0.0.0 --port 8800

# what the local admin console logs: error, warning, info (every request), debug
LOG ?= error
admin: ## open the admin UI with .env (LOG=info: every request logged; default error)
	$(LOAD_ENV) $(UV) run followapp-admin --log-level $(LOG) web

backup: ## pull a snapshot into the local admin backup now
	$(LOAD_ENV) $(UV) run followapp-admin backup

# ---- server deployment (one VPS, systemd + Caddy) ----
check-host:
	@test -n "$(DEPLOY_HOST)" || { echo "set DEPLOY_HOST=user@host"; exit 1; }

deploy-server: check-host test-server ## test, upload and restart the server on DEPLOY_HOST
	rsync -az --delete --exclude .venv --exclude mobile --exclude '__pycache__' \
	  --exclude '.pytest_cache' --exclude '*.db*' --exclude .env ./ $(DEPLOY_HOST):$(DEPLOY_DIR)/
	ssh $(DEPLOY_HOST) 'cd $(DEPLOY_DIR) && $(UV) sync --frozen && sudo systemctl restart $(SERVICE)'
	ssh $(DEPLOY_HOST) 'sleep 2; curl -fsS http://127.0.0.1:8800/health'

install-service: check-host ## first-time systemd + Caddy setup on DEPLOY_HOST (edit /etc/followapp.env and /etc/followapp.secrets afterwards)
	scp deploy/followapp.service deploy/followapp.env.example deploy/Caddyfile.example $(DEPLOY_HOST):/tmp/
	ssh $(DEPLOY_HOST) 'sudo install -m 644 /tmp/followapp.service /etc/systemd/system/ && \
	  ( [ -f /etc/followapp.env ] || sudo install -m 600 /tmp/followapp.env.example /etc/followapp.env ) && \
	  ( [ -f /etc/followapp.secrets ] || sudo install -m 600 /dev/null /etc/followapp.secrets ) && \
	  sudo systemctl daemon-reload && sudo systemctl enable $(SERVICE)'

server-status: check-host ## systemd status on DEPLOY_HOST
	ssh $(DEPLOY_HOST) 'systemctl status $(SERVICE) --no-pager'

server-logs: check-host ## follow the server log on DEPLOY_HOST
	ssh $(DEPLOY_HOST) 'journalctl -u $(SERVICE) -f'

# ---- cloud (Tencent Cloud through tccli, docs/04_cloud.md) ----
# An hourly VM in CLOUD_ENV (default test; docs/04_cloud.md › Environments): cloud-up
# makes it and points app.dragon-quant0.site (the app, the API, the download page),
# admin.dragon-quant0.site (the console) and its own test-<id> name at it,
# cloud-deploy puts the server on it, cloud-test runs the network test on GitHub Actions (cloud-test-here: from
# this machine), cloud-admin opens the admin console on it (cloud-console: where
# the admin signs in to the console the server serves itself), cloud-down destroys
# it. cloud-cycle does up, test and down and always ends with cloud-down, even
# after a failure: no VM is left running.
CLOUD_ENV ?= test
INFRA = $(UV) run --no-progress python deploy/cloud/infra.py --env $(CLOUD_ENV)
CLOUD = CLOUD_ENV=$(CLOUD_ENV) bash deploy/cloud/cloud.sh
# the state of the cloud tools (cloud.sh and infra.py take CLOUD_LOCAL too)
CLOUD_STATE = $(or $(CLOUD_LOCAL),deploy/cloud/local)

# The targets of every project (make help's first list, docs/04_cloud.md › The make targets) carry plain
# comments; make help lists this project's own with theirs.

# what cloud-up would make, checked by the cloud (dry run), and its price
cloud-plan:
	$(INFRA) plan

# the machine alone: the VM, firewall, DNS records; one known here is kept running (infra.py resume powers a paused one on)
cloud-up:
	if [ -f $(CLOUD_STATE)/infra-$(CLOUD_ENV).json ]; then $(INFRA) resume; else $(INFRA) up; fi

# cloud.sh deploy / test (on GitHub Actions) / status / logs (followed)
cloud-deploy cloud-test cloud-status cloud-logs:
	$(CLOUD) $(patsubst cloud-%,%,$@)

# the last backup from COS into an empty server (none: it says so); BACKUP=FILE: that file (make cloud-storage-download)
cloud-restore:
	$(CLOUD) restore $(BACKUP)

# the VM and its DNS records
cloud-vm:
	$(INFRA) status

# a shell on the VM over SSH, with infra.toml's key (after make cloud-ssh-open)
cloud-ssh:
	$(INFRA) ssh login

# the server's backup to COS now, then verified here: the newest decrypted into deploy/cloud/local/backups/
cloud-backup:
	$(CLOUD) backup
	$(INFRA) storage download

# the DNS records deleted, the VM destroyed; refused without a backup decrypted here (make cloud-backup) in the
# last hour (FORCE=1: without). A tenant on another project's host: cloud.sh remove, which backs up itself (not
# with FORCE=1), then takes followapp off the host, never the VM
FRESH_BACKUP = find $(CLOUD_STATE)/backups -maxdepth 1 -name '$(CLOUD_ENV)-*.json' -mmin -60 2>/dev/null | grep -q .
cloud-down:
	@if [ "$$($(INFRA) mode)" = tenant ]; then $(CLOUD) remove $(if $(FORCE),force); else \
	[ -n "$(FORCE)" ] || [ ! -f $(CLOUD_STATE)/infra-$(CLOUD_ENV).json ] || $(FRESH_BACKUP) || { echo "cloud-down: no backup \
	of $(CLOUD_ENV) verified here in the last hour (make cloud-backup, or make cloud-down-auto); FORCE=1 destroys without one"; exit 1; }; \
	echo "$(INFRA) down" && $(INFRA) down; fi

# asked of the cloud: nothing of CLOUD_ENV bills any more (VMs, disks, snapshots, addresses, DNS records, the
# transfer bucket)
cloud-zero:
	$(INFRA) zero

cloud-costs:
	@echo "make cloud-costs: followapp's infra.py has no cost report: make cloud-plan prints the VM's price, make cloud-vm how long it has run"

cloud-pause cloud-resume:
	$(INFRA) $(patsubst cloud-%,%,$@)

# EMPTY=1: an empty start (the newest backup downloaded first), no restore. A tenant ([host] mode = tenant) has no
# machine of its own: no cloud-up (cloud-bootstrap readies it on the host)
cloud-up-auto:
	$(if $(EMPTY),-$(INFRA) storage download)
	@[ "$$($(INFRA) mode)" = tenant ] || $(MAKE) --no-print-directory cloud-up
	$(MAKE) --no-print-directory cloud-bootstrap
	$(MAKE) --no-print-directory cloud-deploy
	$(if $(EMPTY),$(CLOUD) start-empty)
	$(if $(EMPTY),,$(MAKE) --no-print-directory cloud-restore AUTO=1)
	$(MAKE) --no-print-directory cloud-test

cloud-down-auto:
	$(if $(FORCE),,$(MAKE) --no-print-directory cloud-backup)
	$(MAKE) --no-print-directory cloud-down
	$(MAKE) --no-print-directory cloud-zero

cloud-adopt: ## the server of CLOUD_ENV made elsewhere, known here: a CVM or Lighthouse instance by its tag, or HOST=user@address (SSH)
	$(INFRA) adopt $(if $(HOST),--host $(HOST))

cloud-dns: ## the DNS names at the VM again (after a change in infra.toml): a dropped name still at it goes
	$(INFRA) dns

cloud-bandwidth: ## infra.toml's bandwidth_mbps on the running VM (billed by the GB: a higher cap costs nothing more)
	$(INFRA) bandwidth

cloud-bootstrap cloud-test-here cloud-console: ## (cloud.sh bootstrap / test-here / console)
	$(CLOUD) $(patsubst cloud-%,%,$@)

cloud-admin: ## the admin console on this machine against the server (LOG=info: every request logged; default error)
	$(CLOUD) admin $(LOG)

cloud-ssh-open: ## let SSH into the VM from this machine's address only (or IP=a.b.c.d); keys only; close it after
	$(INFRA) ssh open $(if $(IP),--from $(IP))

cloud-ssh-close: ## no SSH into the VM (the deploys go through TAT)
	$(INFRA) ssh close

KEY ?= joinquant
cloud-key: ## a publish key on the server for the quant system (KEY=joinquant): into deploy/cloud/local/KEY-ENV.key
	$(CLOUD) key $(KEY)

ROTATE ?= admin console
cloud-rotate: ## new server secrets, deployed: ROTATE="admin console" (default) or with secret (logs every member out)
	$(CLOUD) rotate $(ROTATE)

cloud-cycle: ## cloud-up-auto (up, deploy, restore, test), then down without a backup and zero, even after a failure; not while a VM of CLOUD_ENV runs
	@[ ! -f $(CLOUD_STATE)/infra-$(CLOUD_ENV).json ] || { echo "a VM of $(CLOUD_ENV) runs: cloud-cycle would destroy it"; exit 1; }
	$(MAKE) cloud-up-auto; s=$$?; \
	$(MAKE) cloud-down FORCE=1 && $(MAKE) cloud-zero; d=$$?; [ $$s = 0 ] && exit $$d; exit $$s

cloud-storage-prune: ## the backup's history in COS deleted: only the current version of CLOUD_ENV's stays (after asking)
	@read -r -p "delete every older version of the $(CLOUD_ENV) backup in COS, keeping the current one? [y/N] " answer; \
	if [ "$$answer" = y ]; then $(INFRA) storage prune; else echo "nothing deleted"; fi

cloud-storage-plan cloud-storage-up cloud-storage-status cloud-storage-download: ## the backup bucket and the CAM users; download: the last backup into deploy/cloud/local/backups/ (infra.py storage)
	$(INFRA) storage $(patsubst cloud-storage-%,%,$@)

cloud-mail-plan cloud-mail-up cloud-mail-status: ## the verification mails through SES: identity, DNS, sender, templates (infra.py mail)
	$(INFRA) mail $(patsubst cloud-mail-%,%,$@)

cloud-sms-plan cloud-sms-up cloud-sms-status: ## SMS codes through Aliyun: the RAM user that may only send them, its key (infra.py sms)
	$(INFRA) sms $(patsubst cloud-sms-%,%,$@)

cloud-sms-test: ## one registration code to PHONE=... with the server's key
	@test -n "$(PHONE)" || { echo "set PHONE=1xxxxxxxxxx"; exit 1; }
	$(INFRA) sms test $(PHONE)

# Their old names: each says its new one, then runs it.
storage-plan storage-up storage-status storage-download storage-prune mail-plan mail-up mail-status \
sms-plan sms-up sms-status sms-test:
	@echo "$@ is now cloud-$@" >&2
	@$(MAKE) --no-print-directory cloud-$@

# ---- mobile release ----
web: ## the web app (iPhone home screen, browsers) into mobile/dist-web; cloud-deploy sends it
	cd mobile && CI=1 npx expo export --platform web --output-dir dist-web

HARMONY_TOOLS_FILE ?= $(HOME)/harmony-tools/commandline-tools-linux-x64-6.1.1.460.zip
harmony-tools: ## Huawei's tools for CI's HarmonyOS build: how to prepare them; with SHA256=..., into the private release
	$(INFRA) harmony-tools --file $(HARMONY_TOOLS_FILE) $(if $(SHA256),--sha256 $(SHA256))

harmony-signing: ## the HarmonyOS key, certificate and profile (local/harmony-release.*) as a CI secret
	$(INFRA) harmony-signing

LOCAL_BACKUP ?= $(HOME)/followapp-local-$(shell date +%Y%m%d).7z
# the 7z command when it is installed (no network); else py7zr, which uv installs the first time
# (from PyPI: on the company network only through its proxy)
PY7ZR = $(UV) run --no-project --with py7zr python
PY7ZR_READY = $(PY7ZR) -c "import py7zr" >/dev/null 2>&1 || { echo "py7zr could not be installed: set HTTPS_PROXY and HTTP_PROXY to the proxy, or install 7z (sudo apt install p7zip-full)" >&2; exit 1; }
# deploy/cloud/local/ (keys, secrets, signing material) and the VM's SSH key in a password-protected 7z to keep offline
local-backup:
	@echo "the archive's password is asked twice (nothing shows while typing); 7-Zip on Windows opens the file"
	@python3 deploy/cloud/local_backup.py --keep-ssh-key
	@if command -v 7z >/dev/null; then \
		7z a -t7z -mhe=on -bsp0 -p "$(LOCAL_BACKUP)" deploy/cloud/local '-xr!commandline-tools-*.zip' '-xr!.tccli-*' '-xr!*.7z' && \
		chmod 600 "$(LOCAL_BACKUP)" && \
		echo "$(LOCAL_BACKUP): copy it to a USB drive or a second disk; keep the password in a password manager"; \
	else $(PY7ZR_READY); $(PY7ZR) deploy/cloud/local_backup.py "$(LOCAL_BACKUP)"; fi

# only a LOCAL_BACKUP given: else the newest 7z in deploy/cloud/local/, then in ~
RESTORE_FROM = $(if $(filter command line environment,$(origin LOCAL_BACKUP)),"$(LOCAL_BACKUP)")
# deploy/cloud/local/ on another machine from a 7z of make local-backup (the newest in deploy/cloud/local/ or ~, or
# LOCAL_BACKUP=FILE): new files added, one here already left alone; the SSH key into ~/.ssh
local-restore:
	@archive=$$(python3 deploy/cloud/local_backup.py --archive $(RESTORE_FROM)) && echo "from $$archive" && \
	if command -v 7z >/dev/null; then \
		tmp=$$(mktemp -d) && trap 'rm -rf "$$tmp"' EXIT && \
		7z x -bsp0 -o"$$tmp" "$$archive" && python3 deploy/cloud/local_backup.py --restore-dir "$$tmp"; \
	else $(PY7ZR_READY); $(PY7ZR) deploy/cloud/local_backup.py --restore "$$archive"; fi

version: ## the release version in every file that carries it; V=1.0.1 sets it (then commit, push, make release)
	@python3 deploy/version.py $(V)

# the version stays until the app is shared: a release of it is replaced (the build number,
# Android's versionCode, still rises, so phones update in place)
release: ## publish the app at mobile/app.config.ts's version from the pushed HEAD (CI builds it; a release of that version is replaced)
	@v=$$(sed -n 's/.*APP_VERSION ?? "\([0-9.]*\)".*/\1/p' mobile/app.config.ts); \
	[ -n "$$v" ] || { echo "no version in mobile/app.config.ts"; exit 1; }; \
	git diff --quiet HEAD || { echo "commit first"; exit 1; }; \
	git fetch -q origin main && [ "$$(git rev-parse HEAD)" = "$$(git rev-parse origin/main)" ] || { echo "push first"; exit 1; }; \
	gh release delete "v$$v" --cleanup-tag --yes >/dev/null 2>&1 || true; \
	git push -q origin ":refs/tags/v$$v" 2>/dev/null || true; git tag -d "v$$v" >/dev/null 2>&1 || true; \
	git tag "v$$v" && git push -q origin "v$$v" && echo "v$$v tagged at $$(git rev-parse --short HEAD): the apps workflow builds and publishes it"

check-servers:
	@test -n "$$FOLLOW_SERVERS" || { echo "set FOLLOW_SERVERS=https://a,https://b"; exit 1; }

mobile-install: ## install the mobile dependencies
	cd mobile && $(NPM) ci

mobile-dev: ## run in Expo Go (no JPush); set FOLLOW_SERVERS to your LAN server
	cd mobile && npx expo start

android-apk: check-servers ## local release APK (needs the Android SDK)
	cd mobile && npx expo prebuild --platform android --clean && cd android && ./gradlew assembleRelease
	@echo "APK: mobile/android/app/build/outputs/apk/release/"

eas-preview: ## EAS cloud build: installable Android APK for direct installs
	cd mobile && npx eas-cli build --platform android --profile preview

eas-android: ## EAS cloud build for the Android stores
	cd mobile && npx eas-cli build --platform android --profile $(EAS_PROFILE)

eas-ios: ## EAS cloud build for iOS (Apple developer account required)
	cd mobile && npx eas-cli build --platform ios --profile $(EAS_PROFILE)

submit-android: ## upload the latest EAS Android build to Google Play
	cd mobile && npx eas-cli submit --platform android --latest

submit-ios: ## upload the latest EAS iOS build to App Store Connect / TestFlight
	cd mobile && npx eas-cli submit --platform ios --latest
