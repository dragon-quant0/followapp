# SMS codes and servers: Tencent Cloud or Aliyun

For the owner's decision; nothing here is bought or set up yet. Chinese
version: [zh/12_hosting.md](zh/12_hosting.md). Tencent's prices come from tccli
(`InquiryPriceRunInstances`, `DescribeBundles`) and its price pages,
Aliyun's from its help center and price pages, all on 2026-12-08; Aliyun's
are not checked in a console yet (no account).

## SMS codes without a company

- **Tencent Cloud SMS: not possible.** Since 2025-09-18 an individually
  certified account cannot apply for an SMS signature for its own use; this
  account gets `FailedOperation.NotEnterpriseCertification`. The server's
  Tencent SMS sender (`FOLLOWAPP_SMS_*`) only works with an enterprise
  account.
- **Aliyun 号码认证服务 › 短信认证: possible.** Aliyun's guide "个人开发者如何接入短信验证码服务"
  says so: an individually certified account calls the API without
  qualification, signature or template review. Messages go out under a
  system signature with a system template, the only ones allowed (100001
  login / registration, 100003 password reset). Mainland numbers (+86)
  only. 0.06 CNY a message up to 1,000 a month, cheaper above; packs of
  1,000 for 54 CNY, valid 12 months; failed sends are free.
- **Our own code.** `SendSmsVerifyCode` at `dypnsapi.aliyuncs.com` takes the
  code in `TemplateParam` (`{"code":"123456","min":"10"}`); Aliyun's
  `CheckSmsVerifyCode` then cannot check it, so the server keeps checking
  its own codes as it does today (hashes, attempts, expiry):
  `AliyunSmsSender` in `followapp/server/verify.py`. The RAM user
  `followapp-sms` (`make cloud-sms-up`) has one action:
  `dypns:SendSmsVerifyCode`.
- **The server does not have to move**: the SMS API is called over the
  internet, from any provider.

## Servers

**Hong Kong, not the mainland.** A mainland server answers a domain on
ports 80 and 443 only after the domain's ICP filing (备案), and an
individual filing covers a personal, non-commercial site, not a paid signal
service. Hong Kong needs no filing.

**The line to the mainland matters more than the price.** Members are on
mainland networks; a Hong Kong server reaches them well only over a
mainland-optimised line. Tencent's hourly CVM in Hong Kong answered a
Guangzhou VM in 36 ms (docs/04_cloud.md). Both providers' cheapest Hong Kong
offers are not optimised: Aliyun's 国际型 Lighthouse runs on BGP_NCO, which
Aliyun itself does not recommend for mainland users; Tencent's Hong Kong
Lighthouse does not guarantee cross-border quality and sells a paid
"优选流量包" (a premium BGP line) to fix it, measured by a Tencent author at
130 ms → 31 ms from Shanghai.

Test VMs, billed by the hour (a network test cycle takes about 15 minutes):

| | Spec | Price (CNY) |
|---|---|---|
| Tencent CVM SA2.MEDIUM2, Hong Kong (in use) | 2 cores, 2 GB, 20 GB | 0.11 an hour, traffic 0.67 per GB |
| Aliyun ECS e-c1m1.large, Hong Kong | 2 cores, 2 GB | about 0.14 an hour, traffic 1.00 per GB; pay-as-you-go needs 100 CNY on the account |
| Lighthouse (both providers) | | monthly only, no hourly billing |

Production, 2 cores and 2 GB (CNY):

| Offer | Line to the mainland | Traffic | A month | A year |
|---|---|---|---|---|
| Tencent Lighthouse HK 入门型 (40 GB, 20 Mbps) | not guaranteed; 优选流量包 extra | 512 GB a month | 38 | 456 |
| Tencent Lighthouse HK 锐驰型 (40 GB, 200 Mbps) | not guaranteed; 优选流量包 not available | unlimited | 55 | 660 |
| Tencent CVM SA2.MEDIUM2 HK, prepaid, traffic billed | measured 36 ms from Guangzhou | 0.67 per GB | | 736.56 + traffic |
| Aliyun Lighthouse HK 通用型 (40 GB, 200 Mbps) | BGP, not guaranteed | unlimited | 56 | 672 |
| Aliyun Lighthouse HK 国际型 (40 GB, 200 Mbps) | BGP_NCO, not for mainland users | unlimited | 39 | 468 |

Aliyun's older Hong Kong series (2 cores, 2 GB, 30 Mbps, 408 a year) is
listed as discontinued by some 2026 sources and as on sale by others;
check in the console. The server needs little: one process with SQLite, a
few hundred members, kilobyte snapshots; traffic is mostly quote polling,
a few MB per member and trading day.

Everything else (CNY):

| Need | Tencent (built and tested) | Aliyun equivalent |
|---|---|---|
| Mail for the codes | SES: 1,000 free, then 0.0019 a mail; sending domain and templates approved | DirectMail: 2,000 free (at most 200 a day), then 0.002 a mail |
| Backups | COS, versioned, write-only key: cents a month | OSS: about the same |
| Remote commands | TAT | 云助手 (Cloud Assistant) |
| DNS | DNSPod, free | stays on DNSPod, or Aliyun DNS, free |
| SMS | not possible for an individual | 短信认证, 0.06 a message |

## What moving everything to Aliyun takes

Rewrite `deploy/cloud/` for the Aliyun CLI (ECS for the test VMs, Cloud
Assistant instead of TAT, OSS and RAM instead of COS and CAM, DirectMail
domain records), a new backup uploader (OSS's signature instead of COS's),
a DirectMail sender instead of SES, then the network test again: a few days
of work and test VMs, for a server that costs the same or more.

## Recommendation

- **Servers stay on Tencent Cloud; SMS from Aliyun.** Aliyun is not cheaper
  for what this needs: its Hong Kong offer meant for mainland users costs
  672 a year against Tencent's 456 to 736, and its cheaper one is not meant
  for mainland users. SMS works across providers, so the migration would
  buy nothing but one bill.
- **Before buying production, measure the line.** From several mainland
  carriers (China Telecom, Unicom, Mobile), during trading hours, to: the
  hourly Tencent CVM in Hong Kong (a few cents a run), and a Tencent Lighthouse
  入门型 for one month (38 CNY, with and without 优选流量包). Pick the
  cheapest that keeps the WebSocket stable; CVM HK is the fallback
  (737 a year plus a few CNY of traffic a month).
- SMS: the RAM user and the sender are done (2026-12-09); the account
  enabled 号码认证服务 › 短信认证 and codes arrive (the owner registered by
  phone on 2026-12-18). The server sends at most 200 a day in all
  (docs/05_security.md); set the console's own frequency limits and a balance
  alert as well (docs/06_account-security.md).
