# Testing

Chinese version: [zh/10_testing.md](zh/10_testing.md) (this English file is the source; both change together).

| Layer | What | Where | Runs |
|---|---|---|---|
| server | the API, accounts, picks, plans and seats, backups, the console's account, demo data, the JoinQuant client (`clients/`) | `tests/` (pytest, 193 tests) | `make test-server`, CI `server` |
| app core | the app's data and rules without a phone: trades, picks, charts, swipes, months, the trading day's phases | `mobile/src/core/core.test.ts` (19 tests) | `make test-mobile`, CI `mobile` |
| end to end | the admin console and the members' web app in a real browser against a real server | `e2e/` (Playwright, 18 tests) | `make e2e`, CI `e2e`; `make e2e-remote` against a test server |
| network | a deployed server from the internet: TLS, registration, devices, live delivery, backups | `deploy/cloud/cloud_test.py` | `make cloud-test` (docs/04_cloud.md) |
| phone | what only a phone shows: fingerprint, notifications with the app closed, HarmonyOS | test tasks on the owner's Honor PC (AGENTS.md) | by hand |

## End-to-end tests (`e2e/`)

Playwright drives Chromium. `make e2e` builds the web app (`make web`), starts a
server of this checkout (`e2e/server.py`: the real app with fake market data for
six real stocks at fixed prices, as a test deployment, with the web app at its
own address the way Caddy serves it), fills it with demo data and runs:

- console (`test_console.py`): sign-in, a wrong password, the language switch,
  one session at a time (a second sign-in signs the first browser out), no API
  keys and no strategy field in the console on the server; stock suggestions by
  pinyin and code, clickable, "no match"; publishing a watch list and a follow /
  clear ticket (one label per ticket); tier names in English and Chinese, the
  expiry column wide enough; seats per plan and any picture (a 1200 px BMP) as
  the payment QR code; the revenue report with the demo payments and its CSV in
  Chinese; a reseller's key for the bands ticked, the guide saved with it (the key,
  the bands, no repository link), a new key stopping the old one, revoking, the guide
  without the key; the audit trail inside the panel, a long detail opening; a running
  cost added to the revenue share and deleted; the members' badge gone once the tab is
  opened; 开通 / 续费 turned on for one device of a member; a tab in the address hidden
  until the session is known.
- the console of this computer (`test_local_console.py`, `followapp-admin web`
  with the admin token): every tab loads, the API keys tab is there and no sign-out;
  a key and a member the web console made show there as its, the member opens, the
  key is revoked.
- web app (`test_webapp.py`, a phone-sized page with touch): login, swiping
  between 监控池 / 跟仓 / 自选, a trade's tickets with the price before the
  position, a pick asking for its position (empty: 30 %), at most four, changing
  a position, 刷新会员状态 saying when, dragging the K-line to earlier days and
  back with 最新, no days counted in the watch pool, the plans with their seats once the
  console shows 开通 / 续费 (hidden before), 我的账户 first in the menu and 退出登录
  asking first.

A failed test leaves a screenshot in `e2e/results/` (CI uploads it).

**Against a test server** (from a network that reaches it; the company network
does not, docs/04_cloud.md):

```bash
E2E_BASE_URL=https://test-<instance id>.dragon-quant0.site E2E_CONSOLE_PASSWORD=... make e2e-remote   # the VM's own name: console and web app
# also the tests that publish tickets and seed demo data (every member's phone gets them):
E2E_BASE_URL=... E2E_CONSOLE_PASSWORD=... E2E_PUBLISH=1 make e2e-remote
```

It signs in to the console (signing out whoever is signed in there), makes
members `demo-e2e-…@example.org` with random passwords (with the admin token,
`E2E_ADMIN_TOKEN`: the console sets no member's password; without it those
tests are skipped), and at the end removes
what it made: its members and demo data, and by their ids the tickets it
published through the console (`{"what": "e2e", "signal_ids": [...]}`; other demo
data stays). A test that changes a setting (the QR code, a plan's seats, a plan
on sale) puts it back, also when it fails. It ignores proxy variables like the
browser does, retries failed connections and waits longer (a slow or proxied
line). Neither the console's password nor the members' are printed in a failure. The first time, Playwright's browser may need the system's
libraries: `uv run --group e2e playwright install --with-deps chromium` (asks for sudo).

## Demo data

`followapp-admin demo` (`followapp/admin/demo.py`) fills a test server: members
of every tier who joined over the last six months, renewals, a partner, two
pending orders, a watch list of six real stocks and follow / add / reduce / clear
tickets at their live prices (stocks already held are left out). `--plans` also
sets the demo plans' prices and seats; `--clear` removes every demo run. Members
are `demo-<run>-<n>@example.org` (a reserved domain: no mail reaches it) with
random passwords used once and kept nowhere; tickets carry a client_id `demo-…`.
The tickets reach every member's phone like any other.

The network test removes its own members, tickets and keys when it ends
(`POST /admin/test/cleanup {"what": "network"}`, test servers only).
