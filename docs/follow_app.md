# 10. Follow-Trade Signal App (MVP, unverified on devices)

> Code: this repository (moved from `quant/app/` on 2026-12-08; section numbers kept).
> Status: server, admin console, accounts, plans and orders, and backups are covered by tests (`tests/`, 164 tests) and by the network test against a real server (docs/cloud.md); the admin console and the web app by end-to-end tests in a browser (`e2e/`, 13 tests, docs/testing.md); the mobile app is type-checked, its core unit-tested (18 tests), and built by CI for all three systems (a signed Android APK, an iOS simulator build, an unsigned HarmonyOS HAP; docs/ci.md). The owner uses the Android APK on his phone since 2026-12-09; JPush, iPhones and HarmonyOS phones are untried. The WeChat mini program was removed on 2026-12-08 (§10.11, docs/delivery.md).

## Contents

- [10.1 Purpose and Compliance](#101-purpose-and-compliance)
- [10.2 Architecture](#102-architecture)
- [10.3 Membership](#103-membership)
- [10.4 Signals](#104-signals)
- [10.5 Delivery: WebSocket and JPush](#105-delivery-websocket-and-jpush)
- [10.6 API](#106-api)
- [10.7 Backup at Minimum Cost](#107-backup-at-minimum-cost)
- [10.8 Build, Deploy and Release (`app/Makefile`)](#108-build-deploy-and-release-appmakefile)
- [10.9 Admin Console](#109-admin-console)
- [10.10 Mobile App](#1010-mobile-app)
- [10.11 WeChat Mini Program (removed)](#1011-wechat-mini-program)
- [10.12 Automation from Strategy Code](#1012-automation-from-strategy-code)
- [10.13 Limitations and Next Steps](#1013-limitations-and-next-steps)

---

<a id="101-purpose-and-compliance"></a>
## 10.1 Purpose and Compliance

Tell paying members which stocks enter the watch pool, when to follow (open / add) and when to exit (reduce / clear), with the result of each exit. Today the admin enters the signals; later strategy code publishes them through the same API.

**Compliance**: in mainland China, giving paid buy/sell recommendations on individual securities is securities investment advisory business and requires a CSRC licence. Operating the service is the owner's responsibility; the app shows a "not investment advice" disclaimer, which does not replace a licence.

**Compliance risk: the CSRC's rules on stock-recommendation software.** The CSRC's 《关于加强对利用"荐股软件"从事证券投资咨询业务监管的暂行规定》 (interim provisions on supervising securities investment advisory business carried out with "stock recommendation software", CSRC announcement [2012] No. 40, in force since 2013-01-01) says:

- Software that gives investors **advice on when to buy or sell specific securities**, sold or provided for a direct or indirect economic benefit, **is securities investment advisory business and needs the CSRC licence** (证券投资咨询业务资格).
- Doing it without the licence is investigated and punished; where it amounts to a crime, **criminal liability** follows (in practice the charge is illegal business operation, 非法经营罪).
- The same provisions forbid **exaggerated publicity and promising returns**, and require that **fees go into the company's account**.

What that means for this project, as built:

| The rule | Here | Risk |
|---|---|---|
| buy/sell timing on specific securities, for money | follow / add / reduce / clear tickets with stock, position and price, delivered only to paying members (§10.3, §10.4) | the core function is exactly what the provisions describe; running it for money without a licensed company is unlicensed advisory business |
| licence held by the operator | none: the trader as a person, no company, no licence | investigation, fines, confiscation of income; criminal liability in serious cases |
| fees into the company's account | members pay the trader directly, by personal or personal business payment code (docs/payments.md) | not allowed even with a licence; the payment flow would have to move to a company account |
| no exaggerated publicity, no promised returns | the app shows simulated returns of the tickets (交割单, picks, results of exits, §10.4) to members; plans and the contact are set by the trader | using these figures in promotion, or any wording that promises or implies returns, falls under the prohibition; the figures are simulations at the tickets' prices, labelled as such in the app |

The disclaimer, the private distribution channels (docs/distribution.md) and the payment by transfer do not change any of this. Before members pay for tickets, the owner needs to settle the licence question with a lawyer: operate through or as a licensed advisory institution, or offer nothing that is a buy/sell timing recommendation for money.

<a id="102-architecture"></a>
## 10.2 Architecture

```mermaid
flowchart LR
    admin["Admin console (PC)\nweb UI + CLI + Python API"]
    mirror[("Local backup mirror\nlatest.json + history")]
    server["followapp server\nFastAPI + SQLite"]
    jpush["JPush\n(APNs + Android vendor channels)"]
    phone["Mobile app\nReact Native + Expo"]
    admin -- "HTTPS, admin token" --> server
    admin -- "snapshot after every write" --> mirror
    server -- "WebSocket (app open)" --> phone
    server -- "REST v3 push" --> jpush -- "system notification (app closed)" --> phone
    phone -- "HTTPS, token bound to the device" --> server
```

| Component | Code | Runs on |
|---|---|---|
| Server | `followapp/server/` (`followapp-server`): `api.py` assembles one route module per feature in `routes/` (accounts, signals, picks, statements, admin users / keys / partners, publishing, backup) over `context.py`, `auth.py` and `store.py` | one small VPS behind HTTPS |
| Admin console | `followapp/admin/` (`followapp-admin`) | the owner's PC |
| Domain rules | `followapp/memberships.py`, `followapp/positions.py`, `followapp/statements.py` (no I/O) | shared |
| Wire format | `followapp/schemas.py`, mirrored in `mobile/src/core/types.ts` | |
| Mobile app | `mobile/` | Android / iOS / HarmonyOS |

<a id="103-membership"></a>
## 10.3 Membership

Tiers (`followapp/memberships.py`). The trader (the admin) sets each member's tier, expiry (`paid_until`) and device limit in the console or the API; the tier's plan only gives the defaults. Each tier's price, term and device limit, whether members can buy it, the trial's length and the payment instructions are set at run time in the console, not in the code (docs/payments.md); the defaults before that:

| Tier (`tier`) | Label | Expires | Devices (default) | Default term when the admin opens it |
|---|---|---|---|---|
| `trial` | 尝鲜用户 | yes | 1 | what registration in the app gives: the trial days of the console (`FOLLOWAPP_TRIAL_DAYS`, 30, until set) |
| `mid` | 中端用户 | yes | 1 | 3 months |
| `high` | 高端用户 | yes | 1 | 12 months |
| `vip` | 尊享用户 | yes | 1 | 12 months |
| `vvip` | 至尊用户 | never | 1 | lifetime |
| `reseller` | 中间商 | yes | any number (0) | 12 months |

- **Accounts**: a phone number or an email address (or both), with a password. Members register themselves in the app with a verification code (email through Tencent Cloud SES, SMS through Aliyun's 短信认证) and get a trial bound to that phone; one trial per device. After the trial they buy a plan in the app: they pay the trader directly and file an order, which the trader confirms in the console (docs/payments.md). The admin can also open accounts directly and set tier, expiry and device limit by hand. Members log in with the password or with a code sent to their phone or email (验证码登录); password reset by code logs the account out everywhere.
- **Entitlement**: `status == active` and (`vvip` or `paid_until >= today`, Asia/Shanghai), or a pending order filed within the console's "hours to confirm an order" (default 24; not after a rejected or cancelled order in the last 30 days). Expired or paused members can log in and see their status but get no signals.
- **Capacity per tier**: the market takes only so much following money, so each plan has its seats (`plans.capacity`; 0: no limit), e.g. at most 20 `vip` and 5 `vvip` members. A tier's paying members (non-trial, entitled) and new buyers' pending orders for it hold its seats; when a tier is full the app marks that plan 已满额 and new orders for it are refused (`sold_out`); the tier's own members always renew, and other tiers keep their own seats.
- **Terms and payments**: opening a membership records a payment (`trial` / `subscription` / `lifetime`); `months` or `paid_until` set the expiry (the plan's months otherwise); `renew` extends from the later of today and the current expiry and records a `renewal` payment; a confirmed order does the same for its plan (another tier starts today). Moving to `vvip` makes the membership lifetime; leaving it needs an explicit `paid_until`.
- **One phone per member, traceable**: an account binds at most `device_limit` devices (default 1; 0 is any number, the reseller default). Logging in on a new device at the limit unbinds the least recently used one, at most the console's "phone changes / 30 days" times (default 3; 0: never), and is refused after that until the admin unbinds; unbinding logs that device out immediately (tokens are bound to the device) and ends its pushes and its fingerprint login key. Lowering the limit keeps the most recently used devices; moving a member out of `reseller` sets the limit back to 1. Every admin action, login, failed login, registration, code sent, device binding, replaced and refused device, and order is written to the audit trail with time and IP.
- **Resellers** sell the signals on: any number of devices, and a member API key for their own systems (`/api/*` and `/ws` without a device, docs/security.md).
- **On-site service**: members carry an address and the date of the on-site installation (`onboarded_on`).
- **Partners**: old customers (must already be a member), teams and platforms with an individually negotiated commission percentage. Members record who referred them; the partner report sums the referred members' payments in a period and the commission due.

<a id="104-signals"></a>
## 10.4 Signals

| Category | Actions | Content |
|---|---|---|
| Watch ticket (监控票) | `watch` | several stocks published as one batch; each expires `days` later at 15:00 and disappears from the watch pool by itself; a later follow ticket on the same stock marks it as followed |
| Follow ticket (跟仓票) | `follow`, `add` | target position (% of the account) and entry price |
| Exit ticket (出仓票) | `reduce`, `clear` | exit price; the server adds the average entry price, the change in % and the holding days |

**Less typing.** A stock is picked by code (`600519`, `sh600519`, `600519.SH` all become `600519.XSHG`), by pinyin initials (`gzmt`) or by name, like the search box of a broker app. The price and the name may be left out: the server fills them from the real-time quote at publish time (follow / add: entry price, reduce / clear: exit price, watch: the price when the stock entered the pool). Without a quote (data source down, unknown code) a trade ticket is refused with "enter the price"; watch items are published without a price.

**Market data.** `followapp/server/market.py` uses Tencent's public web endpoints: `smartbox.gtimg.cn` for the lookup and `qt.gtimg.cn` for quotes. They are free and need no key, but they are not an official API and may change or rate-limit without notice; every failure degrades to "no quote" and never blocks publishing a typed price. Quotes are cached for `FOLLOWAPP_QUOTE_TTL_SECONDS` (10 s), so any number of phones polling costs one upstream request per period. The lookup does not index Beijing Stock Exchange stocks; a full BSE code (`920019`) is still found through its quote. `FOLLOWAPP_QUOTES=0` turns market data off.

The server rebuilds the open positions by replaying the non-retracted follow / add / reduce / clear tickets of each stock (adds update the average entry price). A ticket that does not fit the position is refused: follow on a stock already held, add that does not raise the position, reduce that does not lower it, exit on a stock not held. Members see the open positions in the app as 跟仓中 (the trader's position, not the member's account). `client_id` makes publishing idempotent; a retracted ticket is announced to the members and drops out of the position.

**Picks (自选, `followapp/picks.py`).** A member picks watch items and trades (by their follow ticket) with the share of the account they put in (asked when picking; empty: 30 %, `DEFAULT_PICK_POSITION`), to compare the return of what they actually followed with all trades: since the watch price for a watch item, against the average entry for an open trade, the result for a closed one, and the position-weighted average over the picks next to the average over all trades. At most four are active at a time (`MAX_ACTIVE_PICKS`: watch items in the pool and open trades); a trade closed this month stays without counting; an expired watch item, a retracted ticket and a trade closed before this month leave the picks by themselves (the monthly statements keep the history). A simulation from the tickets' prices; no broker account is connected. Kept per member on the server (`picks`, with `position_pct`), quoted by `/api/quotes`, in the snapshots. The app's copy of the numbers: `mobile/src/core/constants.ts`.

**Virtual monthly statements (交割单, `followapp/statements.py`).** What following every ticket would have earned in a calendar month: each stock held at the ticket's position share of the account, bought and sold at the ticket's price, what is still held valued at the month's last close; fees, slippage and idle cash left out. A stock contributes its weight times its price change segment by segment between its tickets, starting from the previous month's closing marks; the month's return is the sum. The server makes the statement of a month right after it ends (`statement_job.py`: just after midnight of the 1st, China time, while the quotes still show the month's last closes), keeps the last 12 months, and shows this month so far at live prices. Each statement lists the fills, the trades closed in the month, what is still followed at the end with its close, and each stock's contribution.

<a id="105-delivery-websocket-and-jpush"></a>
## 10.5 Delivery: WebSocket and JPush

- **WebSocket** reaches the app only while it is open in the foreground. As soon as the phone is locked or the app is in the background, iOS and Android suspend it and close its connections, so a WebSocket alone misses every signal sent while the app is not on screen.
- **System notifications** (lock screen, notification shade, sound) for a closed app can only come through the operating system's push service: APNs on iOS, and on Android in mainland China each vendor's own service (Huawei, Honor, Xiaomi, OPPO, vivo, Meizu) because Google FCM is unavailable.
- **JPush (极光推送)** is an aggregator: the server sends one request and JPush routes it to APNs and to the vendor channels. The alternative is integrating every vendor SDK and APNs directly. So the phone's notification service is exactly what JPush feeds; in-app alerts while the app is open come from the WebSocket.
- **What it depends on**: the Android vendor channels (some need an enterprise account and a store listing), the vendors' message classes (tickets go out as system messages, `classification: 1`; operational messages are capped at a few a day), JPush's plan (the free one sends at most 30% of a push through the vendor channels) and, for iPhones, the Apple Developer Program. Details, and why the mini program and a browser extension cannot deliver dense signals: docs/delivery.md. Alternatives to JPush: Getui (个推), Umeng U-Push.
- **Who is pushed**: a ticket goes over the WebSocket to every open app of the entitled members, and through JPush (or Web Push for the web app) to their other bound devices: the server pushes to the JPush registration ids of the bound devices whose app has not been heard from in the last 60 s (the app pings every 25 s while on screen, `followapp/server/hub.py`). So a phone that is on screen gets no duplicate notification, and an unbound phone none at all.
- **Quota and rate limit**: pushes to registration ids have no fixed quota on JPush's free plan (2 million a day, shared by all its apps), but a shared rate limit that changes with the load; over it JPush answers 429 (code 2002). The server retries after the reset time JPush gives (at most twice), and the admin console's header shows the last error, when it happened and how much of the minute's limit is left (`/admin/overview` `push`).
- Without JPush credentials the server simply skips the push step and the app works with the WebSocket only.

**Phones that are off.** A push carries a time to live (`time_to_live`): JPush keeps it for an offline device until then and drops it afterwards. Follow / exit / retract notifications live `FOLLOWAPP_PUSH_TTL_TRADE_SECONDS` (default 6 hours, roughly one session), watch notifications until the batch expires, at most one day. The vendor channels apply their own limits on top, and APNs keeps only the latest notification per app for an offline iPhone. Every notification text ends with its publish time, e.g. `（11-05 10:02 发布）`, so a late one is recognisable.

Notifications are only a reminder; the server is the record. When a member who has been offline for a long time opens the app:

1. Expired notifications never arrive; ones still inside their time to live may show up when the phone reconnects, each with its publish time.
2. The app loads all tickets and the open positions from the server (also after every WebSocket reconnect) and marks the ones newer than the last seen ticket as unread; nothing is lost.
3. Watch items past their expiry are gone from the watch pool; exits that happened meanwhile show their result.
4. The login token is valid for `FOLLOWAPP_TOKEN_TTL_DAYS` (30 days). After that the member logs in again on the same, still bound, device; membership expiry is checked on every request.

<a id="106-api"></a>
## 10.6 API

| Endpoint | Who | Purpose |
|---|---|---|
| `GET /api/config` | app (no login) | which registration channels work, the trial days, the trader's contact, the VAPID public key of the web app's notifications |
| `POST /api/codes` | app (no login) | a verification code for `register`, `reset` or `login` to an email or a mainland mobile number (`login`: 404 `account_not_found` without an account) (409 `account_exists`; 429 `too_soon` with `retry_after`, `daily_limit`; 403 `channel_disabled`; a reset for an unknown account answers the same and sends nothing) |
| `POST /api/register` | app (no login) | account + code + password + device → a trial account bound to the device and its token (400 `code_invalid` / `code_expired`, 409 `trial_used` / `account_exists`) |
| `POST /api/login/code` | app (no login) | account + login code + device → token, instead of the password; the device is bound like a password login |
| `PUT /api/login-key`, `DELETE /api/login-key` | app | a login key for this device (fingerprint login), shown once; a new one replaces the old; delete ends it |
| `POST /api/login/key` | app (no login) | account + login key + device → token; only on the device the key was made on while it is bound (401 `login_key_invalid`; failures count towards the lockout) |
| `POST /api/password/reset` | app (no login) | account + code + new password; logs out every device |
| `POST /api/login` | app | phone or email + password + device id → token (a new device at the limit replaces the least recently used one; 409 `device_limit` when no phone change is left; 5 failures lock the account for 15 minutes) |
| `GET /api/me` | app | the member's account, tier and entitlement (no admin notes) |
| `GET /api/signals?since_id=` | entitled app | all tickets, newest first |
| `GET /api/watch` | entitled app | active watch pool |
| `GET /api/positions` | entitled app | open follow positions |
| `GET /api/quotes` | entitled app | real-time quotes of the active watch pool, the open positions and the member's picks (nothing else) |
| `GET /api/picks`, `PUT /api/picks/{signal_id}`, `DELETE /api/picks/{signal_id}` | entitled app | the member's picks with their `position_pct` and `state` (`active` / `kept`); `PUT` with `{"position_pct": 15}` (empty: 30) picks or changes a position; a watch item in the pool or the follow ticket of an open trade (422 `not_pickable`), at most four active (409 `too_many_picks`); the gone ones are removed when listed |
| `GET /api/statements`, `GET /api/statements/current`, `GET /api/statements/{YYYY-MM}` | entitled app | the stored months (last 12), this month so far, one month |
| `POST /api/signals/{id}/ack` | entitled app | "I have seen it" receipt |
| `POST /api/devices` | app | register the JPush registration id of this device: the server pushes to it while the device is bound and its app is not on screen; returns the alias `u<id>` |
| `GET /api/plans` | app (also expired) | the plans on sale, each with its seats left and whether it is sold out for this member, how to pay, the payment QR code, the contact, the hours to confirm |
| `GET /api/kline?code=` | entitled app | a stock's daily bars (Tencent, forward-adjusted, the last 120) and the days of its tickets; only stocks the tickets name (404 `not_a_ticket_stock`) |
| `GET /api/orders`, `POST /api/orders`, `DELETE /api/orders/{id}` | app (also expired) | the member's orders; file one after paying (422 `not_for_sale`, 409 `pending_order`); cancel a pending one |
| `PUT /api/web-push`, `DELETE /api/web-push` | web app | this browser's Web Push subscription (endpoint and keys from the PushManager, the page's origin); only push services' endpoints (422 `not_a_push_service`) |
| `WS /ws?token=` | entitled app, member key | `hello`, `signal`, `signals` (watch batch), `retract`, `denied`, `pong` |
| `/admin/users`, `/admin/users/{id}`, `/admin/users/{id}/renew`, `/admin/users/{id}/devices` | admin | members (tier, expiry, device limit, phone, email), renewals, device binding |
| `/admin/keys`, `DELETE /admin/keys/{id}` | admin token or admin key (not the console's session) | API keys: `publish` (the quant system), `member` (a reseller), `admin`; the key is shown once |
| `/admin/payments`, `/admin/audit` | admin | payment records, audit trail |
| `/admin/partners`, `/admin/partners/{id}/report` | admin | partners and commissions |
| `/admin/watch`, `/admin/signals`, `/admin/signals/{id}/retract`, `/admin/signals/{id}/acks`, `/admin/positions` | admin, publish key | tickets (price and name optional); a ticket or watch list of a paused strategy: 423 `strategy_paused` |
| `GET /admin/strategies`, `PATCH /admin/strategies/{name}` | admin | the strategy labels of the tickets with their counts and last ticket; `{"paused": true}` pauses one (404 for a label no ticket has), `false` resumes it |
| `GET /admin/stocks?q=`, `GET /admin/quotes?codes=` | admin, publish key | stock lookup by code / pinyin initials / name with live prices; quotes for up to 100 codes |
| `GET /admin/statements`, `GET /admin/statements/current`, `GET /admin/statements/{YYYY-MM}` | admin, publish key | the stored months, this month so far, one month (the quant system compares its month with them) |
| `POST /admin/statements/{YYYY-MM}` | admin | a finished month made again at the prices of now (its last closes only right after it ended) |
| `GET /admin/settings`, `PATCH /admin/settings` | admin | trial days, phone changes per 30 days, hours to confirm an order, contact, payment instructions and QR code |
| `GET /admin/reports/revenue?months=` | admin | money received per month, payments, members paying for the first time, by kind and by tier (`followapp/reports.py`) |
| `GET /admin/plans`, `PATCH /admin/plans/{tier}` | admin | each tier's label, price, months, device limit, seats (`capacity`, 0: no limit), on sale, note; `/admin/overview` `seats` has each tier's taken and left |
| `GET /admin/orders?status=`, `POST /admin/orders/{id}/confirm`, `POST /admin/orders/{id}/reject` | admin | members' orders; confirming extends the membership and records the payment |
| `GET /admin/test/code?account=&purpose=` | admin token, test servers only (`FOLLOWAPP_LOG_CODES=1`) | the last verification code sent, for the network test on GitHub Actions |
| `POST /admin/test/cleanup` | admin, test servers only | `{"what": "network"}`: the network test's members, tickets and keys; `{"what": "demo"}`: all demo data; `{"what": "e2e"}`: the end-to-end tests' own (docs/testing.md) |
| `GET /admin/snapshot`, `POST /admin/restore` | admin token or admin key (not the console's session) | backup and restore |
| `GET /console/` | browser | the admin console served by the server (`FOLLOWAPP_CONSOLE_PASSWORD` set; 404 otherwise) |
| `POST /admin/console/login`, `POST /admin/console/logout`, `GET /admin/console/session` | the console's page | the built-in account: sign in (a cookie for `/admin`; 401 `console_login_failed`, 429 `console_locked`), sign out, who is signed in; with the cookie and `X-Followapp-Console`, the console's requests count as the admin's (401 `console_replaced`, `console_expired`, `console_signed_out` once the session is gone) |

<a id="107-backup-at-minimum-cost"></a>
## 10.7 Backup at Minimum Cost

All membership and signal data is created through the admin console and is tiny, so the console is the backup:

1. After every write the console pulls a full snapshot (all tables: members, devices, payments, partners, signals, audit) into its mirror directory (`~/.followapp/backup/latest.json` plus the last 200 revisions in `history/`). The server also keeps its own `latest.json` when `FOLLOWAPP_SNAPSHOT_DIR` is set.
2. If the server is lost: start the server on any new machine with the **same** `FOLLOWAPP_SECRET` and admin token, then `followapp-admin --server <new url> restore`. Members, passwords, device bindings, terms and tickets come back with the same ids; issued tokens stay valid.
3. The app is built with several server URLs (`FOLLOW_SERVERS=https://a,https://b`) and switches to the next one when a server does not answer.
4. If the console sees a server revision older than its backup (the server was reset or replaced), it refuses to overwrite the backup and tells you to restore.

Cost: one small VPS; optionally sync the mirror directory to Cloudflare R2 with rclone (`docs/09_home_data_node.md`). The mirror contains password hashes and member addresses: keep it private. App-written rows newer than the last snapshot (receipts, last-seen times, login audit) are the only thing a crash can lose.

<a id="108-build-deploy-and-release-appmakefile"></a>
## 10.8 Build, Deploy and Release (`Makefile`)

`make help` lists the targets:

| Target | What it does |
|---|---|
| `make test` | server/admin tests, the mobile type check and unit tests, the cloud tools' tests |
| `make cloud-plan`, `cloud-up`, `cloud-test`, `cloud-down`, `cloud-cycle` | the hourly test VM on Tencent Cloud and the network test on GitHub Actions (docs/cloud.md) |
| `make cloud-console`, `cloud-admin`, `cloud-test-here` | the address of the console the test VM serves and where its password is; the admin console on this machine against the test VM; the network test from this machine |
| `make storage-plan`, `storage-up`, `storage-status` | the encrypted backup bucket and the CAM users (docs/cloud.md, docs/security.md) |
| `make mail-up`, `make sms-up`, `make sms-test PHONE=...` | code mails through SES, SMS codes through Aliyun (docs/cloud.md) |
| `make server`, `make admin`, `make backup` | local server, admin UI, manual backup (read `.env`) |
| `make install-service DEPLOY_HOST=user@host` | first-time setup: systemd unit, `/etc/followapp.env` from the template and an empty `/etc/followapp.secrets` (fill them in: the secrets into the second, which systemd hands to the service as a credential, docs/security.md), Caddy example |
| `make deploy-server DEPLOY_HOST=user@host` | run the tests, rsync the code, `uv sync --frozen`, restart, health check |
| `make server-status`, `make server-logs` | systemd status / journal on the host |
| `make mobile-dev` | Expo Go on the LAN (no JPush) |
| `make web` | the web app into `mobile/dist-web`; `make cloud-deploy` sends it along |
| `make android-apk` | local release APK (needs the Android SDK and `FOLLOW_SERVERS`); CI builds the APK, the iOS app and the HarmonyOS HAP (docs/ci.md) |
| `make eas-preview` | EAS cloud build of an installable APK, e.g. for on-site installation |
| `make eas-android`, `make eas-ios`, `make submit-android`, `make submit-ios` | store builds and uploads (Expo account; Apple developer account for iOS) |

Deployment files: `deploy/followapp.service`, `deploy/followapp.env.example`, `deploy/Caddyfile.example`, `mobile/eas.json`. Build-time values for the app (`FOLLOW_SERVERS`, `FOLLOW_PINS`, `JPUSH_APP_KEY`, `JPUSH_CHANNEL`, `APP_ID`, `APP_VERSION`) go into CI variables and secrets or the local shell, never into the repo; the JPush Master Secret stays on the server only.

<a id="109-admin-console"></a>
## 10.9 Admin Console

**For the admin, without a terminal: the browser.** The server serves the console itself at `https://<server>/console/` (the test VM: `https://app.dragon-quant0.site/console/`; `make cloud-console` prints the address and where the password is). It is the same page as `followapp-admin web` below, with a sign-in: one built-in account (user `admin`, `FOLLOWAPP_CONSOLE_PASSWORD`, made by the first `make cloud-deploy` that lacks it), one session at a time — signing in on another computer or phone signs the console out where it was before, which then says so — and an automatic sign-out after 12 hours without use (docs/security.md). Snapshot and restore stay on the command line. Nothing has to be installed or forwarded; any browser that reaches the server works, also a phone's. A network that blocks the server's domain blocks the console with it (the build machine's corporate proxy blocks `dragon-quant0.site` as a newly registered domain, docs/cloud.md).

**Language**: English by default; the selector at the top right switches to Chinese (中文), remembered by the browser (`static/js/i18n.js`: the Chinese text keyed by the English one; a text without a translation stays English).

**The Signals tab, step by step.** Watch pool (left): type a stock code or its pinyin initials (`gzmt`, `600519`) into *Add stock*; the list under the box shows the matching stocks with their live price; click one (or arrow keys + Enter) and it is added to the table below (*no stock added yet* until then), with a note per stock if wanted; set *Days in the pool* (each stock leaves the pool by itself at 15:00 on its last day) and *Publish watch list*. Follow / exit ticket (right): pick the stock the same way (it shows under the box with its live price), choose the action — follow (open), add, reduce, clear (sell all) — and the position the account holds after it in % (a new follow suggests 30 %, add and reduce start from the position held, clear is 0); leave the price empty for the live price; *Publish* asks once more before it reaches the members. A position's add / reduce / clear buttons under *Open positions* fill the form. *Quant strategies* lists the strategies the quant system published under, each with *pause* / *resume*: a paused one's new tickets stop reaching the members at once (§10.12).

Developers and the quant system keep the local console and the command line:

```bash
uv sync
export FOLLOWAPP_SERVER_URL=https://follow.example.com FOLLOWAPP_ADMIN_TOKEN=...
uv run followapp-admin web                                   # http://127.0.0.1:8765/
uv run followapp-admin users add --phone 13800000001 --password ****** --tier high --amount 12000
uv run followapp-admin users renew 1 --months 12 --amount 10000
uv run followapp-admin users add --email wang@example.com --password ****** --tier mid --months 3
uv run followapp-admin users set 2 --tier vip --paid-until 2027-12-31 --devices 2   # after the trial
uv run followapp-admin users set 3 --tier reseller            # any number of devices
uv run followapp-admin users unbind 1                         # member changed phones
uv run followapp-admin keys add quant --scope publish         # the quant system's key, shown once
uv run followapp-admin keys add shop-a --scope member --user-id 3   # a reseller's own systems
uv run followapp-admin keys list | revoke 1
uv run followapp-admin backup-decrypt latest.json.gz.enc > snapshot.json   # the backup from COS
uv run followapp-admin partners add --name 老客户 --kind customer --user-id 1 --commission 10
uv run followapp-admin stock search gzmt                     # 600519.XSHG 贵州茅台 gzmt GP-A 1446.94 +0.03%
uv run followapp-admin signal watch ndsd cybetfyfd:回踩前高 600519 --days 5   # STOCK[:NOTE]
uv run followapp-admin signal follow gzmt 20                  # entry at the live price
uv run followapp-admin signal clear 600519 --price 1680       # typed price → +12.00%, holding days
uv run followapp-admin positions | backup | status | restore
```

A STOCK argument is a code or a pinyin abbreviation / name that matches exactly one stock; an ambiguous one (`cybetf` matches every ChiNext ETF) lists the candidates and publishes nothing.

The web UI has Signals (search boxes with suggestions — type `gzmt` or `600519`, arrow keys + Enter — for the watch batch and the follow / exit ticket, live price, price field optional, exit change preview at the live price, open positions with one-click add / reduce / clear, recent tickets with one label each; the API's strategy label is the quant system's, not asked for here), Users (accounts by phone or email, members who registered in the app marked, tiers named in the console's language — English, or the plans' Chinese labels the members see — expiry and device limit editable in place, renewals, status, devices, onboarding date, payments, audit trail), Partners (commission, report), Plans & payment (the trial, phone changes, hours to confirm an order, contact, payment instructions and QR code — any picture or screenshot, scaled down to 600 px in the browser —; each tier's plan with its seats and how many are taken), Orders (members' orders after paying: confirm with the amount received, or reject with a reason; a badge counts the pending ones, past the hours to confirm in red), Reports (revenue per month by kind and tier, with a bar; the summary and one month's payments as CSV in the console's language, made in the browser), API keys (only in the local console: the server takes keys from the admin token; create, shown once; revoke) and Backup tabs; the header shows the paying members and seats left, a warning when no plan is on sale, and the push status (last error, rate limit left). `followapp-admin web` prints its address (`--open` also opens a browser). Code layout: `static/index.html` the markup, `static/admin.css` the look, `static/js/` the behaviour, one module per tab (`api.js` the only way to the server — this process locally, the server's `/admin/*` with the session cookie when the server serves the page —, `login.js` the sign-in on the server, `i18n.js` the language, `ui.js` the shared presentation, `main.js` the wiring). Locally it only listens on 127.0.0.1, keeps the admin token in the Python process, requires a per-start UI token and a localhost Host header on every request, and cannot reach snapshot / restore; on the server `followapp/server/routes/console.py` serves the same files.

Behind a corporate HTTP proxy, set `NO_PROXY=127.0.0.1,localhost` when the server runs on the same machine.

<a id="1010-mobile-app"></a>
## 10.10 Mobile App

- One codebase for three systems: Expo SDK 55 with react-native 0.83 on Android and iOS, and expo-harmony with RNOH 0.84.1 (React Native for HarmonyOS) on HarmonyOS 5+; `metro.config.js` picks the React Native of each bundle, `Platform.OS === "harmony"` on HarmonyOS. `npm run prebuild:android` / `prebuild:ios` / `prebuild:harmony` generate the native projects (git-ignored), CI builds them (docs/ci.md). Getting the app onto phones without the stores: docs/distribution.md.
- Screens: login with a phone number or an email (bound to the device), by code, or by fingerprint / face (below), registration with a code (a trial), password reset, home with four tabs — watch pool (time left, followed marker, live price, today's change and the change since the stock entered the pool); 跟仓: one entry per trade, the follow ticket and its adds and reduces up to the clear (`src/core/trades.ts`), 跟仓中 ones first with the position, average entry, live price and floating change, closed ones with the result and the holding days; 自选 (☆ on a watch item or a trade): the picks with their returns and the averages; 交割单: this month so far and the stored months, each with its fills, closed trades, holdings and contributions — ticket detail with an "I have seen it" receipt (明细), account (tier, expiry or lifetime, notifications, fingerprint login, 刷新会员状态 to load the expiry again after an order was confirmed, logout) with 开通 / 续费: the plans on sale, how to pay with the QR code, filing an order after paying and the member's orders (docs/payments.md). Tapping a stock opens East Money's mobile quote page with its K-line (`wap.eastmoney.com/quote/stock/<market>.<code>.html`) in the browser. UI text is Chinese (`src/core/i18n.ts`).
- Navigation: a stack of screens (`src/state/useNavigation.ts`); the system back (Android's gesture or key, HarmonyOS's swipe, the browser's back button in the web app: `src/platform/back*.ts`) goes back one screen and leaves the app only from home. iOS has no system back for this kind of screen: the ‹ 返回 buttons. Home has three tabs (监控池, 跟仓, 自选), switched by tapping or by swiping the list sideways (`src/core/swipe.ts`: at least 60 points and twice as wide as high; up-and-down still scrolls), and a ☰ menu: 交割单, 我的账户, 开通 / 续费, 关于.
- What the tabs show: 监控池 the watch items until the moment they expire (a timer to the next expiry); 跟仓 the open trades and those cleared this calendar month (earlier ones: 交割单), each ticket of a trade as action, time, price, position after it (`跟仓 12-10 10:02 100.00 10%`; a clear has no position, so the prices line up); 自选 the picks with their positions (☆ asks for the position, empty is 30 %; at most four at a time, the fifth is refused with a note; 改仓位 changes one) and the position-weighted average. The rules' numbers are in `src/core/constants.ts`.
- 我的账户: 刷新会员状态 shows 刷新中… and then 已刷新（HH:MM:SS） (the expiry after the trader confirmed an order). 开通 / 续费 shows each plan's seats left or 已满额 (a full plan cannot be picked).
- Chart: tapping a stock opens its daily K-line in the app (`src/ui/KLineChart.tsx`, plain views and React Native's PanResponder, the same on all four platforms; layout in `src/core/chart.ts`) with a line on each ticket's day; it opens on the last 40 days, a drag left or right moves through the 120 the server sends, 放大 / 缩小 zoom between 20 and 120 days, 最新 goes back to today; the tickets' letters (监 跟 加 减 清) above it share one label per day and go to a second or third row instead of overlapping the day before; tapping a candle shows that day's prices. East Money's page is one tap further (in the web app always the same browser tab). Open-source chart libraries (TradingView's lightweight-charts, KLineChart, both Apache-2.0) draw on an HTML canvas, so on phones they would need a WebView, which expo-harmony does not provide; not used.
- Opening a ticket's detail is the receipt the trader sees (acks); there is no button for it.
- Code layout (separation of concerns, AGENTS.md): `src/core/` data and pure logic, `src/state/` behaviour (one hook per feature), `src/screens/` and `src/ui/` design, `src/platform/` device APIs, `App.tsx` the wiring.
- Fingerprint login (指纹登录, 面容登录 on a Face ID iPhone; `expo-local-authentication`, on HarmonyOS its port `@expo-harmony/expo-local-authentication`): turned on in the account screen, or offered once after a password login. The server gives the bound device a login key (`PUT /api/login-key`), the app keeps it in the secure store, and after a logout or an expired token the phone's own fingerprint or face check unlocks it for `POST /api/login/key`. The password is never stored on the phone. A check that fails says why (too many tries, nothing enrolled, the system's error code); a key the server ended — the account signed in on another device or the web app (with one device allowed that unbinds this phone), the device unbound, the password reset — says so, and fingerprint login is offered again after the next password login.
- Icon: three rising red candles (`assets/icon.svg`, `assets/render.sh` makes the PNGs).
- Web app: the same code built for the web (react-native-web; `make web` writes `mobile/dist-web`, `make cloud-deploy` puts it at the server's own address, Caddy serves it next to the API). The device APIs have web versions in `src/platform/*.web.ts`: localStorage instead of the keystore, the browser's dialogs, no fingerprint login, and Web Push through a service worker (`public/sw.js`, `public/manifest.webmanifest`) instead of JPush. On an iPhone it is installed to the home screen from Safari and gets lock-screen notifications (iOS 16.4+, docs/distribution.md); in HarmonyOS 5+'s browser it works while open. Not tried on a phone yet.
- Delivery: WebSocket while open (heartbeat, reconnect with backoff, catch-up after every reconnect); JPush notifications while closed on Android and iOS; tapping a notification opens the ticket. On Android the WebSocket also stays open off screen during the trading day: a foreground service (`modules/followapp-session`, `src/state/useBackground.ts`) runs from the app's opening on a weekday until 15:05, through the lunch break, with an ongoing notification 跟仓助手 · 接收中 whose text follows the phase (等待开盘, 交易时段, 午间休市 · 13:00 继续接收); a ticket then becomes a system notification. 我的账户 › 交易时段后台接收 turns it off; 设置指南 lists the phone settings (notifications, autostart, battery 无限制, locked in recents) with a button to the app's system settings. Details and limits: docs/delivery.md. HarmonyOS has no JPush module: the app gets tickets while open and catches up on open (Huawei Push Kit: not implemented yet).
- Transport: HTTPS only; Android and iOS pin the servers to Let's Encrypt's root keys, HarmonyOS trusts no user-installed CA (`plugins/withNetworkSecurity.js`, docs/security.md).
- Live prices: while the app is in the foreground it polls `GET /api/quotes` every 15 s during the session (weekdays 09:15-15:05 China time) and every 5 minutes otherwise, right away when it comes back to the foreground, and on pull-to-refresh. Prices are not pushed; a closed app does not poll.
- Development: `make mobile-dev` runs in Expo Go without push. Release builds include the JPush native module via `expo prebuild` (the local config plugin `plugins/withJPush.js` writes the Android manifest placeholders). iOS needs the push capability and an APNs key uploaded to the JPush console. These steps follow the jpush-react-native documentation and have not been verified on a device yet.
- The HTTP transport is injected (`src/http.ts`: `fetch` with a timeout), so `src/core/` is unit-tested without a network.

<a id="1011-wechat-mini-program"></a>
## 10.11 WeChat Mini Program (removed)

Removed on 2026-12-08. A mini program in the background only reaches the member through one-time subscribe messages, one per dialog the member accepted, which cannot carry several tickets a day during the session; publishing it also needed an enterprise account with the securities advisory licence and an ICP-filed domain. The evaluation is in docs/delivery.md. The last version (WeChat login bound to a device, subscribe messages counted per device) stays in the quant repository under `app/wechat/` and `app/followapp/server/wechat.py`.

<a id="1012-automation-from-strategy-code"></a>
## 10.12 Automation from Strategy Code

```python
from followapp.admin.client import AdminClient

client = AdminClient.from_env()
client.publish_watch([{"code": "600519.XSHG"}], days=5, strategy="S3_sector")
client.publish_signal("follow", "600519.XSHG", 20, strategy="S3_sector",
                      client_id="s3-2026-11-04-600519-follow")      # live price
client.publish_signal("clear", "600519.XSHG", 0, price_ref=1680.0,    # the strategy's fill price
                      client_id="s3-2026-11-20-600519-clear")
```

Strategy code should pass its own fill price when it has one, so the published result matches the trade.

`client_id` makes retries safe.

**API keys.** A program publishes with a key instead of the admin token: `publish` (tickets: publish and retract, read tickets, positions, receipts, the virtual statements, stock search and quotes; nothing about members), `member` (a reseller's own systems read the signals without a phone), `admin`. The server shows a key once and keeps only its hash; a revoked key stops at once. Keys are made with the admin token (the local console's API keys tab, `followapp-admin keys add quant --scope publish`, or `make cloud-key KEY=joinquant`, which makes a publish key on the test server and puts it into `deploy/cloud/local/joinquant-test.key` without printing it); the console the server serves cannot make keys (docs/security.md).

**JoinQuant (聚宽).** `clients/followapp_joinquant.py` is one file with the standard library only (JoinQuant strategies may make HTTPS calls; uploads are limited to 10 KB/s, a ticket is a few hundred bytes). Paste it at the top of the strategy, or put it into the research environment's root and import it:

```python
from followapp_joinquant import FollowappPublisher

def process_initialize(context):
    # names starting with __ stay out of g's pickle: the key and the connection are not saved;
    # runs: the run types that publish, none by default
    g.__followapp = FollowappPublisher("https://app.dragon-quant0.site", "fk_p_...",
                                       strategy="s3", runs=("sim_trade",))

def initialize(context):
    ...                                                # the strategy's own setup and orders, unchanged
    run_daily(followapp_tick, time="every_bar")
    run_daily(followapp_close, time="after_close")

def followapp_tick(context):                           # also right after the orders, for no delay
    g.__followapp.tick(context, get_orders(), get_trades())

def followapp_close(context):
    g.__followapp.close(context, get_orders(), get_trades())
    # by hand: .follow(context, "600519.XSHG", 20, price=1500.0); .watch(context, [...], days=5)
```

- **Tickets follow the fills, not the orders.** The strategy's order calls stay as they are and their return values are not needed: `tick` reads the day's orders and fills itself. An order that fails (the order function returns None, the order is rejected, or canceled with nothing filled) publishes nothing and is named in the log; one whose amount JoinQuant adjusted (cash, lots, T+1) publishes what filled. JoinQuant's `OrderStatus.filled` is a partial fill still open, `held` a complete one; canceled and rejected orders may have filled a part (`Order.filled`).
- **One ticket per stock.** A stock's new fills wait until its orders are done, at most `SPLIT_WAIT_MINUTES` (3); then one ticket: the stock's share of `context.portfolio.total_value` after them (follow, add, reduce or clear against the positions the members follow, `GET /admin/positions`; a change under half a point is none), at the fills' volume-weighted price, so the statement's entry is the account's average cost. A market order in paper trading fills within its minute, so the ticket goes out at the next bar, or at once when `tick` runs right after the orders. A limit order or a slow fill goes out after 3 minutes with what filled, the rest as an add or reduce. The ticket's client_id carries the JoinQuant order id (`jq-<minute>-<code>-<action>-<share>-o<order>-<strategy>`): a retry publishes nothing twice, and a ticket traces back to the account's order.
- **After the close** `close` publishes the fills left (open orders are named in the log), then reconciles: a holding the members lack (follow), one they hold and the strategy no longer does (clear), and a share after the day's fills that no ticket carried (a failure, a pause). It compares with the share right after each stock's last fills, not today's, so a price move is no ticket. Then the log shows each stock's share against the members' position and the day's fills, and the month so far: the strategy's return (its portfolio value) against the members' statement (`GET /admin/statements/current`); on a month's first close also the last month's. The difference is what the statement leaves out: fees, idle cash, shares rounded to 0.1 %. The statement counts every ticket, so the comparison holds while the strategy is the only one publishing.
- **Never into the strategy**: nothing raises. The server not reached: the fills stay and the next tick tries again; refused: logged, the reconciliation catches up.
- **Which runs publish**: `runs`, none by default: `"sim_trade"` (模拟盘), `"live_trade"` (实盘), the backtests `"simple_backtest"` and `"full_backtest"` (e.g. against a test server). The others log what they would publish, keep their own book and call no server; an unknown run type is named in the log. One strategy name should publish from one run only, or the members get every ticket twice.
- **Pause**: the admin console's Signals tab lists the strategies that published (量化策略) with a pause switch (`PATCH /admin/strategies/{name}`, the admin token or the console); a paused strategy's new tickets and watch lists get 423 until it is resumed, the published ones stay. Resumed, the next close publishes what changed in between. The list of paused strategies is a setting: audited and in the snapshots.
- The client's state lives on the context (`followapp_book`, kept by JoinQuant across restarts): the share after each stock's last fills, a backtest's tickets, the months' portfolio values. The thresholds are named constants at the top of the file. Tested against the server with a JoinQuant-like strategy (`tests/test_joinquant.py`, `tests/test_strategies.py`, the console's switch in `e2e/`); not run on JoinQuant itself yet.

<a id="1013-limitations-and-next-steps"></a>
## 10.13 Limitations and Next Steps

- Tried on one Android phone only; JPush not tried end to end (docs/delivery.md); HarmonyOS has no closed-app notifications (Push Kit not integrated); the HarmonyOS HAP is unsigned until the AppGallery Connect certificate and profile are set (docs/ci.md).
- Codes: email codes go through Tencent Cloud SES (set up and approved, docs/cloud.md). SMS codes go through Aliyun's 短信认证 (docs/hosting.md): implemented and signed correctly, waiting for the account to enable the service; until then members register and log in by code with their email (or by password with a phone number the admin entered).
- Android without vendor channels: a swiped-away app gets no notification on Xiaomi, OPPO, vivo and Honor phones (docs/delivery.md); seen on the owner's Honor phone on 2026-12-12: the server handed the watch tickets to JPush (`1 pushed`, no error) and they showed only once the app was open. Fixing it needs Honor's push channel in JPush (an Honor developer account and the app registered with Honor Push: not done yet). The foreground service of the trading session (§10.10) covers a phone where the app was opened that day and not swiped away; built 2026-12-12, not yet tried on a phone.
- One admin token and one built-in console account, no per-operator accounts (the quant system and resellers use scoped API keys).
- Payments go from the member to the trader directly and the trader confirms each order; no online payment (docs/payments.md).
- Market data comes from unofficial public endpoints (no licence, no SLA); a typed price is the fallback. A commercial feed would replace `market.py` behind the same interface.
- Single server process with SQLite; enough for thousands of members, not for horizontal scaling.
- Next: device test (with the foreground service on the owner's Xiaomi phone), JPush end-to-end test, HarmonyOS Push Kit, the JoinQuant client in a paper-trading strategy, operator accounts.
