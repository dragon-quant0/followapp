# Selling memberships: trial, plans and payment

> Status: implemented 2026-12-09 in the server, the admin console and the
> app (`tests/test_billing.py`; the order flow tried in the web app); not
> tried with real money yet. Chinese version: [zh/03_payments.md](zh/03_payments.md).

## What the trader sets

All of it in the admin console, tab Plans & payment, stored on the server
(tables `settings` and `plans`, in every backup). The app loads it each
time the member opens 开通 / 续费; nothing about prices or terms is built
into the app, so a change is live at once, without a new app version.

| Setting | What it does |
|---|---|
| Trial days | the trial a registration in the app gets (1-365) |
| Phone changes / 30 days | how often a member's new phone takes the old one's place by itself (below); 0: only the trader unbinds |
| Contact | shown in the app next to the plans and on the account screen |
| How to pay | text shown above the plans |
| Payment QR code | any picture or screenshot of the trader's WeChat or Alipay payment code (PNG, JPEG, WebP, GIF, BMP…): the console scales it to 600 px and keeps it as PNG (JPEG when that is too large) |
| Hours to confirm an order | the member has the tickets from filing the order until the trader decides, at most this long (default 24); a rejected order ends it, and after a rejected or cancelled order there is none for 30 days; overdue orders show in red; 0: only once confirmed |
| Per tier: label, price, months, devices, on sale, note, sort | a plan; members only see the tiers on sale; `vvip` is lifetime; the trial is not for sale |
| Per tier: seats | how many paying members the tier takes (e.g. 20 `vip`, 5 `vvip`); its paying members plus new buyers' pending orders for it hold its seats; full, the app marks the plan 已满额 and new orders for it are refused (`sold_out`); its members always renew; 0: no limit. The console shows each tier's taken seats |

`FOLLOWAPP_TRIAL_DAYS`, `FOLLOWAPP_CONTACT` and `FOLLOWAPP_DEVICE_SWAPS`
are only the defaults until the trader saves the settings.

## How a member pays (implemented)

The app shows its 开通 / 续费 page (the plans, the prices, how to pay) only where the
console turns it on: Plans & payment › Show 开通 / 续费 in the app on every device
(`plans_in_app`), or one device in a member's Devices (`plans_devices`). It is off by
default, so the app shows nothing of prices or payment to whoever looks at it; a member
whose time ran out is told to contact the trader (the contact set here).

```mermaid
sequenceDiagram
    participant M as Member (app)
    participant S as Server
    participant T as Trader (admin console)
    M->>S: GET /api/plans (plans on sale, how to pay, QR code)
    M-->>T: pays by WeChat / Alipay / bank transfer
    M->>S: POST /api/orders {tier, amount, note}
    T->>S: GET /admin/orders?status=pending
    T->>S: POST /admin/orders/{id}/confirm (or reject)
    S-->>M: membership extended (pull to refresh)
```

1. 我的账户 › 开通 / 续费 shows the plans on sale with price, term,
   devices and note, how to pay, the QR code and the contact. A member
   whose membership ran out still sees it.
2. The member picks the plan, pays the trader its price directly, writes who
   paid (name, last digits of the payment) and taps 我已付款 ¥<price>，提交订单.
   The order states the amount (the plan's price the app showed; a price
   changed meanwhile answers 409 `price_changed` with the new one, and the
   app asks the member to look again). One pending order at a time; the
   member can cancel it.
3. The Orders tab shows the pending orders (a badge in the tab). The trader
   checks that the money arrived, then confirms or rejects (the reason is
   shown to the member). A confirmed order's payment is its amount.
4. Meanwhile the member has the tickets (hours to confirm, above). Confirming extends the membership: the same tier from the later of today
   and the current expiry, another tier from today with that tier's device
   limit, `vvip` for life; it records a payment marked `order <id>`. An
   order keeps the price and term it was filed with.

5. The member sees its orders and its payments (付款记录: date, kind, term,
   amount, and the order or 客服录入) under 开通 / 续费.

## Payments recorded in the console

A member who paid without an order (cash, in person) is added or renewed in
the Users tab, by the plan: adding with Payment = the plan's price records
the tier's plan at its price and term; renewing records terms of the member's
plan (1 to 12), each at its price. Otherwise the membership is opened or
extended by months with no money (amount 0). A payment is of the day it is
recorded, and it keeps the referring partner's commission at the rate of that
day (`payments.partner_id`, `payments.commission`), so the partner's report
and the revenue share do not move when a rate changes later or the member is
deleted.

## Revenue share (收益分成)

The Revenue share tab splits each month's payments among the people who
share the revenue (e.g. the trader 55%, two partners 20% and 25%):

- **What is shared**: the month's payments (confirmed orders, and the plan
  payments recorded in the console) less the partners' commissions and the
  running costs recovered that month; each person's part is computed to the
  cent, the parts adding up exactly (`followapp/shares.py`).
- **Running costs**: what the service costs to run comes out first. A cost is
  monthly (the storage bucket, say 50 a month) until it is ended, or prepaid
  once (a year of the server, say 500). Each month's revenue pays what is due,
  in the order it fell due; what it cannot pay waits for the next months, so a
  prepaid year is recovered over as many months as it takes and then no longer
  deducted; a new year is a new prepaid cost. A cost counts from the month it is
  added (one added this month may be deleted; a monthly one is ended, this
  month its last), so a finished month keeps its figures. The report shows each
  month's costs, what was paid and what still waits; the read-only page too
  (`share_costs`, in every backup).
- **The split**: names and shares adding up to 100%. Saving one makes a new
  split from this month on; the months before keep the split they had, so
  their figures stay as they were. Every split stays in the list with its
  note and time (`share_splits`, in every backup).
- **What the month shows besides**: each payment (date, the member's number
  and masked account, tier, kind, months, amount, commission, partner, the
  order or 后台录入), the memberships opened or extended without a payment,
  expiry dates or tiers set directly in the member's profile, and the plan
  changes of the month; and the months of the last 12 with money received, each
  person's part in each. The month picker lists those months and this one.
- **Read-only links**: Create a link gives one person a link
  (`https://admin.<domain>/console/share#k=...`) to the same report of any
  month, without the console's password; the key is an API key of scope
  `share` that reads `GET /api/share/report` alone. It is shown once; the
  console lists each link with when it was last opened, and revokes it.

## Revenue report

The console's Reports tab sums the recorded payments by the day recorded: money,
payments, members paying for the first time, by kind (subscription,
renewal, lifetime) and by tier (the tier each payment bought). Payments of 0 (trials,
memberships opened for nothing) count in none. It exports the summary and
one month's payments as CSV for a spreadsheet.

## Why not payment inside the app

- Taking payments through WeChat Pay's or Alipay's API needs a merchant
  account: a business licence (an individual business, 个体工商户, can
  apply) and a business category the platform reviews. Paid stock
  recommendations are securities investment advisory, which needs the
  CSRC licence (docs/02_follow_app.md §10.1); a merchant account for it
  without the licence is likely refused or frozen.
- In an App Store or AppGallery app, digital services sold inside the app
  must go through the store's in-app purchase, with its commission (Apple's
  App Review Guideline 3.1.1; Huawei IAP), and the listing itself needs the
  licence (docs/08_distribution.md). The APK and the web app are outside the
  stores, so this rule does not apply to them; the merchant account would.
- The way above needs none of that: the member transfers the money to the
  trader. It is manual (the trader matches each payment to an order),
  which suits dozens to a few hundred members. For receiving business
  payments, WeChat and Alipay offer a personal business payment code
  (个人经营收款码, no business licence needed); check the current terms in
  their apps.
- Neither way makes selling the signals compliant without the licence. The
  app says at payment that the member buys an information service, not
  investment advice.
- The CSRC's provisions on stock-recommendation software (docs/02_follow_app.md
  §10.1) also require that the fees go into the company's account: paying
  the trader in person, as here, would not be allowed even with a licence.
  A licensed operation moves the payment to the company's own account
  (then a merchant account for WeChat Pay or Alipay becomes possible).

## Devices and fingerprint login

- **A new phone replaces the old one.** Logging in on a new phone when the
  device limit is reached unbinds the least recently used device, at most
  "phone changes / 30 days" times (default 3). The old phone is logged out
  at once, and its push registration and fingerprint login key go with the
  binding: the server only pushes to the registration ids of bound devices
  (docs/11_delivery.md), so the old phone gets no further notifications. Past
  the limit the login is refused (`device_limit`) and the member asks the
  trader, who unbinds in Users › devices. Every replacement is in the
  audit trail (`device_replaced`). Resellers have no device limit and are
  never replaced.
- **The fingerprint never leaves the phone.** The phone's system checks the
  finger or face and only tells the app whether it matched; the app then
  takes this device's login key out of the phone's secure storage and logs
  in with it. The server keeps an HMAC of the key, bound to the member, the
  device and the token version (docs/05_security.md). On a new phone there is
  no key: the member logs in once with the password or a code and turns
  fingerprint login on again; the old phone's key is deleted with its
  binding. The password is stored on the server, as an scrypt hash only.
