# CI: tests and the app for three platforms

Workflows in `.github/workflows/`. The repository is public, so GitHub's
standard runners (Linux and macOS) cost nothing; when it becomes private,
the free plan includes 2,000 minutes a month and a macOS minute counts ten
times, which is about one iOS build every day or two.

## ci.yml: tests on every push and pull request

| Job | What |
|---|---|
| server | `uv sync --frozen --group test`, `pytest` (server, admin console, accounts, backups) |
| cloud | `deploy/cloud/infra_test.py` (infra.py against a fake tccli), `shellcheck deploy/cloud/cloud.sh` |
| mobile | `npm ci`, type check, unit tests of `mobile/src/core/`, the web build |

## cloud-test.yml: the network test

Dispatched by `make cloud-test` with the address of a running test VM
(docs/cloud.md); it only accepts `https://<name>.dragon-quant0.site`. It runs
`deploy/cloud/cloud_test.py` from GitHub's machine, which reaches the
server like any phone on the internet, with the admin token from the
secret `CLOUD_TEST_ADMIN_TOKEN` (set by `make cloud-test` each time).

## apps.yml: the app

One Expo project (`mobile/`) builds for all three systems. On a push to
`main` that touches `mobile/`, on a `v*` tag and by hand (Actions → apps →
Run workflow).

| Job | Runs in | Output (artifact) | Signed with |
|---|---|---|---|
| android | container `reactnativecommunity/react-native-android:v20.1` (Android SDK 36, NDK 27.1, JDK 17, Node 22: what react-native 0.83 needs) | `android-apk`: a release APK | `ANDROID_KEYSTORE_*` secrets (set); without them the debug key |
| ios | `macos-26` runner (Xcode 26.6; Expo SDK 55 does not compile with macos-15's default Xcode 16.4) | `ios`: a simulator build, and an Ad Hoc IPA when the signing secrets are set | `IOS_*` secrets (not set yet) |
| harmony | container `node:22-bookworm` with Java and libGL, Huawei's Command Line Tools 6.1.1.280 | `harmony-hap`: a HAP for arm64-v8a (phones) and x86_64 (the emulator) with the Hermes bundle embedded, about 38 MB; unsigned until signing is set | `HARMONY_SIGNING_BASE64` (not set yet) |
| release | on a `v*` tag only, after android | a GitHub release with the APK (a tag with a hyphen, `v0.3.0-test.1`: a pre-release), the server and the SHA-256 in its notes | |

iOS cannot build in a container: Apple's toolchain (Xcode) runs only on
macOS, and Apple's licence allows it only on Apple hardware. GitHub's macOS
runners are such hardware.

### Settings

Repository variables (Settings → Secrets and variables → Actions →
Variables): `FOLLOW_SERVERS` (comma-separated server URLs baked into the
app; now `https://test-api.dragon-quant0.site`), `APP_VERSION`.

Secrets:

| Secret | What | State |
|---|---|---|
| `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_PASSWORD` (the alias is the variable `ANDROID_KEY_ALIAS`, default `followapp`: a secret is masked in every log line) | the release key; every APK that should update an installed one must be signed with the same key | set 2026-12-08 from `deploy/cloud/local/android-release.jks` (SHA-256 `F0:79:01:C6:…:5E:31`). Keep a copy of that file and `android-release.env` offline: a lost key means every member reinstalls |
| `IOS_CERTIFICATE_P12_BASE64`, `IOS_CERTIFICATE_PASSWORD` | an Apple Distribution certificate with its private key (.p12) | needs the Apple Developer Program |
| `IOS_PROFILE_BASE64` | an Ad Hoc provisioning profile for `site.dragonquant0.followapp` listing the members' iPhones (docs/distribution.md) | needs the Apple Developer Program |
| `IOS_TEAM_ID` | the team id of the developer account | |
| `HARMONY_TOOLS_URL`, `HARMONY_TOOLS_SHA256` | where CI downloads Huawei's own Command Line Tools for Linux (zip) and its SHA-256 | optional: without them a pinned third-party copy, see below |
| `HARMONY_SIGNING_BASE64` | a zip of the HarmonyOS signing material and `signing.json` | needs a Huawei developer account |
| `JPUSH_APP_KEY` | JPush's public app key (the Master Secret stays on the server) | optional |

### HarmonyOS: Huawei's tools

Building a HAP needs Huawei's Command Line Tools (HarmonyOS SDK, `ohpm`,
`hvigorw`). Downloading them from Huawei needs a developer login, and they
may not be committed to this public repository.

By the owner's choice (2026-12-08) CI downloads a third party's copy:
`github.com/ErBWs/ohos-sdk`, release 6.1.1.280 (HarmonyOS 6.1.1, API 24,
the `targetSdkVersion` expo-harmony generates), about 2 GB, checked against
the SHA-256 pinned in `apps.yml` (`HARMONY_TOOLS_MIRROR_SHA256`) and cached
between runs. That copy is not Huawei's distribution: the pinned hash only
proves it is the same file as when it was pinned, not that it matches
Huawei's. Huawei's own (`make harmony-tools` prints these steps):

1. Download "Command Line Tools for HarmonyOS", Linux x64, from
   developer.huawei.com/consumer/cn/download/command-line-tools-for-hmos
   (a Huawei login; 6.1.1.460, about 2 GB, on 2026-12-09) and note the
   SHA-256 the page shows next to it.
2. Upload the zip unchanged, in the Tencent Cloud console, into the backup
   bucket's `tools/` folder (outside the lifecycle rule, which covers
   `backups/`). CI runs on GitHub's machines and cannot read this one: the
   zip has to sit at a private address it can download from.
3. `make harmony-tools SHA256=<that SHA-256>` checks the upload (there,
   larger than 500 MB, a link that returns a zip), signs a GET link with
   the `followapp-ops` key for 365 days and sets `HARMONY_TOOLS_URL` and
   `HARMONY_TOOLS_SHA256`. CI then downloads Huawei's zip instead of the
   copy and refuses it unless it matches Huawei's SHA-256. Run it again
   before the link expires.

What keeping the tools in COS costs (2026-12): about 2.3 GB of standard
storage, 0.3 CNY a month, and about 1.2 CNY of traffic each time CI
downloads them, which happens only when GitHub's cache of them is gone (7
days without a HarmonyOS build, or the repository's 10 GB cache limit).
Ways without the bucket, not implemented:

- a release of a private repository of the owner's (free): GitHub takes
  release files up to 2 GB, so the zip goes up in two parts (`split -b
  1900M`); CI downloads them with a token that may only read that
  repository and checks Huawei's SHA-256 of the joined file;
- building the HAP on the owner's own machine with the tools installed
  there, and attaching it to the release by hand;
- staying with the pinned third-party copy above.

### HarmonyOS signing

A HarmonyOS phone installs only a HAP signed by a key that Huawei
certified, under a profile that names the app. Three files, all from
AppGallery Connect (AGC, Huawei's developer console) except the first:

1. **The key** (`deploy/cloud/local/harmony-release.p12`, made 2026-12-08:
   EC P-256, alias `followapp`, passwords in `harmony-release.env`) and its
   certificate request `harmony-release.csr`. The private key never leaves
   this machine and CI; the CSR carries only the public key. Keep a copy of
   both files offline: a new key means a new certificate and profile.
2. **The certificate** (`.cer`): AGC → 证书、APP ID和Profile → 证书 → 新增证书,
   upload the CSR, type 调试证书 (debug) or 发布证书 (release). Huawei signs
   the public key: the key belongs to this developer account.
3. **The profile** (`.p7b`): first an APP ID (APP ID → 新建, HarmonyOS
   app, bundle name `site.dragonquant0.gencang`: AGC refuses a HarmonyOS
   bundle name an Android app uses, or one with a reserved word such as
   `harmony`; the Android app keeps `site.dragonquant0.followapp` for
   Huawei's push on older Huawei phones),
   then Profile → 添加: the
   APP ID, the type and the certificate of that type; a debug profile also
   lists the phones (设备, by UDID, at most 100). It says which app, signed
   by which certificate, may run where.

A debug certificate + debug profile give a HAP for `hdc install` on the
listed phones; a release certificate + release profile give one for invite
testing and AppGallery (docs/distribution.md). One key serves both.

For CI: a zip with the three files and a `signing.json` (paths relative to
it):

```json5
{ name: "default", type: "HarmonyOS",
  material: { storeFile: "harmony-release.p12", certpath: "harmony-release.cer",
              profile: "harmony-release.p7b", keyAlias: "followapp",
              storePassword: "...", keyPassword: "...", signAlg: "SHA256withECDSA" } }
```

`make harmony-signing` builds that zip from `deploy/cloud/local/` and sets
`HARMONY_SIGNING_BASE64`; it refuses while CI still uses the third-party
copy of the tools (`make harmony-tools` first), since the build signs with
the key. The material from 2026-12-09: AppGallery Connect's release
certificate (valid until 2029-12-09) and an `app_gallery` release profile
for `site.dragonquant0.gencang`.

`apps.yml` points `EXPO_HARMONY_SIGNING_CONFIG_FILE` at it, which
`app.config.ts` passes to expo-harmony as `harmony.signingConfigFile`. Not
tried yet: whether hvigor takes the passwords in plain text (DevEco Studio
writes them encrypted); if not, CI signs the unsigned HAP with Huawei's
`hap-sign-tool.jar` instead.

### iOS signing

With the Apple Developer Program: register each member's iPhone (UDID) in
the developer portal, make an Ad Hoc profile for
`site.dragonquant0.followapp` with those devices, export the Apple
Distribution certificate as .p12, then set the four `IOS_*` secrets. Each
new device needs a new profile (and a new build).
