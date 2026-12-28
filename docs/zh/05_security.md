# 安全：传输、账号、密钥、存储

英文原文：[../05_security.md](../05_security.md)，两份一起更新，以英文为准。

哪些已经实现并经过检验（测试，以及 docs/zh/04_cloud.md 中的网络测试），哪些还没有。

## 手机与服务器之间的传输

- **只用 TLS。** Caddy 用 Let's Encrypt 证书终结 HTTPS（TLS 1.2 和 1.3；网络测试看到的是 TLS 1.3），把 HTTP 重定向到 HTTPS（308），发送 HSTS（`max-age=31536000`）、`X-Content-Type-Options: nosniff` 和 `Referrer-Policy: no-referrer`，不发送 `Server` 响应头，并且超过 10 MB 的请求体在到达服务器之前就会被拒绝。应用服务器只监听 127.0.0.1:8800；安全组开放 80 和 443（22 只在 `vm.transport = "ssh"` 时开放）。
- **App 只信任预期的 CA**（`mobile/plugins/withNetworkSecurity.js`）：

  | 平台 | App 强制执行的规则 |
  |---|---|
  | Android | `network_security_config.xml`：在 `FOLLOW_PIN_EXPIRATION`（默认 2028-12-31）之前，`FOLLOW_SERVERS` 中各服务器域名的证书链必须连到某个固定的 CA 公钥；过了这个日期 Android 就不再强制检查，这样一直没有更新的 App 仍能继续使用；不信任用户安装的 CA；拒绝明文 HTTP，列表中的 `http://` 服务器（开发用）除外 |
  | iOS 14+ | `NSPinnedDomains`，使用同样的 CA 公钥（`NSPinnedCAIdentities`）；关闭 `NSAllowsArbitraryLoads`；只对列表中的 `http://` 服务器设例外 |
  | HarmonyOS | `network_config.json`：不信任任何用户安装的 CA（`trust-global-user-ca`、`trust-current-user-ca` 设为 false）；拒绝明文 HTTP，列表中的 `http://` 服务器除外。不设 pin-set：HarmonyOS 拿固定值去比对服务器自己的公钥，而 Caddy 每次续期证书（大约每 60 天一次）都会生成新的密钥，所以固定了公钥的 App 会无法使用 |

  固定值是 Let's Encrypt 各根证书的 SPKI SHA-256，于 2026-12-08 从 letsencrypt.org 读取；测试服务器的证书链（叶证书 ← YE2 ← Root YE ← ISRG Root X2 ← ISRG Root X1）包含它们：

  | CA | SPKI SHA-256（base64） |
  |---|---|
  | ISRG Root X1 | `C5+lpZ7tcVwmwQIMcRtPbsQtWLABXhQzejna0wHFr8M=` |
  | ISRG Root X2 | `diGVwiVYbubAI3RW4hB9xU8e/CH2GnkuvVFZE8zmgzI=` |
  | ISRG Root YE | `sCkq5UWXjg+7mKu9lMhhYF5bGLsy7VI/UNW3tccdR7w=` |
  | ISRG Root YR | `fk6IOKit1ild5647BH06ujSIq5XbCgqlbYl6ANhhi88=` |

  固定 CA 而不是服务器自己的公钥，证书续期后依然有效；只有服务器换到另一家 CA 时才会失效，那时要先发布一个带有新 `FOLLOW_PINS` 的 App 版本。`cloud_test.py` 会打印服务器叶证书的固定值，`openssl s_client -showcerts` 可以显示证书链。

  它能防住的：用代理加上用户安装的 CA（Charles、mitmproxy）读取或篡改流量，以及来自 Let's Encrypt 以外的 CA 的证书。它防不住的：已 root 或越狱、App 被注入代码篡改的手机，以及被复制的令牌在别处使用，直到它被撤销（见下文）。敏感数据不在应用层再加密一次；反正信号会送到每一个付费会员手里。
- **WebSocket** 使用 `wss://`，与 API 同源、同一张证书。
- **网页版**（iPhone 主屏幕、浏览器）由 Caddy 在与 API 相同的源上提供，带有 Content-Security-Policy，只允许它自己的脚本、工作线程和连接（没有第三方脚本，不允许被嵌入框架）。浏览器里没有证书固定；它信任系统的 CA。它的令牌存在浏览器中该源的 localStorage 里（网页没有密钥库），设备 ID 按浏览器区分，像手机一样绑定，而且没有指纹登录。
- **Web Push**（`followapp/server/webpush.py`）：服务器用它的 VAPID 密钥（`FOLLOWAPP_VAPID_KEY`，一旦有浏览器订阅就不再更换）签名，并为订阅的浏览器加密每条消息（RFC 8291），所以 Apple 或其他推送服务传送消息时读不到内容。服务器只接受指向各推送服务自己的 HTTPS 主机（Apple、Google、Mozilla、Microsoft）的订阅：会员无法让服务器向其他地址发送请求。

## 账号与会话

- 密码：scrypt（N=2^14, r=8, p=1，16 字节的盐）。修改或重置密码后，该账号在所有地方都会退出登录（`token_version`）。
- 令牌：对用户 ID、令牌版本、设备 ID 和签发时间计算的 HMAC-SHA256，有效期为 `FOLLOWAPP_TOKEN_TTL_DAYS`（30）天。令牌只在它的设备与账号绑定期间有效：在管理控制台里解绑一台设备（或者调低设备上限，这时保留最近使用的设备），那台设备会在下一次请求时退出登录。
- 登录钥匙（指纹登录）：每台设备 32 个随机字节，服务器上保存的是以 `FOLLOWAPP_SECRET` 为密钥、对用户、设备、令牌版本和这把钥匙计算的 HMAC-SHA256。App 把钥匙存在安全存储里，只在手机的指纹或面容验证通过之后才使用它。它只在自己的设备上、并且只在这台设备处于绑定状态时有效；重置密码（新的令牌版本）、解绑设备、生成新钥匙或调用 `DELETE /api/login-key` 都会让它失效，失败的尝试计入锁定次数。
- 每个会员一部手机：除 `reseller` 以外，每个等级都只绑定一台设备。在新设备上登录会顶替最久没有使用的那台，最多为管理控制台中「每 30 天换机次数」所设的次数（默认 3 次），按审计日志中的 `device_replaced` 条目计数；超过之后登录会被拒绝（409 `device_limit`），直到操盘手解绑。被顶替设备的令牌、推送注册、Web Push 订阅和登录钥匙随它的绑定一起删除，它的实时连接在下一次 ping 时断开（服务器每 25 s 重新检查一次令牌、绑定和会员权限）；90 s 内没有发送 ping 的客户端会被断开（4408），所以没有客户端能靠一直不发消息来继续接收信号。设备 ID 并不保密（网页版把它存在浏览器里），所以每次登录都会给绑定一个新的随机密钥，由令牌携带（`devices.session`）：之后用同一个设备 ID 登录，包括从复制了它的浏览器登录，都会让之前的令牌失效。每个绑定只对应一次登录。
- 登录：密码错误五次，账号锁定 15 分钟；同一 IP 密码错误 30 次（不论哪些账号），该 IP 同样锁定 15 分钟；不存在的账号会拿一个假的哈希值来校验，所以两种情况下响应耗时相同。新密码（注册、重置）至少 8 个字符。
- 验证码（注册、免密码登录、重置密码）：由 `secrets.randbelow` 生成的六位数字，以 `FOLLOWAPP_SECRET` 为密钥存成 HMAC-SHA256，有效期 10 分钟，输错五次即作废；每个账号每分钟一条、每天十条，每个 IP 每小时 60 条，这些计数发生在响应透露账号是否存在之前；每个 IP 每天 100 次注册，只计成功的注册（顾及共用一个办公室地址的同事）；注册时先校验验证码再查账号，所以不会透露谁存在；每个设备 ID 只能尝鲜一次。为不存在的账号重置密码时，响应和已有账号一样，但什么也不发送。开启尝鲜审核时（默认开启），注册验证码只发给申请已获管理员批准的账号：提交申请时什么也不发（每个地址每天 20 次申请），所以验证码只发给会员和已获批准的申请人，机器人也无法拿陌生人的号码来消耗验证码。所有账号加起来每天最多 100 条短信验证码和 500 封邮件验证码（`FOLLOWAPP_CODE_SMS_DAILY_CAP`、`FOLLOWAPP_CODE_EMAIL_DAILY_CAP`，按中国时间的自然日计；为不存在的账号重置密码不计数）：这就是机器人从许多地址向许多号码发送时最多能造成的花费；达到上限后返回 429 `codes_exhausted`，并在日志里记一条警告。管理控制台的状态行显示当天的数量（达到 80 % 时变红）。
- 黑名单和密码：在管理员黑名单上的手机号或邮箱不能申请，收不到注册验证码，也不能注册（403 `blocked`）；黑名单上的会员会被停用，它的令牌和登录钥匙失效（令牌版本），待确认的订单被拒绝，会员被删除后黑名单条目仍然保留。管理员不给任何会员设置密码：管理员开设的账号没有密码（不能用密码登录），直到它的会员用发到那个手机号或邮箱的验证码注册，以此证明账号属于自己；在黑名单上或已停用的账号不能这样做。
- 日志：uvicorn 会记录每个实时连接的 URL，其中带有令牌（`/ws?token=`）；服务器在它写入 systemd 日志之前把令牌替换成 `…`（`followapp/server/main.py`）。
- `/api/me` 只返回会员可以看到的内容；管理员的备注、地址和推荐关系只在 `/admin/users` 里。
- 所有管理员写操作、登录、登录失败、绑定、被顶替和被拒绝的设备、验证码发送、订单、设置和密钥变更都会连同时间和 IP 记入审计日志（收款码记为 `<image>`，联系方式打码）。
- `/admin/test/code`（最近发送的验证码，供网络测试使用）只存在于把验证码写进日志的服务器上（`FOLLOWAPP_LOG_CODES=1`，测试部署），并且需要管理令牌。

## 服务器上的管理控制台

为了没有终端的管理员，服务器自己在 `/console/` 提供管理控制台（`followapp/server/routes/console.py`、`console.py`），带一个内置账号：`FOLLOWAPP_CONSOLE_USER`（`admin`）和 `FOLLOWAPP_CONSOLE_PASSWORD`（至少 12 个字符；`cloud.sh deploy` 会一次性生成 16 个随机字符，写在 `server-<env>.env` 里）。没有设置密码就没有控制台（404）。

- **同一时间只有一个会话**：新的登录会取代之前的会话，旧会话的浏览器在下一次请求时收到 401 `console_replaced`，并显示「后台于 … 在别处登录」；新的登录会被告知被结束的那个会话来自哪里。会话在 `FOLLOWAPP_CONSOLE_IDLE_HOURS`（12）小时内没有请求时结束，退出登录时也会结束；账户的用户名或密码一换（`make cloud-rotate ROTATE=console`），会话立即结束：会话里保存着用 `FOLLOWAPP_SECRET` 对账户算出的 HMAC，与服务器当前运行的账户比对。它以一个 32 字节随机令牌的 SHA-256 形式保存在数据库的 `meta` 表里：不进入快照和备份，服务重启后仍然保留。
- **Cookie**：`followapp_console`，`HttpOnly`、`Secure`、`SameSite=Strict`、`Path=/admin`。只有同时带有 `X-Followapp-Console` 请求头的请求，这个 cookie 才算数；其他网站的页面既无法添加这个请求头（服务器不响应任何 CORS），也无法让浏览器在它发起的请求里带上这个 cookie（SameSite）。
- **密码错误**：同一 IP 在 15 分钟内输错五次，该 IP 锁定 15 分钟（429 `console_locked`）；每次登录、失败和退出都连同 IP 记入审计日志（操作者为 `console`；失败时记录用户名是否正确，不记录输入的内容）。会话在 `FOLLOWAPP_CONSOLE_IDLE_HOURS` 内没有请求时结束，而且无论多忙，都会在登录 7 天后结束。
- **能做什么**：管理令牌通过 `/admin/*` 能做的一切，但以下除外：快照、恢复、API 密钥（密钥比会话存在得久：被盗的会话不能用来生成密钥；例外有两个：收益分成的只读链接，它们是 `share` 范围的密钥，只能读取那份报表；中间商的密钥，`member` 范围，在中间商的会员面板里生成，只能读取会员能读的内容，中间商不在有效期或不再是中间商时就失效——反正被盗的会话也能把任何会员改成终身中间商）、设置会员的密码（由会员在 App 里设置），以及网络测试的验证码（`auth.root`：只限管理令牌或 admin 范围的密钥）。在测试服务器上，它可以删除网络测试的数据和演示数据（`/admin/test/cleanup`，供端到端测试使用，docs/zh/10_testing.md）。页面的 Content-Security-Policy 只允许服务器自己的脚本，不允许被嵌入框架。
- 它和网页版共用同一个源（`app.dragon-quant0.site`）：如果有脚本被注入网页版，在管理员于该浏览器登录期间，这个脚本就能借用控制台的 cookie 进行操作。网页版不运行任何第三方代码，它自己的 CSP 也只允许它自己的脚本；生产服务器可以给控制台单独一个域名。

## API 密钥

`/admin/keys` 生成下列范围的密钥（管理控制台的「收益分成」标签页生成 `share` 范围的密钥，也就是它的只读链接；中间商的会员面板生成 `member` 范围的密钥，`/admin/users/{id}/keys`）；密钥只显示一次，服务器保存它的 SHA-256（快照里也有）以及它最近一次被使用的时间：

| 范围 | 给谁用 | 能做什么 |
|---|---|---|
| `publish` | 量化系统 | 发布和撤回信号，读取信号、持仓、已读回执、虚拟交割单、股票搜索和行情；不涉及会员的任何信息；不能操作它的策略的暂停开关 |
| `member` | 中间商自己的系统（该用户必须是 `reseller`） | 不需要设备就能使用会员 API（`/api/signals`、`/api/watch`、`/api/positions`、`/api/quotes`、`/ws`），读取生成时选定的资金档位；一个中间商只有一个有效密钥（新的会吊销之前那个）；该用户不再是中间商或被停用后即失效 |
| `share` | 参与收益分成的人（docs/zh/03_payments.md） | 只能调用 `GET /api/share/report`：某个月的收益分成，会员只显示编号和打码的账号 |
| `admin` | 需要全部权限的自动化程序 | 管理令牌能做的一切 |

撤销密钥（`followapp-admin keys revoke ID`，或在网页管理控制台里）从下一次请求起生效。审计日志会写明发布某条信号的是哪个密钥（`key:1 quant`）。

## 存储

- **数据库**是 SQLite（WAL），位于虚拟机云硬盘上的 `/var/lib/followapp/followapp.db`，所在目录只有服务用户 `followapp` 能读取（0700；`UMask=0077`；systemd 单元设置了 `ProtectSystem=strict`、`ProtectHome`、`PrivateTmp`、`NoNewPrivileges`，不授予任何特权能力，只允许 `@system-service` 系统调用，只允许 IPv4 / IPv6 / Unix 套接字，并且触及不到内核、时钟、命名空间和其他进程）。足够几千个会员使用；TencentDB 每月大约 100 元起，在这个规模下增益不大。它保存的内容：会员（手机号或邮箱、姓名、等级、到期日、设备上限、地址、备注）、他们绑定的设备、付款、合作方、信号和回执、会员的自选、最近 12 个月的交割单、API 密钥和审计日志（日常条目，即登录、验证码、设备和控制台登录，保留 180 天；业务条目永久保留）。密钥类数据只存哈希：密码（scrypt）、验证码和登录钥匙（以 `FOLLOWAPP_SECRET` 为密钥的 HMAC-SHA256）、API 密钥（SHA-256）；令牌根本不保存。
- **联系方式加密**（`followapp/server/fields.py`）：会员的手机号、邮箱和地址以及合作方的联系方式，都是以 `FOLLOWAPP_DATA_KEY`（独立的 32 个随机字节，不是令牌密钥）加密的 AES-256-GCM 密文，每个值使用独立的随机数，并以所在的列作为关联数据。登录和唯一性检查使用规范化后的手机号或邮箱的 HMAC-SHA256 索引；验证码按账号的索引保存。审计日志对它们打码（`138****0001`、`w***@example.com`），服务器的日志也一样。管理控制台和会员自己的 `/api/me` 通过 API 拿到解密后的内容。SQLite 开启了 `secure_delete`，所以数据库文件、磁盘上的快照或解密后的备份，它们的副本里都看不到任何联系方式。恢复需要同一个 `FOLLOWAPP_DATA_KEY`，含有明文联系方式的快照也会被拒绝。
- **服务器之外的备份**：服务器自己加密每个快照（先 gzip 再 AES-256-GCM，`FOLLOWAPP_BACKUP_KEY`，一个随机的 32 字节密钥），放进 ap-guangzhou 的私有 COS 存储桶 `followapp-backup-<APPID>`，与服务器不在同一个地域；每次数据变化后上传一次（最多每 `FOLLOWAPP_BACKUP_INTERVAL_SECONDS` 一次），另外每小时上传一次，每个环境一个对象：`backups/<env>/latest.json.gz.enc`（`FOLLOWAPP_ENV`，即 cloud.sh 的 `CLOUD_ENV`；不通过 cloud.sh 运行的服务器为 `backups/latest.json.gz.enc`）。存储桶里只有密文；它开启了版本控制，每次上传时被替换的版本保留 30 天（当前版本永不过期：它是唯一的副本）。服务器的 CAM 用户只能在 `backups/` 下添加对象：被攻陷的服务器既不能读取也不能删除任何版本，它覆盖备份时写入的内容也会让之前的版本再保留 30 天。
- **恢复**：下载备份或它的某个更早版本（COS 控制台的版本列表、`tccli cos`，或者用 `followapp-ops` 密钥），运行 `followapp-admin backup-decrypt FILE > snapshot.json`，然后在一台用同一个 `FOLLOWAPP_SECRET` 启动的新服务器上运行 `followapp-admin restore --snapshot snapshot.json`。
- **要离线保管的密钥**：`deploy/cloud/local/backup.key`（没有它就读不了任何备份）、`server-<env>.env`（`FOLLOWAPP_SECRET`、管理令牌、`FOLLOWAPP_DATA_KEY`（没有它就读不了任何联系方式）、`FOLLOWAPP_VAPID_KEY`、管理控制台的密码）、`make cloud-key` 生成的发布密钥（`<name>-<env>.key`）、`android-release.jks` 和 `android-release.env`（没有它们，任何 APK 都无法覆盖更新已安装的 App）、`harmony-release.p12` 以及 `.env`、`.cer` 和 `.p7b`。它们只存放在构建机上被 git 忽略的 `deploy/cloud/local/` 里（权限 600）；`make local-backup` 把整个文件夹打包成一个带密码的 7z，存到 U 盘或第二块硬盘上。其中的 CAM / RAM 密钥和虚拟机状态可以重新生成；这个文件夹和它的 7z 丢失后哪些能恢复、哪些不能（Android 签名密钥），见 docs/zh/04_cloud.md › 关停、备份和密钥。
- **管理控制台的镜像**（操盘手电脑上的 `~/.followapp/backup/`）保存的是未加密的快照：密码哈希、设备、付款、订单和信号都是明文，联系方式则以 `FOLLOWAPP_DATA_KEY` 加密封存。那台电脑及其磁盘要保持加密。

## 服务器的密钥

- **存在哪里**：`/etc/followapp.secrets`（root，0600）保存令牌密钥、`FOLLOWAPP_DATA_KEY`、管理令牌、管理控制台的密码、VAPID 密钥、备份密钥，以及 CAM、RAM 和 JPush 的密钥；`/etc/followapp.env`（root，0600）保存其他设置。`cloud.sh deploy` 按名称把它们分开（SECRET、`_KEY`、TOKEN、PASSWORD）。systemd 把密钥文件作为凭据交给服务（`LoadCredential=secrets:/etc/followapp.secrets`）：服务器从 `$CREDENTIALS_DIRECTORY` 读取它（`followapp/server/config.py`），所以这些密钥不在它的环境变量里，否则它的其他进程和任何子进程都能读到它们（`/proc/<pid>/environ`）。没有凭据时（本地运行），只看环境变量。
- **谁能读取**：虚拟机上的 root，以及服务本身。服务以无特权用户 `followapp` 的身份运行，受上文 systemd 加固措施的限制；安全组只开放 80 和 443，没有 SSH，服务器在 Caddy 后面监听 127.0.0.1。root 权限经由 TAT 获得，也就是经由腾讯云账号：谁能登录这个账号，或者持有构建机上的 tccli 密钥，谁就能在虚拟机上执行命令。以 root 运行的进程，或者被攻破的服务器本身，无论密钥放在哪里都能读到（服务器必须拿到它们才能工作）；把它们分散到多个文件或放进 KMS 也改变不了这一点，所以要保护的是这个账号（docs/zh/06_account-security.md）。TAT 会把每条命令的内容和输出的末尾留在该账号的调用历史里，能读这份历史的人都看得到，而明文的标准输入就是放在命令里传送的。所以经 TAT 时，`cloud.sh` 的每条命令都是封装后发送的（`kario_tcloud.xfer`，经由带 `CLOUD_XFER_BUCKET` 的 `kario_tcloud.remote`）：它的标准输入（每次部署时的密钥文件，恢复时的解密备份）和标准输出（服务器生成的发布密钥，网络测试从日志里读的验证码）都为对端加密，用的是每次新生成的 AES-256 密钥，再用对端的 RSA 公钥包起来；虚拟机的密钥在虚拟机上生成，从不离开它，这台电脑的是 `local/xfer/local.pem`。一条命令装不下的内容经环境自己的中转桶（`followapp-xfer-<env>-<APPID>`：私有，每个对象读取后即删除，规则在一天后删掉剩下的）用预签名地址传送，一个地址只能打开一个对象一小时。这样调用历史里只有脚本（脚本和它的参数里从不放密钥）、封装后的数据和这些地址。没有 `CLOUD_XFER_BUCKET` 时，`cloud.sh` 宁可拒绝走 TAT，也不明文发送任何东西。
- **泄露后能做什么**：令牌密钥、管理令牌和管理控制台的密码：冒充任何会员或管理员；数据密钥：读取联系方式（同一个攻击者也能从数据库里读到它们）；JPush Master Secret 和 VAPID 密钥：向会员发送通知；CAM 和 RAM 密钥：以该账号付费发送邮件和短信，并往备份存储桶里添加对象（不能读取或删除对象）。账号自己的密钥、Android 签名密钥和 HarmonyOS 证书从不放在服务器上。
- **轮换**：`make cloud-rotate`（管理令牌和管理控制台的密码；加上 `ROTATE="admin console secret"` 还会轮换令牌密钥，这会让所有会员退出登录，并让指纹登录失效），立即部署。数据密钥和 VAPID 密钥不能这样轮换（已存储的联系方式和浏览器的订阅依赖它们）。云密钥、短信密钥和 JPush Master Secret：见 docs/zh/06_account-security.md。

## 来自互联网的攻击

地址公开以后，服务器会被扫描，也可能被流量攻击。保护它的有（2026-12-21 核实）：

- **腾讯云，免费且默认开启**：DDoS 基础防护清洗网络层的流量攻击（SYN、UDP 等），云服务器最高 2 Gbps，香港也一样；超过后腾讯云会把这个地址封堵 2 小时（最长 24 小时）。它挡不住大量普通 HTTPS 请求的攻击（CC）。主机安全基础版（镜像里运行的云镜代理）报告异常登录和 SSH 暴力破解，并推送紧急漏洞；自动阻断要付费版（每月 80 元）。
- **服务器**：对互联网开放的只有 80 和 443（Caddy）；应用的 8800 端口和 Caddy 的管理端口只监听本机。SSH 只认密钥：每次部署都会写入 `/etc/ssh/sshd_config.d/00-followapp.conf`（不允许密码，root 只能用密钥），因为镜像默认允许密码登录，之前一周里已有机器人试了 81 次；`transport = "tat"` 时安全组根本不需要开 22 端口（构建机用 TAT），所以它是关着的：需要上去看看时，`make cloud-ssh-open` 只放行这台电脑的地址，`make cloud-ssh` 用密钥登录，`make cloud-ssh-close` 再关上。Ubuntu 的自动安全更新已开启；服务运行在 systemd 的沙箱里（见上文）。
- **应用**：登录失败 5 次锁定，后台登录按地址锁定；验证码有冷却时间，并按账号、地址、每天设上限；试用申请每个地址每天 20 次；不接受跨域请求；请求体最大 10 MB；90 秒没有消息的 WebSocket 会被关闭。没有的是按地址的总请求上限：会员通过运营商的 NAT 共用地址，加了先误伤他们。客户端的地址只经前端代理得到：服务器只认那个代理给的 `X-Forwarded-For`（`--forwarded-allow-ips`：同一台机器上的 Caddy 是 127.0.0.1，主机的 k3s Traefik 后面是 pod 网段，见 docs/zh/04_cloud.md），别人带的这个头一律不认。
- **真遇到攻击时**（或者大范围推广之前）：在服务器前面加 EdgeOne（免费版是限量内测，个人版每月 29.9 元），能自适应限制 CC 攻击、提供基础 WAF、按地址或地区封禁，还能隐藏服务器的地址（安全组随后只放行 EdgeOne 的地址段）。它的边缘节点用自己的证书：App 固定信任 Let's Encrypt 的根证书，所以要么让边缘节点使用 Let's Encrypt 证书，要么先发布一个带新固定值的版本。DDoS 高防每月数千元起。

## 云凭据

构建机上的 tccli 使用账号自己的密钥；本仓库里没有任何代码读取它，也没有任何服务器拿到它。服务器拿到的是 CAM 用户 `followapp-server` 的密钥（不能登录控制台）：对 `backups/*` 的 `cos:PutObject`、`ses:SendEmail`、`sms:SendSms`。负责人的工具使用 `followapp-ops`：存储桶的版本控制和生命周期、列出和读取备份，不能删除。`deploy/cloud/infra.py storage up` 会创建这两个用户（docs/zh/04_cloud.md）。短信验证码通过阿里云发送，使用 RAM 用户 `followapp-sms` 的密钥（不能登录控制台），它唯一的权限是 `dypns:SendSmsVerifyCode`；构建机上的 aliyun 命令行工具以负责人的身份登录，`infra.py sms up` 负责创建这个用户。

## 尚未完成

- 运营人员账号：本地网页管理控制台使用唯一的管理令牌（存在操盘手的电脑上，从不进入浏览器），服务器上的管理控制台使用一个内置账号；没有每人一个的账号，没有第二因素认证，也不能在控制台里修改密码（由负责人修改 `FOLLOWAPP_CONSOLE_PASSWORD` 并部署）。
- 设备认证（Play Integrity、App Attest、HarmonyOS Device Certification），以及用手机密钥库中的密钥给请求签名。
- 发送验证码之前的人机验证（图形验证码）：每日上限限制了机器人能造成的花费，但一旦达到上限，直到第二天谁也收不到验证码。阿里云和腾讯云的人机验证都是付费服务。
