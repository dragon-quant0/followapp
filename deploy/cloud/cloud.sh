#!/bin/bash
# The followapp server on a cloud VM, from the build machine (docs/cloud.md);
# the Makefile's cloud-* targets call this.
#
#   cloud.sh bootstrap   Caddy, uv, the followapp user and its directories on the VM
#   cloud.sh deploy      the server code, /etc/followapp.env and /etc/followapp.secrets,
#                        the systemd unit and the Caddyfile; restart and wait for /health
#   cloud.sh restore     the last backup from COS into the new, empty server (cloud-up)
#   cloud.sh test        cloud_test.py, the network test, on GitHub Actions against the
#                        public address (.github/workflows/cloud-test.yml)
#   cloud.sh test-here   the same from this machine (through its proxy)
#   cloud.sh admin       the admin console on this machine, on the deployed server
#   cloud.sh console     the address and user of the console the server itself serves
#   cloud.sh key NAME    a publish key for the quant system, into local/NAME-<env>.key
#   cloud.sh rotate ...  new admin token / console password / FOLLOWAPP_SECRET, deployed
#   cloud.sh status      what runs, memory and disk
#   cloud.sh logs        the server's journal, followed
#
# CLOUD_DOMAIN is the server's names, comma-separated (Caddy gets a
# certificate for each), CLOUD_TEST_DOMAIN the one the test uses.
# CLOUD_HOST is user@address or an ssh config Host; unset, the VM
# deploy/cloud/infra.py made for CLOUD_ENV (make cloud-up), reached through
# TAT (CLOUD_TRANSPORT=tat, tat.py: the VM's agent runs the commands, an
# HTTPS API call from here) or SSH (CLOUD_TRANSPORT=ssh). CLOUD_DOMAIN is
# the server's name, with a Let's Encrypt certificate through Caddy; empty,
# the VM's address with Caddy's own CA, which the test then trusts. Secrets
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
if [ -z "${CLOUD_HOST:-}" ] && [ -f "$LOCAL/infra-$ENV_NAME.json" ]; then
	eval "$(python3 "$here/infra.py" --env "$ENV_NAME" env)"
fi
HOST=${CLOUD_HOST:-}
TRANSPORT=${CLOUD_TRANSPORT:-ssh}

die() { echo "cloud: $*" >&2; exit 1; }
say() { printf '== %s\n' "$*"; }
[ -n "$HOST" ] || die "CLOUD_HOST is not set (user@address or an ssh config Host), and no VM from make cloud-up"
[ "$TRANSPORT" != tat ] || [ -n "${CLOUD_INSTANCE:-}" ] || die "CLOUD_TRANSPORT=tat needs CLOUD_INSTANCE and CLOUD_REGION"

# remote_in SCRIPT [ARG...]: SCRIPT runs as root on the VM (bash -c), the
# ARGs are its $1...; stdin and stdout are passed through. remote: the same
# with no stdin.
remote_in() {
	local script="set -euo pipefail; $1" args=""
	shift
	if [ "$TRANSPORT" = tat ]; then
		python3 "$here/tat.py" "$CLOUD_INSTANCE" "$CLOUD_REGION" "$script" "$@"
		return
	fi
	[ $# -gt 0 ] && args=$(printf '%q ' "$@")
	# shellcheck disable=SC2086,SC2029
	ssh ${CLOUD_SSH_OPTS:-} "$HOST" "sudo -n bash -c $(printf %q "$script") bash $args"
}
remote() { remote_in "$@" < /dev/null; }

# remote_command: what runs one command string on the VM (cloud_test.py).
remote_command() {
	if [ "$TRANSPORT" = tat ]; then
		printf 'python3 %q %q %q' "$here/tat.py" "$CLOUD_INSTANCE" "$CLOUD_REGION"
	else
		printf 'ssh %s %q' "${CLOUD_SSH_OPTS:-}" "$HOST"
	fi
}

# The server's settings whose names say they are secrets: deploy puts them into
# /etc/followapp.secrets, which systemd hands to the service alone as a credential
# (deploy/followapp.service), and the others into /etc/followapp.env.
SECRET_NAMES='^[A-Z0-9_]*(SECRET|_KEY|TOKEN|PASSWORD)[A-Z0-9_]*='
# the admin token on the VM, for a curl to the server there; it never leaves the VM
VM_ADMIN_TOKEN='T=$(sed -n "s/^FOLLOWAPP_ADMIN_TOKEN=//p" /etc/followapp.secrets)'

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

server_env() {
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
				echo "# test deployments: codes for example.com addresses go to the log (cloud_test.py reads them), backups every 30 s"
				echo "FOLLOWAPP_LOG_CODES=1"
				echo "FOLLOWAPP_BACKUP_INTERVAL_SECONDS=30"
			fi
		} > "$f")
	fi
	if ! grep -q '^FOLLOWAPP_DATA_KEY=' "$f"; then
		say "$f: a new FOLLOWAPP_DATA_KEY (it encrypts the members' contact details; keep it)" >&2
		(umask 077 && echo "FOLLOWAPP_DATA_KEY=$(openssl rand -base64 32)" >> "$f")
	fi
	# the admin console on the server (/console/): its built-in account's password, made once
	if ! grep -q '^FOLLOWAPP_CONSOLE_PASSWORD=' "$f"; then
		say "$f: a new FOLLOWAPP_CONSOLE_PASSWORD (the console at /console/, user admin)" >&2
		(umask 077 && echo "FOLLOWAPP_CONSOLE_PASSWORD=$(new_secret FOLLOWAPP_CONSOLE_PASSWORD)" >> "$f")
	fi
	# the web app's Web Push key: browsers subscribe to it, so it never changes
	if ! grep -q '^FOLLOWAPP_VAPID_KEY=' "$f"; then
		say "$f: a new FOLLOWAPP_VAPID_KEY (Web Push; keep it)" >&2
		(umask 077 && {
			echo "FOLLOWAPP_VAPID_KEY=$(openssl ecparam -name prime256v1 -genkey -noout -outform DER | base64 -w0)"
			echo "FOLLOWAPP_VAPID_SUBJECT=https://${CLOUD_DOMAIN%%,*}"
		} >> "$f")
	fi
	echo "FOLLOWAPP_DB=/var/lib/followapp/followapp.db"
	echo "FOLLOWAPP_SNAPSHOT_DIR=/var/lib/followapp/snapshots"
	cat "$f"
	[ ! -f "$LOCAL/server-cloud.env" ] || cat "$LOCAL/server-cloud.env"
	[ ! -f "$LOCAL/server-mail.env" ] || cat "$LOCAL/server-mail.env"
	[ ! -f "$LOCAL/server-sms.env" ] || cat "$LOCAL/server-sms.env"
	[ ! -f "$LOCAL/jpush.env" ] || cat "$LOCAL/jpush.env"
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
	local site
	if [ -n "${CLOUD_DOMAIN:-}" ]; then
		site=$CLOUD_DOMAIN
	else
		site="https://$(address)"
	fi
	[ -z "${CLOUD_EMAIL:-}" ] || printf '{\n\temail %s\n}\n\n' "$CLOUD_EMAIL"
	printf '%s {\n' "$site"
	[ -n "${CLOUD_DOMAIN:-}" ] || printf '\ttls internal\n'
	cat <<'EOF'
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
	@api path /api/* /admin/* /ws /health /console /console/*
	handle @api {
		reverse_proxy 127.0.0.1:8800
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
		header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self' wss:; worker-src 'self'; manifest-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
		header Cache-Control "no-cache"
		header /manifest.webmanifest Content-Type "application/manifest+json"
		try_files {path} /index.html
		file_server
	}
}
EOF
}

bootstrap() {
	say "packages, the followapp user, directories"
	remote 'export DEBIAN_FRONTEND=noninteractive
apt-get update -q >/dev/null
apt-get install -yq caddy curl ca-certificates >/dev/null
id followapp >/dev/null 2>&1 || useradd --system --home-dir /var/lib/followapp --shell /usr/sbin/nologin followapp
install -d -o followapp -g followapp -m 700 /var/lib/followapp /var/lib/followapp/snapshots
install -d -m 755 /opt/followapp /opt/followapp/web'
	if remote '[ "$(uv --version 2>/dev/null | cut -d" " -f2)" = "$1" ]' "$UV_VERSION"; then
		echo "uv $UV_VERSION: there"
	elif remote 'base=https://github.com/astral-sh/uv/releases/download/$1/uv-x86_64-unknown-linux-gnu.tar.gz
cd "$(mktemp -d)" && curl -fsSL --max-time 120 -o uv.tgz "$base" && curl -fsSL --max-time 30 -o uv.sha256 "$base.sha256" &&
[ "$(sha256sum < uv.tgz | cut -d" " -f1)" = "$(cut -d" " -f1 uv.sha256)" ] &&
tar -xzf uv.tgz --strip-components=1 -C /usr/local/bin uv-x86_64-unknown-linux-gnu/uv' "$UV_VERSION"; then
		echo "uv $UV_VERSION: from GitHub"
	else
		say "uv from this machine (GitHub not reachable from the VM)"
		[ "$(uv --version | cut -d' ' -f2)" = "$UV_VERSION" ] || die "local uv is not $UV_VERSION"
		gzip -c "$(command -v uv)" | remote_in 'gunzip -c > /usr/local/bin/uv.part && chmod 755 /usr/local/bin/uv.part && mv /usr/local/bin/uv.part /usr/local/bin/uv'
	fi
}

deploy() {
	remote 'command -v uv >/dev/null && command -v caddy >/dev/null' || die "no uv or caddy on $HOST (make cloud-bootstrap)"
	local files=(followapp pyproject.toml uv.lock) lock
	lock=$(sha256sum < "$repo/uv.lock" | cut -d' ' -f1)
	if [ "$(remote 'sha256sum < /opt/followapp/uv.lock 2>/dev/null | cut -d" " -f1 || true')" = "$lock" ]; then
		files=(followapp pyproject.toml)
	fi
	say "code ($(git -C "$repo" rev-parse --short HEAD)$(git -C "$repo" diff --quiet HEAD -- followapp pyproject.toml uv.lock || echo ', with local changes'); ${files[*]})"
	git -C "$repo" ls-files -z -- "${files[@]}" | tar -C "$repo" --null -T - -cJf - |
		remote_in 'cd /opt/followapp && rm -rf followapp && tar -xJf - && UV_PYTHON_DOWNLOADS=never uv sync --frozen --no-progress -q'
	if [ -d "$repo/mobile/dist-web" ]; then
		say "web app (mobile/dist-web)"
		tar -C "$repo/mobile/dist-web" -czf - . |
			remote_in 'rm -rf /opt/followapp/web.new && install -d -m 755 /opt/followapp/web.new &&
tar -xzf - -C /opt/followapp/web.new && chmod -R a+rX /opt/followapp/web.new &&
rm -rf /opt/followapp/web.old && { [ ! -d /opt/followapp/web ] || mv /opt/followapp/web /opt/followapp/web.old; } &&
mv /opt/followapp/web.new /opt/followapp/web && rm -rf /opt/followapp/web.old'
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
caddy validate --config /etc/caddy/Caddyfile.part --adapter caddyfile >/dev/null 2>&1
mv /etc/followapp.env.part /etc/followapp.env
mv /etc/followapp.secrets.part /etc/followapp.secrets
mv /etc/systemd/system/followapp.service.part /etc/systemd/system/followapp.service
mv /etc/caddy/Caddyfile.part /etc/caddy/Caddyfile'
	remote 'systemctl daemon-reload && systemctl enable --now followapp >/dev/null 2>&1 && systemctl restart followapp && systemctl reload-or-restart caddy
for _ in $(seq 30); do curl -fsS http://127.0.0.1:8800/health && exit 0; sleep 1; done
journalctl -u followapp -n 30 --no-pager >&2; exit 1'
	echo
}

cloud_test() {
	local url ca="" backup=""
	if [ -n "${CLOUD_DOMAIN:-}" ]; then
		url=https://${CLOUD_TEST_DOMAIN:-${CLOUD_DOMAIN%%,*}}
	else
		url=https://$(address)
		ca=$(mktemp)
		trap 'rm -f "$ca"' EXIT
		remote 'cat /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt' > "$ca"
	fi
	if [ -f "$LOCAL/server-cloud.env" ] && [ -f "$LOCAL/followapp-ops.key" ]; then
		backup="$(env_value FOLLOWAPP_BACKUP_BUCKET),$(env_value FOLLOWAPP_BACKUP_REGION),$LOCAL/followapp-ops.key,$LOCAL/backup.key"
	fi
	say "network test against $url"
	(cd "$repo" && CLOUD_TEST_URL=$url CLOUD_TEST_ADMIN=$(env_value FOLLOWAPP_ADMIN_TOKEN) CLOUD_TEST_CA=$ca \
		CLOUD_TEST_REMOTE=$(remote_command) CLOUD_TEST_BACKUP=$backup uv run --no-progress python deploy/cloud/cloud_test.py)
}

# The network test from GitHub's machines: the admin token goes to the repository's
# CLOUD_TEST_ADMIN_TOKEN secret (from stdin), the run is dispatched and followed.
github_test() {
	local url started run="" status=0
	[ -n "${CLOUD_DOMAIN:-}" ] || die "the network test on GitHub needs the server's domain (CLOUD_DOMAIN)"
	url=https://${CLOUD_TEST_DOMAIN:-${CLOUD_DOMAIN%%,*}}
	cd "$repo"
	env_value FOLLOWAPP_ADMIN_TOKEN | gh secret set CLOUD_TEST_ADMIN_TOKEN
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
# here (the ops key, local/backup.key), the VM posts it to /admin/restore. A server that
# already has data refuses it (409): nothing is overwritten.
cloud_restore() {
	local body
	if [ ! -f "$LOCAL/server-cloud.env" ]; then
		say "no backup bucket (make storage-up): the server starts empty"
		return 0
	fi
	body=$(cd "$repo" && uv run --no-progress python deploy/cloud/infra.py --env "$CLOUD_ENV" storage latest)
	if [ -z "$body" ]; then
		say "no backup yet: the server starts empty"
		return 0
	fi
	say "restore the last backup"
	printf '%s' "$body" | remote_in "$VM_ADMIN_TOKEN"'
code=$(curl -sS -o /tmp/restore.out -w "%{http_code}" -X POST -H @<(printf "Authorization: Bearer %s" "$T") -H "Content-Type: application/json" --data-binary @- http://127.0.0.1:8800/admin/restore)
answer=$(cat /tmp/restore.out); rm -f /tmp/restore.out
case $code in
200) echo "restored: $answer" ;;
409) echo "not restored, the server already has data: $answer" ;;
*) echo "restore failed: HTTP $code $answer" >&2; exit 1 ;;
esac'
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
curl -fsS -X POST -H @<(printf "Authorization: Bearer %s" "$T") -H "Content-Type: application/json" --data "$body" http://127.0.0.1:8800/admin/keys' "$name")
	(umask 077 && printf '%s' "$answer" | python3 -c 'import json, sys; print(json.load(sys.stdin)["key"])' > "$file")
	say "publish key $name (#$(printf '%s' "$answer" | python3 -c 'import json, sys; print(json.load(sys.stdin)["api_key"]["id"])')): $file"
}

# Where the admin signs in to the console on the server; the password stays in the file.
console_address() {
	[ -n "${CLOUD_DOMAIN:-}" ] || die "the console needs the server's domain (CLOUD_DOMAIN)"
	say "the admin console: https://${CLOUD_DOMAIN%%,*}/console/"
	echo "user: $(env_value FOLLOWAPP_CONSOLE_USER | grep . || echo admin)"
	echo "password: FOLLOWAPP_CONSOLE_PASSWORD in $LOCAL/server-$ENV_NAME.env (on the server after make cloud-deploy)"
}

# New values for the server's own secrets in local/server-<env>.env, then a deploy. admin
# (the admin token) and console (the console's password) change nothing for the members;
# secret (FOLLOWAPP_SECRET) logs every member out and ends every fingerprint login. Not
# FOLLOWAPP_DATA_KEY or the VAPID key: the stored contact details and the browsers'
# subscriptions depend on them. The cloud keys: docs/account-security.md.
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
	deploy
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
	FOLLOWAPP_SERVER_URL=https://${CLOUD_DOMAIN%%,*} FOLLOWAPP_ADMIN_TOKEN=$(env_value FOLLOWAPP_ADMIN_TOKEN) \
		FOLLOWAPP_BACKUP_DIR=$LOCAL/admin-backup-$CLOUD_ENV exec uv run --no-progress followapp-admin web
}

case ${1:-} in
bootstrap) bootstrap ;;
deploy) deploy ;;
restore) cloud_restore ;;
test) github_test ;;
test-here) cloud_test ;;
admin) admin_console ;;
console) console_address ;;
key) api_key "${2:-}" ;;
rotate) shift; rotate "$@" ;;
status) remote 'systemctl --no-pager --lines=5 status followapp caddy || true; echo; curl -fsS http://127.0.0.1:8800/health; echo
'"$VM_ADMIN_TOKEN"'
curl -fsS -H @<(printf "Authorization: Bearer %s" "$T") http://127.0.0.1:8800/admin/overview |
	python3 -c "import json, sys; b = json.load(sys.stdin)[\"backup\"]; print(\"backup:\", b and \"revision %s at %s %s\" % (b[\"last_revision\"], b[\"last_upload\"], b[\"last_error\"] or \"ok\"))"
free -m; df -h / | tail -n 1' ;;
logs) remote 'journalctl -u followapp -f' ;;
*) die "usage: cloud.sh bootstrap|deploy|restore|test|test-here|admin|console|key [NAME]|rotate [admin] [console] [secret]|status|logs" ;;
esac
