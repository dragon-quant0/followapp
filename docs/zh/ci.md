# CI：测试与三个平台的 App

英文原文：[../ci.md](../ci.md)，两份一起更新，以英文为准。

工作流在 `.github/workflows/` 里。仓库是公开的，所以 GitHub 的标准运行器（Linux 和 macOS）不收费；改成私有仓库后，免费计划每月含 2,000 分钟，macOS 的 1 分钟按 10 分钟计，大约够每一两天构建一次 iOS。

## ci.yml：每次推送和拉取请求都运行测试

| 作业 | 内容 |
|---|---|
| server | `uv sync --frozen --group test`、`pytest`（服务器、管理控制台、账户、备份） |
| cloud | `deploy/cloud/infra_test.py`（在项目的环境里用假的 tccli 测试 infra.py）、`shellcheck deploy/cloud/cloud.sh` |
| mobile | `npm ci`、类型检查、`mobile/src/core/` 的单元测试、网页版构建 |

## cloud-test.yml：网络测试

由 `make cloud-test` 触发，并传入一台正在运行的测试虚拟机的地址（docs/zh/cloud.md）；它只接受 `https://<name>.dragon-quant0.site`。它在 GitHub 的机器上运行 `deploy/cloud/cloud_test.py`，这台机器像互联网上的任何一部手机一样访问服务器，使用的管理令牌来自仓库密钥 `CLOUD_TEST_ADMIN_TOKEN`（由 `make cloud-test` 为这次运行设置，运行结束后删除）。

## apps.yml：App

一个 Expo 项目（`mobile/`）为三个系统构建。推送到 `main` 且改动了 `mobile/` 时、推送 `v*` 标签时都会运行，也可以手动运行（Actions → apps → Run workflow）。

| 作业 | 运行环境 | 输出（工件） | 签名方式 |
|---|---|---|---|
| android | 容器 `reactnativecommunity/react-native-android:v20.1`（Android SDK 36、NDK 27.1、JDK 17、Node 22：react-native 0.83 需要的版本） | `android-apk`：发布版 APK | 仓库密钥 `ANDROID_KEYSTORE_*`（已设置）；没有时用调试签名密钥 |
| ios | `macos-26` 运行器（Xcode 26.6；macos-15 默认的 Xcode 16.4 编译不了 Expo SDK 55） | `ios`：模拟器构建；设置了签名用的仓库密钥时还有 Ad Hoc IPA | 仓库密钥 `IOS_*`（尚未设置） |
| harmony | 容器 `node:22-bookworm`，加装 Java 和 libGL，以及华为的 Command Line Tools 6.1.1.280 | `harmony-hap`：适用于 arm64-v8a（手机）和 x86_64（模拟器）的 HAP，内嵌 Hermes 包，约 38 MB；设置签名之前不签名 | `HARMONY_SIGNING_BASE64`（尚未设置） |
| release | 只在 `v*` 标签时运行，在 android 之后 | 一个带 APK 的 GitHub 发布版本（标签带连字符时，如 `v1.0.1-test.1`，为预发布），只以版本号命名（`followapp-1.0.0.apk`），说明里写明服务器和 SHA-256；发布版本（不是预发布）随后会删除其他所有发布版本及其标签 | |

iOS 不能在容器里构建：苹果的工具链（Xcode）只能在 macOS 上运行，苹果的许可协议也只允许在苹果硬件上运行。GitHub 的 macOS 运行器就是这样的硬件。

### 设置

仓库变量（Settings → Secrets and variables → Actions → Variables）：`FOLLOW_SERVERS`（编进 App 的服务器地址，用逗号分隔；`https://app.dragon-quant0.site`），`APP_VERSION`（默认值是 `mobile/app.config.ts` 里的版本；发布版本的标签必须写明这个版本号）。

打 `v*` 标签就会发布一个发布版本；标签里带 `-test.` 的（如 `v1.0.1-test.1`）标为预发布。`make release` 给已推送的 HEAD 打上 `mobile/app.config.ts` 里的版本号标签；分享出去之前版本号一直是 1.0.0，每次 `make release` 都会替换这个版本的发布（先删掉旧的发布及其标签）。分享出去以后要先升版本号：`make version V=1.0.1` 会改掉所有带版本号的文件（`deploy/version.py`），然后提交、推送，再 `make release`。发布只是在 GitHub 上构建 App 并替换 GitHub 上的发布版本，不会改动服务器、服务器上的数据或 `deploy/cloud/local/`。每次构建的构建号（安卓的 versionCode、iOS 的 Build 号，会员永远看不到）就是工作流的运行编号，所以较新的发布版本总能覆盖安装较早的（签名密钥相同）；测试构建的文件名里带构建号，发布版本的文件名只带版本号。同一时间只保留一个发布版本：新版本包含之前所有版本的修复，所以它一发布，这个作业就删除其他发布版本（包括测试用的预发布）及其标签；手机上已经装好的 APK 不受影响，会原地更新到新的发布版本。

仓库密钥：

| 仓库密钥 | 内容 | 状态 |
|---|---|---|
| `ANDROID_KEYSTORE_BASE64`、`ANDROID_KEYSTORE_PASSWORD`、`ANDROID_KEY_PASSWORD`（别名是变量 `ANDROID_KEY_ALIAS`，默认 `followapp`：仓库密钥的值在每一行日志里都会被遮盖） | 发布签名密钥；凡是要覆盖更新已装版本的 APK，都必须用同一把密钥签名 | 2026-12-08 用 `deploy/cloud/local/android-release.jks` 设置（SHA-256 `F0:79:01:C6:…:5E:31`）。请把这个文件和 `android-release.env` 离线备份一份：密钥丢了，每个会员都要重装 |
| `IOS_CERTIFICATE_P12_BASE64`、`IOS_CERTIFICATE_PASSWORD` | 一张 Apple Distribution 证书及其私钥（.p12） | 需要苹果开发者计划 |
| `IOS_PROFILE_BASE64` | `site.dragonquant0.followapp` 的 Ad Hoc Profile，列出会员的 iPhone（docs/zh/distribution.md） | 需要苹果开发者计划 |
| `IOS_TEAM_ID` | 开发者账号的团队 ID | |
| `HARMONY_TOOLS_REPO`、`HARMONY_TOOLS_TAG`、`HARMONY_TOOLS_SHA256`、`HARMONY_TOOLS_TOKEN` | 存放华为官方 Linux 版 Command Line Tools（zip）的私有发布版本、它的 SHA-256，以及一个只能读取那个仓库的令牌 | 可选：没有时使用一份固定了哈希的第三方副本，见下文 |
| `HARMONY_SIGNING_BASE64` | HarmonyOS 签名材料和 `signing.json` 打成的 zip | 需要华为开发者账号 |
| `JPUSH_APP_KEY` | JPush 的公开 AppKey（Master Secret 只留在服务器上） | 可选 |

### HarmonyOS：华为的工具

构建 HAP 需要华为的 Command Line Tools（HarmonyOS SDK、`ohpm`、`hvigorw`）。从华为下载需要登录开发者账号，而且这些工具不能提交到这个公开仓库里。

负责人决定（2026-12-08）由 CI 下载一份第三方副本：`github.com/ErBWs/ohos-sdk` 的发布版本 6.1.1.280（HarmonyOS 6.1.1，API 24，也就是 expo-harmony 生成的 `targetSdkVersion`），约 2 GB，用 `apps.yml` 里固定的 SHA-256（`HARMONY_TOOLS_MIRROR_SHA256`）校验，并在两次运行之间缓存。这份副本不是华为发布的：固定的哈希只能证明它和固定时是同一个文件，不能证明它和华为的一致。改用华为官方的工具（`make harmony-tools` 会打印这些步骤）：

1. 从 developer.huawei.com/consumer/cn/download/command-line-tools-for-hmos 下载 Linux x64 版的“Command Line Tools for HarmonyOS”（需要登录华为账号；2026-12-09 时为 6.1.1.460，2.0 GiB），并记下页面上它旁边显示的 SHA-256。
2. 在有这个文件（`HARMONY_TOOLS_FILE`，默认 `~/harmony-tools/<name>`）、并且 `gh` 已用负责人的账号登录的机器上运行 `make harmony-tools SHA256=<that SHA-256>`：它用 SHA-256 校验文件；需要时创建私有仓库 `dragon-quant0/harmony-tools`（`deploy/cloud/infra.toml` 里的 `[harmony]`），如果那是公开仓库就拒绝执行；把 zip 分成 256 MiB 的分块，放进该仓库里同名的发布版本（GitHub 每个文件最多 2 GiB，而且有一次通过构建机的代理上传 2 GiB 的文件超时了；中断后再运行一次即可，已经上传的分块会跳过）；最后设置仓库密钥 `HARMONY_TOOLS_REPO`、`HARMONY_TOOLS_TAG` 和 `HARMONY_TOOLS_SHA256`。
3. 只需做一次：创建一个只能读取那个仓库的细粒度令牌（资源所有者 `dragon-quant0`，仅限 `harmony-tools`，Contents 只读），存为仓库密钥 `HARMONY_TOOLS_TOKEN`（运行 `gh secret set HARMONY_TOOLS_TOKEN`，在提示处粘贴令牌）。私有仓库的发布版本不收费；作业自带的令牌读不了别的仓库，所以需要这个令牌。

之后 CI 按文件名顺序把发布版本里的文件拼接起来，只有和华为的 SHA-256 一致才接受这个 zip，并把它缓存起来（只有 GitHub 上的缓存没了才重新下载：连续 7 天没有 HarmonyOS 构建时）。没有这个令牌时，CI 继续使用上面那份副本。2026-12-10 之前，原计划把 zip 放在备份存储桶的 `tools/` 下（每月约 0.3 元，每次下载 1.2 元）；一条生命周期规则会删除那里剩下的文件。

### HarmonyOS 签名

HarmonyOS 手机只安装这样的 HAP：用经过华为认证的密钥签名，并附带一个指明这个 App 的 Profile。需要三个文件，除了第一个都来自 AppGallery Connect（AGC，华为的开发者控制台）：

1. **密钥**（`deploy/cloud/local/harmony-release.p12`，2026-12-08 生成：EC P-256，别名 `followapp`，密码在 `harmony-release.env` 里）及其证书请求文件 `harmony-release.csr`。私钥只在这台机器和 CI 里，从不外传；CSR 里只有公钥。请把这两个文件离线备份一份：换新密钥就要重新申请证书和 Profile。
2. **证书**（`.cer`）：AGC → 证书、APP ID和Profile → 证书 → 新增证书，上传 CSR，类型选调试证书（调试用）或发布证书（发布用）。华为对公钥签名，表明这把密钥属于这个开发者账号。
3. **Profile**（`.p7b`）：先建一个 APP ID（APP ID → 新建，HarmonyOS 应用，包名 `site.dragonquant0.gencang`：AGC 不接受安卓应用已经在用的包名作为 HarmonyOS 包名，也不接受含有 `harmony` 这类保留字的包名；安卓应用保留 `site.dragonquant0.followapp`，供老华为手机上的华为推送使用），然后 Profile → 添加：选择 APP ID、类型和该类型的证书；调试 Profile 还要列出手机（设备，按 UDID 登记，最多 100 台）。Profile 规定了哪个 App、用哪张证书签名、可以在哪里运行。

调试证书加调试 Profile，得到可以用 `hdc install` 装到所列手机上的 HAP；发布证书加发布 Profile，得到用于邀请测试和 AppGallery 的 HAP（docs/zh/distribution.md）。两者用同一把密钥。

给 CI 用的：一个 zip，里面是这三个文件和一个 `signing.json`（路径相对于它）：

```json5
{ name: "default", type: "HarmonyOS",
  material: { storeFile: "harmony-release.p12", certpath: "harmony-release.cer",
              profile: "harmony-release.p7b", keyAlias: "followapp",
              storePassword: "...", keyPassword: "...", signAlg: "SHA256withECDSA" } }
```

`make harmony-signing` 用 `deploy/cloud/local/` 里的文件打出这个 zip，并设置 `HARMONY_SIGNING_BASE64`；只要 CI 还在用第三方的工具副本，它就拒绝执行（先运行 `make harmony-tools`），因为构建时要用这把密钥签名。2026-12-09 的签名材料：AppGallery Connect 的发布证书（有效期到 2029-12-09），以及 `site.dragonquant0.gencang` 的 `app_gallery` 发布 Profile。

`apps.yml` 把 `EXPO_HARMONY_SIGNING_CONFIG_FILE` 指向它，`app.config.ts` 再把它作为 `harmony.signingConfigFile` 传给 expo-harmony。还没试过：hvigor 是否接受明文密码（DevEco Studio 写入的是加密后的密码）；如果不接受，CI 就改用华为的 `hap-sign-tool.jar` 给未签名的 HAP 签名。

### iOS 签名

加入苹果开发者计划之后：在开发者网站上登记每个会员的 iPhone（UDID），为 `site.dragonquant0.followapp` 建一个包含这些设备的 Ad Hoc Profile，把 Apple Distribution 证书导出为 .p12，然后设置四个 `IOS_*` 仓库密钥。每增加一台新设备都需要新的 Profile（以及新的构建）。
