# Delivering tickets in real time: which channel

Decision of 2026-12-08: tickets reach members through the app, with the
WebSocket while it is open and JPush while it is closed. The WeChat mini
program is removed; a browser extension is not built. Chinese version:
[zh/11_delivery.md](zh/11_delivery.md).

Platform rules below are as the vendors' documentation and price pages
stated them on 2026-12-08; they change, check before relying on them.

## The requirement

During the session (09:30-11:30, 13:00-15:00) the trader may publish many
tickets, sometimes minutes apart: watch batches, follow / add, reduce /
clear, retractions. A member has to see each one within seconds, also with
the phone locked or the app swiped away. A late notification is tolerable
(the server is the record and the app catches up on open, 02_follow_app.md
§10.5); a missing one during the session is not.

## The channels compared

| Channel | While the app is closed | Many messages a day | Verdict |
|---|---|---|---|
| App + JPush | system notification through APNs (iPhone), the Android vendor channels or JPush's own connection | yes, sent as system messages | chosen |
| WeChat mini program | subscribe messages only: one per dialog the member accepted | no | removed |
| Browser extension | only while a desktop browser runs; phone browsers in China take no extensions | n/a | not built |
| Web Push (a web app) | Android: Chrome's push service is FCM, unreachable in mainland China; iPhone: works through APNs for a web app added to the home screen | partly | not built |

## Why the mini program cannot do it

- WeChat suspends a mini program a few seconds after it leaves the
  foreground and closes its sockets. From then on the only way to reach the
  member is a subscribe message (订阅消息, shown as a service notification).
- A service like this only gets one-time subscriptions: each subscription
  dialog the member accepts allows exactly one message, and the dialog only
  shows inside a tap. A member following twenty tickets a day would have to
  tap twenty times in advance; one who stops tapping gets nothing. Long-term
  subscriptions are granted only to offline public services (government,
  medical care, transport, finance, education) after WeChat's review.
- Publishing also needs an enterprise account and the category 金融业 ›
  证券/期货投资咨询 with the 《经营证券期货业务许可证》 (personal accounts cannot
  use finance categories), and a domain with an ICP filing.

So the mini program is, by WeChat's rules, unfit for dense real-time
signals. It was removed on 2026-12-08; its last version stays in the quant
repository (`app/wechat/`, 02_follow_app.md §10.11).

## Why not a browser extension

- A Chrome or Edge extension (Manifest V3) runs in a service worker that the
  browser stops after about 30 seconds without events. A push wakes it only
  through the browser's push service, FCM for Chrome, which mainland China
  cannot reach, and only while the browser process runs.
- Members follow on their phones; the phone browsers common in China do not
  install extensions.
- It could at most be a desktop add-on later, on the same `/ws` API.

## The app with JPush

What the code does:

- Server (`followapp/server/push.py`): for every ticket, watch batch and
  retraction, one JPush REST v3 request (`api.jpush.cn/v3/push`, HTTP Basic
  with the AppKey and the Master Secret) to the registration ids of the
  entitled members' bound devices whose app is not on screen (no WebSocket
  heartbeat in the last 60 s; the app on screen got the ticket live), at
  most 1,000 per request, with `time_to_live` (6 hours for trades, until
  expiry for watch batches) and `classification: 1` (system message). An
  unbound phone (replaced by a new one, or unbound by the trader) has no
  registration id on the server any more and gets nothing. Without the keys
  the server skips this step.
- App (`mobile/src/push.ts`, `plugins/withJPush.js`): `jpush-react-native`
  starts with the AppKey baked in at build time (`JPUSH_APP_KEY`), sets the
  alias `u<id>` after login and reports its registration id
  (`POST /api/devices`); tapping a notification opens the ticket. The Master
  Secret never leaves the server.

The path a ticket takes:

| App state | Android (mainland China) | iPhone | HarmonyOS 5+ |
|---|---|---|---|
| on screen | WebSocket | WebSocket | WebSocket |
| in the background, process alive | JPush's own connection | APNs | WebSocket until the system suspends the app |
| swiped away, killed, after a reboot | the vendor's channel only | APNs | Push Kit (not integrated yet) |

What that depends on:

1. **Vendor channels (Android).** Each phone brand delivers to a killed app
   only through its own push service, registered on its developer platform
   and entered in the JPush console. Huawei and Meizu accept individual
   developer accounts; Xiaomi, OPPO and vivo need an enterprise account and
   the app listed in their store; Honor needs an enterprise account. On a
   brand without a channel, a killed app gets nothing until it is opened.
2. **Message class.** The vendors cap operational (marketing) messages at a
   few per phone and day, 2 to 5 depending on the brand, and do not cap
   service / private messages (Huawei 服务与通讯, Honor 服务通讯, Xiaomi 私信,
   OPPO 私信, vivo 系统消息), which each vendor grants on request for the
   app. The server marks tickets as system messages; the per-vendor fields
   (`third_party_channel`, e.g. Huawei's `category`) are not set yet, they
   follow the classes the vendors grant.
3. **JPush's free plan.** The vendor channels carry at most 30% of a push's
   audience, and offline messages are kept in limited number (5 a day, for
   3 days). Checked again on 2026-12-12 (JPush "厂商限额及 QPS 限制", updated
   2025-04-07, and "通知下发策略"): a free app's default is `secondary_push`
   (JPush's own connection first, the vendor channel only when the phone is
   not connected to JPush), forcing the vendor channel (`first_ospush`,
   `ospush`) and the console's "厂商运营消息策略" are VIP only; the vendor's own
   limits apply on top (e.g. Xiaomi without an approved message class: 1
   notification per app, phone and day). With most members on killed apps and several tickets a day, the
   VIP plan is needed (price on request at jiguang.cn). Pushes to
   registration ids have no fixed quota on the free plan (2 million a day,
   shared by all of an account's apps; the 10 a day are broadcasts to all
   devices, which the server never sends), but a rate limit shared with other
   free users that changes with the load. Over it JPush answers 429 with code
   2002: the server waits for the reset time JPush returns and retries (at
   most twice), and keeps the last success, the last error and the
   `X-Rate-Limit-*` headers, which the admin console's About tab shows
   (`/admin/overview` › `push`). A paid plan gets its own limit.
4. **iPhone.** APNs needs the Apple Developer Program (688 CNY a year,
   08_distribution.md); the APNs key goes into the JPush console.
5. **HarmonyOS 5+.** Push Kit, through JPush's HarmonyOS plugin
   (`jpush-harmony-rn-plugin`), with push enabled for the app in AppGallery
   Connect: not integrated yet.

**Xiaomi (HyperOS), the owner's phone, as of 2026-12-12** (小米澎湃OS开发者平台
"推送服务启用指南" 2026-08-03, "小米推送2026年消息分类新规" 2026-08-07, "关于消息模板推送
新规的更新通知" 2026-06-02): push is enabled per app on the Xiaomi developer
platform and needs the app listed in Xiaomi's store (individual accounts
included; a listing in the securities advisory category needs the licence,
02_follow_app.md §10.1); without an approved message class a phone gets one
notification per app and day; 私信 (unlimited) is granted on request for listed
scenarios, among them 投资理财 and 交易提醒, and since 2026-07-01 a 私信 is sent with
its channel_id and an approved template id. The AppID, AppKey and AppSecret
then go into JPush (推送设置 › 集成设置 › 厂商通道配置 › 小米), and the APK needs
JPush's Xiaomi plugin with the AppID and AppKey (not built in yet).

**The owner's plan (2026-12-12)**: Android on the APK, iPhone and HarmonyOS on
the web app. What each part gets with free resources:

| Phone | App on screen or in the background | Swiped away / killed |
|---|---|---|
| Android, any brand | WebSocket, kept open off screen during the session by the app's foreground service (below); JPush's own connection (free) | a vendor channel through JPush: free for at most 30% of each push's audience, and only for brands whose channel is set up (accounts and store listings above) |
| iPhone, web app on the home screen | WebSocket | Web Push through APNs, sent by the server itself (free, no JPush; iOS 16.4+) |
| HarmonyOS 5+, web app | WebSocket while the page is open | nothing: the browser has no documented Web Push (08_distribution.md); only a HarmonyOS app with Push Kit gets there |

**Receiving in the background during the session (Android, built
2026-12-12, not yet tried on a phone).** Without a securities advisory licence
there is no Xiaomi store listing, so no Xiaomi channel; instead the APK keeps
its own WebSocket alive during the trading day. A foreground service
(`mobile/modules/followapp-session`, a local Expo module; Android 14's type
`specialUse`) starts when the app is opened on a weekday before 15:05 and shows
a quiet ongoing notification, 跟仓助手 · 接收中, whose text follows the day:
等待开盘 before 09:15, 交易时段, 午间休市 · 13:00 继续接收 from 11:30 to 13:00. It
keeps running through the lunch break, because Android 12+ does not let an app
start a foreground service from the background, so a service stopped at 11:30
could not come back at 13:00 without the member opening the app. It stops at
15:05. While it runs:

- the process lives on with the phone locked or another app in front; a
  headless JS task keeps React Native's timers going (the live connection's
  25 s ping and its reconnects), and a partial wake lock keeps the CPU awake
  for them, renewed at every phase change;
- the server sees the phone as live and sends it no JPush (no notification
  twice); a ticket arriving over the WebSocket becomes a system notification
  of the channel 跟仓信号 (high importance: sound, heads-up) that opens the app;
- the account screen has 交易时段后台接收 (on by default, can be turned off)
  and a 设置指南 page: notifications allowed, 自启动 on, 省电策略 无限制, the app
  locked in the recent apps (written for Xiaomi's HyperOS, with a line for
  Huawei / Honor and OPPO / vivo / OnePlus), with a button to the app's
  system settings.

It needs no vendor channel and works on every brand, at the cost of battery
during the session. What it cannot do: receive after the member swiped the app
away or the system killed it (the service is not restarted without the app),
or on a day the app was not opened. The rules' times are in
`mobile/src/core/constants.ts`, the phases in `mobile/src/core/session.ts`.

## Setting up JPush

The JPush app `dragon-quant0` exists (AppKey `6799c9b9a75b5d2ffd1fb972`, a
public value the APK carries; the repository secret `JPUSH_APP_KEY` since
2026-12-09). In its console, 推送设置 › 集成设置:

1. Android: 应用包名 `site.dragonquant0.followapp` (it cannot be changed
   later). Without it JPush refuses the app's registration.
2. Master Secret: 查看, then into `deploy/cloud/local/jpush.env`
   (`JPUSH_MASTER_SECRET=`); `cloud.sh deploy` gives it to the server only.
3. 厂商通道配置: Huawei first (an individual account is enough), with the
   AppGallery Connect app of the Android package; the others need an
   enterprise account (above).
4. HarmonyOS: the bundle name `site.dragonquant0.gencang`, once Push Kit is
   integrated; iOS: the APNs key, once there is an Apple Developer account.

## Verification

- Payload (registration ids, time to live, class), the retry on 429 and
  skipping the apps on screen are unit-tested against a fake JPush; nothing
  has been sent through the real JPush yet.
- End-to-end needs the owner's JPush app for `site.dragonquant0.followapp`
  (AppKey and Master Secret, kept in `deploy/cloud/local/jpush.env`). Then:
  the test VM with the Master Secret, an APK built with the AppKey, a member
  logged in on a phone, a ticket published from the admin CLI; checked with
  the app on screen, in the background and swiped away, and with JPush's
  report API (`report.jpush.cn/v3/received`). Not done yet.

Sources: WeChat 小程序 subscribe message documentation; Chrome extension
service worker lifecycle (developer.chrome.com); push documentation of
Huawei, Honor, Xiaomi, OPPO, vivo and Meizu; JPush price and vendor channel
pages (docs.jiguang.cn).
