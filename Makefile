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
        cloud-plan cloud-up cloud-bootstrap cloud-deploy cloud-restore cloud-test cloud-test-here cloud-admin cloud-console cloud-key cloud-rotate cloud-ssh cloud-ssh-open cloud-ssh-close \
        cloud-status cloud-logs \
        cloud-down cloud-zero cloud-cycle cloud-adopt cloud-vm cloud-dns cloud-bandwidth storage-plan storage-up storage-status storage-download storage-prune \
        mail-plan mail-up mail-status sms-plan sms-up sms-status sms-test harmony-tools \
        harmony-signing local-backup local-restore web version release \
        mobile-install mobile-dev android-apk eas-preview eas-android eas-ios submit-android submit-ios

help: ## list the targets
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

test-cloud: ## the copy of kario-tcloud against its lock, infra.py against a fake tccli, shellcheck of the cloud scripts
	cd deploy/cloud && $(UV) run --no-progress python -m kario_tcloud.vendored
	cd deploy/cloud && $(UV) run --no-progress python -m unittest -q infra_test
	shellcheck deploy/cloud/cloud.sh

cloud-kario-tcloud: ## kario-tcloud (deploy/cloud/kario_tcloud, docs/04_cloud.md) at KARIO_TCLOUD's commit, pinned in deploy/cloud/kario-tcloud.lock; KARIO_TCLOUD=a checkout of it without local changes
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

cloud-plan: ## what cloud-up would make, checked by the cloud (dry run), and its price
	$(INFRA) plan

cloud-up: ## make the VM, firewall, DNS records; bootstrap, deploy, restore the last backup (EMPTY=1: start empty, a download first; BACKUP=FILE: restore that file)
	$(if $(EMPTY),-$(INFRA) storage download)
	$(INFRA) up
	$(MAKE) cloud-bootstrap cloud-deploy
	$(if $(EMPTY),$(CLOUD) start-empty,$(MAKE) cloud-restore)

cloud-adopt: ## the server of CLOUD_ENV made elsewhere, known here: a CVM or Lighthouse instance by its tag, or HOST=user@address (SSH)
	$(INFRA) adopt $(if $(HOST),--host $(HOST))

cloud-vm: ## the VM and its DNS records
	$(INFRA) status

cloud-dns: ## the DNS names at the VM again (after a change in infra.toml): a dropped name still at it goes
	$(INFRA) dns

cloud-bandwidth: ## infra.toml's bandwidth_mbps on the running VM (billed by the GB: a higher cap costs nothing more)
	$(INFRA) bandwidth

cloud-restore: ## the last backup from COS into an empty server; BACKUP=FILE: that file (make storage-download)
	$(CLOUD) restore $(BACKUP)

cloud-bootstrap cloud-deploy cloud-test cloud-test-here cloud-console cloud-status cloud-logs: ## (cloud.sh bootstrap / deploy / test / test-here / console / status / logs)
	$(CLOUD) $(patsubst cloud-%,%,$@)

cloud-admin: ## the admin console on this machine against the server (LOG=info: every request logged; default error)
	$(CLOUD) admin $(LOG)

cloud-ssh-open: ## let SSH into the VM from this machine's address only (or IP=a.b.c.d); keys only; close it after
	$(INFRA) ssh open $(if $(IP),--from $(IP))

cloud-ssh: ## a shell on the VM over SSH, with infra.toml's key (after make cloud-ssh-open)
	$(INFRA) ssh login

cloud-ssh-close: ## no SSH into the VM (the deploys go through TAT)
	$(INFRA) ssh close

KEY ?= joinquant
cloud-key: ## a publish key on the server for the quant system (KEY=joinquant): into deploy/cloud/local/KEY-ENV.key
	$(CLOUD) key $(KEY)

ROTATE ?= admin console
cloud-rotate: ## new server secrets, deployed: ROTATE="admin console" (default) or with secret (logs every member out)
	$(CLOUD) rotate $(ROTATE)

cloud-down: ## the backup to COS now, then delete the DNS records and destroy the VM (FORCE=1: without the backup); then cloud-zero
	$(if $(FORCE),,[ ! -f $(CLOUD_STATE)/infra-$(CLOUD_ENV).json ] || $(CLOUD) backup)
	$(INFRA) down
	$(INFRA) zero

cloud-zero: ## asked of the cloud: nothing of CLOUD_ENV bills any more (VMs, disks, snapshots, addresses, DNS records, the transfer bucket)
	$(INFRA) zero

cloud-cycle: ## up, deploy, test, down (down even after a failure); not while a VM of CLOUD_ENV runs
	@[ ! -f $(CLOUD_STATE)/infra-$(CLOUD_ENV).json ] || { echo "a VM of $(CLOUD_ENV) runs: cloud-cycle would destroy it"; exit 1; }
	$(MAKE) cloud-up; s=$$?; \
	if [ $$s = 0 ]; then $(MAKE) cloud-test; s=$$?; fi; \
	$(MAKE) cloud-down FORCE=1; d=$$?; [ $$s = 0 ] && exit $$d; exit $$s

storage-prune: ## the backup's history in COS deleted: only the current version of CLOUD_ENV's stays (after asking)
	@read -r -p "delete every older version of the $(CLOUD_ENV) backup in COS, keeping the current one? [y/N] " answer; \
	if [ "$$answer" = y ]; then $(INFRA) storage prune; else echo "nothing deleted"; fi

storage-plan storage-up storage-status storage-download: ## the backup bucket and the CAM users; download: the last backup into deploy/cloud/local/backups/ (infra.py storage)
	$(INFRA) storage $(patsubst storage-%,%,$@)

mail-plan mail-up mail-status: ## the verification mails through SES: identity, DNS, sender, templates (infra.py mail)
	$(INFRA) mail $(patsubst mail-%,%,$@)

sms-plan sms-up sms-status: ## SMS codes through Aliyun: the RAM user that may only send them, its key (infra.py sms)
	$(INFRA) sms $(patsubst sms-%,%,$@)

sms-test: ## one registration code to PHONE=... with the server's key
	@test -n "$(PHONE)" || { echo "set PHONE=1xxxxxxxxxx"; exit 1; }
	$(INFRA) sms test $(PHONE)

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
local-backup: ## deploy/cloud/local/ (keys, secrets, signing material) and the VM's SSH key in a password-protected 7z to keep offline
	@echo "the archive's password is asked twice (nothing shows while typing); 7-Zip on Windows opens the file"
	@python3 deploy/cloud/local_backup.py --keep-ssh-key
	@if command -v 7z >/dev/null; then \
		7z a -t7z -mhe=on -bsp0 -p "$(LOCAL_BACKUP)" deploy/cloud/local '-xr!commandline-tools-*.zip' '-xr!.tccli-*' '-xr!*.7z' && \
		chmod 600 "$(LOCAL_BACKUP)" && \
		echo "$(LOCAL_BACKUP): copy it to a USB drive or a second disk; keep the password in a password manager"; \
	else $(PY7ZR_READY); $(PY7ZR) deploy/cloud/local_backup.py "$(LOCAL_BACKUP)"; fi

# only a LOCAL_BACKUP given: else the newest 7z in deploy/cloud/local/, then in ~
RESTORE_FROM = $(if $(filter command line environment,$(origin LOCAL_BACKUP)),"$(LOCAL_BACKUP)")
local-restore: ## deploy/cloud/local/ on another machine from a 7z of make local-backup (the newest in deploy/cloud/local/ or ~, or LOCAL_BACKUP=FILE): new files added, one here already left alone; the SSH key into ~/.ssh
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
