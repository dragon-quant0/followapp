# CI: tests and the app for three platforms

Chinese version: [zh/ci.md](zh/ci.md) (this English file is the source; both change together).

Workflows in `.github/workflows/`. The repository is public, so GitHub's
standard runners (Linux and macOS) cost nothing; when it becomes private,
the free plan includes 2,000 minutes a month and a macOS minute counts ten
times, which is about one iOS build every day or two.

## ci.yml: tests on every push and pull request

| Job | What |
|---|---|
| server | `uv sync --frozen --group test`, `pytest` (server, admin console, accounts, backups) |
| cloud | `deploy/cloud/infra_test.py` (infra.py against a fake tccli, in the project's environment), `shellcheck deploy/cloud/cloud.sh` |
| mobile | `npm ci`, type check, unit tests of `mobile/src/core/`, the web build |

## cloud-test.yml: the network test

Dispatched by `make cloud-test` with the address of a running test VM
(docs/cloud.md); it only accepts `https://<name>.dragon-quant0.site`. It runs
`deploy/cloud/cloud_test.py` from GitHub's machine, which reaches the
server like any phone on the internet, with the admin token from the
secret `CLOUD_TEST_ADMIN_TOKEN` (set by `make cloud-test` for the run and deleted after it).

## apps.yml: the app

One Expo project (`mobile/`) builds for all three systems. On a push to
`main` that touches `mobile/`, on a `v*` tag and by hand (Actions → apps →
Run workflow).

| Job | Runs in | Output (artifact) | Signed with |
|---|---|---|---|
| android | container `reactnativecommunity/react-native-android:v20.1` (Android SDK 36, NDK 27.1, JDK 17, Node 22: what react-native 0.83 needs) | `android-apk`: a release APK | `ANDROID_KEYSTORE_*` secrets (set); without them the debug key |
| ios | `macos-26` runner (Xcode 26.6; Expo SDK 55 does not compile with macos-15's default Xcode 16.4) | `ios`: a simulator build, and an Ad Hoc IPA when the signing secrets are set | `IOS_*` secrets (not set yet) |
| harmony | container `node:22-bookworm` with Java and libGL, Huawei's Command Line Tools 6.1.1.280 | `harmony-hap`: a HAP for arm64-v8a (phones) and x86_64 (the emulator) with the Hermes bundle embedded, about 38 MB; unsigned until signing is set | `HARMONY_SIGNING_BASE64` (not set yet) |
| release | on a `v*` tag only, after android | a GitHub release with the APK (a tag with a hyphen, `v1.0.1-test.1`: a pre-release), named by the version alone (`followapp-1.0.0.apk`), the server and the SHA-256 in its notes; a release (not a pre-release) then deletes every other release with its tag | |

iOS cannot build in a container: Apple's toolchain (Xcode) runs only on
macOS, and Apple's licence allows it only on Apple hardware. GitHub's macOS
runners are such hardware.

### Settings

Repository variables (Settings → Secrets and variables → Actions →
Variables): `FOLLOW_SERVERS` (comma-separated server URLs baked into the
app; `https://app.dragon-quant0.site`), `APP_VERSION` (the default is the one in
`mobile/app.config.ts`; a release's tag must name it).

A `v*` tag publishes a release; a tag with `-test.` in it (`v1.0.1-test.1`) is
marked a pre-release. `make release` tags the pushed HEAD with the version of
`mobile/app.config.ts`; until the app is shared that version stays 1.0.0 and
each `make release` replaces its release (the old one and its tag go first).
Once it is shared, a new version first: `make version V=1.0.1` sets it in every
file that carries it (`deploy/version.py`), then commit, push and `make release`.
A release only builds the app on GitHub and replaces the GitHub release: neither
the server, its data nor `deploy/cloud/local/` changes. Every build's number (Android's versionCode, iOS's build,
never shown to members) is the workflow's run number, so a later release always
installs over an earlier one (same signing key); a test build's files carry it
in their name, a release's only the version. One release at a time: a new one
has every fix of those before, so once it is out the job deletes the others
(test pre-releases too) with their tags; the APKs on phones stay and update to
the new release in place.

Secrets:

| Secret | What | State |
|---|---|---|
| `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_PASSWORD` (the alias is the variable `ANDROID_KEY_ALIAS`, default `followapp`: a secret is masked in every log line) | the release key; every APK that should update an installed one must be signed with the same key | set 2026-12-08 from `deploy/cloud/local/android-release.jks` (SHA-256 `F0:79:01:C6:…:5E:31`). Keep a copy of that file and `android-release.env` offline: a lost key means every member reinstalls |
| `IOS_CERTIFICATE_P12_BASE64`, `IOS_CERTIFICATE_PASSWORD` | an Apple Distribution certificate with its private key (.p12) | needs the Apple Developer Program |
| `IOS_PROFILE_BASE64` | an Ad Hoc provisioning profile for `site.dragonquant0.followapp` listing the members' iPhones (docs/distribution.md) | needs the Apple Developer Program |
| `IOS_TEAM_ID` | the team id of the developer account | |
| `HARMONY_TOOLS_REPO`, `HARMONY_TOOLS_TAG`, `HARMONY_TOOLS_SHA256`, `HARMONY_TOOLS_TOKEN` | the private release holding Huawei's own Command Line Tools for Linux (zip), its SHA-256, and a token that may only read that repository | optional: without them a pinned third-party copy, see below |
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
   (a Huawei login; 6.1.1.460, 2.0 GiB, on 2026-12-09) and note the
   SHA-256 the page shows next to it.
2. `make harmony-tools SHA256=<that SHA-256>` on a machine with the file
   (`HARMONY_TOOLS_FILE`, default `~/harmony-tools/<name>`) and `gh` logged
   in as the owner: checks the file against the SHA-256, makes the private
   repository `dragon-quant0/harmony-tools` (`[harmony]` in
   `deploy/cloud/infra.toml`) if needed and refuses a public one, puts the
   zip into its release of the same name in 256 MiB parts (GitHub takes at
   most 2 GiB a file, and one 2 GiB upload through the build machine's proxy
   timed out; run it again after an interruption, it skips the parts already
   there), and sets the secrets `HARMONY_TOOLS_REPO`, `HARMONY_TOOLS_TAG`
   and `HARMONY_TOOLS_SHA256`.
3. Once: a fine-grained token that may only read that repository (resource
   owner `dragon-quant0`, only `harmony-tools`, Contents read-only), as the
   secret `HARMONY_TOOLS_TOKEN` (`gh secret set HARMONY_TOOLS_TOKEN`, the
   token pasted at the prompt). A private repository's release is free; the
   job's own token cannot read another repository, hence this one.

CI then joins the release's files in name order, refuses the zip unless it
matches Huawei's SHA-256, and caches it (a new download only when GitHub's
cache of it is gone: 7 days without a HarmonyOS build). Without the token
it keeps using the copy above. Until 2026-12-10 the zip was planned in the
backup bucket's `tools/` (about 0.3 CNY a month and 1.2 CNY a download);
a lifecycle rule removes what is left there.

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
