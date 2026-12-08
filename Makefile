# Test, run, deploy and release the follow-trade app (docs/follow_app.md,
# docs/cloud.md). Secrets never go in here: the server reads /etc/followapp.env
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

.PHONY: help test test-server test-mobile test-cloud e2e e2e-remote server admin backup \
        deploy-server install-service server-status server-logs \
        cloud-plan cloud-up cloud-bootstrap cloud-deploy cloud-restore cloud-test cloud-test-here cloud-admin cloud-console cloud-key cloud-rotate \
        cloud-status cloud-logs \
        cloud-down cloud-cycle cloud-vm storage-plan storage-up storage-status \
        mail-plan mail-up mail-status sms-plan sms-up sms-status sms-test harmony-tools \
        harmony-signing local-backup web release-clean-tests \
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

e2e: ## the end-to-end tests in a browser: console and web app against a local server (docs/testing.md)
	cd mobile && $(NPM) ci && CI=1 npx expo export --platform web --output-dir dist-web
	$(UV) sync --group e2e
	$(UV) run --group e2e playwright install chromium
	$(UV) run --group e2e pytest e2e -q

e2e-remote: ## the same against a test server: E2E_BASE_URL=https://... E2E_CONSOLE_PASSWORD=... [E2E_PUBLISH=1]
	@[ -n "$$E2E_BASE_URL" ] && [ -n "$$E2E_CONSOLE_PASSWORD" ] || { echo "set E2E_BASE_URL and E2E_CONSOLE_PASSWORD"; exit 1; }
	$(UV) sync --group e2e
	$(UV) run --group e2e playwright install chromium
	$(UV) run --group e2e pytest e2e -q

test-cloud: ## infra.py against a fake tccli, shellcheck of the cloud scripts
	cd deploy/cloud && $(UV) run --no-progress python -m unittest -q infra_test
	shellcheck deploy/cloud/cloud.sh

# ---- local ----
server: ## run the server locally with .env
	$(LOAD_ENV) $(UV) run followapp-server --host 0.0.0.0 --port 8800

admin: ## open the admin UI with .env
	$(LOAD_ENV) $(UV) run followapp-admin web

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

# ---- cloud (Tencent Cloud through tccli, docs/cloud.md) ----
# An hourly VM in CLOUD_ENV (default test) exists only while something is
# tested: cloud-up makes it and points test-api.dragon-quant0.site and
# app.dragon-quant0.site (the web app) at it, cloud-deploy puts the server on
# it, cloud-test runs the network test on GitHub Actions (cloud-test-here: from
# this machine), cloud-admin opens the admin console on it (cloud-console: where
# the admin signs in to the console the server serves itself), cloud-down destroys
# it. cloud-cycle does up, test and down and always ends with cloud-down, even
# after a failure: no VM is left running.
CLOUD_ENV ?= test
INFRA = $(UV) run --no-progress python deploy/cloud/infra.py --env $(CLOUD_ENV)
CLOUD = CLOUD_ENV=$(CLOUD_ENV) bash deploy/cloud/cloud.sh

cloud-plan: ## what cloud-up would make, checked by the cloud (dry run), and its price
	$(INFRA) plan

cloud-up: ## make the VM, firewall, DNS records; then bootstrap, deploy and restore the last backup
	$(INFRA) up
	$(MAKE) cloud-bootstrap cloud-deploy cloud-restore

cloud-vm: ## the VM and its DNS records
	$(INFRA) status

cloud-bootstrap cloud-deploy cloud-restore cloud-test cloud-test-here cloud-admin cloud-console cloud-status cloud-logs: ## (cloud.sh bootstrap / deploy / restore / test / test-here / admin / console / status / logs)
	$(CLOUD) $(patsubst cloud-%,%,$@)

KEY ?= joinquant
cloud-key: ## a publish key on the server for the quant system (KEY=joinquant): into deploy/cloud/local/KEY-ENV.key
	$(CLOUD) key $(KEY)

ROTATE ?= admin console
cloud-rotate: ## new server secrets, deployed: ROTATE="admin console" (default) or with secret (logs every member out)
	$(CLOUD) rotate $(ROTATE)

cloud-down: ## delete the DNS records, destroy the VM
	$(INFRA) down

cloud-cycle: ## up, deploy, test, down (down even after a failure)
	$(MAKE) cloud-up; s=$$?; \
	if [ $$s = 0 ]; then $(MAKE) cloud-test; s=$$?; fi; \
	$(MAKE) cloud-down; d=$$?; [ $$s = 0 ] && exit $$d; exit $$s

storage-plan storage-up storage-status: ## the backup bucket and the CAM users (infra.py storage)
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

release-clean-tests: ## delete the GitHub releases and tags of the test versions (v*-test.*), after asking
	@tags=$$(gh release list --limit 200 --json tagName --jq '.[] | select(.tagName | contains("-test.")) | .tagName'); \
	if [ -z "$$tags" ]; then echo "no test release"; exit 0; fi; \
	echo "$$tags"; read -r -p "delete these releases and their tags? [y/N] " answer; \
	if [ "$$answer" = y ]; then for tag in $$tags; do gh release delete "$$tag" --cleanup-tag --yes; done; fi

LOCAL_BACKUP ?= $(HOME)/followapp-local-$(shell date +%Y%m%d).7z
local-backup: ## deploy/cloud/local/ (keys, secrets, signing material) in a password-protected 7z to keep offline
	@echo "the archive's password is asked twice (nothing shows while typing); 7-Zip on Windows opens the file"
	@if command -v 7z >/dev/null; then \
		7z a -t7z -mhe=on -p "$(LOCAL_BACKUP)" deploy/cloud/local '-xr!commandline-tools-*.zip' '-xr!.tccli-*' '-xr!*.7z' && \
		echo "$(LOCAL_BACKUP): copy it to a USB drive or a second disk; keep the password in a password manager"; \
	else $(UV) run --no-project --with py7zr python deploy/cloud/local_backup.py "$(LOCAL_BACKUP)"; fi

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
