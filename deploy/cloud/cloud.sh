#!/bin/bash
# The followapp server on a cloud VM, from the build machine (docs/04_cloud.md);
# the Makefile's cloud-* targets call this.
#
#   cloud.sh bootstrap   Caddy, uv, the followapp user and its directories on the VM
#   cloud.sh deploy      the server code, /etc/followapp.env and /etc/followapp.secrets,
#                        the systemd unit and the Caddyfile; restart and wait for /health
#   cloud.sh restore [FILE]  the last backup from COS (or FILE, make storage-download's)
#                        into the new, empty server (cloud-up)
#   cloud.sh start-empty an empty start remembered (cloud-up EMPTY=1)
#   cloud.sh backup      the backup to COS now (cloud-down runs it first)
#   cloud.sh test        cloud_test.py, the network test, on GitHub Actions against the
#                        public address (.github/workflows/cloud-test.yml)
#   cloud.sh test-here   the same from this machine (through its proxy)
#   cloud.sh admin [LEVEL]  the admin console on this machine, on the deployed server; it
#                        logs errors only (LEVEL info: every request too)
#   cloud.sh console     the address and user of the console the server itself serves
#   cloud.sh key NAME    a publish key for the quant system, into local/NAME-<env>.key
#   cloud.sh rotate ...  new admin token / console password / FOLLOWAPP_SECRET, deployed
#   cloud.sh status      what runs, memory and disk
#   cloud.sh logs        the server's journal, followed
#   cloud.sh remove [force]  a tenant's: the backup to COS and a copy of its data here (not with
#                        force), then followapp off the host by its record and a check that nothing
#                        of it is left there; the host, its front and DNS stay
#   cloud.sh site        what deploy gives the front: a tenant's site, or followapp's own Caddyfile
#   cloud.sh files DIR   a tenant's: the files deploy installs on the host, staged into DIR
#                        (TENANT_LISTEN and TENANT_PROXIES as kario_tcloud.tenant check gives them)
#
# A tenant ([host] mode = "tenant" in infra.toml, docs/04_cloud.md) runs on a host another
# project keeps, through kario-tcloud's tenant module (kario_tcloud.tenant, [host] and
# [service]): no Caddy, uv or sshd settings of its own on the host, no package that upgrades the
# host's; the server under the followapp user in followapp.slice on [service] port, its site in
# the host's Caddy (or an Ingress for k3s's Traefik: the API and the console only), uv in
# /opt/followapp/bin. bootstrap and deploy do that; remove takes it away.
#
# CLOUD_DOMAIN is the server's names, comma-separated (Caddy gets a
# certificate for each; the first is its address), CLOUD_ADMIN_DOMAIN the
# name of the admin console alone, CLOUD_TEST_DOMAIN the VM's own (the tests).
# CLOUD_HOST is user@address or an ssh config Host; unset, the VM
# deploy/cloud/infra.py made for CLOUD_ENV (make cloud-up). kario_tcloud.remote
# (vendored beside this file) reaches it as CLOUD_TRANSPORT says (infra.py env:
# infra.toml's vm.transport): tat (the VM's agent runs the commands, an HTTPS
# API call from here), ssh, or auto (a CLOUD_HOST of one's own: SSH where it
# answers, else TAT for CLOUD_INSTANCE in CLOUD_REGION). TAT keeps every
# command, a plain stdin and the output in the account's records, and these
# commands carry the server's secrets both ways: through TAT each goes sealed
# (kario_tcloud.xfer: stdin and stdout encrypted for the other end, the large
# ones through the environment's transfer bucket CLOUD_XFER_BUCKET, this
# machine's key in CLOUD_XFER_KEYS; infra.py env gives both), never plain.
# CLOUD_DOMAIN is the server's name, with a Let's Encrypt certificate through
# Caddy; empty, the VM's address with Caddy's own CA, which the test then trusts. Secrets
# never go on a command line: they reach the VM through the connection's
# stdin. deploy/cloud/local/ (not in git) keeps server-<env>.env (made once:
# FOLLOWAPP_SECRET and the admin token, keep them for a restore; add the
# owner's settings there), server-cloud.env (infra.py storage up),
# server-mail.env (mail up), server-sms.env (sms up) and jpush.env (the JPush
# AppKey and Master Secret, from the JPush console). A test deployment
# logs the verification codes for the reserved test domains (example.com:
# cloud_test.py registers with them and reads the codes) and sends the
# others.
# shellcheck disable=SC2016
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
LOCAL=${CLOUD_LOCAL:-$here/local}
ENV_NAME=${CLOUD_ENV:-test}
UV_VERSION=${UV_VERSION:-0.13.12}
command -v python3 >/dev/null || { echo "cloud: python3 is not on PATH" >&2; exit 1; }
# own, or tenant on another project's host ([host] mode): a tenant's host is [host]'s alone
MODE=$(python3 "$here/infra.py" --env "$ENV_NAME" mode) || exit 1
if [ "$MODE" = tenant ] || { [ -z "${CLOUD_HOST:-}" ] && [ -f "$LOCAL/infra-$ENV_NAME.json" ]; }; then
	vars=$(python3 "$here/infra.py" --env "$ENV_NAME" env) || exit 1
	eval "$vars"
fi
HOST=${CLOUD_HOST:-}

die() { echo "cloud: $*" >&2; exit 1; }
say() { printf '== %s\n' "$*"; }
# what this machine lacks when the server was made on another one
ELSEWHERE="copy deploy/cloud/local/ from the machine that made it (make local-backup there; the 7z into deploy/cloud/local/ here, then make local-restore); a VM made there again later: make cloud-adopt here. The admin console needs none of this: open https://admin.<domain>/console/ in a browser"
[ -n "$HOST" ] || [ "$MODE" = tenant ] || die "no VM of CLOUD_ENV=$ENV_NAME known on this machine ($LOCAL/infra-$ENV_NAME.json is written by make cloud-up on the machine that made it): $ELSEWHERE; or set CLOUD_HOST for a server of your own"
rmt() { PYTHONPATH="$here" python3 -m kario_tcloud.remote "$@"; }
# kario_tcloud.tenant for this environment: followapp as a tenant on another project's host
tn() {
	PYTHONPATH="$here" python3 -m kario_tcloud.tenant --settings "$here/infra.toml" --local "$LOCAL" --env "$ENV_NAME" \
		--tag followapp-cloud "$@"
}
tenant() { [ "$MODE" = tenant ]; }
export CLOUD_HOST=$HOST CLOUD_SSH_OPTS=${CLOUD_SSH_OPTS:-} CLOUD_INSTANCE=${CLOUD_INSTANCE:-} CLOUD_REGION=${CLOUD_REGION:-} \
	CLOUD_XFER_BUCKET=${CLOUD_XFER_BUCKET:-} CLOUD_XFER_KEYS=${CLOUD_XFER_KEYS:-$LOCAL/xfer}
# decided once (auto asks SSH), for every command after it
TRANSPORT=$(CLOUD_TRANSPORT=${CLOUD_TRANSPORT:-auto} rmt choose) || exit 1
export CLOUD_TRANSPORT=$TRANSPORT

sealed() {
	[ "$TRANSPORT" != tat ] || [ -n "$CLOUD_XFER_BUCKET" ] ||
		die "through TAT the commands go sealed, and CLOUD_XFER_BUCKET (the environment's transfer bucket; infra.py env gives it) is not set: plain TAT would keep the server's secrets in its records"
}

# remote_in SCRIPT [ARG...]: SCRIPT runs as root on the VM (bash -c), the
# ARGs are its $1...; stdin and stdout are passed through (through TAT,
# sealed: stdin sent ahead, stdout once it is done, stderr's end apart).
# remote: the same with no stdin. No secret goes in SCRIPT or the ARGs:
# sealing covers stdin and stdout only.
remote_in() {
	local script="set -euo pipefail; $1"
	shift
	sealed
	rmt run --stdin -- "$script" "$@"
}
remote() { remote_in "$@" < /dev/null; }

# remote_command: what runs one command string as root on the VM (cloud_test.py).
remote_command() {
	sealed
	printf 'env PYTHONPATH=%q python3 -m kario_tcloud.remote' "$here"
	printf ' %q' --transport "$TRANSPORT" --host "$HOST" --ssh-key "${CLOUD_SSH_KEY:-}" --ssh-opts "$CLOUD_SSH_OPTS" \
		--instance "$CLOUD_INSTANCE" --region "$CLOUD_REGION" --xfer-bucket "$CLOUD_XFER_BUCKET" \
		--xfer-keys "$CLOUD_XFER_KEYS" --xfer-dir "${CLOUD_XFER_DIR:-}" run --
}

# The server's settings whose names say they are secrets: deploy puts them into
# /etc/followapp.secrets, which systemd hands to the service alone as a credential
# (deploy/followapp.service), and the others into /etc/followapp.env.
SECRET_NAMES='^[A-Z0-9_]*(SECRET|_KEY|TOKEN|PASSWORD)[A-Z0-9_]*='
# the server's address on the VM: 127.0.0.1:8800 on followapp's own, a tenant's in /etc/followapp/listen
VM_APP='A=$(cat /etc/followapp/listen 2>/dev/null || echo 127.0.0.1:8800)'
# the admin token on the VM, for a curl to the server there (and its address); it never leaves the VM
VM_ADMIN_TOKEN=$VM_APP'; T=$(sed -n "s/^FOLLOWAPP_ADMIN_TOKEN=//p" /etc/followapp.secrets)'
# where uv is on the VM: /usr/local/bin on followapp's own, a tenant's in its own directory with its cache and
# its lock files (uv's go to the temporary directory) there too: root's home and /tmp are the host's
UV_BIN=uv UV_CACHE=
if [ "$MODE" = tenant ]; then UV_BIN=/opt/followapp/bin/uv UV_CACHE=/opt/followapp/.cache; fi

# A new value of one of the server's own secrets (server_env makes them, rotate again).
new_secret() {
	case $1 in
	FOLLOWAPP_SECRET) openssl rand -hex 32 ;;
	FOLLOWAPP_ADMIN_TOKEN) openssl rand -hex 24 ;;
	# no 0/O/1/l/I, the admin types it
	FOLLOWAPP_CONSOLE_PASSWORD) openssl rand -base64 48 | tr -dc 'A-HJ-NP-Za-km-z2-9' | cut -c1-16 ;;
	*) die "no new value for $1" ;;
	esac
}

# The server's own secrets, in $LOCAL/server-$ENV_NAME.env: deploy makes those the server has
# not got yet (make_secrets, after same_secrets), nothing else does. Made anywhere else they
# would not be the server's: the admin token would not work, and a deploy would give the server
# another FOLLOWAPP_DATA_KEY (its members' contact details unreadable) and FOLLOWAPP_SECRET
# (every login gone).
make_secrets() {
	local f=$LOCAL/server-$ENV_NAME.env
	if [ ! -f "$f" ]; then
		mkdir -p "$LOCAL" && chmod 700 "$LOCAL"
		say "$f (new secrets; keep them, a restore needs the same FOLLOWAPP_SECRET)"
		(umask 077 && {
			echo "# make cloud-deploy wrote this for CLOUD_ENV=$ENV_NAME; add the owner's settings here"
			echo "FOLLOWAPP_SECRET=$(new_secret FOLLOWAPP_SECRET)"
			echo "FOLLOWAPP_DATA_KEY=$(openssl rand -base64 32)"
			echo "FOLLOWAPP_ADMIN_TOKEN=$(new_secret FOLLOWAPP_ADMIN_TOKEN)"
			if [ "$ENV_NAME" != prod ]; then
				echo "# test deployments: codes for example.com addresses go to the log (cloud_test.py reads them)"
				echo "FOLLOWAPP_LOG_CODES=1"
			fi
		} > "$f")
	fi
	if ! grep -q '^FOLLOWAPP_DATA_KEY=' "$f"; then
		say "$f: a new FOLLOWAPP_DATA_KEY (it encrypts the members' contact details; keep it)"
		(umask 077 && echo "FOLLOWAPP_DATA_KEY=$(openssl rand -base64 32)" >> "$f")
	fi
	# the admin console on the server (/console/): its built-in account's password, made once
	if ! grep -q '^FOLLOWAPP_CONSOLE_PASSWORD=' "$f"; then
		say "$f: a new FOLLOWAPP_CONSOLE_PASSWORD (the console at /console/, user admin)"
		(umask 077 && echo "FOLLOWAPP_CONSOLE_PASSWORD=$(new_secret FOLLOWAPP_CONSOLE_PASSWORD)" >> "$f")
	fi
	# the web app's Web Push key: browsers subscribe to it, so it never changes
	if ! grep -q '^FOLLOWAPP_VAPID_KEY=' "$f"; then
		say "$f: a new FOLLOWAPP_VAPID_KEY (Web Push; keep it)"
		local site=${CLOUD_DOMAIN:-$(address)}
		(umask 077 && {
			echo "FOLLOWAPP_VAPID_KEY=$(openssl ecparam -name prime256v1 -genkey -noout -outform DER | base64 -w0)"
			echo "FOLLOWAPP_VAPID_SUBJECT=https://${site%%,*}"
		} >> "$f")
	fi
}

server_env() {
	local f=$LOCAL/server-$ENV_NAME.env
	[ -f "$f" ] || die "no $f: the server's secrets are kept on the machine that deployed it; $ELSEWHERE"
	# the environment's own backup object in the bucket (followapp/server/backup.py object_for)
	echo "FOLLOWAPP_ENV=$ENV_NAME"
	# the members' name (not the test's, not the console's): a reseller's guide names it
	local name
	local domains=${CLOUD_DOMAIN:-}
	for name in ${domains//,/ }; do
		[ "$name" = "${CLOUD_TEST_DOMAIN:-}" ] || { echo "FOLLOWAPP_APP_URL=https://$name"; break; }
	done
	echo "FOLLOWAPP_DB=/var/lib/followapp/followapp.db"
	echo "FOLLOWAPP_SNAPSHOT_DIR=/var/lib/followapp/snapshots"
	cat "$f"
	[ ! -f "$LOCAL/server-cloud.env" ] || cat "$LOCAL/server-cloud.env"
	[ ! -f "$LOCAL/server-mail.env" ] || cat "$LOCAL/server-mail.env"
	[ ! -f "$LOCAL/server-sms.env" ] || cat "$LOCAL/server-sms.env"
	[ ! -f "$LOCAL/jpush.env" ] || cat "$LOCAL/jpush.env"
}

# NAME and a short hash of its value for each NAME=value line on stdin, the last of a name
# counting (as for the server): secrets compared without showing them. Runs on the VM too.
secret_hashes() {
	local line
	while IFS= read -r line; do
		case $line in [A-Z]*=*) ;; *) continue ;; esac
		printf '%s %s\n' "${line%%=*}" "$(printf %s "${line#*=}" | sha256sum | cut -c1-16)"
	done | tac | LC_ALL=C sort -s -u -k1,1
}

# A deploy never changes a secret the server has: the names it has that this machine lacks or
# has another value of (an older local/, say a 7z from before a change), cloud-rotate's own
# (ROTATING) aside. Empty when they agree.
same_secrets() {
	local ours theirs
	ours=$(server_env | grep -E "$SECRET_NAMES" | secret_hashes)
	theirs=$(remote "$(declare -f secret_hashes); secret_hashes < /etc/followapp.secrets")
	LC_ALL=C comm -23 <(echo "$theirs") <(echo "$ours") | cut -d' ' -f1 |
		grep -vxF -f <(tr ' ' '\n' <<< "${ROTATING:-}" | grep .) || true
}

env_value() { server_env | sed -n "s/^$1=//p" | tail -n 1; }

# shellcheck disable=SC2086
address() {
	if [ -n "${CLOUD_ADDRESS:-}" ]; then
		echo "$CLOUD_ADDRESS"
	else
		ssh -G ${CLOUD_SSH_OPTS:-} "$HOST" | awk '$1 == "hostname" {print $2}'
	fi
}

caddyfile() {
	local app="" test="" admin=${CLOUD_ADMIN_DOMAIN:-} name ip=""
	# a client that comes to the address names no server (SNI): Caddy takes that one's certificate then
	[ -n "${CLOUD_DOMAIN:-}" ] || ip=$(address)
	if [ -n "${CLOUD_EMAIL:-}" ] || [ -n "$ip" ]; then
		printf '{\n'
		[ -z "${CLOUD_EMAIL:-}" ] || printf '\temail %s\n' "$CLOUD_EMAIL"
		[ -z "$ip" ] || printf '\tdefault_sni %s\n' "$ip"
		printf '}\n\n'
	fi
	snippets
	if [ -z "${CLOUD_DOMAIN:-}" ]; then
		# the VM's address with Caddy's own CA: everything on it
		printf 'https://%s {\n\ttls internal\n\timport common\n\timport console\n\timport app\n}\n' "$ip"
		return
	fi
	# the members' names: the app, the API and the download page, the console on its own
	# name (no hint of it on theirs: /console is not found there); the VM's own name
	# (CLOUD_TEST_DOMAIN) everything, for the tests
	for name in ${CLOUD_DOMAIN//,/ }; do
		if [ "$name" = "${CLOUD_TEST_DOMAIN:-}" ]; then test=$name; else app="${app:+$app, }$name"; fi
	done
	if [ -n "$app" ]; then
		printf '%s {\n\timport common\n' "$app"
		if [ -n "$admin" ]; then
			printf '\thandle /console* {\n\t\trespond 404\n\t}\n'
		else
			printf '\timport console\n'
		fi
		printf '\timport app\n}\n\n'
	fi
	[ -z "$test" ] || printf '%s {\n\timport common\n\timport console\n\timport app\n}\n\n' "$test"
	[ -z "$admin" ] || printf '%s {\n\timport common\n\timport console\n\tredir / /console/\n\thandle {\n\t\trespond 404\n\t}\n}\n' "$admin"
}

# What every site of followapp's imports: (common), (console), (app)
snippets() {
	cat <<'EOF'
(common) {
	# the largest request is a restore of a snapshot (kilobytes today)
	request_body {
		max_size 10MB
	}
	encode zstd gzip
	header {
		Strict-Transport-Security "max-age=31536000"
		X-Content-Type-Options "nosniff"
		Referrer-Policy "no-referrer"
		-Server
	}
	# the API on every name (the apps, the quant system, the console's own calls)
	@api path /api/* /admin/* /ws /health
	handle @api {
		reverse_proxy 127.0.0.1:8800
	}
}

(console) {
	@console path /console /console/*
	handle @console {
		reverse_proxy 127.0.0.1:8800
	}
}

(app) {
	# the download page and the newest release's APK (deploy); a page without scripts
	redir /download /download/
	handle /download/* {
		root * /opt/followapp
		header Content-Security-Policy "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
		header Cache-Control "no-cache"
		header /download/followapp.apk Content-Type "application/vnd.android.package-archive"
		file_server
	}
	# the web app (make web): its own files only, the API on the same origin; the
	# bundles carry their hash in the name, everything else is checked every time
	handle /_expo/* {
		root * /opt/followapp/web
		header Cache-Control "public, max-age=31536000, immutable"
		file_server
	}
	handle {
		root * /opt/followapp/web
		header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self' wss://{host}; worker-src 'self'; manifest-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
		header Cache-Control "no-cache"
		header /manifest.webmanifest Content-Type "application/manifest+json"
		try_files {path} /index.html
		file_server
	}
}

EOF
}

# followapp's site for the host's Caddy when it is a tenant there: one site block for its names
# ([host] name) with the snippets' contents in it (a snippet's name would be global in the host's
# config; no global options: the host's Caddyfile has them), the server on [service] port
tenant_site() {
	echo "# followapp on this host: written by deploy/cloud/cloud.sh (tenant, docs/04_cloud.md); make cloud-down removes it"
	echo "$CLOUD_DOMAIN {"
	snippets | awk '/^\((common|console|app)\) \{$/ {on = 1; next} on && /^\}$/ {on = 0; next} on' |
		sed "s/127\.0\.0\.1:8800/127.0.0.1:$CLOUD_TENANT_PORT/"
	echo "}"
}

# uv $UV_VERSION at $1 on the VM (/usr/local/bin/uv on followapp's own, a tenant's in its own
# directory): there, from GitHub (checked against its digest), or streamed from this machine
install_uv() {
	if remote '[ "$("$2" --version 2>/dev/null | cut -d" " -f2)" = "$1" ]' "$UV_VERSION" "$1"; then
		echo "uv $UV_VERSION: there"
	elif remote 'base=https://github.com/astral-sh/uv/releases/download/$1/uv-x86_64-unknown-linux-gnu.tar.gz
d=$(mktemp -d) && trap '"'"'rm -rf "$d"'"'"' EXIT && cd "$d" &&
curl -fsSL --max-time 120 -o uv.tgz "$base" && curl -fsSL --max-time 30 -o uv.sha256 "$base.sha256" &&
[ "$(sha256sum < uv.tgz | cut -d" " -f1)" = "$(cut -d" " -f1 uv.sha256)" ] &&
tar -xzf uv.tgz --strip-components=1 -C "$(dirname "$2")" uv-x86_64-unknown-linux-gnu/uv' "$UV_VERSION" "$1"; then
		echo "uv $UV_VERSION: from GitHub"
	else
		say "uv from this machine (GitHub not reachable from the VM)"
		[ "$(uv --version | cut -d' ' -f2)" = "$UV_VERSION" ] || die "local uv is not $UV_VERSION"
		gzip -c "$(command -v uv)" | remote_in 'gunzip -c > "$1.part" && chmod 755 "$1.part" && mv "$1.part" "$1"' "$1"
	fi
}

bootstrap() {
	if tenant; then
		tenant_check
		tenant_prepare
		return
	fi
	say "packages, the followapp user, directories"
	remote 'export DEBIAN_FRONTEND=noninteractive
apt-get update -q >/dev/null
apt-get install -yq caddy curl ca-certificates >/dev/null
id followapp >/dev/null 2>&1 || useradd --system --home-dir /var/lib/followapp --shell /usr/sbin/nologin followapp
install -d -o followapp -g followapp -m 700 /var/lib/followapp /var/lib/followapp/snapshots
install -d -m 755 /opt/followapp /opt/followapp/web'
	install_uv /usr/local/bin/uv
}

# ---- a tenant on another project's host ([host] mode = "tenant", docs/04_cloud.md) ----

# Whether followapp may be a tenant on the host as [host] and [service] say, read before anything
# changes (kario_tcloud.tenant check: its front runs, the name and the port are nobody else's,
# Python is new enough, the host keeps [host] min_available_mb besides the slice): TENANT_LISTEN
# (where the server listens), TENANT_PROXIES, TENANT_ISSUER
tenant_check() {
	local vars
	vars=$(tn check) || die "followapp may not be a tenant on ${CLOUD_INSTANCE:-$HOST} as infra.toml says (above): nothing changed there"
	eval "$vars"
}

# The followapp user and its directories (kario_tcloud.tenant prepare; no package: uv brings
# what the server needs), uv in /opt/followapp/bin
tenant_prepare() {
	say "the followapp user and its directories (kario_tcloud.tenant prepare), uv in /opt/followapp/bin"
	tn prepare || die "kario_tcloud.tenant prepare (above)"
	remote 'install -d -o followapp -g followapp -m 700 /var/lib/followapp/snapshots
install -d -m 755 /opt/followapp/web /opt/followapp/bin'
	install_uv "$UV_BIN"
}

# kario_tcloud.tenant install's stdin, staged in $1: the settings, the secrets, the unit as it is,
# followapp.slice and the unit's drop-in (the server on TENANT_LISTEN and [service] port, taking
# X-Forwarded-For from TENANT_PROXIES, in the slice), the server's address for the scripts here
# (/etc/followapp/listen)
tenant_files() {
	local d=$1 start units=$1/etc/systemd/system
	start=$(sed -n 's/^ExecStart=//p' "$repo/deploy/followapp.service")
	[[ $start == *"--host 127.0.0.1 --port 8800 --forwarded-allow-ips 127.0.0.1"* ]] ||
		die "followapp.service's ExecStart is not what the tenant's drop-in rewrites"
	start=${start/--host 127.0.0.1 --port 8800 --forwarded-allow-ips 127.0.0.1/--host $TENANT_LISTEN --port $CLOUD_TENANT_PORT --forwarded-allow-ips $TENANT_PROXIES}
	install -d -m 755 "$d/etc/followapp" "$units/followapp.service.d"
	(umask 077 && server_env | grep -Ev "$SECRET_NAMES" > "$d/etc/followapp.env" &&
		server_env | grep -E "$SECRET_NAMES" > "$d/etc/followapp.secrets")
	printf '%s:%s\n' "$TENANT_LISTEN" "$CLOUD_TENANT_PORT" > "$d/etc/followapp/listen"
	install -m 644 "$repo/deploy/followapp.service" "$units/followapp.service"
	tn slice > "$units/followapp.slice"
	tn dropin followapp --listen "$TENANT_LISTEN" --exec-start "$start" > "$units/followapp.service.d/tenant.conf"
	chmod 644 "$d/etc/followapp/listen" "$units/followapp.slice" "$units/followapp.service.d/tenant.conf"
}

# The files of tenant_files through kario_tcloud.tenant install (each checked to be followapp's,
# recorded), the server restarted; then the site in the host's front and its health through it
deploy_tenant() {
	local stage
	say "/etc/followapp.env, /etc/followapp.secrets, the systemd unit, followapp.slice and its drop-in (kario_tcloud.tenant install); restart"
	stage=$(mktemp -d)
	tenant_files "$stage"
	if ! tar -C "$stage" -cf - . | tn install followapp.service; then
		rm -rf "$stage"
		die "kario_tcloud.tenant install (above)"
	fi
	rm -rf "$stage"
	if [ "$CLOUD_FRONT" = caddy ]; then
		tenant_site | tn front || die "the host's Caddy (above)"
	else
		tn front --listen "$TENANT_LISTEN" --issuer "$TENANT_ISSUER" < /dev/null || die "the host's Traefik (above)"
	fi
	tn health --listen "$TENANT_LISTEN" || die "followapp does not answer through the host's $CLOUD_FRONT (above)"
}

# A tenant off its host: the backup to COS and a copy of its data here (local/backups/tenant-<env>/,
# kario_tcloud.tenant backup: /var/lib/followapp, checked file by file), not with force; then
# kario_tcloud.tenant remove: by the host's record, then the host asked for anything of
# followapp's left (it fails when there is)
remove() {
	tenant || die "remove is a tenant's ([host] mode = tenant): followapp's own VM goes with make cloud-down"
	if [ "${1:-}" != force ]; then
		backup_now
		say "a copy of followapp's data here (kario_tcloud.tenant backup)"
		tn backup "$LOCAL/backups/tenant-$ENV_NAME" || die "no copy of the data (above): nothing removed (FORCE=1 removes without one)"
	fi
	say "followapp off ${CLOUD_INSTANCE:-$HOST}: its unit, followapp.slice, its site, files, data, user; the host, its front and DNS stay"
	tn remove || die "kario_tcloud.tenant remove failed (above): make cloud-down again"
}

# /download/: the page (deploy/download/index.html) and the APK of the repository's newest
# release (not a pre-release, gh here), which the VM fetches from GitHub itself (too big for
# TAT's stdin) when it changed, checked against GitHub's digest. No release: the page alone.
download_page() {
	local site=${CLOUD_DOMAIN:-$(address)} tag="" name="" url="" digest=""
	site=https://${site%%,*}
	IFS=$'\t' read -r tag name url digest < <(cd "$repo" && gh release view --json tagName,assets --jq \
		'[.tagName] + ([.assets[] | select(.name | endswith(".apk"))][0] | [.name, .url, ((.digest // "") | sub("^sha256:"; ""))]) | @tsv' \
		2>/dev/null) || true
	say "download page (/download/)${tag:+ with the APK of $tag}"
	sed -e "s#{{SITE}}#$site#g" -e "s#{{VERSION}}#${tag:-—}#g" "$repo/deploy/download/index.html" |
		remote_in 'dir=/opt/followapp/download
install -d -m 755 "$dir"
cat > "$dir/index.html.part"
# a release of the same version made again is another APK: its digest tells
if [ -n "$2" ] && [ "$(cat "$dir/release" 2>/dev/null || true)" != "$1 $2 $4" ]; then
	if curl -fsSL --max-time 600 -o "$dir/followapp.apk.part" "$3" &&
		{ [ -z "$4" ] || [ "$(sha256sum < "$dir/followapp.apk.part" | cut -d" " -f1)" = "$4" ]; }; then
		chmod 644 "$dir/followapp.apk.part" && mv "$dir/followapp.apk.part" "$dir/followapp.apk"
		echo "$1 $2 $4" > "$dir/release"
		echo "APK $2 of $1"
	else
		rm -f "$dir/followapp.apk.part"
		echo "warning: the APK of $1 was not fetched from GitHub (or did not match its digest); the page keeps the one before" >&2
	fi
fi
chmod 644 "$dir/index.html.part" && mv "$dir/index.html.part" "$dir/index.html"' "$tag" "$name" "$url" "$digest"
}

deploy() {
	if tenant; then
		tenant_check
	else
		remote 'command -v uv >/dev/null && command -v caddy >/dev/null' || die "no uv or caddy on $HOST (make cloud-bootstrap)"
	fi
	# a new server gets new secrets; one that has them keeps them
	if [ ! -f "$LOCAL/server-$ENV_NAME.env" ]; then
		remote 'test ! -s /etc/followapp.secrets' || die "$HOST has its secrets already, $LOCAL/server-$ENV_NAME.env does not: $ELSEWHERE"
	elif remote 'test -s /etc/followapp.secrets'; then
		local differ
		differ=$(same_secrets)
		[ -z "$differ" ] || die "$HOST has other values of $(echo "$differ" | paste -sd, -) than $LOCAL/server-$ENV_NAME.env (an older copy of deploy/cloud/local/?): the server's are kept, nothing was changed; $ELSEWHERE"
	fi
	make_secrets
	! tenant || tenant_prepare
	local files=(followapp pyproject.toml uv.lock) lock
	lock=$(sha256sum < "$repo/uv.lock" | cut -d' ' -f1)
	if [ "$(remote 'sha256sum < /opt/followapp/uv.lock 2>/dev/null | cut -d" " -f1 || true')" = "$lock" ]; then
		files=(followapp pyproject.toml)
	fi
	say "code ($(git -C "$repo" rev-parse --short HEAD)$(git -C "$repo" diff --quiet HEAD -- followapp pyproject.toml uv.lock || echo ', with local changes'); ${files[*]})"
	git -C "$repo" ls-files -z -- "${files[@]}" | tar -C "$repo" --null -T - -cJf - |
		remote_in 'cd /opt/followapp && rm -rf followapp && tar -xJf - &&
{ [ -z "$2" ] || install -d -m 700 "$2/tmp"; } &&
env ${2:+UV_CACHE_DIR=$2/uv TMPDIR=$2/tmp} UV_PYTHON_DOWNLOADS=never "$1" sync --frozen --no-progress -q' "$UV_BIN" "$UV_CACHE"
	if [ -d "$repo/mobile/dist-web" ]; then
		say "web app (mobile/dist-web)"
		tar -C "$repo/mobile/dist-web" -czf - . |
			remote_in 'rm -rf /opt/followapp/web.new && install -d -m 755 /opt/followapp/web.new &&
tar -xzf - -C /opt/followapp/web.new && chmod -R a+rX /opt/followapp/web.new &&
rm -rf /opt/followapp/web.old && { [ ! -d /opt/followapp/web ] || mv /opt/followapp/web /opt/followapp/web.old; } &&
mv /opt/followapp/web.new /opt/followapp/web && rm -rf /opt/followapp/web.old'
	fi
	download_page
	if tenant; then
		deploy_tenant
		return
	fi
	say "/etc/followapp.env, /etc/followapp.secrets, systemd unit, Caddyfile"
	{
		server_env | sed -E -e "/$SECRET_NAMES/{s/^/S /;b" -e "}" -e 's/^/E /'
		sed 's/^/U /' "$repo/deploy/followapp.service"
		caddyfile | sed 's/^/C /'
	} | remote_in 'umask 077; : > /etc/followapp.env.part; : > /etc/followapp.secrets.part
: > /etc/systemd/system/followapp.service.part; : > /etc/caddy/Caddyfile.part
while IFS= read -r line; do
	case ${line:0:2} in
	"E ") printf "%s\n" "${line:2}" >> /etc/followapp.env.part ;;
	"S ") printf "%s\n" "${line:2}" >> /etc/followapp.secrets.part ;;
	"U ") printf "%s\n" "${line:2}" >> /etc/systemd/system/followapp.service.part ;;
	"C ") printf "%s\n" "${line:2}" >> /etc/caddy/Caddyfile.part ;;
	esac
done
chmod 644 /etc/systemd/system/followapp.service.part /etc/caddy/Caddyfile.part
caddy validate --config /etc/caddy/Caddyfile.part --adapter caddyfile >/dev/null
mv /etc/followapp.env.part /etc/followapp.env
mv /etc/followapp.secrets.part /etc/followapp.secrets
mv /etc/systemd/system/followapp.service.part /etc/systemd/system/followapp.service
mv /etc/caddy/Caddyfile.part /etc/caddy/Caddyfile'
	# SSH, where the VM has it: keys only (the image allows passwords, root's too, and bots try
	# them all day); the first file read wins over the image's 50-cloud-init.conf
	remote '[ -d /etc/ssh/sshd_config.d ] || exit 0
printf "%s\n" "# deploy/cloud/cloud.sh: keys only" "PasswordAuthentication no" "KbdInteractiveAuthentication no" "PermitRootLogin prohibit-password" > /etc/ssh/sshd_config.d/00-followapp.conf
sshd -t && { systemctl reload ssh 2>/dev/null || systemctl reload sshd 2>/dev/null || true; }'
	remote 'systemctl daemon-reload && systemctl enable --now followapp >/dev/null 2>&1 && systemctl restart followapp && systemctl reload-or-restart caddy
for _ in $(seq 30); do curl -fsS http://127.0.0.1:8800/health && exit 0; sleep 1; done
journalctl -u followapp -n 30 --no-pager >&2; exit 1'
	echo
}

cloud_test() {
	local url ca="" backup=""
	sealed
	if [ -n "${CLOUD_DOMAIN:-}" ]; then
		url=https://${CLOUD_TEST_DOMAIN:-${CLOUD_DOMAIN%%,*}}
	else
		url=https://$(address)
		ca=$(mktemp)
		# shellcheck disable=SC2064 # ca is this function's: gone by the time the script exits
		trap "rm -f $(printf %q "$ca")" EXIT
		remote 'cat /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt' > "$ca"
	fi
	if [ -f "$LOCAL/server-cloud.env" ] && [ -f "$LOCAL/followapp-ops.key" ]; then
		backup="$(env_value FOLLOWAPP_BACKUP_BUCKET),$(env_value FOLLOWAPP_BACKUP_REGION),$LOCAL/followapp-ops.key,$LOCAL/backup.key"
	fi
	say "network test against $url"
	(cd "$repo" && CLOUD_TEST_LISTEN=$(remote "$VM_APP"'; echo "$A"') CLOUD_TEST_URL=$url CLOUD_TEST_ADMIN=$(env_value FOLLOWAPP_ADMIN_TOKEN) CLOUD_TEST_CA=$ca \
		CLOUD_TEST_REMOTE=$(remote_command) CLOUD_TEST_BACKUP=$backup uv run --no-progress python deploy/cloud/cloud_test.py)
}

# The network test from GitHub's machines: the admin token goes to the repository's
# CLOUD_TEST_ADMIN_TOKEN secret (from stdin), the run is dispatched and followed.
github_test() {
	local url started run="" status=0
	[ -n "${CLOUD_DOMAIN:-}" ] || die "the network test on GitHub needs the server's domain (CLOUD_DOMAIN)"
	url=https://${CLOUD_TEST_DOMAIN:-${CLOUD_DOMAIN%%,*}}
	cd "$repo"
	# the admin token is a GitHub secret only while the test runs
	env_value FOLLOWAPP_ADMIN_TOKEN | gh secret set CLOUD_TEST_ADMIN_TOKEN
	trap 'gh secret delete CLOUD_TEST_ADMIN_TOKEN >/dev/null 2>&1 || true' EXIT
	started=$(date -u -d '-1 minute' +%Y-%m-%dT%H:%M:%SZ)
	gh workflow run cloud-test.yml -f url="$url"
	for _ in $(seq 30); do
		run=$(gh run list --workflow cloud-test.yml --event workflow_dispatch --limit 5 \
			--json databaseId,createdAt --jq "map(select(.createdAt >= \"$started\"))[0].databaseId // empty")
		[ -n "$run" ] && break
		sleep 2
	done
	[ -n "$run" ] || die "the dispatched run of cloud-test.yml did not show up"
	say "network test on GitHub Actions against $url: $(gh run view "$run" --json url --jq .url)"
	gh run watch "$run" --exit-status --interval 10 >/dev/null || status=$?
	gh run view "$run" --log | grep -E 'ok  |CLOUD-TEST' | cut -f3- | cut -d' ' -f2-
	return "$status"
}

# The last backup into a new server: infra.py storage latest downloads and decrypts it
# here (the ops key, local/backup.key), the VM posts it to /admin/restore; or FILE, one
# make storage-download saved (or a snapshot of the admin console's mirror). A server
# that already has data refuses it (409): nothing is overwritten.
cloud_restore() {
	local body file=${1:-}
	if [ -n "$file" ]; then
		[ -f "$file" ] || die "$file does not exist"
		# a download (make storage-download), a body of storage latest, or the local console's
		# backup (its latest.json, with the time it was mirrored)
		body=$(python3 -c 'import json, sys; d = json.load(open(sys.argv[1], encoding="utf-8")); d.pop("mirrored_at", None); print(json.dumps(d if "snapshot" in d else {"snapshot": d}, ensure_ascii=False))' "$file")
		say "restore $file"
	elif [ ! -f "$LOCAL/server-cloud.env" ]; then
		say "no backup bucket (make storage-up): the server starts empty"
		return 0
	else
		body=$(cd "$repo" && uv run --no-progress python deploy/cloud/infra.py --env "$ENV_NAME" storage latest)
		if [ -z "$body" ]; then
			say "no backup yet: the server starts empty"
			return 0
		fi
		say "restore the last backup"
	fi
	printf '%s' "$body" | remote_in "$VM_ADMIN_TOKEN"'
code=$(curl -sS -o /tmp/restore.out -w "%{http_code}" -X POST -H @<(printf "Authorization: Bearer %s" "$T") -H "Content-Type: application/json" --data-binary @- http://$A/admin/restore)
answer=$(cat /tmp/restore.out); rm -f /tmp/restore.out
case $code in
200) echo "restored: $answer" ;;
409) echo "not restored, the server already has data: $answer" >&2; exit 1 ;;
*) echo "restore failed: HTTP $code $answer" >&2; exit 1 ;;
esac'
}

# The backup to COS now (make cloud-down runs it first): logins and device changes bump no
# revision and would otherwise go up only with the hourly one.
backup_now() {
	say "the backup to COS, now"
	remote "$VM_ADMIN_TOKEN"'
code=$(curl -sS -o /tmp/backup.out -w "%{http_code}" -X POST -H @<(printf "Authorization: Bearer %s" "$T") http://$A/admin/backup)
answer=$(cat /tmp/backup.out); rm -f /tmp/backup.out
case $code in
200) echo "backed up: $answer" ;;
404) echo "no backup bucket on this server" ;;
*) echo "backup failed: HTTP $code $answer (FORCE=1 destroys the VM anyway)" >&2; exit 1 ;;
esac'
}

# An empty start (make cloud-up EMPTY=1), remembered: the new server restores its own empty
# snapshot, so its backup is one of a server emptied on purpose (followapp/server/backup.py
# EMPTIED) and a later cloud-up does not go back to the data before.
start_empty() {
	say "an empty database; the backups before stay 30 days in COS (make storage-download keeps one)"
	remote "$VM_ADMIN_TOKEN"'
snapshot=$(curl -fsS -H @<(printf "Authorization: Bearer %s" "$T") http://$A/admin/snapshot)
printf "{\"snapshot\": %s}" "$snapshot" | curl -fsS -o /dev/null -X POST -H @<(printf "Authorization: Bearer %s" "$T") -H "Content-Type: application/json" --data-binary @- http://$A/admin/restore'
}

# A publish key (tickets only) for a system that publishes, e.g. the JoinQuant strategy
# (clients/followapp_joinquant.py), made on the server; it goes into local/<name>-<env>.key
# and is printed nowhere (shown once by the server).
api_key() {
	local name=${1:-joinquant} file answer
	[[ $name =~ ^[a-z0-9-]{1,40}$ ]] || die "a key name is lowercase letters, digits and -"
	file=$LOCAL/$name-$ENV_NAME.key
	[ ! -e "$file" ] || die "$file exists: revoke that key first (followapp-admin keys revoke ID), then remove the file"
	answer=$(remote "$VM_ADMIN_TOKEN"'
body=$(printf "{\"name\": \"%s\", \"scope\": \"publish\"}" "$1")
curl -fsS -X POST -H @<(printf "Authorization: Bearer %s" "$T") -H "Content-Type: application/json" --data "$body" http://$A/admin/keys' "$name")
	(umask 077 && printf '%s' "$answer" | python3 -c 'import json, sys; print(json.load(sys.stdin)["key"])' > "$file")
	say "publish key $name (#$(printf '%s' "$answer" | python3 -c 'import json, sys; print(json.load(sys.stdin)["api_key"]["id"])')): $file"
}

# Where the admin signs in to the console on the server; the password stays in the file.
console_address() {
	[ -n "${CLOUD_DOMAIN:-}" ] || die "the console needs the server's domain (CLOUD_DOMAIN)"
	say "the admin console: https://${CLOUD_ADMIN_DOMAIN:-${CLOUD_DOMAIN%%,*}}/console/"
	echo "user: $(env_value FOLLOWAPP_CONSOLE_USER | grep . || echo admin)"
	echo "password: FOLLOWAPP_CONSOLE_PASSWORD in $LOCAL/server-$ENV_NAME.env (on the server after make cloud-deploy)"
}

# New values for the server's own secrets in local/server-<env>.env, then a deploy. admin
# (the admin token) and console (the console's password) change nothing for the members;
# secret (FOLLOWAPP_SECRET) logs every member out and ends every fingerprint login. Not
# FOLLOWAPP_DATA_KEY or the VAPID key: the stored contact details and the browsers'
# subscriptions depend on them. The cloud keys: docs/06_account-security.md.
rotate() {
	local f=$LOCAL/server-$ENV_NAME.env what name names=()
	[ -f "$f" ] || die "$f does not exist (make cloud-deploy makes it)"
	[ $# -gt 0 ] || set -- admin console
	for what in "$@"; do
		case $what in
		admin) names+=(FOLLOWAPP_ADMIN_TOKEN) ;;
		console) names+=(FOLLOWAPP_CONSOLE_PASSWORD) ;;
		secret) names+=(FOLLOWAPP_SECRET) ;;
		*) die "rotate: admin, console or secret, not $what" ;;
		esac
	done
	for name in "${names[@]}"; do
		(umask 077 && { grep -v "^$name=" "$f" || true; echo "$name=$(new_secret "$name")"; } > "$f.part" && mv "$f.part" "$f")
		say "$name: a new value in $f"
	done
	ROTATING="${names[*]}" deploy
	for name in "${names[@]}"; do
		case $name in
		FOLLOWAPP_ADMIN_TOKEN) echo "admin token: the old one is refused; make cloud-admin and cloud-key read the file, make cloud-test sets the GitHub secret again" ;;
		FOLLOWAPP_CONSOLE_PASSWORD) echo "console: sign in with the new password (make cloud-console says where it is), also for make e2e-remote" ;;
		FOLLOWAPP_SECRET) echo "secret: every member logs in again and turns fingerprint login on again" ;;
		esac
	done
}

admin_console() {
	[ -n "${CLOUD_DOMAIN:-}" ] || die "the admin console needs the server's domain (CLOUD_DOMAIN)"
	cd "$repo"
	FOLLOWAPP_SERVER_URL=https://${CLOUD_ADMIN_DOMAIN:-${CLOUD_DOMAIN%%,*}} FOLLOWAPP_ADMIN_TOKEN=$(env_value FOLLOWAPP_ADMIN_TOKEN) \
		FOLLOWAPP_BACKUP_DIR=$LOCAL/admin-backup-$ENV_NAME exec uv run --no-progress followapp-admin --log-level "$1" web
}

# every command but these reads the server's secrets (their file is made by the first deploy)
case ${1:-} in
bootstrap | deploy | status | logs | remove | site | "") ;;
*) [ -f "$LOCAL/server-$ENV_NAME.env" ] || die "no $LOCAL/server-$ENV_NAME.env: the server's secrets are kept on the machine that deployed it; $ELSEWHERE" ;;
esac

case ${1:-} in
bootstrap) bootstrap ;;
deploy) deploy ;;
restore) cloud_restore "${2:-}" ;;
start-empty) start_empty ;;
backup) backup_now ;;
test) github_test ;;
test-here) cloud_test ;;
admin) admin_console "${2:-error}" ;;
console) console_address ;;
key) api_key "${2:-}" ;;
rotate) shift; rotate "$@" ;;
status)
	if tenant; then tn status; fi
	remote "$VM_ADMIN_TOKEN"'
[ -f /etc/followapp/listen ] || { systemctl --no-pager --lines=5 status followapp caddy || true; echo; }
curl -fsS http://$A/health; echo
curl -fsS -H @<(printf "Authorization: Bearer %s" "$T") http://$A/admin/overview |
	python3 -c "import json, sys; b = json.load(sys.stdin)[\"backup\"]; print(\"backup:\", b and \"revision %s at %s %s\" % (b[\"last_revision\"], b[\"last_upload\"], b[\"last_error\"] or \"ok\"))"
free -m; df -h / | tail -n 1' ;;
logs) remote 'journalctl -u followapp -f' ;;
remove) remove "${2:-}" ;;
site) if tenant; then tenant_site; else caddyfile; fi ;;
files)
	tenant || die "files is a tenant's ([host] mode = tenant)"
	if [ -z "${2:-}" ] || [ -z "${TENANT_LISTEN:-}" ] || [ -z "${TENANT_PROXIES:-}" ]; then
		die "cloud.sh files DIR, with TENANT_LISTEN and TENANT_PROXIES as kario_tcloud.tenant check gives them"
	fi
	tenant_files "$2" ;;
*) die "usage: cloud.sh bootstrap|deploy|restore [FILE]|start-empty|backup|test|test-here|admin [LOG LEVEL]|console|key [NAME]|rotate [admin] [console] [secret]|status|logs|remove [force]|site|files DIR" ;;
esac
