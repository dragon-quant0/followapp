# 保护负责人的账号

服务器上的密钥有多安全，取决于谁能拿到这台虚拟机的 root；而拿到 root 的途径就是腾讯云账号：能登录这个账号、或者持有这台电脑上 tccli 密钥的人，都能通过 TAT 以 root 在虚拟机上执行命令（docs/security.md › The server's secrets）。下面这些都在控制台里做一次，不花钱。英文原文：docs/account-security.md。

## 1. 腾讯云：开启 MFA

1. 控制台 › 账号中心 › 安全设置：绑定 MFA 设备（虚拟 MFA：「腾讯云助手」小程序，或 Microsoft / Google Authenticator 等验证器 App）。
2. 「登录保护」开启，验证方式选 MFA；「操作保护」开启（敏感操作也要输入 MFA 验证码）；「异地登录保护」也可以开着。
3. 验证：退出再登录，控制台会要求输入验证码。

如果有恢复码，和 `deploy/cloud/local/` 的 7z 放在一起保管。

## 2. 这台电脑上的 tccli：改用子账号密钥，不用主账号密钥

这里的工具（`infra.py`、`tat.py`、`cloud.sh`）用的是 tccli 的默认密钥，目前是主账号自己的 API 密钥，什么都能做，包括费用相关的操作。

1. 访问管理 CAM › 用户 › 新建用户 › 自定义创建 › 可访问资源并接收消息：用户名 `followapp-builder`，只勾「编程访问」（不允许登录控制台）。
2. 日常命令（`make cloud-up` / `cloud-down` / `cloud-deploy` / `cloud-status` / `cloud-key` / `cloud-rotate`）需要的策略：`QcloudCVMFullAccess`、`QcloudVPCFullAccess`、`QcloudTATFullAccess`、`QcloudDNSPodFullAccess`、`QcloudCOSReadOnlyAccess`。如果某个命令报 `UnauthorizedOperation`，报错里会写缺哪个操作，给子账号加上对应服务的策略即可。
3. `make storage-up`、`mail-up` 和下面的密钥轮换会改 CAM 用户和 SES，只在搭建时跑过一次，以后很少用。要用时临时给子账号加 `QcloudCamFullAccess` 和 `QcloudSESFullAccess`，用完立即移除（能改 CAM 的人就能给自己任何权限）。
4. 运行 `tccli configure`，填子账号的 SecretId 和 SecretKey，地域填 `ap-hongkong`。之后 `make cloud-status` 和 `make cloud-plan` 应该都能正常运行。
5. 访问管理 › 访问密钥 › API 密钥管理：先禁用主账号自己的密钥，过一段时间确认没有东西再用它，就删除。

## 3. 限制被盗密钥能花的钱

服务器自己的密钥只能发邮件、发短信（以及往备份桶里写入）；被盗了最多是花钱，做不了别的。服务器对每个账号、每个 IP 的验证码数量有限制，但被盗的密钥不经过服务器。

- 腾讯云 › 费用中心：设置「余额预警」，金额设低一点，用短信或微信通知。SES 控制台的发送统计如果突然上涨，就要警惕。
- 阿里云 › 费用中心：设置「可用额度预警」和高额消费预警。账户余额留少一点：短信费从余额里扣。

## 4. 这台电脑

`deploy/cloud/local/` 里有和服务器上一样的密钥，还有更多（备份密钥、签名密钥）。它已被 git 忽略，权限是 700 / 600；另外：

- 磁盘加密：Windows 上开 BitLocker，WSL 的虚拟磁盘也在它的保护范围内；
- `local/` 每次有变化后运行 `make local-backup`，7z 存两个分开放的 U 盘，密码放在密码管理器里。

## 5. 轮换密钥

什么时候换：电脑或 U 盘丢了、7z 和它的密码一起出现在不该出现的地方、有权限的人离开，或者心里没底的时候。每一步做完都运行一次 `make local-backup`。

| 密钥 | 怎么换 |
|---|---|
| 管理令牌、控制台密码 | `make cloud-rotate`（在 `local/server-<env>.env` 里生成新值并部署） |
| FOLLOWAPP_SECRET | `make cloud-rotate ROTATE="admin console secret"`：所有会员要重新登录，并重新开启指纹登录 |
| 服务器的 CAM 密钥（`followapp-server`） | `mv deploy/cloud/local/followapp-server.key{,.old}`，`make storage-up`（生成第二个密钥，CAM 允许两个），`make cloud-deploy`；然后在 CAM › 用户 › followapp-server › API 密钥里禁用并删除旧密钥（它的 SecretId 是 `.old` 文件里的 `id`），删掉 `.old` 文件 |
| 负责人的 CAM 密钥（`followapp-ops`） | 同上，换成 `followapp-ops.key`（不用部署：服务器不用它） |
| 短信密钥（阿里云 RAM `followapp-sms`） | `mv deploy/cloud/local/followapp-sms.key{,.old}`，`make sms-up`，`make cloud-deploy`；然后在 RAM › 用户 › followapp-sms 里删除旧的 AccessKey |
| 极光 Master Secret | 极光控制台 › 该应用的「应用信息」：重置 Master Secret，填进 `local/jpush.env`，`make cloud-deploy`（这期间推送会失败） |
| 发布密钥（聚宽） | `followapp-admin keys revoke ID`（或本地管理端），删掉 `local/<name>-<env>.key`，`make cloud-key KEY=<name>`，把新密钥填进策略 |

不能这样轮换的：FOLLOWAPP_DATA_KEY（已存的联系方式是用它加密的）、VAPID 密钥（浏览器的订阅绑定在它上面）、备份密钥（最近 30 天的备份要用它解密）、安卓签名密钥（换了就成了另一个 App）。
