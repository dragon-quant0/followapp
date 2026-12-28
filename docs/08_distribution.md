# Getting the app onto phones

Rules of Apple and Huawei as their documentation stated them on
2026-12-08 and 2026-12-09 (sources at the end); they change, check before
relying on them. Chinese version: [zh/08_distribution.md](zh/08_distribution.md).

## The decision (2026-12-09)

The owner does not publish versions only to keep an app alive, so ways that
expire every 90 days (TestFlight, AppGallery invite testing) are out.

| Phones | Without a store | With a store |
|---|---|---|
| Android | the APK, no limits (now) | not needed |
| iPhone | the web app on the home screen: no Apple account, no review, no expiry, no device limit, lock-screen notifications through APNs (iOS 16.4+); built and deployed 2026-12-09, not tried on an iPhone yet. Or Ad Hoc for at most 100 iPhones a year | App Store |
| HarmonyOS 5+ | no sideloading. Debug signing: at most 100 phones per profile, reinstalled with a computer once a year; or the web version in the browser, without notifications while closed | AppGallery: the only way for many members with notifications |
| HarmonyOS 4 and older | the APK | not needed |

A store listing of a paid securities signal service needs a company, the
app's ICP filing and the securities advisory licence anyway (below), so
until then: the APK for Android and older Huawei phones, a web app for
iPhones, and for HarmonyOS 5+ the web version or a few debug installs.

## What a store listing needs

What the stores ask of this app, as far as checked; the details of each
store's review were not checked one by one:

| Requirement | Why | Status |
|---|---|---|
| Securities investment advisory licence (CSRC) | the business itself (paid buy/sell recommendations); every store reviews the category; Apple: apps for investing "should be submitted by the financial institution performing such services" (App Review Guideline 3.2.1 (viii)); Huawei asks finance apps for their qualifications | none |
| A company (an enterprise developer account) | Huawei's individual accounts cannot publish finance apps; the licence is held by a company anyway | none |
| The app's ICP filing (APP 备案) | MIIT's rule since 2023-09: an app distributed in mainland China is filed, and the stores ask for the filing number (App Store China too); filed through the host of its servers, which have to be in mainland China for it (the test server is in Hong Kong) | none |
| Software copyright registration (软件著作权) | most mainland Android stores ask for it; Huawei for some categories | none |
| Privacy policy, personal-information consent at first start, account deletion inside the app | App Review Guideline 5.1.1, and mainland China's personal information rules that the stores check | not in the app yet |
| Payment through the store's in-app purchase | digital services sold inside a store app (docs/03_payments.md) | not applicable outside the stores |
| Apple Developer Program (688 CNY a year) / Huawei developer account | the listing itself | Huawei: an individual account (2026-12-09); Apple: none |

Outside the stores (the APK, the iPhone web app, HarmonyOS debug installs)
none of these is checked; it does not make the business compliant either
(Compliance below).

## Android

A signed APK installs directly: the member allows "install unknown apps"
for the browser or file manager once. CI builds it (docs/09_ci.md) and a `v*`
tag publishes it on the repository's GitHub releases page; every release is
signed with the same key, so a new APK updates the old one. GitHub is slow or
blocked in parts of mainland China, so the server serves it too:
`https://<server>/download/` is one link for everybody, the newest release's
APK (not a pre-release; `cloud.sh deploy` has the VM fetch it from GitHub when it
changed, checked against GitHub's digest) and how iPhones and HarmonyOS 5 phones
use the web app (`deploy/download/index.html`). WeChat's browser does not
download APKs; the page says to open it in the phone's browser.
Mainland vendors (Huawei EMUI / HarmonyOS 4 and earlier, Honor, Xiaomi,
OPPO, vivo) warn about unknown sources but install. App stores (Huawei,
Xiaomi, OPPO, vivo, Tencent) are optional and each requires the app's ICP
filing (APP 备案) and a review.

## iPhone without the App Store

Possible, with limits. Every way but the home-screen web app needs the Apple
Developer Program (688 CNY a year in China):

| Way | Who can install | Limits | Review |
|---|---|---|---|
| Ad Hoc | registered iPhones: each member's UDID added to the developer account and to the build's profile | 100 iPhones per membership year; a removed device does not free its slot until renewal; each new device needs a new build | none |
| TestFlight | up to 10,000 testers by email or a public link, through Apple's TestFlight app | each build expires 90 days after upload | the first build of each version |
| Unlisted App Store link | anyone with the link | none | full App Review; in China the app's ICP filing |
| Custom app (Apple Business Manager) | organisations | | App Review |
| Home-screen web app (Safari, 添加到主屏幕) | anyone | iOS 16.4+ for notifications; the member adds it to the home screen and allows notifications in it | none; no developer account either |

A home-screen web app gets Web Push through Apple's own push service
(APNs), shown on the lock screen like an app's (WebKit, "Web Push for Web
Apps on iOS and iPadOS"); no Apple Developer Program needed. followapp's
web app is the same Expo code built for the web (`make web`), served by the
server at its own address (members use https://app.dragon-quant0.site/, now on the test server).
A member on an iPhone:

1. opens the address in Safari, logs in, or applies for the trial (申请试用) and registers once the admin approves;
2. taps Share (分享) › Add to Home Screen (添加到主屏幕), then opens the app
   from the new icon (notifications need this);
3. 我的账户 › 通知 › 开启通知, and allows the notifications iOS asks for.

Not tried on an iPhone yet.

An individual can enroll; no company is needed (the developer's own name is
shown as the seller). There is no cheaper tier: the fee is waived only for
nonprofits, schools and government bodies.

Not usable here: the Enterprise Program (299 USD) is only for an
organisation's own employees (apps for customers get the certificate
revoked), and a free Apple ID only installs from Xcode onto the developer's
own connected iPhone, for 7 days, without push notifications. Alternative app stores and
web downloads exist only in the EU, Japan and Brazil, not in China.

For this business, where the trader installs the app on site and each member
uses one phone, Ad Hoc fits the first 100 iPhones: register the UDID at the
on-site installation, CI builds a new IPA with the updated profile
(docs/09_ci.md), install it through Apple Configurator, Xcode or an
over-the-air link. Beyond 100 iPhones, TestFlight (90-day builds, so a
release at least every three months) or an unlisted App Store link (review;
a securities advisory app needs the licence there too).

## HarmonyOS 5 and later (HarmonyOS NEXT)

These phones run only HarmonyOS apps (HAP), not Android APKs. Huawei's FAQ
(updated 2026-11-11): "目前不支持侧载（直接安装包体）的方式，需通过应用市场上架流程进行安装" — an
ordinary user cannot install a HAP file directly. What exists instead:

| Way | Who can install | Limits | Review / filing |
|---|---|---|---|
| Debug signing, `hdc install` | devices registered in AppGallery Connect (by UDID), developer mode on | 100 devices per profile (Huawei raises the quota on request, agconnect@huawei.com); the debug certificate is valid 1 year for a real-name account, then the installed app stops starting until it is re-signed and installed again; a computer with `hdc` | none |
| The browser's 添加至桌面 | anyone | a shortcut to the web page (at most 10 in Huawei's browser); no documented Web Push, so no notifications while closed | none |
| Designated-device release (指定设备发布, formerly internal test) | registered devices, through a download link | 100 devices; developer mode on; a version stops starting 90 days after it was installed | none; the restricted profile is a whitelist Huawei grants |
| Invite testing (邀请测试) in AppGallery | invited users, by email, SMS or a link with an invite code | 10,000 users; mainland China only; a test version starts at most 90 days after installation | a machine review of 1-2 hours; no ICP filing needed |
| Unlisted release (非公开发布) | anyone with the link | an enterprise account | AppGallery review |
| Public AppGallery | everyone | | review, the app's ICP filing, a securities advisory app needs the licence |
| Enterprise in-house (企业内部分发) | the company's own employees | a separate enterprise developer account | none; not for customers |

Invite testing reaches up to 10,000 members but each version stops 90 days
after installation, and the owner does not release only for that. A release
certificate is valid 3 years; an app listed in AppGallery keeps working when
it expires. The release profile made on 2026-12-09
(`site.dragonquant0.gencang`) is for AppGallery distribution: a HAP signed
with it does not install directly on a phone.

Older Huawei phones (HarmonyOS 4.x and earlier) install the Android APK.

## Compliance

Paid buy/sell recommendations on individual securities are securities
investment advisory business in mainland China and need a CSRC licence
(docs/02_follow_app.md §10.1). Every public channel above (App Store, AppGallery,
vendor stores) checks the category and asks for the
licence; the private channels (Ad Hoc, invite testing, direct APK) do not
make the business itself compliant. The CSRC's provisions on
stock-recommendation software (荐股软件) apply to the app however it is
installed: buy/sell timing on specific securities for money needs the
licence, fees go into the company's account, no exaggerated publicity or
promised returns; without the licence the business is investigated, and
criminal liability follows where it amounts to a crime (docs/02_follow_app.md
§10.1).

Sources: Apple's TestFlight overview and unlisted app distribution pages
(developer.apple.com, 2026); WebKit, "Web Push for Web Apps on iOS and
iPadOS" (2023) and "Meet Declarative Web Push" (2025); Huawei HarmonyOS FAQ
"应用安装到设备方式常见问题" (2026-11-11), AppGallery Connect "指定设备发布" FAQ
(2026-10-12), invite testing "业务介绍", "企业内部应用发布常见问题" (2026-10-27),
"申请调试证书" and the certificate FAQ (2026-10-12, 2026-11-24), Huawei
support "华为浏览器中设置网站桌面快捷方式" (HarmonyOS 5.0+).
