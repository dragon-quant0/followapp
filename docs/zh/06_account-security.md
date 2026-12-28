# 保护负责人的账号

英文原文：[../06_account-security.md](../06_account-security.md)，两份一起更新，以英文为准。

服务器上的密钥有多安全，取决于拿到这台虚拟机 root 权限的途径有多安全，而这条途径就是腾讯云账号：谁能登录这个账号，或者持有构建机上的 tccli 密钥，TAT 就会替谁以 root 身份执行命令（docs/zh/05_security.md › 服务器的密钥）。下面这些步骤都只需在各个控制台里做一次，而且都不花钱。

## 1. 腾讯云：MFA

1. 控制台 › 账号中心 › 安全设置：绑定一个 MFA 设备（虚拟 MFA：「腾讯云助手」小程序，或者 Microsoft Authenticator、Google Authenticator 这类验证器 App）。
2. 「登录保护」：开启，用 MFA 验证。「操作保护」：开启（敏感操作也要输入 MFA 验证码）。「异地登录保护」也可以继续开着。
3. 检查：退出再登录，控制台会要求输入验证码。

如果 MFA 设备提供了恢复码，把它们和 `deploy/cloud/local/` 的 7z 放在一起保管。

## 2. 构建机上的 tccli：用子用户的密钥，不用主账号的密钥

这里的工具（`infra.py`、`cloud.sh` 以及它们底下的 kario-tcloud）使用 tccli 的默认密钥，目前就是主账号自己的 API 密钥，它什么都能做，包括费用相关的操作。

1. CAM › 用户 › 新建用户 › 自定义创建 › 可访问资源并接收消息：用户名 `followapp-builder`，只勾选「编程访问」（不允许登录控制台）。
2. 日常命令（`make cloud-up` / `cloud-down` / `cloud-deploy` / `cloud-status` / `cloud-key` / `cloud-rotate`）所需的策略：`QcloudCVMFullAccess`、`QcloudVPCFullAccess`、`QcloudTATFullAccess`、`QcloudDNSPodFullAccess`、`QcloudCOSReadOnlyAccess`。如果某个命令因 `UnauthorizedOperation` 失败，报错里会写明它缺少的操作：给子用户加上那个服务的策略即可。
3. `make cloud-storage-up`、`cloud-mail-up` 和下文的密钥轮换会修改 CAM 用户和 SES；它们已经运行过一次，以后也很少运行。运行这些命令时，临时给子用户关联 `QcloudCamFullAccess` 和 `QcloudSESFullAccess`，用完再解除关联（谁能修改 CAM，谁就能给自己任何权限）。
4. 运行 `tccli configure`：填入子用户的 SecretId 和 SecretKey，地域填 `ap-hongkong`。之后 `make cloud-status` 和 `make cloud-plan` 必须都能正常运行。
5. 访问管理 › 访问密钥 › API 密钥管理：禁用主账号自己的密钥；等过了一段时间、确认没有任何东西再需要它之后，再把它删除。

## 3. 限制被盗密钥能花的钱

服务器自己的密钥只能发邮件和短信（以及添加备份）；被盗了只会花钱，不会造成别的损失。服务器会限制每个账号和每个 IP 地址能收到的验证码数量，但被盗的密钥不经过服务器。

- 腾讯云 › 费用中心：设置「余额预警」，用短信或微信通知，金额设低一点。SES：控制台的发送统计能看出发送量是否突然上涨。
- 阿里云 › 费用中心：设置「可用额度预警」和高额消费预警。账户余额保持得少一点：短信费从余额里扣。

## 4. 构建机

`deploy/cloud/local/` 里存有和服务器上相同的密钥，还有更多（备份密钥、签名密钥）。它被 git 忽略，权限为 700 / 600；此外：

- 磁盘要加密：Windows 上用 BitLocker，它也覆盖 WSL 的虚拟磁盘；
- `local/` 里每次有改动后都运行 `make local-backup`，7z 存到两个分开存放的 U 盘上，密码放在密码管理器里。

## 5. 轮换密钥

什么时候轮换：笔记本电脑或 U 盘丢失或被盗、7z 和它的密码一起出现在不该出现的地方、曾有访问权限的人离开，或者有任何疑虑的时候。每一步做完都运行一次 `make local-backup`。

| 密钥 | 怎么轮换 |
|---|---|
| 管理令牌、管理控制台的密码 | `make cloud-rotate`（新值写入 `local/server-<env>.env` 并部署；管理控制台上已登录的会话立即结束） |
| FOLLOWAPP_SECRET | `make cloud-rotate ROTATE="admin console secret"`：每个会员都要重新登录，并重新开启指纹登录 |
| 服务器的 CAM 密钥（`followapp-server`） | `mv deploy/cloud/local/followapp-server.key{,.old}`，`make cloud-storage-up`（生成第二个密钥；CAM 允许有两个），`make cloud-deploy`；然后在 CAM › 用户 › followapp-server › API 密钥里禁用并删除旧密钥（它的 SecretId 就是 `.old` 文件里的 `id`），再删除 `.old` 文件 |
| 负责人的 CAM 密钥（`followapp-ops`） | 步骤相同，换成 `followapp-ops.key`（不用部署：服务器不使用它） |
| 短信密钥（阿里云 RAM `followapp-sms`） | `mv deploy/cloud/local/followapp-sms.key{,.old}`，`make cloud-sms-up`，`make cloud-deploy`；然后在 RAM › 用户 › followapp-sms 里删除旧的 AccessKey |
| JPush 的 Master Secret | JPush 控制台 › 该应用的「应用信息」：重置 Master Secret，填入 `local/jpush.env`，运行 `make cloud-deploy`（这期间推送会失败） |
| 发布密钥（聚宽） | `followapp-admin keys revoke ID`（或者用本地管理控制台），删除 `local/<name>-<env>.key`，运行 `make cloud-key KEY=<name>`，把新密钥填进策略 |

不能这样轮换的：FOLLOWAPP_DATA_KEY（已存储的联系方式是用它加密的）、VAPID 密钥（浏览器的订阅绑定在它上面）、备份密钥（最近 30 天的备份需要用它）、Android 签名密钥（换一个新的就成了另一个 App）。
