# 腾讯云上的服务器与网络测试

英文原文：[../04_cloud.md](../04_cloud.md)，两份一起更新，以英文为准。

`deploy/cloud/` 沿用 kario-internal 里 `deploy/cloud/` 的设计：由云厂商自己的命令行工具（tccli，在构建机上用它自己的凭据登录）完成工作；按小时计费的虚拟机只在测试期间存在；测试从外部访问服务器，方式和客户端一样。

这些工具底下的腾讯云操作来自 **kario-tcloud**（Python 包名 `kario_tcloud`）：一个公开的 Python 包（Apache-2.0），其他项目也在用。它包括按小时计费的 CVM 实例（包年包月的实例只读取，从不停止或销毁）、DNSPod 记录、CAM 用户、策略和密钥、带预签名 URL 和只限指定存储桶的 STS 临时密钥的 COS、通过 TAT 在虚拟机上执行命令、备份归档的校验、零残留检查和价格查询。它按 `deploy/cloud/kario-tcloud.lock` 记下的提交（仓库地址、提交、版本以及各文件的 SHA-256）复制到 `deploy/cloud/kario_tcloud/`，所以这些工具、CI 和主人的电脑都不需要再检出一个仓库，也不需要软件包索引；副本和锁文件不一致时，`make test-cloud` 和 CI 都会失败；`make test-cloud` 还用一行说副本是不是 kario-tcloud 的 main（`python3 -m kario_tcloud.vendored --latest`：落后或离线都只说一声，不算失败）。这里从不直接修改它：改动先进 kario-tcloud，再用 `make cloud-kario-tcloud KARIO_TCLOUD=<kario-tcloud 的检出目录>` 把那个提交复制进来并重写锁文件。仍属于 followapp 自己的：`infra.py`（环境、域名、Lighthouse 接管、备份存储桶的用户、邮件、短信、HarmonyOS 的密钥）、`cloud.sh`（Caddy、uv、服务）、`local_backup.py`（`local/` 的 7z 备份）以及测试。

| 文件 | 作用 |
|---|---|
| `infra.toml` | 设置（虚拟机、防火墙、DNS、存储）；`local/infra.toml`（不在 git 里）会覆盖这些设置，例如构建机的 SSH 代理 |
| `infra.py` | 虚拟机的 `plan` / `up` / `status` / `dns` / `down` / `zero` / `env` / `mode`；备份存储桶和 CAM 用户的 `storage plan` / `up` / `status` |
| `infra_test.py` | 用假的 tccli 测试 infra.py（`make test-cloud`） |
| `tenant_test.py` | 把 `cloud.sh` 为租户主机准备的文件装到一台替身主机上（一个目录当作 `/`，在里面跑 kario-tcloud 的 `tenant.sh`），再完整拿走（`make test-cloud`） |
| `kario_tcloud/`、`kario-tcloud.lock` | 锁定版本的 kario-tcloud（见上）；`python3 -m kario_tcloud.remote run -- SCRIPT` 通过 TAT 或 SSH（`CLOUD_TRANSPORT`，见下文）在虚拟机上以 root 身份执行一条命令，可以传入标准输入 |
| `cloud.sh` | `bootstrap` / `deploy` / `restore` / `test`（在 GitHub Actions 上）/ `test-here` / `admin` / `status` / `logs`；租户的 `remove` 和 `site`（见下文） |
| `cloud_test.py` | 网络测试；`.github/workflows/cloud-test.yml` 在 GitHub 的机器上运行它 |
| `local/` | 状态、各种密钥和服务器密钥：权限 700，不在 git 里，绝不要把里面的内容打印出来 |

## 命令

```bash
make cloud-plan              # 只预演虚拟机的创建：价格、DNS 名称
make cloud-up                # 只建机器：虚拟机、防火墙、域名 app、admin 和 test-<id>.dragon-quant0.site（这台电脑认得的留着、暂停的开机）
make cloud-deploy            # 服务器代码、它的密钥、systemd 单元和 Caddyfile；重启，检查 /health
make cloud-restore           # 把 COS 里最近的备份恢复到新服务器（cloud-up-auto 会做这一步；服务器已有数据时拒绝执行）
make cloud-test              # 在 GitHub Actions 上运行网络测试，在这台电脑上跟踪进度
make cloud-test-here         # 同样的测试，从这台电脑运行（经过它的代理）
make cloud-up-auto           # cloud-up、cloud-bootstrap、cloud-deploy、cloud-restore、cloud-test（EMPTY=1、BACKUP=FILE：见下）
make cloud-admin             # 在这台电脑上运行管理控制台，连接测试虚拟机（只记录错误；LOG=info：每个请求都记录）
make cloud-console           # 虚拟机自己提供的管理控制台（admin.dragon-quant0.site）：显示用户名和密码存放的位置
make cloud-key KEY=joinquant # 为量化系统生成一个发布密钥，写入 local/joinquant-<env>.key（不打印）
make cloud-status            # systemd、健康检查（修订号）、最近一次备份的修订号、内存、磁盘
make cloud-vm                # 虚拟机和它的 DNS 记录（infra.py status）
make cloud-logs              # 服务器的 journal，持续跟踪
make cloud-backup            # 服务器现在往 COS 做一次备份，再把最新的一份解密到这里的 local/backups/（校验）
make cloud-ssh-open          # 只放行这台电脑当前的公网地址 SSH 登录虚拟机（IP=a.b.c.d：放行别的地址）
make cloud-ssh               # 用 infra.toml 里的密钥登录虚拟机（不接受密码）
make cloud-ssh-close         # 重新关闭 22 端口：部署走 TAT，用不到它
make cloud-down              # 删除 DNS 记录，销毁虚拟机；一小时内没有在这里解密校验过的备份就拒绝（FORCE=1：不要）
                             # （住在别的项目主机上的租户：把 followapp 从主机上拿走，从不碰虚拟机；见下文）
make cloud-down-auto         # cloud-backup、cloud-down、cloud-zero（FORCE=1：不备份）
make cloud-pause             # 关机不收费：只有盘计费，DNS 记录先删
make cloud-resume            # 再开机：新地址，DNS 记录和 ssh 配置指过去
make cloud-zero              # 问云：这个 CLOUD_ENV 还有没有计费的东西
make cloud-costs             # 这里没有：infra.py 没有费用报告（它会这么说；价格看 cloud-plan）
make cloud-adopt             # 让这台电脑也认得另一台电脑用 cloud-up 创建的虚拟机（按标签查找）
make cloud-cycle             # cloud-up-auto，然后不备份地 down 再 zero；失败后也会 down
make cloud-storage-plan      # storage up 会创建什么
make cloud-storage-up        # 存储桶（私有、开启版本控制、生命周期规则）、CAM 用户、密钥、备份密钥
make cloud-storage-status    # 版本控制状态、备份最近一次写入的时间
make cloud-mail-plan         # mail up 会做什么：SES 发信域名、DNS 记录、发件人、模板
make cloud-mail-up           # 完成这些设置；SES 审核通过模板后，写入 local/server-mail.env
make cloud-mail-status
make cloud-sms-plan          # sms up 会创建什么：只能发送短信验证码的阿里云 RAM 用户
make cloud-sms-up            # 创建这个用户和它的密钥，写入 local/server-sms.env
make cloud-sms-test PHONE=1xxxxxxxxxx   # 用服务器的密钥给这个手机号发一条注册验证码
# local/jpush.env（JPUSH_APP_KEY、JPUSH_MASTER_SECRET，从 JPush 控制台获取）随每次部署一起发送
make local-backup            # 把 deploy/cloud/local/ 和虚拟机的 SSH 密钥打包成带密码的 7z（各种密钥、服务器密钥、签名材料）：离线保存
make local-restore           # 在另一台电脑上把这个 7z 解到 deploy/cloud/local/（只添加，从不覆盖）：用 deploy/cloud/local/ 里最新的 7z，没有就用 ~ 里的；或者 LOCAL_BACKUP=file.7z
make web                     # 构建网页版；下一次 cloud-deploy 会把它放到服务器的地址上
# server-<env>.env 里缺少 FOLLOWAPP_DATA_KEY 和 FOLLOWAPP_VAPID_KEY 时，第一次部署会把它们补上
```

`storage-*`、`mail-*`、`sms-*` 从 2026-12-26 起叫 `cloud-storage-*`、`cloud-mail-*`、`cloud-sms-*`，和另外几个项目的云目标一样的叫法；旧名字照样能用（先说一句新名字）。

### make 目标

原则：每件事一个单步命令，再加把整件事一次做完的组合命令，组合命令都以 `-auto` 结尾。vox、followapp、chesskid 和 Kario 的服务都用 kario-tcloud 部署，这些目标在四个项目里名字一样、意思一样；`make help` 按这个顺序（先单步，再暂停、恢复，再两个组合，最后 `local-backup` / `local-restore`）、用同样的一行说明列出它们。某个项目用不上的目标也在，跑它只说为什么、退出 0。项目自己的其他云目标都叫 `cloud-<东西>`。

| 目标 | 意思 |
|---|---|
| `cloud-plan` | `cloud-up` 会建什么，云端核对过（dry run），和价格 |
| `cloud-up` | 只建机器：VM、防火墙、DNS 记录；已经在的留着（暂停的开机） |
| `cloud-deploy` | 把这份代码的服务部署到机器上，然后检查健康 |
| `cloud-restore` | 把一份备份恢复进服务：`BACKUP=...`，或最新的；一份都没有时，从组合目标里调用就说一声、退出 0 |
| `cloud-test` | 从外面测试正在运行的服务 |
| `cloud-status` | 机器上在跑什么：各个服务、健康、内存、磁盘 |
| `cloud-vm` | VM 本身：状态、开了多久、它的 DNS 记录 |
| `cloud-logs` | 服务的 journal |
| `cloud-ssh` | 经 SSH 登录 VM 的 shell |
| `cloud-backup` | 现在给服务的数据做一次备份，并校验 |
| `cloud-down` | 销毁 VM 和它的 DNS 记录（数据桶留着）；没有这台 VM 最近一小时内校验过的备份就拒绝（`FORCE=1`：不要备份） |
| `cloud-zero` | 问云：这个 `CLOUD_ENV` 还有没有计费的东西；有意保留的列为保留 |
| `cloud-costs` | 在跑什么、花多少钱 |
| `cloud-kario-tcloud` | 把 `KARIO_TCLOUD` 那个提交的 kario-tcloud 复制进来，钉在 `kario-tcloud.lock` |
| `test-cloud` | `deploy/cloud` 自己的测试，不用云：假 tccli、替身租户主机、kario-tcloud 副本对锁文件的校验、shellcheck |
| `cloud-pause` | VM 关机，盘留着：只有盘计费（竞价实例不行：拒绝） |
| `cloud-resume` | VM 再开机：新的地址，DNS 记录跟过去 |
| `cloud-up-auto` | `cloud-up`、`cloud-deploy`、`cloud-restore`（有备份就恢复最新的）、`cloud-test` |
| `cloud-down-auto` | `cloud-backup`（校验）、`cloud-down`、`cloud-zero` |
| `local-backup` | 这台机器管云的状态（`deploy/cloud/local/`：秘密、密钥、VM 的状态）加密成一个文件 |
| `local-restore` | 把这个文件放回去，在这台或另一台机器上 |

`cloud-up` 只管机器，不部署、不恢复；`cloud-down` 只销毁、不备份，没有这台 VM 最近一小时内校验过的备份就拒绝。两个组合把单步串起来；`cloud-up-auto` 调 `cloud-restore` 时带 `AUTO=1`，新环境一份备份都没有时说一声、退出 0。改了名的目标旧名字照样能用：先打印「<旧名> is now <新名>」，再跑新的。

followapp 里：这台电脑认得虚拟机（`local/infra-<env>.json`）时，`cloud-up` 就是 `infra.py resume`：在跑的留着，暂停的开机。`cloud-up-auto` 在 `cloud-up` 和 `cloud-deploy` 之间跑 `cloud-bootstrap`（Caddy、uv、用户）：新虚拟机需要它；`EMPTY=1` 从空开始、不恢复，`BACKUP=FILE` 恢复那个文件。没有备份时 `cloud-restore` 总是说一声、退出 0。备份是服务器自己在 COS 里的对象，每个环境一个：`cloud-backup` 让服务器现在写一份，再把最新的一份解密到这里的 `local/backups/`（`infra.py storage download`：这就是校验），`cloud-down` 要一小时内的这样一个文件。`cloud-test` 在 GitHub Actions 上跑。`cloud-costs` 没有可跑的（infra.py 没有费用报告），只说这句话；`cloud-ssh` 要先 `cloud-ssh-open`。`cloud-pause` 拒绝竞价实例（腾讯云的关机不收费是给按量计费实例的）、接管来的自己的服务器和 Lighthouse 实例。住在别的项目主机上的租户（见下文）没有自己的机器：`cloud-up`、`cloud-pause`、`cloud-resume` 都拒绝，`cloud-up-auto` 跳过 `cloud-up`，它的 `cloud-down` 把 followapp 从主机上拿走。`storage-*`、`mail-*`、`sms-*` 现在叫 `cloud-storage-*`、`cloud-mail-*`、`cloud-sms-*`，旧名字是别名。

**第二台电脑。** `cloud.sh` 操作一台服务器所需的东西，都在创建这台服务器的那台电脑的 `local/` 里：`infra-<env>.json`（是哪台虚拟机；没有它会报 "no VM of CLOUD_ENV=test known on this machine"）和 `server-<env>.env`（服务器的密钥：`cloud-admin` 使用的管理令牌、FOLLOWAPP_SECRET、FOLLOWAPP_DATA_KEY）。第二台电脑上的 tccli 能找到虚拟机（`make cloud-adopt`），却找不到这些密钥：它们不在任何云上。所以：在第一台电脑上运行 `make local-backup`，把 7z 拷过去（放进 deploy/cloud/local/ 或 ~），在第二台电脑上运行 `make local-restore`；之后每个 `make cloud-`* 在那里也都能用，而且第一台电脑以后再运行 `cloud-up` 时，第二台电脑运行 `make cloud-adopt` 就能接上新的虚拟机。只有一台服务器的第一次部署会生成它的密钥，之后任何部署都不会改动服务器已有的密钥（`make cloud-rotate` 除外）：每次部署都会逐个比较服务器上和这台电脑上每个密钥的哈希，只要有一个在这里缺失或者不一致（例如用的是较旧的 7z），就停下来并指出是哪些（换成新值会让会员的联系方式无法读取，并让所有登录失效）。密钥文件缺失时，其他所有命令都会在连到服务器之前停下。`local/` 有变化之后（新的密钥、一次轮换、新的虚拟机），要再运行一次 `make local-backup`。管理控制台不需要这些：在任何浏览器里打开 `https://admin.dragon-quant0.site/console/` 即可。

## 关停、备份和密钥

**关停：**`make cloud-down-auto`，在构建机上运行（tccli 已登录）：删除 DNS 记录，销毁虚拟机，停止计费。这不是在虚拟机里关机：按小时计费的实例停机后可能仍在计费（至少磁盘要收费），而 infra.py 不会知道。它会先让服务器备份到 COS，再把最新的一份解密到这里（`make cloud-backup`：`cloud.sh backup`，`POST /admin/backup`）：登录和设备变动不会增加修订号，否则只会随每小时一次的备份上传。备份失败时它会停下；加上 `FORCE=1` 则无论如何都销毁虚拟机。然后（`make cloud-down`，一小时内没有这样的备份就拒绝）清空环境的中转桶（被中断的封装传送留下的东西），再由 `make cloud-zero`（`infra.py zero`，只调用 Describe 接口）向云查一遍这个环境还有没有收费的东西：按标签找到的虚拟机和 down 记在 `local/destroyed.log` 里的虚拟机、它们的硬盘、快照和地址、指向这些地址的 DNS 记录、中转桶里的对象；只要还有剩下的，它就失败。之后 `make cloud-up-auto` 会创建新的虚拟机，并把这份备份恢复进去。只停几天的话，`make cloud-pause`（只有盘计费）和 `make cloud-resume` 把虚拟机留着。只要它所在的环境有一台虚拟机在运行，`make cloud-cycle` 就拒绝执行（它在失败后执行的 down 会把那台虚拟机销毁）。

构建机上的工具需要它的代理（`HTTPS_PROXY` 和 `HTTP_PROXY`，见下文）：没有代理，`uv` 下载不了它的包（"invalid peer certificate"），tccli 也连不上腾讯云。运行 `make cloud-*` 之前，先在 shell 里设置好代理。

**自己留一份：**`make cloud-storage-download` 把最新一份有数据的备份解密后（联系方式仍由 `FOLLOWAPP_DATA_KEY` 加密着）写到 `local/backups/<env>-<day>-r<revision>.json`；`make local-backup` 会把它和 `local/` 里的其他内容一起放进离线的 7z。

**重新开始：**

| | |
|---|---|
| `make cloud-up-auto` | COS 里最新一份有数据的备份 |
| `make cloud-up-auto BACKUP=deploy/cloud/local/backups/<file>.json` | 这个文件（也可以用 `make cloud-restore BACKUP=...` 恢复到一台刚创建、仍然是空的服务器） |
| `make cloud-up-auto EMPTY=1` | 空数据库：没有会员和信号，除默认值外没有任何设置 |

`EMPTY=1` 会先下载最新的备份（`cloud-storage-download`），然后新服务器恢复它自己的空快照（`cloud.sh start-empty`），于是它的备份就是一台被有意清空的服务器的备份：以后的 `make cloud-up-auto` 会停在这里，再次从空开始，而不是回到之前的数据（网络测试从一台空服务器上删掉自己的数据之后也是这样；`followapp/server/backup.py` 里的 `EMPTIED`）。新服务器在恢复之前的快照从不上传。之前的版本在 COS 里保留 30 天，然后过期：以后可能还需要的数据，要下载一份保存（用 `BACKUP=` 可以恢复）。

**存储桶**几乎不花钱：备份只有几十 KB，30 天的各个版本加起来也只有几 MB。存储桶被删除后（在 COS 控制台里要先删除所有版本），运行中服务器的备份会失败，`make cloud-up-auto` 也没有东西可恢复：`make cloud-storage-up` 会重新创建它（空的，密钥不变），数据只能从下载的副本恢复（`BACKUP=`），不会自己回来。

**历史**就是备份被替换掉的各个版本，保留 30 天（`noncurrent_days`）：有变化时每 5 分钟最多一个版本，外加每小时一个，所以总大小约为快照大小的几千倍。快照是用 gzip 压缩的 JSON，压缩前每个会员约 1 KB，每个信号或每条审计记录约 0.3 KB：几百个会员是几十 KB，一万个会员是几 MB，30 天的版本加起来就是几 GB（COS：每 GB 每月约 0.12 元）。增长最多的是审计记录；其中的例行记录（登录、验证码、设备、管理控制台登录）180 天后删除，业务记录一直保留（`statement_job.py` 里的 `tidy`）。`make cloud-storage-prune` 删除历史（会先询问）：确认 `CLOUD_ENV` 的备份的当前版本能解密后，只保留这一个版本。它通过 tccli 用账号自己的密钥删除；服务器的密钥和运维密钥都没有删除权限。

**用 JSON，不用 SQLite 文件**：快照用 AES-GCM 加密，所以损坏的副本在解密时就会被拒绝，而不会只恢复一半；恢复要经过导入流程（`followapp/server/store.py` 里的 `import_snapshot`），它接受旧表结构的快照，拒绝用另一个 `FOLLOWAPP_DATA_KEY` 加密的快照；上传是对整个对象的一次 PUT（一个版本要么完整出现，要么根本不出现）。数据库文件的副本会绑定服务器的表结构，还会带上恢复时本应丢弃的验证码和回执。

## 服务器坏了：重建

虚拟机上没有任何只存在于它那里的东西：服务器坏了或被删了，大约 15 分钟就能重建，会员的数据和登录状态都和原来一样。

**服务器坏了也不会丢的：**

| 什么 | 在哪里 |
|---|---|
| 会员、设备（连同推送注册）、信号、套餐、订单、设置、收益分成、API 密钥（哈希） | COS 里的加密备份：每次修改后 5 分钟内写入，另外每小时一次（登录和设备变更只按小时备份），旧版本保留 30 天（`make cloud-storage-status` 显示它的修订号）；本地后台的备份（`local/admin-backup-<env>/latest.json`：从它做的每次修改都有，别处的修改截至它上一次拉取） |
| 服务器的密钥（FOLLOWAPP_SECRET、FOLLOWAPP_DATA_KEY、管理令牌、后台密码、VAPID 密钥）、备份密钥、云上的密钥、`infra-<env>.json`、签名密钥 | 构建机上的 `deploy/cloud/local/` 和它的离线 7z |
| SSH 密钥对（`~/.ssh/followapp-cloud` 和 `.pub`） | 在构建机上，也在 7z 里（`make local-backup`）；虚拟机上只有公钥的一份副本。公钥可以由私钥算出来：`ssh-keygen -y -f ~/.ssh/followapp-cloud > ~/.ssh/followapp-cloud.pub` 就能重新得到，缺少时 `make cloud-up` 也会自动这样做。私钥丢了就生成一对新的（`ssh-keygen -t ed25519 -N '' -f ~/.ssh/followapp-cloud`）：下一台虚拟机用新的公钥；部署本来就不需要它（走 TAT） |
| 代码、App（GitHub 发布版本里的 APK）、网页版（由代码构建） | GitHub 仓库和它的发布版本 |
| 安全组、DNS 记录、存储桶、邮件和短信发送 | 腾讯云和阿里云账号；`make cloud-up` 会重新建好安全组和 DNS 记录 |

**按小时计费的虚拟机（现在的服务器）：**

1. 在构建机上设好代理（`HTTPS_PROXY`、`HTTP_PROXY`）。如果这台电脑也没了：换一台，先用 7z 运行 `make local-restore`（SSH 密钥也一起恢复），再运行 `make mobile-install web`（部署要发送网页版）。
2. `make cloud-down FORCE=1`：销毁坏掉的虚拟机（或者确认它已不在），删掉它的 DNS 记录；`FORCE=1` 跳过坏掉的服务器做不了的那次备份。
3. 用哪份备份：COS 里最新的（`make cloud-storage-status` 显示修订号），或者本地后台的那份——如果它的修订号更高（「关于」› 本地备份；它有服务器坏掉前几分钟里的修改）。
4. `make cloud-up-auto`（用 COS 的）或 `make cloud-up-auto BACKUP=deploy/cloud/local/admin-backup-<env>/latest.json`（用本地后台的）：大约 5 分钟后得到一台新虚拟机：开放 80 和 443 端口，域名指向它的地址，新的 Let's Encrypt 证书，密钥不变的服务器，网页版，带最新 APK 的下载页，以及数据。
5. `make cloud-test` 从外部检查一遍；后台密码不变（需要重新登录：登录会话不在备份里）。

会员感受到的：域名解析到新地址后（DNS 记录的 TTL 是 10 分钟），App 会自己重新连上，登录状态（FOLLOWAPP_SECRET）、联系方式（FOLLOWAPP_DATA_KEY）、极光推送和 Web Push（注册信息在备份里，VAPID 密钥不变）以及信号都和原来一样，期间发布的信号会补上。聚宽策略的发布密钥照常可用（它的哈希在备份里）。会丢的：恢复的那份备份之后的修改（最多几分钟），正在使用的验证码，以及「我已看到」的已读回执（不在备份里）。

**包年购买的服务器**（见下文「正式服务器」）：在控制台买一台新的，打上同样的标签，运行 `make cloud-adopt`，再运行 `make cloud-dns cloud-bootstrap cloud-deploy cloud-restore`（`BACKUP=` 同上）；坏掉的那台到购买的地方结束。

**提前演练**，挑个空闲时段：`make cloud-down-auto`（服务器会先备份）再 `make cloud-up-auto`，就是同样的重建过程，会员会离线 15 分钟左右。2026-12-10 已验证过把真实备份恢复到空服务器（见下文「自己动手测试」），2026-12-21 完整演练过一次 down 和 up（见下文「彻底停用，保留数据」）。

## 彻底停用，保留数据

App、网页版和管理控制台都只运行在虚拟机上；其他一切（存储桶、邮件和短信发送、JPush、域名）在什么都不运行时不花钱，或者只花几分钱。要暂停一段时间或者永久停用，在构建机上（已设好代理，tccli 已登录）：

1. `make cloud-down-auto`：服务器先备份到 COS，然后删除 DNS 记录、销毁虚拟机；按小时计费随之结束。之后会员的 App 会提示服务器无法连接；GitHub 上的 APK 仍然可以下载，但什么也连不上。
2. `make cloud-storage-download`：把这份备份解密后存到 `local/backups/<env>-<day>-r<revision>.json`（其中的联系方式仍由 `FOLLOWAPP_DATA_KEY` 加密着）。
3. `make local-backup`：`local/` 的 7z，里面有这个文件、服务器密钥（`server-<env>.env`：没有 `FOLLOWAPP_DATA_KEY`，备份里的会员数据就再也读不出来；没有 `FOLLOWAPP_SECRET`，每个会员都要重新登录）、备份密钥，以及各个 App 的签名密钥。两份副本分开存放，密码放在密码管理器里。
4. **剩下的东西**（每一项都可以选择删除，除此之外没有别的收费）：
   | 项目 | 费用 | 怎么删除 |
   |---|---|---|
   | COS 存储桶 `followapp-backup-<APPID>` | 每月几分钱 | 保留它（`make cloud-up-auto` 从这里恢复）；或者在核对过 7z 之后，在 COS 控制台里删除所有版本和这个存储桶 |
   | 域名 `dragon-quant0.site` | 在注册商处每年续费 | 让它过期（各个子域名、邮件发件人和管理控制台的地址都随之失效） |
   | SES 发件人和模板、阿里云短信、JPush | 按发送条数计费：不发送就不收费 | 在各自的控制台里删除；它们的密钥在 `local/` 里 |
   | CAM 用户 `followapp-*`、RAM 用户 `followapp-sms` | 不收费 | CAM / RAM 控制台（删除后它们的密钥失效） |
   | 带 APK 的 GitHub 发布版本 | 不收费 | `gh release delete <tag> --cleanup-tag` |

**恢复运行**：`make cloud-up-auto` 会创建新的虚拟机，并恢复存储桶里最新的备份；如果存储桶已经删了，先运行 `make cloud-storage-up`，再运行 `make cloud-up-auto BACKUP=deploy/cloud/local/backups/<file>.json`。在另一台电脑上，要先用 7z 运行 `make local-restore`（见上文「第二台电脑」）。down 之后等 10 分钟再 up（DNS 记录的 TTL，见上文）；管理控制台要重新登录，手机会自己重新连上；第二台电脑运行 `make cloud-adopt` 认出新虚拟机，再运行 `make local-backup` 把新的 `infra-<env>.json` 存进 7z。

**确认不再收费**：`make cloud-vm` 显示 `none`；腾讯云控制台的 费用中心 › 账单 里，down 的那个小时之后不再有 `followapp-test` 的虚拟机、硬盘或公网 IP。只剩存储桶这一项：2026-12-21 时是 0.5 MB，存储费用几乎为零（从里面下载每 GB 0.5 元）。账号里的其他东西各自计费。

**2026-12-21 实际演练过**，用的是正在使用的服务器（那时的 `cloud-down`、`cloud-up` 就是今天的 `cloud-down-auto`、`cloud-up-auto`）：`make cloud-down` 25 秒（先备份了修订号 18），`make cloud-storage-download` 下载了这份备份，等 10 分钟让 DNS 缓存过期，`make cloud-up` 6 分钟。修订号 18 恢复回来，会员、设备、信号、申请、套餐、设置、收益分成的固定支出和密钥都和之前一样（每张表在前后各算一次摘要比较）；如上文所说，丢失的只有正在使用的验证码和已读回执；审计记录多了一条（`restored`）。

**2026-12-22 已彻底停用**，存储桶也删了：`make cloud-down`（先备份了修订号 18），`make cloud-storage-download`，`local/` 的 7z（核对过：里面每个文件都和 `local/` 里的一样，包括这份备份），然后按版本号逐个删除存储桶里的所有版本和删除标记，最后删除存储桶（开启了版本控制的存储桶，只删除对象时旧版本仍然保留；只要还有版本，存储桶就删不掉；此后 kario-tcloud 的 `COS.empty()` 也会这样逐个删除，`count()` 和零残留检查也会把这些版本算进去）。之后 kario-tcloud 的零残留检查没有发现 followapp 的任何虚拟机、硬盘、快照、公网 IP、负载均衡、镜像、A 记录或存储桶；域名已付费到 2027-12-08，只能手动续费。恢复运行：先 `make cloud-storage-up`，再 `make cloud-up-auto BACKUP=deploy/cloud/local/backups/test-2026-12-22-r18.json`。

## 环境（`CLOUD_ENV`）

`CLOUD_ENV`（默认 `test`）指定一台独立的服务器，它的一切都是自己的：虚拟机 `followapp-<env>` 及其状态文件 `local/infra-<env>.json`，密钥文件 `local/server-<env>.env`（有自己的 `FOLLOWAPP_SECRET` 和 `FOLLOWAPP_DATA_KEY`：一个环境的备份不能恢复到另一个环境），自己的备份对象 `backups/<env>/latest.json.gz.enc`，以及自己的域名（`[dns]`，其中带 `{env}`）。测试部署（名称不是 `prod` 的都算）会把 example.com 地址的验证码写进日志，并向网络测试提供 `/admin/test/*`。`make cloud-up-auto CLOUD_ENV=x` 会在第一台虚拟机旁边再创建一台；两份 DNS 列表不能有相同的名称（在 `local/infra.toml` 里设置第二台的 `[dns] names`）。目前同事们使用的环境是 `test`。包年购买的正式服务器（见下文「正式服务器」）用 `CLOUD_ENV=prod` 加上 `CLOUD_HOST` 或 TAT 相关变量部署；它的数据从空开始，或者来自下载的 `test` 的备份（先 `make cloud-storage-download`，再 `cloud.sh restore FILE`，并把 `test` 的 `FOLLOWAPP_DATA_KEY` 和 `FOLLOWAPP_SECRET` 复制到 `server-prod.env`：没有前者，恢复会被拒绝；没有后者，每个会员都要重新登录）。

**什么东西在哪里：**

| 内容                                                                                                                                                                                     | 位置                                                                            | 丢失时                  |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- | -------------------- |
| 会员、设备、信号、套餐、订单、设置、交割单                                                                                                                                                                  | COS 里加密的备份（`followapp-backup-<APPID>`，一个对象，早先的版本保留 30 天），由服务器写入               | 由 `make cloud-up-auto` 恢复 |
| 密钥和服务器密钥：`local/`（server-.env，含 FOLLOWAPP_SECRET、FOLLOWAPP_DATA_KEY、管理令牌、管理控制台的密码、VAPID 密钥；backup.key；CAM / RAM 密钥；jpush.env；安卓和 HarmonyOS 的签名材料；infra-.json；`make cloud-key` 生成的发布密钥；`xfer/`，这台电脑的封装密钥和各台虚拟机的公钥，丢了会自己重新生成） | 只在构建机上，以及 `make local-backup` 生成的离线 7z 里（不在 COS 里：COS 里的备份正是用 backup.key 加密的） | 见下文                  |

`make local-backup` 生成 7z（用 7z 命令，不需要联网；没有 7z 时用 py7zr，uv 第一次会自动安装它，需要经过代理），连同 infra.toml 指定的 SSH 密钥对的一份副本（从 `~/.ssh` 复制到 `local/ssh/`；虚拟机只接受密钥登录，`make local-restore` 在 `~/.ssh` 里没有时会放回去）；`local/` 每次有变化后都做一份，两份副本分开存放（一个 U 盘、另一块硬盘），密码放在密码管理器里。

**如果** `local/` **和它的 7z 都丢了：**

- 虚拟机还在运行时，它上面的 `/etc/followapp.secrets` 保存着服务器那部分密钥（FOLLOWAPP_SECRET、FOLLOWAPP_DATA_KEY、管理令牌、管理控制台的密码、VAPID 密钥、FOLLOWAPP_BACKUP_KEY，以及 CAM、短信和 JPush 的密钥），`/etc/followapp.env` 保存其他设置：通过 TAT 封装后读出这两个文件（`PYTHONPATH=deploy/cloud python3 -m kario_tcloud.remote --transport tat --instance ins-... --region ap-hongkong --xfer-bucket followapp-xfer-<env> --xfer-keys deploy/cloud/local/xfer run -- 'cat /etc/followapp.env /etc/followapp.secrets'`），写进新的 `local/server-<env>.env`。运行 `make cloud-down` 之后，它们会随虚拟机一起消失。
- 可以用各个账号重新生成的：CAM 密钥（`make cloud-storage-up`）、短信密钥（`make cloud-sms-up`）、JPush 密钥（JPush 控制台）、HarmonyOS 证书和 Profile（AppGallery Connect）、发布密钥（`make cloud-key`）、infra.toml。
- 无法找回的：安卓签名密钥（`android-release.jks` 及其密码；CI 里的那份是 GitHub 仓库密钥，存进去就读不出来）：换了新密钥就成了一个新 App，不能覆盖更新已经安装的那个（会员要卸载后重新安装）。没有 backup.key 和 FOLLOWAPP_DATA_KEY（而且虚拟机也不在了），COS 里的备份就无法读取；没有 FOLLOWAPP_SECRET，会员要重新登录。

## 住在别的项目的主机上：租户

一个环境可以没有自己的虚拟机，而是作为**租户**住在别的项目已有的主机上，和那个项目的服务放在一起，用那台主机的前端代理
（它的 Caddy，或 k3s 的 Traefik）和它的 DNS。这是配置，不是 followapp 自己的代码：主机那一侧的事由 kario-tcloud 的租户模块
（`kario_tcloud.tenant` 和它送到主机上的 `tenant.sh`）做，每个项目都一样（chesskid 也是）；规则和每个键见它的 README
（"A tenant on another project's host"）和 `docs/design.md`（"Tenants"）。在 `local/infra.toml` 里把一个环境设成租户：

```toml
[envs.shared.host]
mode = "tenant"                # "own"（默认）：followapp 自己的虚拟机
front = "caddy"                # 主机的 Caddy；"traefik"（k3s）：只有 API 和控制台
instance = "ins-..."           # 主机（TAT），在 [tencent] region；或 address = "user@地址"（SSH）
name = "followapp.example.org" # 站点的名字，所有页面都在它上面；DNS 是主机的
# memory_max = "320M"，cpu_quota = "100%"，cpu_weight = 50，min_available_mb = 768（infra.toml 里的）
```

`infra.toml` 的 `[service]` 说 followapp 在主机上跑什么：`followapp` 单元和用户、端口 18090、`/health`、服务器在 slice 的 320 MB
里最多 256 MB、Python 3.12、配置文件 `/etc/followapp.env` 和 `/etc/followapp.secrets`、数据 `/var/lib/followapp`。然后：

- `make cloud-deploy CLOUD_ENV=shared`（包括 bootstrap）：先只读地看主机，不满足就停下、什么都不改（它的 Caddy 在跑，名字不在
  别人的站点里，端口空着，python3 是 3.12 或更新，主机在 slice 之外还剩 768 MB）；和自己的虚拟机一样比对密钥；`followapp` 用户和
  它的目录；uv 放在 `/opt/followapp/bin`（它的缓存和临时文件在 `/opt/followapp/.cache`：root 的家目录和 `/tmp` 是主机的）；代码、
  `uv sync`、网页版和下载页照旧；配置文件（`FOLLOWAPP_APP_URL`，即给中间商的接入说明里的会员地址，是站点的第一个名字）、单元、
  `followapp.slice` 和把服务器放进 slice 的 drop-in：端口 18090，Caddy 前端时听 127.0.0.1，Traefik 前端时听节点在 pod 网络上的地址，
  而且只认这个前端给的客户端地址（`--forwarded-allow-ips`：127.0.0.1 或 pod 网段；限流和审计记录看到的是会员，不是代理）；每个文件
  都检查是 followapp 的，记在主机的 `/etc/followapp/tenant.env` 里；它的站点是一个块，内容就是它自己 Caddyfile 里那些 snippet
  说的（没有 snippet、没有全局选项：那是主机的），放进主机 Caddyfile import 的目录（没有这样的 import 时加上），连同主机的整个配置
  检查后 reload，从不 restart；最后在主机上经它的 Caddy 做健康检查。不写 followapp 自己的 Caddy、sshd、防火墙设置；主机上什么都不升级。
- `make cloud-status`（slice 的内存和 CPU、主机的）、`cloud-restore`、`cloud-key`、`cloud-admin`、`cloud-console` 和自己的虚拟机上
  一样（脚本从主机上的 `/etc/followapp/listen` 读服务器的地址）。
- `make cloud-down CLOUD_ENV=shared`：先备份到 COS（服务器有存储桶时），再把 `/var/lib/followapp` 复制一份到本机
  （`local/backups/tenant-<env>/`，逐个文件核对；`FORCE=1` 两样都跳过），然后按记录把 followapp 从主机上拿走：单元、slice、站点
  （它是 import 下最后一个站点时，连 import 那两行一起）、文件、目录、用户；再问一遍主机，还有 followapp 的东西就报错。虚拟机、
  前端、DNS 都不碰。`make cloud-down-auto` 在它之前跑 `cloud-backup`、之后跑 `cloud-zero`（传输桶；主机不是 followapp 的）。
  租户的 `cloud-up`（`cloud-up-auto` 跳过它）、`cloud-adopt`、`cloud-pause`、`cloud-resume`、`cloud-dns`、`cloud-bandwidth`、
  `cloud-ssh-*` 都拒绝。
- `cloud.sh site` 打出部署交给前端的东西（租户的站点，或自己虚拟机的 Caddyfile），`cloud.sh files DIR` 把部署要装到主机上的文件
  放进 DIR。`tenant_test.py`（`make test-cloud`、CI）把它们装到一台替身主机上（一个目录当作 `/`，在里面跑 kario-tcloud 的 `tenant.sh`，
  systemctl、caddy、curl 都是替身），经它的 Caddy 上线，再把 followapp 拿走：主机的 Caddyfile 恢复原样，followapp 的东西一样不剩；
  另外检查 Traefik 前端时准备的文件。

**2026-12-26 实测**：为测试开的一台竞价 SA2.MEDIUM2（2 核 2 GB，ap-hongkong-2），装一个普通的 Caddy 2.6.2 当主机自己的前端（它自己的
站点在 `host.<地址>.sslip.io`），followapp 和 chesskid 都只靠配置（各一个 `local/infra.toml`）作为租户部署上去（followapp 是测试模式，
新生成的密钥，没有短信、邮件、JPush、COS 的密钥；用 sslip.io 的名字，没改 DNS）：followapp 部署 2 分钟，两个都经同一个 Caddy、用各自的
Let's Encrypt 证书应答（`/health`、`/console/`、带发布版 APK 的 `/download/`；HTTP 308 到 HTTPS；HSTS、nosniff、no-referrer），服务器
只听 127.0.0.1:18080 和 18090，Caddy 只 reload、从没 restart。内存：`followapp.slice` 58 MB（上限 320 MB），`chesskid.slice` 在 Stockfish
下过棋之后 160 MB（上限 384 MB），Caddy 13 MB；主机可用 1307 MB / 1964 MB（租户来之前 1552 MB）。两个都按记录拿走了（followapp 最后走：
它和 chesskid 共用的 import 行和 `/etc/caddy/sites/` 跟着它走了），每次主机检查都说什么都不剩；主机的状态和部署前的快照比（软件包、
用户、`/etc` 逐个文件、单元、`/opt`、`/srv`、`/var/lib`、`/root`、`/tmp`、监听端口），只差主机自己的每日任务和建、删用户时 shadow 工具
留的备份文件（`/etc/passwd-` 之类）。第一轮发现了三件事，模块现在都做了：apt 等主机自己的 apt（拿走时主机的每日升级正占着锁），purge
失败就保留记录；pip 和 uv 不在 root 的家目录和 `/tmp` 留东西；第二轮带着这些修正，什么都没留下。虚拟机已销毁，零残留检查什么都没找到；
约 0.04 元。

## 构建机怎样连到虚拟机：用 TAT，不用 SSH

构建机的代理会检查 CONNECT 隧道，只放行 TLS：通过它用 SSH 连任何主机，哪怕是 GitHub 在 443 端口上的 SSH，得到的都是代理自己返回的 `HTTP/1.1 400 Bad Request`（2026-12-08；kario 在 2026-11-25 的笔记里 SSH 还能用）。所以 `cloud.sh` 通过 TencentCloud Automation Tools 执行命令（`vm.transport = "tat"`）：`kario_tcloud.remote` 用 `tccli tat RunCommand`（一次 HTTPS API 调用）把脚本发给虚拟机上的 TAT 客户端，等待结果并打印输出；标准输入预先按 24 KB 分块发送（TAT 每条命令最多接受 64 KB 的 base64），并用 SHA-256 校验。管理不需要任何入站端口，所以安全组只开放 80 和 443。能连 SSH 的电脑可以设置 `vm.transport = "ssh"`（或者 `"auto"`：SSH 能连就用 SSH，否则用 TAT），并把 22 加进 `vm.tcp`；只想改一次就设 `CLOUD_TRANSPORT`。`infra.py env` 把这个选择作为 `CLOUD_TRANSPORT` 交给 `cloud.sh`，连同 `CLOUD_HOST`、`CLOUD_SSH_OPTS`、`CLOUD_INSTANCE` 和 `CLOUD_REGION`：kario-tcloud 的 `remote` 在每个项目里读的都是这些名字。`vm.transport` 的旧名字 `vm.access` 仍然会从 `local/infra.toml` 和改名之前写下的状态文件里读出来。

经 TAT 时每条命令都封装后发送：TAT 会把每条命令和输出的末尾留在账号的记录里，而 `cloud.sh` 会发送服务器的密钥（部署、恢复、轮换），也会读回一些（`make cloud-key`，网络测试里的验证码）。`kario_tcloud.remote` 把每条命令交给 `kario_tcloud.xfer`（`CLOUD_XFER_BUCKET`、`CLOUD_XFER_KEYS`，由 `infra.py env` 给出）：它的标准输入和标准输出都为对端加密，虚拟机的密钥在第一条命令时于虚拟机上生成（`/var/lib/tcloud/xfer`），这台电脑的是 `local/xfer/local.pem`；一条 TAT 命令装不下的内容（代码、uv）经环境自己的中转桶 `followapp-xfer-<env>-<APPID>` 用预签名地址传送，桶在虚拟机所在的地域（`[xfer] bucket`；私有，在第一次大的传送时创建，每个对象读取后即删除，规则在一天后删掉剩下的；空桶不收费）。脚本和它的参数里从不放密钥，它们仍然是可读的；没有这个桶时 `cloud.sh` 拒绝走 TAT（docs/zh/05_security.md）。虚拟机上需要 bash、openssl、curl、base64 和 sha256sum，Ubuntu 都有。

用 TAT 还是 SSH，取决于构建机所在的网络，而不是服务器：TAT 客户端在 CVM 和 Lighthouse 实例上都能运行（腾讯云的公共镜像里自带），两种实例在开放 22 端口时也都能接受 SSH。其他云厂商的服务器没有 TAT，只能用 SSH（`make cloud-adopt HOST=user@address`）。

每台虚拟机有三个域名（infra.toml 里的 `[dns]`）：`app.dragon-quant0.site`，是网页版、CI 构建的 App、量化系统调用的 API 以及下载页的地址；`admin.dragon-quant0.site`，只用于管理控制台（在 `app` 上访问 `/console/` 会返回未找到；API 在每个域名上都有，管理控制台的页面只在这个域名和虚拟机自己的域名上）；以及 `test-<instance id>.dragon-quant0.site`，虚拟机自己的域名，提供全部服务，网络测试和 `make e2e-remote` 用的就是它。`make cloud-dns` 会重新指向这些域名，并删除已经不在列表中、却仍指向这台虚拟机的记录；`make cloud-down` 会删除指向虚拟机地址的所有记录。DNSPod 免费版的 TTL 是 10 分钟，所以如果在这段时间内先 down 再 up，解析器（构建机的代理、Let's Encrypt）可能仍会把固定域名解析到已销毁虚拟机的地址；虚拟机自己的域名不在任何缓存里。

## 虚拟机上运行什么

Ubuntu 24.04；`bootstrap` 安装 Caddy（Ubuntu 的软件包）、uv（和这里同一个版本，从 GitHub 下载，或者从这台电脑传过去）、`followapp` 用户和 `/var/lib/followapp`（0700）。`deploy` 发送代码（`followapp/`、`pyproject.toml`，`uv.lock` 有变化时也发送），运行 `uv sync --frozen`，把 `local/server-<env>.env` 和其他 `local/*.env` 里的设置写进两个文件，都归 root 所有、权限 0600：密钥（名称里带 SECRET、`_KEY`、TOKEN 或 PASSWORD 的）写进 `/etc/followapp.secrets`，其余写进 `/etc/followapp.env`；然后写入加固过的 systemd 单元（`deploy/followapp.service`）和 Caddyfile；重启服务并等待 `/health` 正常。systemd 把环境变量文件读进服务器的环境，并把密钥文件作为凭据交给服务（`LoadCredential=`）：在 `/run/credentials/followapp.service/` 里放一份只有这个服务能读的副本，所以密钥不在进程的环境变量里（docs/zh/05_security.md）。`make cloud-rotate` 给管理令牌和管理控制台的密码换上新值并部署（`ROTATE="admin console secret"` 还会换掉 FOLLOWAPP_SECRET，这会让所有会员退出登录）；云上的密钥见 docs/zh/06_account-security.md。设置了 `CLOUD_DOMAIN` 时，Caddy 会申请 Let's Encrypt 证书（在 443 上用 TLS-ALPN-01）；没有设置时，它用自己的 CA 为虚拟机的地址提供服务，测试会信任这个 CA。测试部署（`FOLLOWAPP_LOG_CODES=1`）会把发给保留测试域名（example.com，网络测试用它注册）的验证码写进日志，其他验证码像正式环境一样发送。数据有变化后，服务器会在 `FOLLOWAPP_BACKUP_INTERVAL_SECONDS`（300）秒内备份，另外每小时备份一次；网络测试会让它立即备份（`POST /admin/backup`）。

## 自己动手测试：启动、试用、关停

```bash
make cloud-up-auto     # 约 7 分钟：虚拟机、DNS、Caddy 的证书、服务器、网页版、最近的备份，
                       #   然后在 GitHub Actions 上跑网络测试（约 2 分钟；随时可以再 make cloud-test）
make cloud-test        # 在 GitHub Actions 上运行网络测试（约 2 分钟）
make cloud-console     # 管理员用的管理控制台：https://admin.dragon-quant0.site/console/，用户名 admin
make cloud-admin       # 在 http://127.0.0.1:8765/ 运行管理控制台，连接虚拟机（需要能访问虚拟机的网络）
# 手机：最新发布版本的 APK（它连接 app.dragon-quant0.site），
# 网页版在 https://app.dragon-quant0.site/
make cloud-down-auto   # 备份到 COS 并在这里解密校验；销毁虚拟机，删除它的 DNS 记录；cloud-zero
```

两个管理控制台是同一个页面。服务器上的那个（`cloud-console`）是给管理员用的，用管理控制台账户登录。这台电脑上的那个（`cloud-admin`）用 `local/server-<env>.env` 里的管理令牌，并多出只有管理令牌才能做的：「API 密钥」标签页，以及这台电脑上的备份。这个标签页列出到目前为止生成的所有密钥（publish：量化系统；admin：管理令牌能做的一切；member：中间商自己的系统，在两个后台的中间商会员面板里都能生成；share：收益分成的只读链接），注明是网页后台还是管理令牌生成的，还列出最近 30 天新增的会员及添加方；它能新建 publish 和 admin 密钥。两者都不管理控制台账户：它是服务器设置里的唯一一个账户，`FOLLOWAPP_CONSOLE_USER`（`admin`）和 `local/server-<env>.env` 里的 `FOLLOWAPP_CONSOLE_PASSWORD`，没有第二个。换密码：`make cloud-rotate ROTATE=console`，再把新密码交给管理员。用旧密码登录的会话立即结束，所以要收回某人的管理控制台，也是这样做；然后在「API 密钥」标签页里查看网页后台生成的内容，吊销或删除不认识的。部署时会写入 `FOLLOWAPP_APP_URL`（会员用的域名），也就是给中间商的接入说明里的服务器地址；部署还会让 SSH 只接受密钥登录（docs/zh/05_security.md「来自互联网的攻击」）。

down 会把虚拟机上的数据库一起带走；COS 里加密的备份保存着会员及其设备、信号、套餐和设置（在 down 之前一小时内写入；`make cloud-status` 会把它的修订号和服务器的修订号放在一起显示）。`make cloud-up-auto` 会把它恢复到新服务器：`infra.py storage latest` 在这台电脑上下载并解密，再由虚拟机把它 POST 到 `/admin/restore`。服务器保留原来的 `FOLLOWAPP_SECRET` 和 `FOLLOWAPP_DATA_KEY`（`local/server-test.env`），所以手机保持登录和绑定，联系方式也能解密。网络测试用过即弃的会员和信号也留在备份里。2026-12-10 用真实备份验证过：修订号 30、9 个会员、负责人已绑定的手机、6 个套餐、10 个信号，都恢复到了一台空服务器上；正在运行的服务器拒绝了这次恢复（409）。down 之后 10 分钟内再 up，可能会因为 DNS 缓存而连到旧地址（见上文）。虚拟机存在期间每小时 0.11 元。

## 网络测试（`make cloud-test`）

从 2026-12-09（北京时间约 20:30）起，构建机的代理会接受到任何 `*.dragon-quant0.site` 域名的 CONNECT，随后重置 TLS 握手（ClientHello 之后立即 `SSL_ERROR_SYSCALL`），其他网站则正常通过；从虚拟机本身和从公网访问，服务器都正常响应。2026-12-10 查明了原因：不经过代理时，公司的 Zscaler 会用它自己的证书替这个域名应答，并返回页面 "Not allowed to browse Newly Registered and Observed Domains"。所以公司网络里的任何东西都连不到服务器，包括这里的 `make cloud-admin`（`server unreachable: EOF occurred in violation of protocol`），SSH 端口转发也改变不了这一点；管理员要在其他网络里使用服务器提供的管理控制台（`make cloud-console`）。因此 `make cloud-test` 在 GitHub Actions 上运行测试（`.github/workflows/cloud-test.yml`）：`cloud.sh test` 把服务器的管理令牌放进仓库密钥 `CLOUD_TEST_ADMIN_TOKEN`，用虚拟机自己的域名触发工作流，跟踪运行过程并打印各项检查结果，然后再删除这个仓库密钥（运行失败时也会删除）。工作流只接受 `https://<name>.dragon-quant0.site` 形式的地址。在 GitHub 的机器上，验证码来自 `/admin/test/code`（仅限测试服务器，`FOLLOWAPP_LOG_CODES=1`），备份检查采用服务器的报告（`/admin/overview`）；`make cloud-test-here` 在这台电脑上运行同样的测试，通过 TAT 从服务器日志里读取验证码，并用运维密钥从 COS 取回备份解密。

测试像互联网上的一部手机那样访问服务器；它发布的信号使用真实股票的名称和实时价格，结束时会从测试服务器上删除它创建的会员、信号和密钥（`POST /admin/test/cleanup`，失败后也会执行），所以会员的 App 里不会留下这些内容。一条信号会送到每个有权接收的会员，所以如果服务器上有不属于测试的会员（试用 App 的同事），测试就跳过实时信号这一项（设置 `CLOUD_TEST_PUBLISH=1` 则照样发布）。它的日志是公开的：日志里不出现任何会员，也不出现存储桶（存储桶的名称里含有账号的 APPID）。用于试用 App 和管理控制台的演示数据：`followapp-admin demo`（docs/zh/10_testing.md）。2026-12-08，在 ap-hongkong-2 的一台 SA2.MEDIUM2 上测试 `test-api.dragon-quant0.site`，所有检查都通过（`CLOUD-TEST: PASS`）：

| 检查项 | 结果 |
|---|---|
| TLS | TLS 1.3，Let's Encrypt 证书还有 89 天有效，打印出叶证书的固定值 |
| HTTP → HTTPS | 308 |
| 健康检查和响应头 | HSTS、nosniff，没有 Server 响应头 |
| App 端口 | 8800 只监听 127.0.0.1（在虚拟机上检查） |
| 管理令牌 | 错误的令牌返回 401，正确的返回 200 |
| 尝鲜申请 | 在开启了尝鲜审批的服务器上：用测试的邮箱提交申请，用管理令牌批准 |
| 注册 | 给新邮箱发一个验证码（通过 TAT 从服务器日志读取），一分钟内再要一个验证码返回 429，注册后得到 30 天尝鲜期 |
| 每个会员一部手机 | 同一账号在第二台设备上登录：新手机顶替旧手机，旧手机的令牌返回 401 |
| 验证码登录 | 用登录验证码（从日志读取）在已绑定的手机上登录 |
| 中间商 | 同一账号在三台设备上登录 |
| 实时送达 | 用发布密钥发布的信号送达会员的 `wss://` 连接，以及中间商用会员密钥建立的连接；从发布请求到两条消息到达用时 530 ms（主要耗在这台电脑的代理上） |
| 密钥范围 | 发布密钥不能读取会员信息；被撤销的密钥返回 401 |
| 延迟 | 经过代理、保持连接的 `/health`：p50 522 ms，p95 526 ms（耗时在代理，不在服务器） |
| 备份 | 测试最后一个修订号的快照，用运维密钥从 COS 读回并解密后，里面有新会员 |

从 ap-guangzhou-6（中国电信，广州）的一台临时虚拟机上测，相当于华南地区一部手机看到的情况：ping 36 ms，丢包 0 %；新建一个 HTTPS 连接（DNS、TCP、TLS、请求）93 ms。

## 费用（2026-12-08，来自 InquiryPriceRunInstances 和控制台）

| | |
|---|---|
| 测试虚拟机 SA2.MEDIUM2（2 核、2 GB、20 GB SSD），按小时计费 | 每小时 0.11 元，出流量每 GB 0.67 元 |
| 它的出带宽上限 50 Mbps（`bandwidth_mbps`；`make cloud-bandwidth` 可以在运行中的虚拟机上设置） | 不收费：按 GB 计费；36 MB 的 APK 每次下载约 0.02 元，在到内地的线路允许时，按上限速度 6 秒下完 |
| 广州的探测虚拟机，用几分钟 | 每小时 0.05 元 |
| COS 备份 | 每 GB 每月约 0.12 元；一个几 KB 的对象，被替换的版本保留 30 天 |
| DNSPod 免费版、TAT | 免费 |

## 正式服务器：包年购买

**需要多少资源**（测试虚拟机，2026-12-19，已运行一天）：2 GB 内存里用了 0.5 GB，其中服务器 84 MB，Caddy 45 MB，其余是系统和腾讯云的客户端程序；负载 0.00；20 GB 磁盘用了 6 GB。1 核 1 GB 就够用；就算有几万个会员，变化也不大（服务器为每个在线会员保持一个连接，每个几 KB）。

**在香港能买到的**（DescribeZoneInstanceConfigInfos、DescribeBundles、InquirePriceCreateInstances，2026-12-19；单位：元）：

| | 每月 | 每年 | 流量 |
|---|---|---|---|
| CVM SA2.MEDIUM2（2 核、2 GB），按小时计费，一直开着 | 约 65（每小时 0.09） | 约 790 | 每 GB 0.67 |
| CVM SA2.MEDIUM2，包年包月 | 43.89 | 437.76 | 每 GB 0.67（按流量计费，上限 50 Mbps） |
| Lighthouse 2 核、2 GB、40 GB SSD（`bundle_excl_hk_lin_med2_01`） | 38 | 456 | 每月含 512 GB，20 Mbps |

SA2.MEDIUM2 是 ap-hongkong-2 和 -3 在售的最小 CVM：那里仅有的 1 核机型都配 8 GB 内存（M5.SMALL8，每月约 195），所以没有更低的档次可以降。Lighthouse 一年的费用差不多，而且含流量（36 MB 的 APK：在 20 Mbps 下 15 秒）。两者都按标签接管，所有 `make cloud-*` 目标照常可用（见下文）。

**包年包月的 CVM**（工具支持的方式）：

1. 在 CVM 控制台里购买：香港，可用区 ap-hongkong-2，SA2.MEDIUM2，Ubuntu Server 24.04 LTS，20 GB SSD，按流量计费、带宽上限 50 Mbps 的公网 IP，安全组 `followapp`（由 `make cloud-up` 创建：开放 80 和 443），标签 `followapp-cloud` = `test`（它服务的环境，也就是用哪套域名、密钥和备份），购买一年，是否续费按需要选择。不需要登录密钥：工具通过它的 TAT 客户端访问它。
2. `make cloud-down-auto`：按小时计费的虚拟机完成备份后销毁。
3. `make cloud-adopt`：按标签找到包年的虚拟机，这台电脑从此认得它。
4. `make cloud-dns cloud-bootstrap cloud-deploy cloud-restore`，然后 `make cloud-test`：域名指向它，服务器用同样的密钥安装好，并取回数据。

此后用 `make cloud-deploy` 更新它，`cloud-status`、`cloud-logs`、`cloud-admin` 照常使用；`make cloud-down` 不会动它和它的域名（只销毁按小时计费的虚拟机），只要这台电脑认得它，`make cloud-up` 就让它保持原样（`cloud-pause` 拒绝它）。续费和停用都在控制台里操作；要停止在这里管理它，先备份，再删除 `local/infra-test.json`。

**CVM 还是 Lighthouse。** 两者都是带公网地址的腾讯云服务器。CVM（云服务器）是完整的产品：任意实例规格，磁盘和带宽自选，流量按 GB 计费，可以按小时计费也可以包年包月，有安全组，用 `cvm` API；`make cloud-up` 创建的就是按小时计费的 CVM。Lighthouse（轻量应用服务器）是按月或按年购买的套餐：CPU、内存、SSD 和每月的流量额度一口价，有自己的简易防火墙，用 `lighthouse` API，不能按小时计费。对于这样一台小而且一直开着的服务器，Lighthouse 的账单更简单；按小时计费的测试循环则需要 CVM。

**Lighthouse**：购买上面那个套餐，系统选 Ubuntu 24.04，在它的防火墙里开放 80 和 443，并给它加上标签 `followapp-cloud` = `test`（在它的控制台的「标签」里）。然后和 CVM 一样：`make cloud-down-auto`（按小时计费的虚拟机完成备份后销毁）、`make cloud-adopt`（按标签找到它；和 CVM 一样通过 TAT 访问）、`make cloud-dns cloud-bootstrap cloud-deploy cloud-restore`、`make cloud-test`。`cloud-down` 不会动它和它的域名。

**其他任何 Ubuntu 服务器**（其他云厂商）：把构建机的 SSH 公钥加给一个有 sudo 权限的用户，开放 80 和 443，然后运行 `make cloud-adopt HOST=ubuntu@<address>`（用 IPv4 地址：DNS 记录会指向它），再运行同样的那些目标；cloud.sh 通过 SSH 访问它（需要从构建机所在的网络能连到 22 端口，见上文说明）。

要先做的选择：

- **地域。** 香港不需要为这个域名上的网站做 ICP 备案，到广州 36 ms。内地地域需要先为 `dragon-quant0.site` 做 ICP 备案（要几周）。两者的价格以及阿里云的价格见 docs/zh/12_hosting.md。
- **验证码邮件**（`make cloud-mail-up`，2026-12-08）：`dragon-quant0.site` 是 SES ap-hongkong 里已验证的发信域名（DNSPod 里配了 SPF `v=spf1 include:qcloudmail.com ~all`、DKIM `qcloudhk2048._domainkey`、MX、DMARC `p=none`），发件人 `跟仓助手 <noreply@dragon-quant0.site>` 已创建，模板 `followapp-register`（242164）、`followapp-reset`（242165）和 `followapp-login`（242166）在一小时内就通过了 SES 审核。用服务器自己的密钥，用注册模板调用 `SendEmail` 被接受（向发件人自己的地址发了一封验证码为 000000 的邮件，这个地址没有邮箱），其他所有 SES 操作都被拒绝（`ListEmailTemplates`：`UnauthorizedOperation`）。`local/server-mail.env` 已经写好，所以从这台电脑做的每次部署都会发送验证码邮件；测试部署除外，它们用 `FOLLOWAPP_LOG_CODES=1` 把验证码写进日志（网络测试从日志里读取）。
- **短信验证码**（`make cloud-sms-up`，2026-12-09）通过阿里云的「号码认证服务 › 短信认证」发送，个人账号也能开通（腾讯云短信需要企业认证的账号：`FailedOperation.NotEnterpriseCertification`；见 docs/zh/12_hosting.md）。RAM 用户 `followapp-sms` 只能调用 `dypns:SendSmsVerifyCode`；它的密钥在 `local/server-sms.env` 里，每次部署都会发送。签名是「速通互联验证码」，模板是 100001 / 100003。账号已开通这项服务，验证码能收到（2026-12-18）。
- 尝鲜、价格和联系方式在管理控制台里设置（docs/zh/03_payments.md）；JPush 密钥放在 `local/jpush.env` 里。
