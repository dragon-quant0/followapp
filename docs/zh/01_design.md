# 设计

操盘手发布哪些股票进入监控池、什么时候跟仓、什么时候出仓；付费会员的手机立即收到这些票。本页是总览：由哪些部分组成、怎样配合、为什么这样设计；细节见其他文档。

## 组成部分

| 部分 | 是什么 | 详见 |
|---|---|---|
| 服务器 | `followapp/server/`：FastAPI 和 SQLite，每个功能一个路由模块，共用一个上下文（`context.py`）和鉴权（`auth.py`） | docs/zh/02_follow_app.md |
| 管理后台 | 同一个网页（`followapp/admin/static/`，每个标签页一个模块，中英文，从同一个数据存储绘制）：由服务器在 `/console/` 提供给操盘手（一个内置账户），也由 `followapp-admin web` 在负责人自己的电脑上用管理令牌提供；另有命令行和 Python 客户端 | docs/zh/02_follow_app.md |
| App | 一套 Expo 代码，用于安卓、iOS 和鸿蒙，同一套代码也是网页版：数据和逻辑在 `src/core`，行为在 `src/state`，界面在 `src/screens` 和 `src/ui`，设备接口在 `src/platform` | docs/zh/02_follow_app.md、docs/zh/08_distribution.md |
| 量化系统 | `clients/followapp_joinquant.py`：聚宽策略用发布密钥发布，同一天重复发布只算一次 | docs/zh/02_follow_app.md |
| 中间商 | 他们自己的系统用会员密钥读取所选档位的票（WebSocket 和 HTTP）；后台保存给他们的接入说明 | docs/zh/07_reseller-api.md |
| 部署 | `deploy/`：systemd 和 Caddy；`deploy/cloud/`：`infra.py`（通过 tccli 操作腾讯云：虚拟机、安全组、DNS、备份存储桶、子用户）、`cloud.sh`（通过 TAT 初始化、部署、恢复）、`cloud_test.py`（网络测试）；它们底下的腾讯云操作：`kario_tcloud/`，即 kario-tcloud，一个公开的包，复制进来并由 `kario-tcloud.lock` 锁定版本 | docs/zh/04_cloud.md |
| CI | `ci.yml`（测试、网页版、浏览器测试）、`apps.yml`（APK、iOS 构建、鸿蒙 HAP、发布）、`cloud-test.yml` | docs/zh/09_ci.md、docs/zh/10_testing.md |

## 一张票怎样送达

操盘手（后台）或量化系统（发布密钥）为一个或几个资金档位发布一张票；每个档位是一个独立的组合，持仓由它的票推算出来。服务器保存这张票，通过 WebSocket 发给正在屏幕上的 App 和中间商的密钥，再推送（安卓和 iOS 用极光推送，浏览器用 Web Push）给会员其他已绑定的设备。会员不会漏掉票：App 每次重连后都会补上错过的。docs/zh/02_follow_app.md、docs/zh/11_delivery.md。

## 设计决定

- **会员直接付款给操盘手，不在 App 里付款。** 会员提交订单并写明付了多少；后台确认或拒绝，不能改金额。每笔付款记下当时的套餐、合作方及其佣金。docs/zh/03_payments.md。
- **收益分成对分成的人公开。** 分成比例和固定支出只从添加的那个月起生效；支出先从收入里扣（包年费用分几个月扣完）；每个分成人通过只读链接看同一份报表。docs/zh/03_payments.md。
- **一个会员一部手机。** 登录会绑定设备；每月可以换几次手机；中间商不限设备，并有一个密钥。docs/zh/05_security.md。
- **用手机号或邮箱注册**，验证码走阿里云短信和腾讯云 SES 邮件，试用由操盘手审批。docs/zh/02_follow_app.md、docs/zh/12_hosting.md。
- **两个后台，同一个页面。** 操盘手的不需要终端；负责人的（本地，管理令牌）多出不应依赖浏览器会话的功能：快照、恢复、发布和 admin 密钥、核查网页后台生成的内容、本地备份。docs/zh/04_cloud.md、docs/zh/05_security.md。
- **处处有备份。** 服务器在修改后把加密备份写入 COS；本地后台镜像每一次修改；每份数据库都有自己的标识，所以能分清「重置」和「丢数据」；`deploy/cloud/local/`（各种密钥）和 SSH 密钥打包成离线 7z。所以服务器上没有只属于它的东西：坏了大约 15 分钟就能重建，会员的登录状态和数据都和原来一样（docs/zh/04_cloud.md「服务器坏了：重建」）。
- **密钥不进仓库**（仓库是公开的）：它们在 `deploy/cloud/local/` 里，服务器上则在 systemd 凭据里。SSH 只接受密钥，端口平时关闭（部署走 TAT）。docs/zh/05_security.md、docs/zh/06_account-security.md。
- **版本。** 分享出去之前，App 一直是 1.0.0，数据库结构一直是第 1 版；之后用 `make version` 升版本，并做数据库迁移。docs/zh/09_ci.md。
- **合规。** 有偿提供买卖时机需要证监会的牌照；本项目没有（见 README）。
