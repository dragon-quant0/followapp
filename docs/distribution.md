# Getting the app onto phones

Rules of Apple and Huawei as their documentation stated them on
2026-12-08 (links below); they change, check before relying on them.

## Android

A signed APK installs directly: the member allows "install unknown apps"
for the browser or file manager once. CI builds it (docs/ci.md) and a `v*`
tag publishes it on the repository's GitHub releases page; every release is
signed with the same key, so a new APK updates the old one.
Mainland vendors (Huawei EMUI / HarmonyOS 4 and earlier, Honor, Xiaomi,
OPPO, vivo) warn about unknown sources but install. App stores (Huawei,
Xiaomi, OPPO, vivo, Tencent) are optional and each requires the app's ICP
filing (APP 备案) and a review.

## iPhone without the App Store

Possible, with limits. Every way needs the Apple Developer Program
(688 CNY a year in China):

| Way | Who can install | Limits | Review |
|---|---|---|---|
| Ad Hoc | registered iPhones: each member's UDID added to the developer account and to the build's profile | 100 iPhones per membership year; a removed device does not free its slot until renewal; each new device needs a new build | none |
| TestFlight | up to 10,000 testers by email or a public link, through Apple's TestFlight app | each build expires 90 days after upload | the first build of each version |
| Unlisted App Store link | anyone with the link | none | full App Review; in China the app's ICP filing |
| Custom app (Apple Business Manager) | organisations | | App Review |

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
(docs/ci.md), install it through Apple Configurator, Xcode or an
over-the-air link. Beyond 100 iPhones, TestFlight (90-day builds, so a
release at least every three months) or an unlisted App Store link (review;
a securities advisory app needs the licence there too).

## HarmonyOS 5 and later (HarmonyOS NEXT)

These phones run only HarmonyOS apps (HAP), not Android APKs. Huawei's FAQ
(updated 2026-11-11): "目前不支持侧载（直接安装包体）的方式，需通过应用市场上架流程进行安装" — an
ordinary user cannot install a HAP file directly. What exists instead:

| Way | Who can install | Limits | Review / filing |
|---|---|---|---|
| Debug signing, `hdc install` | devices registered in AppGallery Connect, developer mode on | 100 devices; a computer with `hdc` connected to the phone | none |
| Designated-device release (指定设备发布, formerly internal test) | registered devices, through a download link | 100 devices; developer mode on; a version stops starting 90 days after it was installed | none; the restricted profile is a whitelist Huawei grants |
| Invite testing (邀请测试) in AppGallery | invited users, by email, SMS or a link with an invite code | 10,000 users; mainland China only; a test version starts at most 90 days after installation | a machine review of 1-2 hours; no ICP filing needed |
| Unlisted release (非公开发布) | anyone with the link | an enterprise account | AppGallery review |
| Public AppGallery | everyone | | review, the app's ICP filing, a securities advisory app needs the licence |
| Enterprise in-house (企业内部分发) | the company's own employees | a separate enterprise developer account | none; not for customers |

For members on HarmonyOS 5+, invite testing is the practical way without a
public listing: up to 10,000, a new version at least every 90 days (members
update from AppGallery's test area). The 90 days count per version: a member
who updated keeps working, so a release every two months or so (CI builds
it; the upload and the 1-2 hour machine review are the trader's) keeps the
app running without a listing. TestFlight on the iPhone works the same way
(builds expire 90 days after upload). Designated-device release or debug
signing fits a handful of phones installed on site.

Older Huawei phones (HarmonyOS 4.x and earlier) install the Android APK.

## Compliance

Paid buy/sell recommendations on individual securities are securities
investment advisory business in mainland China and need a CSRC licence
(docs/follow_app.md §10.1). Every public channel above (App Store, AppGallery,
vendor stores) checks the category and asks for the
licence; the private channels (Ad Hoc, invite testing, direct APK) do not
make the business itself compliant.

Sources: Apple's TestFlight overview and unlisted app distribution pages
(developer.apple.com, 2026); Huawei HarmonyOS FAQ "应用安装到设备方式常见问题"
(2026-11-11), AppGallery Connect "指定设备发布" FAQ (2026-10-12), invite testing
"业务介绍", "企业内部应用发布常见问题" (2026-10-27).
