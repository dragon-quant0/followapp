# 10. 跟仓信号 App（MVP，尚未在真机上验证）

英文原文：[../02_follow_app.md](../02_follow_app.md)，两份一起更新，以英文为准。

> 代码：本仓库（2026-12-08 从 `quant/app/` 迁来；章节编号保持不变）。
> 状态：服务器、管理控制台、账户、套餐和订单以及备份都有测试覆盖（`tests/`，208 个测试），并通过了针对真实服务器的网络测试（docs/zh/04_cloud.md）；管理控制台和网页版 App 有在浏览器里运行的端到端测试（`e2e/`，19 个测试，docs/zh/10_testing.md）；手机 App 通过了类型检查，核心逻辑有单元测试（19 个测试），并由 CI 为三个系统构建（签名的安卓 APK、iOS 模拟器构建、未签名的鸿蒙 HAP；docs/zh/09_ci.md）。主人在自己的手机上使用安卓 APK；JPush、iPhone 和鸿蒙手机都还没有试过。微信小程序已于 2026-12-08 删除（§10.11，docs/zh/11_delivery.md）。

## 目录

- [10.1 目的与合规](#101-purpose-and-compliance)
- [10.2 架构](#102-architecture)
- [10.3 会员](#103-membership)
- [10.4 信号](#104-signals)
- [10.5 送达：WebSocket 与 JPush](#105-delivery-websocket-and-jpush)
- [10.6 API](#106-api)
- [10.7 最低成本的备份](#107-backup-at-minimum-cost)
- [10.8 构建、部署与发布（`app/Makefile`）](#108-build-deploy-and-release-appmakefile)
- [10.9 管理控制台](#109-admin-console)
- [10.10 手机 App](#1010-mobile-app)
- [10.11 微信小程序（已删除）](#1011-wechat-mini-program)
- [10.12 由策略代码自动发布](#1012-automation-from-strategy-code)
- [10.13 局限与下一步](#1013-limitations-and-next-steps)

---

<a id="101-purpose-and-compliance"></a>
## 10.1 目的与合规

这个 App 告诉付费会员：哪些股票进入了监控池，什么时候跟仓（建仓 / 加仓），什么时候出仓（减仓 / 清仓），以及每次出仓的结果。目前由管理员录入信号；以后由策略代码通过同一套 API 发布。

**合规**：在中国大陆，有偿提供个股买卖建议属于证券投资咨询业务，需要证监会颁发的牌照。运营这项服务是主人的责任；App 显示“不构成投资建议”的免责声明，但免责声明不能代替牌照。

**合规风险：证监会关于荐股软件的规定。** 证监会《关于加强对利用"荐股软件"从事证券投资咨询业务监管的暂行规定》（证监会公告〔2012〕40 号，自 2013-01-01 起施行）规定：

- 以直接或间接获取经济利益为目的，销售或提供向投资者给出**具体证券买卖时机建议**的软件，**属于证券投资咨询业务，需要取得证监会的牌照**（证券投资咨询业务资格）。
- 没有牌照而从事这项业务的，会被查处；构成犯罪的，依法追究**刑事责任**（实践中的罪名是非法经营罪）。
- 同一规定还禁止**夸大宣传和承诺收益**，并要求**服务费进入公司的账户**。

对照本项目目前的实现，这意味着：

| 规定 | 本项目 | 风险 |
|---|---|---|
| 有偿提供具体证券的买卖时机 | 跟仓 / 加仓 / 减仓 / 清仓信号，带有股票、仓位和价格，只发给付费会员（§10.3、§10.4） | 核心功能正是规定所描述的；没有持牌公司而收费运营，就是无牌从事咨询业务 |
| 运营方持有牌照 | 没有：运营者是操盘手个人，没有公司，也没有牌照 | 被查处、罚款、没收所得；情节严重的追究刑事责任 |
| 服务费进入公司的账户 | 会员通过个人收款码或个人经营收款码直接付款给操盘手（docs/zh/03_payments.md） | 即使有牌照也不允许；收款流程必须改为公司账户 |
| 不得夸大宣传，不得承诺收益 | App 向会员显示信号的模拟收益（交割单、自选、出仓结果，§10.4）；套餐和联系方式由操盘手设置 | 把这些数字用于推广，或者使用任何承诺或暗示收益的措辞，都属于禁止之列；这些数字是按信号价格计算的模拟结果，App 里也是这样标注的 |

免责声明、私下的分发渠道（docs/zh/08_distribution.md）和转账付款都改变不了上述任何一点。在会员为信号付费之前，主人需要和律师一起解决牌照问题：要么通过持牌咨询机构运营，或者自己成为持牌咨询机构；要么不再有偿提供任何属于买卖时机建议的内容。

<a id="102-architecture"></a>
## 10.2 架构

```mermaid
flowchart LR
    admin["管理控制台（PC）\n网页界面 + 命令行 + Python API"]
    mirror[("本地备份镜像\nlatest.json + history")]
    server["followapp 服务器\nFastAPI + SQLite"]
    jpush["JPush\n（APNs + 安卓厂商通道）"]
    phone["手机 App\nReact Native + Expo"]
    admin -- "HTTPS，管理员令牌" --> server
    admin -- "每次写入后拉取快照" --> mirror
    server -- "WebSocket（App 打开时）" --> phone
    server -- "REST v3 推送" --> jpush -- "系统通知（App 关闭时）" --> phone
    phone -- "HTTPS，与设备绑定的令牌" --> server
```

| 组件 | 代码 | 运行在 |
|---|---|---|
| 服务器 | `followapp/server/`（`followapp-server`）：`api.py` 把 `routes/` 里每个功能一个的路由模块（账户、信号、自选、月度账单、管理端的会员 / 密钥 / 合作方、发布、备份）组装起来，它们建立在 `context.py`、`auth.py` 和 `store.py` 之上 | 一台通过 HTTPS 访问的小型 VPS |
| 管理控制台 | `followapp/admin/`（`followapp-admin`） | 主人的电脑 |
| 领域规则 | `followapp/memberships.py`、`followapp/positions.py`、`followapp/statements.py`（不做 I/O） | 共用 |
| 传输格式 | `followapp/schemas.py`，在 `mobile/src/core/types.ts` 中有对应的副本 | |
| 手机 App | `mobile/` | 安卓 / iOS / 鸿蒙 |

<a id="103-membership"></a>
## 10.3 会员

会员等级（`followapp/memberships.py`）。操盘手（即管理员）在管理控制台或通过 API 设置每个会员的等级、到期日（`paid_until`）和设备上限；等级对应的套餐只提供默认值。每个等级的价格、期限和设备上限、会员能否购买、尝鲜期的长度以及付款说明，都在运行时于管理控制台中设置，而不是写在代码里（docs/zh/03_payments.md）；设置之前的默认值如下：

| 等级（`tier`） | 名称 | 是否到期 | 设备数（默认） | 管理员开通时的默认期限 |
|---|---|---|---|---|
| `trial` | 尝鲜用户 | 是 | 1 | 在 App 里注册得到的期限：管理控制台中的尝鲜天数（`FOLLOWAPP_TRIAL_DAYS`，设置之前为 30） |
| `mid` | 中端用户 | 是 | 1 | 3 个月 |
| `high` | 高端用户 | 是 | 1 | 12 个月 |
| `vip` | 尊享用户 | 是 | 1 | 12 个月 |
| `vvip` | 至尊用户 | 永不 | 1 | 终身 |
| `reseller` | 中间商 | 是 | 不限（0） | 12 个月 |

- **账户**：一个手机号或一个邮箱（或两者都有），加一个密码。尝鲜不是对所有人开放的（`FOLLOWAPP_TRIAL_APPROVAL`，默认开启）：访客在 App 里提交申请（申请试用：填写将用来注册的手机号或邮箱、名称和备注），管理员在管理控制台里批准或拒绝（「会员 › 试用申请」），只有获批的账号才能收到注册验证码；之后会员在 App 里用这个验证码注册（邮件通过腾讯云 SES 发送，短信通过阿里云的短信认证发送），得到一段与这部手机绑定、为期 `trial_days`（30）天的尝鲜期；每台设备只能尝鲜一次。提交申请时不发送任何东西，所以没人能把验证码浪费在没有获批的号码上。尝鲜结束后，会员在 App 里购买套餐：直接付款给操盘手并提交订单，由操盘手在管理控制台确认（docs/zh/03_payments.md）。管理员也可以直接开通账户，手动设置等级、到期日和设备上限；这样的账户在会员自己设置密码之前没有密码：会员在 App 里点「已通过审核？注册」，填写手机号或邮箱和验证码，就设置了密码，会员资格保持管理员设置的样子（没有尝鲜，也不需要申请）；在此之前也可以用验证码登录。同一个账户的手机号和邮箱属于同一个会员：设置密码后，用其中任何一个注册都会提示账户已存在，用任何一个都能登录。管理员可以把手机号或邮箱加入黑名单（如果是会员的：两者都加入，会员被停用并退出登录，待确认的订单被拒绝）：之后它不能再申请、获取注册验证码或注册，会员被删除后也一样。删除会员会删除账户、它的设备及其尝鲜标记（这部手机可以重新申请），以及它的手机号和邮箱提交的申请；它的付款保留在营收报表里。会员可以用密码登录，也可以用发到手机或邮箱的验证码登录（验证码登录）；通过验证码重置密码会让该账户在所有设备上退出登录。
- **资金档位（资金规模，`followapp/bands.py`）**：跟随一条信号的资金必须足够小，才不会影响市场，所以每个会员都要申报自己用来跟仓的账户规模：默认为 50万以下 / 50–200万 / 200–500万 / 500万以上（`bands`；管理员可以在「套餐与收款」里改名、增加档位，并设置每个档位的名额以及新会员能否选择它）。资金档位由会员选择、管理员确认：会员在提交申请时选择（必填；关闭尝鲜审批时在注册时选择），批准申请即确认档位（选错了就拒绝，申请人重新申请）；档位显示在 App 的账户页上；要调整档位，会员在 App 里申请换到另一个档位（`band_request`），由管理员在「会员」标签页里批准或拒绝。只有管理员自己开通的账户才由管理员选择档位。**每个资金档位是一个独立的组合**：一条信号只属于一个档位，仓位、监控池、月度账单、自选和图表标记都按档位区分；会员只能看到、也只会收到自己档位的信号。仓位是占账户的比例，两个档位的信号加在一起，持有的可能超过整个账户：这就是每个会员只能属于一个档位的原因。管理控制台为当前操作的档位发布信号，如果勾选了，也同时发给更小的档位：一个档位的资金能承接的，更小的账户也能承接，反过来则不行（每个档位各一条信号，发布前都先对照各自的仓位检查，只要有一个档位拒绝就全部不发布）；量化策略只发布到它的代码指定的那一个档位（聚宽客户端里的 `band=`；只有在原档位不再持有任何仓位后才能换档位）。一个档位的名额（`capacity`，0 表示不限）计算的是该档位在有效期内的会员，加上已批准但尚未注册的申请；档位满额后不再接收新会员（批准、注册、调整档位：409 `band_full`），但已有会员仍然可以续费。引入资金档位之前已有的数据（会员、信号、月度账单、策略）都归默认档位。
- **收信号资格**：`status == active`，并且（是 `vvip` 或 `paid_until >= today`，按 Asia/Shanghai 时区），或者有一笔在管理控制台的「订单确认时限」之内提交的待确认订单（默认 24 小时；最近 30 天内有订单被拒绝或取消的不适用）。已到期或被暂停的会员可以登录并查看自己的状态，但收不到信号。
- **每个等级的名额**：市场能容纳的跟仓资金有限，所以每个套餐都有名额（`plans.capacity`；0 表示不限），例如最多 20 个 `vip` 会员和 5 个 `vvip` 会员。一个等级的付费会员（非尝鲜、有收信号资格）和新买家对它的待确认订单占用它的名额；等级满额后，App 把这个套餐标为「已满额」，对它的新订单会被拒绝（`sold_out`）；该等级自己的会员始终可以续费，其他等级的名额也不受影响。
- **期限和付款**：开通会员资格时记一笔付款（`trial` / `subscription` / `lifetime`）；到期日由 `months` 或 `paid_until` 决定（否则按套餐的月数）；`renew` 从今天和当前到期日中较晚的那天起延长，并记一笔 `renewal` 付款；确认一笔订单时，按订单的套餐做同样的处理（换成另一个等级则从今天起算）。改为 `vvip` 会让会员资格变为终身；从 `vvip` 改出时必须明确给出 `paid_until`。
- **一个会员一部手机，可追溯**：一个账户最多绑定 `device_limit` 台设备（默认 1；0 表示不限，这是中间商的默认值）。设备数已达上限时在新设备上登录，会解绑最久没有使用的那台，次数最多为管理控制台里的「每 30 天换机次数」（默认 3；0 表示从不自动解绑），超过之后登录会被拒绝，直到管理员解绑；解绑会让那台设备立即退出登录（令牌与设备绑定），并停止对它的推送、作废它的指纹登录钥匙。调低上限时保留最近使用的设备；把会员从 `reseller` 改为其他等级时，上限恢复为 1。每次管理员操作、登录、登录失败、注册、发送验证码、设备绑定、被顶替和被拒绝的设备，以及每笔订单，都会连同时间和 IP 写入审计记录。
- **中间商**转售信号：不限设备数，并有一把会员 API 密钥供他们自己的系统使用，读取生成时勾选的资金档位，一个中间商只有一个有效密钥（不需要设备即可访问 `/api/*` 和 `/ws`，docs/zh/05_security.md）；后台生成密钥时同时保存给中间商的接入说明（docs/zh/07_reseller-api.md）。
- **上门服务**：会员资料里记有地址和上门安装的日期（`onboarded_on`）。
- **合作方**：老客户（必须已经是会员）、团队和平台，各自单独谈定佣金比例。会员资料记录推荐人；合作方报表汇总一段时间内被推荐会员的付款以及应付的佣金。

<a id="104-signals"></a>
## 10.4 信号

| 类别 | 操作 | 内容 |
|---|---|---|
| 监控票 | `watch` | 多只股票作为一批发布；每只在 `days` 个交易日后的 15:00 到期（`followapp/trading_days.py`：不含周末和交易所假日；周五发布、为期 1 天的会持续到周一的交易时段结束），并自动从监控池中消失；之后对同一只股票发布的跟仓票会把它标记为已跟仓 |
| 跟仓票 | `follow`、`add` | 目标仓位（占账户的 %）和建仓价 |
| 出仓票 | `reduce`、`clear` | 出仓价；服务器补上平均建仓价、涨跌幅（%）和持有天数 |

**少打字。** 选股票可以用代码（`600519`、`sh600519`、`600519.SH` 都会变成 `600519.XSHG`）、拼音首字母（`gzmt`）或名称，就像券商 App 的搜索框一样。价格和名称可以不填：服务器在发布时用实时行情补上（跟仓 / 加仓：建仓价；减仓 / 清仓：出仓价；监控：股票进入监控池时的价格）。没有行情时（数据源故障、代码不认识），交易信号会被拒绝，并提示“请填写价格”；监控项则不带价格发布。同一档位里同一只股票的信号逐条检查、逐条保存（每个档位和股票代码一把锁），所以管理控制台和量化系统在同一时刻发布，也不会都建仓。

**行情数据。** `followapp/server/market.py` 使用腾讯的公开网页接口：查找股票用 `smartbox.gtimg.cn`，行情用 `qt.gtimg.cn`。它们免费，不需要密钥，但不是官方 API，可能不经通知就改变或限流；任何失败都降级为“无报价”，绝不会妨碍发布手动填写的价格。行情缓存 `FOLLOWAPP_QUOTE_TTL_SECONDS`（10 秒），所以无论多少部手机轮询，每个周期只向上游请求一次。查找接口不收录北京证券交易所的股票；完整的北交所代码（`920019`）仍能通过它的行情找到。`FOLLOWAPP_QUOTES=0` 关闭行情数据。

服务器按股票重放每个档位中未撤回的跟仓 / 加仓 / 减仓 / 清仓信号，重建该档位当前的仓位（加仓会更新平均建仓价）。与仓位不符的信号会被拒绝：对已持有的股票跟仓、加仓却没有提高仓位、减仓却没有降低仓位、对未持有的股票出仓、跟仓或加仓后该档位的仓位合计会超过账户的 100 %（409 `over_100`），以及策略对不是自己建立的仓位加仓、减仓或清仓（操盘手的或另一个策略的：409 `not_its_position`）。减仓带的是这一笔自身的涨跌幅；清仓带的是整笔交易的涨跌幅：每次出仓的盈亏之和，占这笔交易最大仓位的比例（跟仓 30 % @10，减到 10 % @15，清仓 @9：+30 %）。会员在 App 里看到这些当前仓位显示为「跟仓中」（这是操盘手的仓位，不是会员自己的账户）。`client_id` 让发布具有幂等性（管理控制台每发一条信号和每份监控清单都带一个，失败后重发时保持不变）；撤回的信号会通知会员，并且不再计入仓位。只能撤回一只股票最新的那条信号（撤回更早的会让之后的信号失效：409 `later_tickets`），而且只能撤回一次（409 `already_retracted`）；发布密钥能撤回策略的信号，不能撤回操盘手的。

**自选（`followapp/picks.py`）。** 会员把监控项和交易（以交易的跟仓票为准）加入自选，并填上自己投入的账户比例（加入自选时询问；不填为 30 %，`DEFAULT_PICK_POSITION`），用来比较自己实际跟了的部分与全部交易的收益：监控项从进入监控池时的价格算起，未平的交易对比平均建仓价，已平的交易取其结果；自选的仓位加权平均值和全部交易的平均值并排显示。同一时间最多四个处于活跃状态（`MAX_ACTIVE_PICKS`：监控池里的监控项和未平的交易）；本月平掉的交易留在自选里，但不计入这四个；已到期的监控项、已撤回的信号和本月之前平掉的交易会自动离开自选（历史记录保存在月度账单里）。这是按信号价格做的模拟，没有连接任何券商账户。自选按会员保存在服务器上（`picks`，带 `position_pct`），由 `/api/quotes` 提供行情，并包含在快照中。App 里这些数字的副本在 `mobile/src/core/constants.ts`。

**虚拟月度账单（交割单，`followapp/statements.py`）。** 每个资金档位一份，根据该档位的信号生成；会员看到的是自己档位的账单。它计算的是在一个自然月里跟随每一条信号能赚多少：每只股票按信号的仓位比例持有，按信号的价格买卖，月底仍持有的按当月最后一个收盘价估值；手续费、滑点和闲置资金都不计。一只股票的贡献是在它的各条信号之间逐段计算的权重乘以价格变化，从上个月的收盘估值开始；当月收益就是所有贡献之和。服务器在一个月结束后立即生成该月的账单（`statement_job.py`：每月 1 日北京时间零点刚过），持仓按当月最后一个交易日的收盘价估值，收盘价取自日 K 线（没有 K 线的股票按实时报价）；如果有持仓没有收盘价（当时没有行情数据：`stale`），就在 7 天内每 10 分钟重新生成一次。管理控制台的「报表」标签页列出每个档位的月度账单，其中缺收盘价的持仓也会列出，并有「重新生成」按钮。服务器保留最近 12 个月的账单，并按实时价格显示本月到目前为止的情况。每份账单列出成交、当月平掉的交易、月底仍在跟的持仓及其收盘价，以及每只股票的贡献。

<a id="105-delivery-websocket-and-jpush"></a>
## 10.5 送达：WebSocket 与 JPush

- **WebSocket** 只在 App 打开并处于前台时才能送达。手机一锁屏或 App 一转入后台，iOS 和安卓就会把它挂起并关闭它的连接，所以只靠 WebSocket，会漏掉 App 不在屏幕上时发出的每一条信号。
- App 关闭时的**系统通知**（锁屏、通知栏、声音）只能通过操作系统的推送服务送达：iOS 上是 APNs；在中国大陆的安卓手机上，由于无法使用 Google FCM，是各厂商自己的推送服务（华为、荣耀、小米、OPPO、vivo、魅族）。
- **JPush（极光推送）**是一个聚合服务：服务器发一个请求，JPush 把它转给 APNs 和各厂商通道。另一种做法是直接集成每个厂商的 SDK 和 APNs。所以手机的通知服务收到的正是 JPush 送来的消息；App 打开时的应用内提醒则来自 WebSocket。
- **依赖的条件**：安卓厂商通道（有些需要企业账号并在应用商店上架）、厂商的消息分类（信号按系统消息发送，`classification: 1`；运营消息每天只能发几条）、JPush 的套餐（免费版每次推送最多 30% 走厂商通道），以及 iPhone 所需的 Apple Developer Program。详情，以及为什么小程序和浏览器插件无法送达密集的信号，见 docs/zh/11_delivery.md。JPush 的替代品：个推（Getui）、友盟 U-Push（Umeng U-Push）。
- **推给谁**：一条信号经 WebSocket 发给有收信号资格的会员所有打开着的 App，并经 JPush（网页版 App 则用 Web Push）发给他们其他已绑定的设备：服务器推送给那些已绑定、且 App 在最近 60 秒内没有动静的设备的 JPush registration id（App 在屏幕上时每 25 秒 ping 一次，`followapp/server/hub.py`）。所以正在屏幕上的手机不会收到重复通知，未绑定的手机则什么也收不到。
- **额度和频率限制**：在 JPush 免费版上，按 registration id 推送没有固定额度（每天 200 万条，由账号下所有应用共用），但有一个共用的、随负载变化的频率限制；超过时 JPush 返回 429（错误码 2002）。服务器等到 JPush 给出的重置时间后重试（最多两次），管理控制台的顶部会显示最近一次错误、发生时间以及本分钟还剩多少额度（`/admin/overview` `push`）。
- 没有 JPush 凭据时，服务器直接跳过推送这一步，App 只靠 WebSocket 工作。

**关机的手机。** 每次推送都带有效期（`time_to_live`）：在此之前 JPush 为离线设备保留这条推送，过期后丢弃。跟仓 / 出仓 / 撤回通知的有效期为 `FOLLOWAPP_PUSH_TTL_TRADE_SECONDS`（默认 6 小时，大约一个交易日），监控通知直到这批监控到期为止，最长一天。厂商通道在此之上还有自己的限制，而 APNs 对离线的 iPhone 每个 App 只保留最新的一条通知。每条通知的文字都以发布时间结尾，例如 `（11-05 10:02 发布）`，所以晚到的通知一眼就能认出来。

通知只是提醒，以服务器上的记录为准。一个长时间离线的会员打开 App 时：

1. 已过期的通知永远不会到达；仍在有效期内的通知可能在手机重新联网时出现，每条都带着发布时间。
2. App 加载最新的 500 条信号、当前仓位和会员自选的交易的全部信号（无论多久以前，`with_open`），以及当前仓位（每次 WebSocket 重连后也会这样做），并把比上次看到的信号更新的标为未读；不会丢失任何信号。
3. 已过期的监控项已经从监控池中消失；期间发生的出仓会显示结果。
4. 登录令牌的有效期为 `FOLLOWAPP_TOKEN_TTL_DAYS`（30 天）。过期后，会员在同一台仍然绑定的设备上重新登录；每个请求都会检查会员资格是否到期。

<a id="106-api"></a>
## 10.6 API

| 接口 | 调用方 | 用途 |
|---|---|---|
| `GET /api/config` | App（无需登录） | 哪些注册渠道可用、尝鲜天数、操盘手的联系方式、网页版 App 通知所用的 VAPID 公钥 |
| `POST /api/applications` | App（无需登录） | 尝鲜申请：账号、名称、备注；不发送任何东西（返回 202 和它的 `status`；409 `account_exists`；429 `too_many_applications`，每个 IP 地址每天 20 次；被拒绝后可以重新申请） |
| `GET /admin/applications?status=`, `PATCH /admin/applications/{id}` | 管理员 | 申请列表；`{"status": "approved"}` 或 `rejected`（已注册的返回 409） |
| `POST /api/codes` | App（无需登录） | 向邮箱或中国大陆手机号发送用于 `register`、`reset` 或 `login` 的验证码（`login`：没有账户时返回 404 `account_not_found`；开启尝鲜审批时的 `register`：在该账号的申请获批之前返回 403 `application_needed` / `application_pending` / `application_rejected`）（409 `account_exists`；429 `too_soon` 带 `retry_after`、`daily_limit`、`codes_exhausted`；403 `channel_disabled`；为不存在的账户申请重置时，回应相同，但什么也不发送） |
| `POST /api/register` | App（无需登录） | 账号 + 验证码 + 密码 + 设备 → 一个与该设备绑定的尝鲜账户及其令牌，或者为管理员开通而没有密码的账户设置密码（400 `code_invalid` / `code_expired`，403 `blocked`，409 `trial_used` / `account_exists`） |
| `POST /api/login/code` | App（无需登录） | 账号 + 登录验证码 + 设备 → 令牌，代替密码；设备的绑定方式与密码登录相同 |
| `PUT /api/login-key`, `DELETE /api/login-key` | App | 这台设备的登录钥匙（指纹登录），只显示一次；新的替换旧的；删除即作废 |
| `POST /api/login/key` | App（无需登录） | 账号 + 登录钥匙 + 设备 → 令牌；只能在生成钥匙的那台设备上、且该设备仍然绑定时使用（401 `login_key_invalid`；失败次数计入账户锁定） |
| `POST /api/password/reset` | App（无需登录） | 账号 + 验证码 + 新密码；所有设备都退出登录 |
| `POST /api/login` | App | 手机号或邮箱 + 密码 + 设备 id → 令牌（新设备在已达上限时顶替最久没有使用的那台；没有剩余换机次数时返回 409 `device_limit`；失败 5 次锁定账户 15 分钟） |
| `GET /api/me` | App、会员密钥 | 会员的账户、等级和收信号资格（不含管理员备注）；`bands`：读取的资金档位（中间商的密钥：生成时选定的那些） |
| `GET /api/signals?since_id=&limit=&with_open=` | 有收信号资格的 App | 最新的信号（最多 500 条）；`with_open=true` 时还包括当前仓位和会员自选的交易的全部信号 |
| `GET /api/watch` | 有收信号资格的 App | 当前的监控池 |
| `GET /api/positions` | 有收信号资格的 App | 当前的跟仓仓位，每个都带有建仓那条跟仓票的 `strategy`（手动发布的为 ""） |
| `GET /api/quotes` | 有收信号资格的 App | 当前监控池、当前仓位和会员自选的实时行情（不提供其他股票） |
| `GET /api/picks`, `PUT /api/picks/{signal_id}`, `DELETE /api/picks/{signal_id}` | 有收信号资格的 App | 会员的自选，带 `position_pct` 和 `state`（`active` / `kept`）；`PUT` 带 `{"position_pct": 15}`（不填为 30）表示加入自选或修改仓位；只能是监控池里的监控项或未平交易的跟仓票（422 `not_pickable`），最多四个活跃（409 `too_many_picks`）；已经消失的在列出时删除 |
| `GET /api/statements`, `GET /api/statements/current`, `GET /api/statements/{YYYY-MM}` | 有收信号资格的 App、会员密钥 | 已保存的月份（最近 12 个）、本月到目前为止、某一个月；`?band=` 中间商密钥的档位之一（否则 404；默认第一个） |
| `POST /api/signals/{id}/ack` | 有收信号资格的 App | “我已看到”的已读回执 |
| `POST /api/logout` | App | 会员在这台设备上退出登录：不再向它发送 JPush 或 Web Push；绑定保留 |
| `POST /api/devices` | App | 登记这台设备的 JPush registration id：在设备保持绑定且 App 不在屏幕上时，服务器向它推送；返回别名 `u<id>` |
| `GET /api/plans` | App（到期后也可以） | 在售的套餐，每个都带剩余名额以及对这个会员是否已满额；付款方式、收款码、联系方式、订单确认时限 |
| `GET /api/kline?code=` | 有收信号资格的 App | 一只股票的日 K 线（腾讯，前复权，最近 120 根）和它的信号日期；只限信号中出现过的股票（404 `not_a_ticket_stock`） |
| `GET /api/orders`, `POST /api/orders`, `DELETE /api/orders/{id}` | App（到期后也可以） | 会员的订单；付款后提交一笔（422 `not_for_sale`，409 `pending_order`）；取消待确认的订单 |
| `PUT /api/web-push`, `DELETE /api/web-push` | 网页版 App | 这个浏览器的 Web Push 订阅（来自 PushManager 的端点和密钥，以及页面的来源）；只接受推送服务的端点（422 `not_a_push_service`） |
| `WS /ws?token=` | 有收信号资格的 App、会员密钥 | `hello`、`signal`、`signals`（监控批次）、`retract`、`denied`、`pong`；客户端发送 `ping`（App 每 25 秒一次）：90 秒没有消息，服务器就关闭连接（4408） |
| `/admin/users`, `/admin/users/{id}`, `/admin/users/{id}/renew`, `/admin/users/{id}/devices` | 管理员 | 会员（等级、到期日、设备上限、手机号、邮箱；`expired`、`blocked`、`password_set`）、续费、设备绑定；`DELETE /admin/users/{id}` 删除会员（付款和已处理的订单保留） |
| `GET /admin/users/{id}/keys`, `POST /admin/users/{id}/keys`, `DELETE /admin/users/{id}/keys/{key_id}` | 管理员（管理控制台也可以） | 中间商给自己的系统用的 `member` 范围密钥（docs/zh/07_reseller-api.md）：列表（含已吊销的）、按 `{"bands": [...]}` 新建一个并吊销之前那个（只显示一次；422 `not_a_reseller`、`band_invalid`）、吊销一个 |
| `GET /admin/events`, `GET /admin/revision` | 管理员（管理控制台） | 数据版本：前者是一个服务器推送事件流，给出当前版本和之后的每一个新版本（`?seconds=`，默认 600，到时管理控制台再打开下一个流），后者只查询一次 |
| `GET /admin/bands`, `POST /admin/bands`, `PATCH /admin/bands/{key}`, `DELETE /admin/bands/{key}` | 管理员 | 资金档位：名称、排序、名额、是否开放；附带已占用的名额、会员数以及其中有收信号资格的人数；只能删除没有被任何东西使用的档位（409 `band_in_use`，并说明被什么使用；默认档位为 `band_default`） |
| `PUT /api/band-request` | App | `{"band": ...}`：会员申请调整档位（填自己当前的档位即撤回申请）；`POST /admin/users/{id}/band-request` 用 `{"approve": true}` 批准，用 `false` 拒绝 |
| `GET /admin/blocklist`, `POST /admin/blocklist`, `DELETE /admin/blocklist/{id}` | 管理员 | 黑名单；`{"account": ...}` 或 `{"user_id": ...}`，加一个 `note`；把会员的某一条移出黑名单时，它的其他条目也一并移出，会员恢复正常 |
| `/admin/keys`, `DELETE /admin/keys/{id}` | 管理员令牌或管理员密钥（不能用管理控制台的登录会话） | API 密钥：`publish`（量化系统）、`member`（中间商）、`admin`；密钥只显示一次 |
| `/admin/payments`, `/admin/audit` | 管理员 | 付款记录、审计记录 |
| `/admin/partners`, `/admin/partners/{id}`, `/admin/partners/{id}/report` | 管理员 | 合作方和佣金；`DELETE /admin/partners/{id}` 删除一个合作方（它推荐的会员的推荐关系被清除） |
| `/admin/watch`, `/admin/signals`, `/admin/signals/{id}/retract`, `/admin/signals/{id}/acks`, `/admin/positions` | 管理员、发布密钥 | 信号（价格和名称可以不填）；已暂停的策略发布信号或监控清单时返回 423 `strategy_paused` |
| `GET /admin/strategies`, `PATCH /admin/strategies/{name}` | 管理员 | 信号中出现的策略标签，带各自的信号数量和最近一条信号；`{"paused": true}` 暂停一个策略（没有任何信号使用的标签返回 404），`false` 恢复 |
| `GET /admin/stocks?q=`, `GET /admin/quotes?codes=` | 管理员、发布密钥 | 按代码 / 拼音首字母 / 名称查找股票，带实时价格；最多 100 个代码的行情 |
| `GET /admin/statements`, `GET /admin/statements/current`, `GET /admin/statements/{YYYY-MM}` | 管理员、发布密钥 | 已保存的月份、本月到目前为止、某一个月（量化系统拿自己的当月收益与它们比较） |
| `POST /admin/statements/{YYYY-MM}` | 管理员 | 重新生成一个已结束的月份，按日 K 线中的最后收盘价计算 |
| `GET /admin/settings`, `PATCH /admin/settings` | 管理员 | 尝鲜天数、每 30 天换机次数、订单确认时限、联系方式、付款说明和收款码 |
| `GET /admin/reports/revenue?months=` | 管理员 | 每月收入、付款笔数、首次付费的会员数，按种类和等级分列（`followapp/reports.py`） |
| `GET /admin/plans`, `PATCH /admin/plans/{tier}` | 管理员 | 每个等级的名称、价格、月数、设备上限、名额（`capacity`，0 表示不限）、是否在售、备注；`/admin/overview` 的 `seats` 给出每个等级已占用和剩余的名额 |
| `GET /admin/shares`, `POST /admin/shares`, `GET /admin/shares/report?month=`, `POST /admin/shares/costs`, `POST /admin/shares/costs/{id}/end`, `DELETE /admin/shares/costs/{id}`, `POST /admin/shares/viewers`, `DELETE /admin/shares/viewers/{id}`; `GET /api/share/report` | 管理员（管理控制台也可以）；share 密钥 | 收益分成（docs/zh/03_payments.md）：分成比例、固定支出及其扣回情况、只读链接；新的分成比例或支出从本月起生效；结束一项按月支出（本月是最后一个月，409 `cost_not_running`），删除本月添加的支出（409 `cost_in_past_months`）；某个月的报表；只读链接看到的报表 |
| `GET /admin/orders?status=`, `POST /admin/orders/{id}/confirm`, `POST /admin/orders/{id}/reject` | 管理员 | 会员的订单；确认会延长会员资格并记录付款 |
| `GET /admin/test/code?account=&purpose=` | 管理员令牌，仅限测试服务器（`FOLLOWAPP_LOG_CODES=1`） | 最近一次发送的验证码，供 GitHub Actions 上的网络测试使用 |
| `POST /admin/test/cleanup` | 管理员，仅限测试服务器 | `{"what": "network"}`：网络测试的会员、信号和密钥；`{"what": "demo"}`：全部演示数据；`{"what": "e2e"}`：端到端测试自己的数据（docs/zh/10_testing.md） |
| `GET /admin/snapshot`, `POST /admin/restore` | 管理员令牌或管理员密钥（不能用管理控制台的登录会话） | 备份和恢复 |
| `POST /admin/backup` | 管理员令牌或管理员密钥（不能用管理控制台的登录会话） | 立即备份到 COS（`make cloud-down` 会先运行它）；没有存储桶时返回 404 |
| `GET /console/` | 浏览器 | 由服务器提供的管理控制台（需设置 `FOLLOWAPP_CONSOLE_PASSWORD`；否则返回 404） |
| `POST /admin/console/login`, `POST /admin/console/logout`, `GET /admin/console/session` | 管理控制台页面 | 内置账户：登录（为 `/admin` 设置 cookie；401 `console_login_failed`，429 `console_locked`）、退出登录、查询谁已登录；带上 cookie 和 `X-Followapp-Console` 后，管理控制台的请求视为管理员的请求（登录会话失效后返回 401 `console_replaced`、`console_expired`、`console_signed_out`） |

<a id="107-backup-at-minimum-cost"></a>
## 10.7 最低成本的备份

真正起作用的备份是服务器自己做的、加密保存在 COS 里的备份（docs/zh/04_cloud.md）：有改动后备份（最多每 `FOLLOWAPP_BACKUP_INTERVAL_SECONDS`，即 5 分钟一次），另外每小时一次；服务器如果在两次上传之间丢失，期间新增的数据也会丢失。除此之外：

1. 本地的命令行控制台（`followapp-admin`）每次自己写入后，都会拉取一份完整快照存进它的镜像目录（`~/.followapp/backup/latest.json`，外加 `history/` 里最近的 200 个版本）；来自 App、服务器托管的管理控制台和量化系统的写入，会随下一次这样的拉取进入镜像。设置了 `FOLLOWAPP_SNAPSHOT_DIR` 时，服务器也保存自己的 `latest.json`，在改动之后稍等片刻写入（`FOLLOWAPP_SNAPSHOT_DELAY_SECONDS`，2 秒：一连串写入只导出一次）。
2. 服务器丢失时：在任意一台新机器上用**相同的** `FOLLOWAPP_SECRET` 和管理员令牌启动服务器，然后运行 `followapp-admin --server <new url> restore`。会员、密码、设备绑定、期限和信号都会以原来的 id 恢复；已经发出的令牌仍然有效。
3. App 构建时写入多个服务器地址（`FOLLOW_SERVERS=https://a,https://b`），一个服务器没有响应时就切换到下一个。
4. 每份数据库都有自己的标识（`meta` 里的 `dataset`，每个快照都带着；恢复时沿用快照的，新建或重置的数据库会得到一个新的）。同一份数据库、修订号却比备份旧，说明服务器丢了数据：控制台拒绝覆盖备份，并提示你恢复。另一份数据库（服务器被重置，或者是新服务器）：在本地控制台「关于」里点「立即备份」会先问你，并列出两边的修订号和会员数；是有意重置的，就备份服务器上的这份，旧备份移到 `previous/` 里保留（「关于」里会显示）；不是有意的，什么都不备份，用 `followapp-admin restore` 把备份恢复回去（命令行里用 `followapp-admin backup --adopt` 表示「是有意重置的」）。控制台里做的修改无论如何都会生效：之后的拉取只会报告备份为什么没跟上。别处的修改（服务器上的后台、量化系统）不需要任何操作：下一次拉取就会带上。

成本：一台小型 VPS；可以选择用 rclone 把镜像目录同步到 Cloudflare R2。镜像里有密码哈希和会员地址：不要公开。崩溃时唯一可能丢失的，是 App 写入的、比最近一次快照更新的记录（已读回执、最后在线时间、登录审计）。

<a id="108-build-deploy-and-release-appmakefile"></a>
## 10.8 构建、部署与发布（`Makefile`）

`make help` 列出所有目标：

| 目标 | 作用 |
|---|---|
| `make test` | 服务器 / 管理端测试、手机 App 的类型检查和单元测试、云工具的测试 |
| `make cloud-plan`, `cloud-up`, `cloud-test`, `cloud-down`, `cloud-pause`, `cloud-resume`, `cloud-up-auto`, `cloud-down-auto`, `cloud-cycle` | 腾讯云上按小时计费的测试虚拟机，以及 GitHub Actions 上的网络测试（单步各做一件事；`-auto` 组合一次做完）；目标的名字和意思与 vox、chesskid、Kario 一样（docs/zh/04_cloud.md › make 目标） |
| `make cloud-console`, `cloud-admin`, `cloud-test-here` | 测试虚拟机提供的管理控制台的地址及其密码所在位置；在本机运行、连接测试虚拟机的管理控制台；从本机运行网络测试 |
| `make local-backup`, `local-restore LOCAL_BACKUP=...`, `cloud-adopt` | 把 `deploy/cloud/local/` 打包成带密码的 7z，并在第二台机器上还原；让本机知道在另一台机器上创建的测试虚拟机（docs/zh/04_cloud.md） |
| `make cloud-storage-plan`, `cloud-storage-up`, `cloud-storage-status` | 加密的备份存储桶和 CAM 用户（docs/zh/04_cloud.md、docs/zh/05_security.md） |
| `make cloud-mail-up`, `make cloud-sms-up`, `make cloud-sms-test PHONE=...` | 通过 SES 发送验证码邮件，通过阿里云发送短信验证码（docs/zh/04_cloud.md） |
| `make server`, `make admin`, `make backup` | 本地服务器、管理界面、手动备份（读取 `.env`） |
| `make install-service DEPLOY_HOST=user@host` | 首次安装：systemd 单元、根据模板生成的 `/etc/followapp.env` 和一个空的 `/etc/followapp.secrets`（把它们填好：密钥填进后者，systemd 会把它作为凭据交给服务，docs/zh/05_security.md）、Caddy 示例配置 |
| `make deploy-server DEPLOY_HOST=user@host` | 运行测试，rsync 代码，`uv sync --frozen`，重启，健康检查 |
| `make server-status`, `make server-logs` | 主机上的 systemd 状态 / 日志 |
| `make mobile-dev` | 局域网内的 Expo Go（没有 JPush） |
| `make web` | 把网页版 App 构建到 `mobile/dist-web`；`make cloud-deploy` 会把它一起部署 |
| `make android-apk` | 在本地构建发布版 APK（需要 Android SDK 和 `FOLLOW_SERVERS`）；CI 构建 APK、iOS App 和鸿蒙 HAP（docs/zh/09_ci.md） |
| `make eas-preview` | 用 EAS 云构建一个可安装的 APK，例如用于上门安装 |
| `make eas-android`, `make eas-ios`, `make submit-android`, `make submit-ios` | 应用商店构建和上传（需要 Expo 账号；iOS 还需要苹果开发者账号） |

部署文件：`deploy/followapp.service`、`deploy/followapp.env.example`、`deploy/Caddyfile.example`、`mobile/eas.json`。App 的构建时参数（`FOLLOW_SERVERS`、`FOLLOW_PINS`、`JPUSH_APP_KEY`、`JPUSH_CHANNEL`、`APP_ID`、`APP_VERSION`）放在 CI 的变量和密钥里或本地 shell 中，绝不放进仓库；JPush 的 Master Secret 只保存在服务器上。

<a id="109-admin-console"></a>
## 10.9 管理控制台

**给管理员用，不需要终端：用浏览器。** 服务器自己在 `https://<server>/console/` 提供管理控制台（测试虚拟机：`https://admin.dragon-quant0.site/console/`，这是一个单独的域名，会员用的 `app` 域名上不提供（那里返回 404）；`make cloud-console` 会打印地址和密码所在位置）。它和下文的 `followapp-admin web` 是同一个页面，只是多了登录：一个内置账户（用户名 `admin`，密码为 `FOLLOWAPP_CONSOLE_PASSWORD`，缺少时由第一次 `make cloud-deploy` 生成），同一时间只有一个登录会话——在另一台电脑或手机上登录，之前那处的管理控制台就会退出，并显示原因——没有操作 12 小时后自动退出（docs/zh/05_security.md）。快照和恢复仍然只在命令行里做。不需要安装任何东西，也不需要端口转发；任何能访问服务器的浏览器都可以用，手机浏览器也行。屏蔽了服务器域名的网络也会一并屏蔽管理控制台（构建机所在公司网络的代理把 `dragon-quant0.site` 当作新注册的域名屏蔽了，docs/zh/04_cloud.md）。

**语言**：默认为英文；右上角的选择框可以切换为「中文」，由浏览器记住（`static/js/i18n.js`：中文文本以英文原文为键；没有翻译的文本保持英文）。

**管理控制台里的资金档位。** 「信号」标签页顶部是档位栏（每个档位旁显示其中有收信号资格的会员数）：用它选择当前操作的档位，页面显示这个档位的仓位和最近的信号，表单也为它发布；如果某个档位里没有有收信号资格的会员，页面会说明这一点（在那里发布的信号只记入该档位的组合和月度账单，成为将来的会员看到的记录）。两个表单都有「同时发给更小的档位」，每个更小的档位一个勾选框（最小的档位会显示没有更小的档位，以保持表单布局不变；绝不包括档位本身或更大的档位）；发布前的确认对话框会列出这些档位及其中有收信号资格的会员人数，预览会显示每个档位的仓位。「量化策略」显示每个策略的档位（在策略代码中设置）。「套餐与收款」里有「资金档位」：名称、排序（账户最小的排在最前）、名额、已占用、会员数、是否开放给新会员，以及新建档位。

**统一的外观。** 管理控制台的每个询问都用它自己的对话框（`admin/static/js/ui.js` 里的 `ask`：顶部是标题和 ×，然后是输入项，右边是「取消」和操作按钮，按 Enter 执行，按 Esc 取消），从不使用浏览器的 prompt 或 confirm；较大的内容（一个会员、一份报表、一把新密钥）在面板里打开，面板的顶部与对话框相同。每个表单都是带标签的输入项组成的网格，按钮在右边；表格的按钮在最后一列；主要操作是蓝色的，无法撤销的操作是红色的。套餐和资金档位对所有改过的行只有一个「保存修改」按钮（没有改动时是灰色的，并显示有几项待保存）。

**长页面。** 卡片的说明藏在标题旁的“i”后面（鼠标悬停或获得焦点时显示，点一下就保持打开）；用于添加内容的表单排在八列的网格上，所以输入项上下对齐，添加按钮位于最后一行的末尾。点击卡片标题可以把卡片折叠到只剩标题（浏览器会记住哪些折叠了），内容少又一直要看的卡片除外（「信号」页的资金档位、「关于」）；信号发布后表单清空，和监控池一样；长表格（会员、申请、黑名单、订单、最近的信号、合作方）每页显示 20 行，并有翻页按钮，改变筛选条件后回到第一页。申请和订单只加载最近 61 天的以及所有待处理的（有一个按钮可以显示全部，包括更早的）；即使积累了一年，页面也依然轻快。**数据驱动。** 管理控制台把它显示的所有资源都放在一个存储里（`admin/static/js/store.js`），通过一轮并行请求加载，每个标签页都从这里绘制：切换档位、筛选条件或标签页都不需要向服务器请求。服务器把自己的数据版本以流的形式推给管理控制台（`GET /admin/events`，服务器推送事件，`routes/admin_events.py`；每半秒检查一次，每 15 秒发送一次保活消息，登录会话结束时也借此结束这个流），所以访客的申请、会员的订单或量化系统的信号大约一秒内就会出现；随后管理控制台重新加载存储。管理员正在页面上输入或选择时，来自别处的改动会等到之后再绘制；操作本身的结果则立即绘制。`followapp-admin web` 的代理不能保持流，所以它每 3 秒请求一次 `GET /admin/revision`。刷新页面后停留在原来的标签页（记在地址里，如 `#users`），并且页面在切换成管理控制台的语言之后才显示；在服务器上，确认登录状态之后才显示各标签页（未登录时直接显示登录界面，不会先闪出地址里的那个标签页）。在服务器托管的管理控制台上，顶部状态行不显示服务器地址（浏览器已经显示了）；本地的管理控制台会写明它连接的服务器。收益分成报表只列出有收款的月份（以及本月）；分成比例编辑区的「+ 添加一人」和合计单独一行。「信号」页的监控池和跟仓票表单用八栏网格：股票和天数（或操作、仓位、价格）在一行，档位勾选和「发布」在最后一行。

**「会员」标签页。** 最上面是试用申请（有待审核、已批准、已拒绝、已注册、全部几个按钮；批准、拒绝、拉黑；显示每个申请选择的档位，批准即确认该档位）。「添加会员」不设密码：由会员在 App 里设置。「会员列表」：可以用等级和搜索词（手机号、邮箱、名称、备注）缩小列表，每种状态各有一个按钮，只显示处于该状态的会员并标出人数：试用中、付费有效、7 天内到期、付费已过期、试用已结束、有待确认订单、申请调整档位、暂停或停用、黑名单；选择档位也可以缩小列表。表格里显示每个会员的档位；会员申请调整档位时，申请显示在档位下面，带批准 / 拒绝按钮。推荐人（其佣金报表计入该会员付款的合作方）和上门安装日期在会员的「编辑」对话框里，不在表格中。「付款记录」列出会员的钱从哪里来：管理员添加会员时填写的金额、每次「续费」、每笔已确认的订单。「订单」标签页说明了订单的来源：会员付款后在 App 里提交（开通 / 续费）；管理员确认（填写实收金额）或拒绝，除此之外在那里不能编辑任何东西。每个会员的那一行一眼就能看到要紧的信息，并有一个「管理」按钮：它打开该会员的面板，其中有几个标签页：资料（联系方式、等级、状态、到期日、允许的设备数、推荐人、上门安装；一个「保存」按钮）、续费（月数、金额、付款日期）、设备（解绑）、付款记录和审计记录，另外用红色单独放着「拉黑」和「删除会员」（需要输入会员编号确认）。「黑名单」列出其中的手机号和邮箱，可以手动添加一个，也可以移出。在 App 里付款并提交了订单的会员，会显示在「有待确认订单」下以及「订单」标签页里（默认显示待确认的订单；有按状态的按钮和搜索词），在那里点「确认」就按套餐延长会员资格；付款但没有下单的会员，用「续费」（月数和金额）续期，或者在表格里直接设置等级和到期日。「合作方」也有按类型的按钮和搜索词，以及「删除」（之后这个合作方推荐的会员就没有推荐人了；他们的付款保留）。管理控制台手动添加的东西都可以手动删除：会员、黑名单条目、合作方、资金档位（只能删除没有被任何东西使用的档位，而且绝不能删除默认档位；正在使用的档位改为不再向新会员开放）；API 密钥则是吊销。

**「信号」标签页，一步一步来。** 监控池（左边）：在「添加股票」里输入股票代码或拼音首字母（`gzmt`、`600519`）；输入框下的列表显示匹配的股票及其实时价格；点击其中一只（或用方向键 + Enter），它就被加到下面的表格里（在此之前显示「还没有添加股票」），需要的话可以给每只股票写一条备注；设置「监控天数」（每只股票在最后一天的 15:00 自动离开监控池），然后点「发布监控票」。跟仓票 / 出仓票（右边）：用同样的方法选股票（它会连同实时价格显示在输入框下），选择操作——跟仓（建仓）、加仓、减仓、清仓（全部卖出）——并填写操作后账户持有的仓位（%）（新跟仓建议 30 %，加仓和减仓从当前仓位开始，清仓为 0）；价格留空就按实时价；点「发布」后会再确认一次，然后才发给会员。「跟仓中」下每个仓位的加仓 / 减仓 / 清仓按钮会填好表单。「量化策略」列出量化系统发布信号时用过的策略，每个都有「暂停推送」/「恢复推送」：暂停后，它的新信号立即不再发给会员（§10.12）。

开发者和量化系统仍然使用本地控制台和命令行：

```bash
uv sync
export FOLLOWAPP_SERVER_URL=https://follow.example.com FOLLOWAPP_ADMIN_TOKEN=...
uv run followapp-admin web                                   # http://127.0.0.1:8765/
uv run followapp-admin users add --phone 13800000001 --tier high --amount 12000   # the member sets the password in the app
uv run followapp-admin users renew 1 --months 12 --amount 10000
uv run followapp-admin users add --email wang@example.com --tier mid --months 3
uv run followapp-admin users set 2 --tier vip --paid-until 2027-12-31 --devices 2   # after the trial
uv run followapp-admin users set 3 --tier reseller            # any number of devices
uv run followapp-admin users unbind 1                         # member changed phones
uv run followapp-admin keys add quant --scope publish         # the quant system's key, shown once
uv run followapp-admin keys add shop-a --scope member --user-id 3 --band b1 --band b2   # a reseller's own systems, replaces its key before
uv run followapp-admin keys list | revoke 1
uv run followapp-admin backup-decrypt latest.json.gz.enc > snapshot.json   # the backup from COS
uv run followapp-admin partners add --name 老客户 --kind customer --user-id 1 --commission 10
uv run followapp-admin stock search gzmt                     # 600519.XSHG 贵州茅台 gzmt GP-A 1446.94 +0.03%
uv run followapp-admin signal watch ndsd cybetfyfd:回踩前高 600519 --days 5   # STOCK[:NOTE]
uv run followapp-admin signal follow gzmt 20                  # entry at the live price
uv run followapp-admin signal clear 600519 --price 1680       # typed price → +12.00%, holding days
uv run followapp-admin positions | backup | status | restore
```

STOCK 参数是股票代码，或者只匹配一只股票的拼音缩写 / 名称；有歧义的（`cybetf` 匹配所有创业板 ETF）会列出候选股票，不发布任何东西。

网页界面有以下标签页：「信号」（带建议列表的搜索框——输入 `gzmt` 或 `600519`，用方向键 + Enter——用于监控批次和跟仓票 / 出仓票；实时价格；价格可以不填；按实时价预览出仓涨跌幅；当前仓位带一键加仓 / 减仓 / 清仓；最近的信号每条一个标签；API 中的策略标签属于量化系统，这里不需要填写）、「会员」（角标：还没看过的待审核申请和调整档位申请，打开这个标签页后就消失；按手机号或邮箱区分账户，标出在 App 里自己注册的会员；等级按管理控制台的语言显示——英文，或会员看到的套餐中文名称；到期日和设备上限可以直接在表格里编辑；续费、状态、设备、上门安装日期、付款记录、审计记录，中间商的 API 密钥及要一起发出去的接口文档）、「合作方」（佣金、报表）、「套餐与收款」（尝鲜、换机次数、订单确认时限、联系方式、付款说明和收款码——任意图片或截图都可以，在浏览器里缩小到 600 px——；每个等级的套餐及其名额和已占用数）、「订单」（会员付款后的订单：填写实收金额后确认，或填写原因拒绝；角标显示待确认订单的数量，超过订单确认时限的显示为红色）、「报表」（按种类和等级统计的每月收入，带条形图；汇总和某个月的付款明细可以导出 CSV，使用管理控制台的语言，在浏览器里生成）、「API 密钥」（只在本地控制台中有，用管理员令牌：到目前为止生成的所有密钥，注明是网页后台还是管理令牌生成的、给谁用；最近 30 天新增的会员及添加方，后台密码泄露时可以据此查看和撤销；新建 publish 和 admin 密钥，只显示一次；吊销）和「关于」（版本、服务器、可收信号和付费的会员、在售套餐、当天的验证码、推送、云备份，以及数据修订号，即保存修改的计数；本地的管理控制台还有本机备份和「立即备份」；以及给管理员的后台使用说明）；部署前就打开着的页面会在顶部提示刷新（页面的 `build` 是后台文件的摘要，与 `/admin/overview` 的 `console_build` 比较）；会员操作日志里较长的详情显示为一行，点开看全部；顶部只显示需要处理的情况：没有在售套餐、当天验证码快用完、推送或云备份失败。`followapp-admin web` 会打印自己的地址（加 `--open` 还会打开浏览器）。代码结构：`static/index.html` 是页面结构，`static/admin.css` 是外观，`static/js/` 是行为，每个标签页一个模块（`api.js` 是访问服务器的唯一途径——在本地是这个进程，由服务器提供页面时是带登录会话 cookie 的服务器 `/admin/*`——，`login.js` 负责在服务器上登录，`i18n.js` 负责语言，`ui.js` 是共用的界面展示，`main.js` 负责把各部分连接起来）。在本地，它只监听 127.0.0.1，把管理员令牌保存在 Python 进程里，每个请求都要求带上每次启动时生成的界面令牌和 localhost 的 Host 头，并且不能访问快照 / 恢复；在服务器上，由 `followapp/server/routes/console.py` 提供同样的文件。

在公司的 HTTP 代理后面，如果服务器运行在同一台机器上，请设置 `NO_PROXY=127.0.0.1,localhost`。

<a id="1010-mobile-app"></a>
## 10.10 手机 App

- 一套代码支持三个系统：安卓和 iOS 上是 Expo SDK 55 加 react-native 0.83，鸿蒙 5+ 上是 expo-harmony 加 RNOH 0.84.1（React Native for HarmonyOS）；`metro.config.js` 为每个包选择对应的 React Native，鸿蒙上 `Platform.OS === "harmony"`。`npm run prebuild:android` / `prebuild:ios` / `prebuild:harmony` 生成原生工程（被 git 忽略），由 CI 构建（docs/zh/09_ci.md）。不经应用商店把 App 装到手机上的方法见 docs/zh/08_distribution.md。
- 界面：登录（密码和验证码两个标签，密码下面是「忘记密码」，再往下是指纹 / 面容登录；与设备绑定），登录下方是按顺序排列的「新用户」流程：① 申请试用（账号、资金档位、名称、备注）→ 申请已提交（保留账号，继续去注册）→ ② 审核通过后注册（验证码和密码，得到尝鲜）→ ③ 登录；关闭尝鲜审批时只有一步：注册新账号（含档位）；密码重置；首页有四个标签——监控池（已跟仓标记、实时价格、今日涨跌幅以及股票进入监控池以来的涨跌幅；不显示天数，到期自动消失）；跟仓：每笔交易一项，从跟仓票、其后的加仓和减仓直到清仓（`src/core/trades.ts`），只显示未平仓的和最近 15 天内平掉的（`recentTrades`；自选也一样；更早的在交割单里），「跟仓中」的排在前面，显示仓位、平均建仓价、实时价格和浮动涨跌幅，已平的显示结果和持有天数；自选（在监控项或交易上点 ☆）：自选及其收益和平均值；交割单：本月到目前为止和已保存的月份，每月都有成交、已平的交易、持仓和贡献——信号详情，带“我已看到”的已读回执（明细）；账户（等级、到期日或终身、通知、指纹登录、订单确认后用「刷新会员状态」重新加载到期日、最下面的退出登录，会再确认一次），以及「开通 / 续费」（只在后台允许的设备上显示：设置 `plans_in_app` 对所有设备，`plans_devices` 对单台设备，在会员的「设备」里设置；默认关闭；不显示时，到期会员看到「续费请联系我们」）：在售的套餐、付款方式和收款码、付款后提交订单，以及会员自己的订单（docs/zh/03_payments.md）。点击一只股票会在浏览器里打开东方财富的手机行情页及其 K 线（`wap.eastmoney.com/quote/stock/<market>.<code>.html`）。界面文字是中文（`src/core/i18n.ts`）。
- 导航：一个界面栈（`src/state/useNavigation.ts`）；系统返回（安卓的手势或返回键、鸿蒙的滑动、网页版 App 里浏览器的后退按钮：`src/platform/back*.ts`）返回上一个界面，只有在首页时才会离开 App。iOS 对这类界面没有系统返回：用「‹ 返回」按钮。首页有三个标签（监控池、跟仓、自选），点击或左右滑动列表即可切换（`src/core/swipe.ts`：至少 60 点，且横向距离至少是纵向的两倍；上下滑动仍然是滚动），另有一个 ☰ 菜单：我的账户、交割单、开通 / 续费（允许时才有）、关于。各界面都待在手机的状态栏和导航栏（手势横线或按键）之间：安卓让 App 铺满全屏、画到这两条栏下面，所以 `src/state/useSystemBars.ts` 从 `modules/followapp-session` 取得它们的高度；网页版 App 的页面用安全区域边距（`public/index.html`）避开它们。
- 各标签显示的内容：监控池显示监控项，直到它们到期的那一刻（有一个计时器倒数到下一次到期）；跟仓显示未平的交易和本自然月内清仓的交易（更早的见交割单），一笔交易的每条信号显示为操作、时间、价格和操作后的仓位（`跟仓 12-10 10:02 100.00 10%`；清仓没有仓位，价格依然上下对齐）；自选显示自选及其仓位（点 ☆ 时询问仓位，不填为 30 %；同一时间最多四个，第五个会被拒绝并给出提示；用「改仓位」修改）以及按仓位加权的平均值。这些规则用到的数字在 `src/core/constants.ts`。
- 我的账户：点「刷新会员状态」先显示「刷新中…」，然后显示「已刷新（HH:MM:SS）」（用于在操盘手确认订单后获取新的到期日）。「开通 / 续费」显示每个套餐的剩余名额或「已满额」（满额的套餐不能选）。
- 图表：点击一只股票会在 App 内打开它的日 K 线（`src/ui/KLineChart.tsx`，只用普通视图和 React Native 的 PanResponder，在全部四个平台上都一样；布局在 `src/core/chart.ts`），每条信号的那一天画一条标线（休市时发布的画在下一个交易日的 K 线上，那根 K 线出来之前画在最后一根 K 线右边单独的位置）；打开时显示最近 40 天，左右拖动可以浏览服务器发来的 120 天，「放大」/「缩小」在 20 到 120 天之间缩放，「最新」回到今天；K 线上方的信号标记字（监 跟 加 减 清）每天共用一个标签，放不下时移到第二或第三行，而不是和前一天的重叠；点击一根 K 线显示当天的价格。再点一下就能打开东方财富的页面（在网页版 App 里总是同一个浏览器标签页）。开源图表库（TradingView 的 lightweight-charts、KLineChart，都是 Apache-2.0）在 HTML canvas 上绘制，所以在手机上需要 WebView，而 expo-harmony 不提供 WebView；因此没有采用。
- 打开信号详情就算作操盘手能看到的已读回执（acks）；没有专门的按钮。
- 代码结构（关注点分离，见 AGENTS.md）：`src/core/` 是数据和纯逻辑，`src/state/` 是行为（每个功能一个 hook），`src/screens/` 和 `src/ui/` 是界面设计，`src/platform/` 是设备 API，`App.tsx` 负责连接各部分。
- 指纹登录（在支持 Face ID 的 iPhone 上叫面容登录；`expo-local-authentication`，鸿蒙上用它的移植版 `@expo-harmony/expo-local-authentication`）：在账户页开启，或在密码登录后提示一次。服务器给已绑定的设备一把登录钥匙（`PUT /api/login-key`），App 把它保存在安全存储里；退出登录或令牌过期后，手机自己的指纹或面容验证会解锁这把钥匙，用于 `POST /api/login/key`。密码从不保存在手机上。验证失败时会说明原因（尝试次数太多、没有录入指纹或面容、系统的错误码）；服务器已作废的钥匙——账户在另一台设备或网页版 App 上登录了（只允许一台设备时，这会解绑这部手机）、设备被解绑、密码被重置——也会说明，并在下一次密码登录后再次提示开启指纹登录。
- 图标：三根上涨的红色 K 线（`assets/icon.svg`，由 `assets/render.sh` 生成 PNG）。
- 网页版 App：同一套代码为网页构建（react-native-web；`make web` 输出到 `mobile/dist-web`，`make cloud-deploy` 把它放到服务器自己的地址上，由 Caddy 在 API 旁边提供）。设备 API 在 `src/platform/*.web.ts` 里有网页版本：用 localStorage 代替密钥库，用浏览器的对话框，没有指纹登录，并用 service worker（`public/sw.js`、`public/manifest.webmanifest`）实现的 Web Push 代替 JPush。在 iPhone 上，从 Safari 添加到主屏幕后就能收到锁屏通知（iOS 16.4+，docs/zh/08_distribution.md）；在鸿蒙 5+ 的浏览器里，页面打开时可以用。还没有在手机上试过。
- 送达：App 打开时走 WebSocket（有心跳；一个 ping 到下一个 ping 时还没有回应，就断开连接，并按退避策略重连；每次重连后补齐信号，不在屏幕上时补到的信号会像实时信号一样响铃提醒；服务器拒绝连接时，App 会发一次普通请求，这样登录已失效时就会退出登录，而不是一直重试）；在安卓和 iOS 上，App 关闭时走 JPush 通知；点击通知会打开对应的信号。在安卓上，交易日里 App 不在屏幕上时 WebSocket 也保持连接：一个前台服务（`modules/followapp-session`、`src/state/useBackground.ts`）从工作日打开 App 起运行到 15:05，午休期间也不停，通知栏常驻一条通知「跟仓助手 · 接收中」，文字随时段变化（等待开盘、交易时段、午间休市 · 13:00 继续接收）；此时收到的信号会变成系统通知。「我的账户 › 交易时段后台接收」可以关闭它；「设置指南」列出需要的手机设置（通知、自启动、电池设为「无限制」、在最近任务中锁定），并有按钮打开本 App 的系统设置。详情和局限见 docs/zh/11_delivery.md。鸿蒙没有 JPush 模块：App 在打开时接收信号，并在打开时补齐（华为 Push Kit：尚未实现）。
- 传输：只用 HTTPS；安卓和 iOS 把服务器固定到 Let's Encrypt 的根密钥，鸿蒙不信任用户自行安装的 CA（`plugins/withNetworkSecurity.js`，docs/zh/05_security.md）。
- 实时价格：App 在前台时，交易时段内（工作日北京时间 09:15-15:05）每 15 秒轮询一次 `GET /api/quotes`，其他时间每 5 分钟一次；回到前台时和下拉刷新时也会立即轮询。价格不推送；关闭的 App 不轮询。
- 开发：`make mobile-dev` 在 Expo Go 里运行，没有推送。发布版通过 `expo prebuild` 包含 JPush 原生模块（本地配置插件 `plugins/withJPush.js` 写入安卓 manifest 的占位符）。iOS 需要开启推送能力，并把 APNs 密钥上传到 JPush 控制台。这些步骤按照 jpush-react-native 的文档编写，还没有在真机上验证过。
- HTTP 传输是注入的（`src/http.ts`：带超时的 `fetch`），所以 `src/core/` 可以在没有网络的情况下做单元测试。

<a id="1011-wechat-mini-program"></a>
## 10.11 微信小程序（已删除）

2026-12-08 删除。小程序在后台时只能通过一次性订阅消息触达会员，会员每同意一次弹窗才能发一条，这承载不了交易时段内一天好几条信号；而且发布小程序还需要一个持有证券投资咨询牌照的企业账号，以及一个已做 ICP 备案的域名。评估见 docs/zh/11_delivery.md。最后一个版本（与设备绑定的微信登录、按设备计数的订阅消息）保留在 quant 仓库的 `app/wechat/` 和 `app/followapp/server/wechat.py` 下。

<a id="1012-automation-from-strategy-code"></a>
## 10.12 由策略代码自动发布

```python
from followapp.admin.client import AdminClient

client = AdminClient.from_env()
client.publish_watch([{"code": "600519.XSHG"}], days=5, strategy="S3_sector")
client.publish_signal("follow", "600519.XSHG", 20, strategy="S3_sector",
                      client_id="s3-2026-11-04-600519-follow")      # live price
client.publish_signal("clear", "600519.XSHG", 0, price_ref=1680.0,    # the strategy's fill price
                      client_id="s3-2026-11-20-600519-clear")
```

策略代码有自己的成交价时应当传入，这样发布的结果才与实际交易一致。每条信号都写明它的资金档位（`bands`）；策略的信号只写它自己的那一个档位。`GET /admin/positions?band=` 和 `/admin/statements?band=` 读取某个档位的数据（仓位接口不带这个参数时返回所有档位的仓位，每个都标明档位）。

`client_id` 让重试是安全的。

**API 密钥。** 程序用密钥而不是管理员令牌来发布：`publish`（信号：发布和撤回，读取信号、仓位、已读回执、虚拟月度账单，股票搜索和行情；不涉及任何会员信息）、`member`（中间商自己的系统不需要手机就能读取信号）、`admin`。服务器只显示一次密钥，并且只保存它的哈希；被吊销的密钥立即失效。密钥要用管理员令牌创建（本地控制台的「API 密钥」标签页、`followapp-admin keys add quant --scope publish`，或者 `make cloud-key KEY=joinquant`，它在测试服务器上创建一把发布密钥，并把它写进 `deploy/cloud/local/joinquant-test.key`，不打印出来）；服务器提供的管理控制台不能创建密钥（docs/zh/05_security.md）。

**聚宽（JoinQuant）。** `clients/followapp_joinquant.py` 是一个只用标准库的单文件（聚宽策略可以发起 HTTPS 请求；上传限速 10 KB/s，一条信号只有几百字节）。把它粘贴到策略的开头，或者放进研究环境的根目录再导入：

```python
from followapp_joinquant import FollowappPublisher

def process_initialize(context):
    # names starting with __ stay out of g's pickle: the key and the connection are not saved;
    # band: the capital band the strategy publishes to (the size of the account it runs with;
    # the console's Plans & payment › Capital bands lists the keys); runs: the run types that
    # publish, none by default; orders: JoinQuant's get_orders, called only when needed
    g.__followapp = FollowappPublisher("https://app.dragon-quant0.site", "fk_p_...",
                                       strategy="s3", band="b2", runs=("sim_trade",),
                                       orders=get_orders)

def initialize(context):
    ...                                                # the strategy's own run_daily first
    run_daily(followapp_check, time="every_bar")       # after them: the minute of their orders
    run_daily(followapp_close, time="after_close")

def followapp_check(context):                          # or at the end of handle_data
    g.__followapp.check(context)

def followapp_close(context):
    g.__followapp.close(context)
    # by hand: .follow(context, "600519.XSHG", 20, price=1500.0); .watch(context, [...], days=5)
```

**聚宽提供什么（2026-12-19 调研）。** joinquant.com 拒绝这台机器所在地区的访问，所以官方文字是从以下来源读到的：一份 2026 年的 API 文档副本（[help?name=api 的镜像](https://github.com/gaaiyun/joinquant-skill/blob/main/api%E6%96%87%E6%A1%A3/api.txt)）、官方的 [JoinQuantAPI.pdf](https://cdn.joinquant.com/help/img/JoinQuantAPI.pdf)（较旧）以及 FAQ（[help?name=faq 的镜像](https://github.com/lzwme/finance-quant-skills/blob/main/skills/joinquant-strategy/faq.md)）：

- **没有成交回调。** 策略的钩子有 `initialize`、`run_daily` / `run_weekly` / `run_monthly`、`handle_data`、`before_trading_start`、`after_trading_end`、`on_strategy_end`、`process_initialize`、`after_code_changed`、`handle_tick`（tick 频率）和 `on_event`，而 `on_event` 只通知分红和强制平仓。`on_order_response` / `on_trade_response` 是 PTrade 的，`subscribe_event(EVENT.TRADE)` 是 RiceQuant 的。成交只能通过查看 `get_orders()` 得知（当天的订单：`filled`、作为成交均价的 `price`、`status`、`is_buy`）。
- **订单何时成交。** 无论回测还是模拟盘，市价单都在下单函数内部成交：函数返回时，订单和持仓已经变了。限价单能立即成交的部分立即成交，其余部分在每根分钟 K 线结束时撮合。未成交的订单在当天收盘时撤销；`after_trading_end`（15:30）看到的是已撤销的状态。
- **策略何时运行。** 在分钟频率下，`run_daily(..., "every_bar")` 和 `handle_data` 在 9:30–11:29 和 13:00–14:59 每分钟运行一次；同一时间的 `run_*` 函数按注册顺序运行，都在 `handle_data` 之前。模拟盘有大约 10 秒的系统延迟；免费（永久）的模拟盘名额延迟运行，在收盘后的夜里才跑；实时名额需要 VIP 或积分。
- 自一创聚宽于 2023-12-29 关闭以来，聚宽上**没有实盘交易**：运行类型只有 `simple_backtest`、`full_backtest` 和 `sim_trade`。
- **网络**是允许的（上传限速 10 KB/s，较新的文档里写的是 10 kbit/s）；发到微信的 `send_message` 是聚宽提供的唯一推送方式。**线程**在较旧的文档中被禁止，较新的文档没有提到。模拟盘进程会保存 `g` 和 `context`（用 pickle 序列化；以 `__` 开头的名字不保存），并在中午和每天结束后退出。
- 尚未确认、需要在实时名额里跑一天来验证的：`get_orders()` 的开销有多大，挂着的限价单的成交是在盘中就能看到还是收盘后才能看到，以及线程能否运行。

**客户端。**

- **何时运行。** `check` 在每根分钟 K 线运行；注册在策略自己的 `run_daily` 函数之后，它就在同一分钟里紧接着它们运行，所以市价单的信号在下单的那一分钟就发出（在 `handle_data` 里交易的策略在 `handle_data` 末尾调用 `check`）。没有事情发生时，一次检查几乎没有开销：只有在账户资金变动时（`available_cash`、`locked_cash`：有订单成交或冻结了资金）、它看到过的订单仍未完成时、有信号在等待发送时，或者每隔 `FULL_CHECK_MINUTES`（5）分钟，它才查看订单；否则只比较两个数字。每次收盘后的日志会说明检查了多少次、其中多少次查看了订单，以及一次检查的平均开销。
- **信号跟随成交，而不是订单。** 策略的下单调用保持原样。失败的订单（下单函数返回 None、被拒绝、撤销时一股未成交）不发布任何东西，只在日志里记一次；部分成交的订单按已成交的部分发布。一个订单的新成交量就是 `filled` 的增量，价格由 `filled × price` 的变化算出。
- **每只股票一条信号。** 一只股票的订单都完成后，它的成交合成一条信号；或者在 `SPLIT_WAIT_MINUTES`（3）分钟后按已成交的部分发出（其余的作为之后的加仓或减仓）：信号的仓位是成交后这只股票占 `context.portfolio.total_value` 的比例（对照该档位会员所跟的仓位，`GET /admin/positions?band=`，决定是跟仓、加仓、减仓还是清仓；变化不到半个百分点视为没有变化），价格是按成交量加权的成交均价。信号的 client_id 中带有聚宽的订单 id。
- **只在 `check` 和 `close` 中访问服务器**，各有自己的时间预算：`CHECK_BUDGET_SECONDS`（3）、`CLOSE_BUDGET_SECONDS`（20），单个请求最多 `REQUEST_SECONDS`（2；Python 的超时限制不了 DNS 查询）。一旦有请求连不上服务器，这次回调里就不再发其他请求，之后的尝试依次等待 1、2、4 …… `MAX_BACKOFF_MINUTES`（5）分钟。没有发出去的内容留在 context 上的账本里（`followapp_book`，聚宽在重启后会保留它），等以后的检查再发。不使用线程。
- **只在实时运行时发布。** 落后时钟超过 `MAX_LAG_SECONDS`（300）的运行（在夜里跑的免费名额、恢复后重放错过日子的模拟盘）不发布任何东西，并且每天在日志里说明一次：它的信号会晚好几个小时才到达会员。下一次实时运行的收盘会让会员的仓位重新一致。
- **它的档位。** `band` 是必填的：策略的信号和监控清单只发给这个资金档位，它的仓位和月度账单也从这个档位读取。管理控制台显示每个策略的档位（取它最近一条信号的档位）。在代码里改到另一个档位的策略，只有在原档位不再持有任何仓位后才能在新档位发布（在原档位的仓位清掉之前返回 409 `strategy_holds`）：这些仓位留给建仓时所在档位的会员。
- **收盘后**，`close` 发布剩下的成交（仍未完成的订单会在日志里列出），然后核对它自己的仓位（由它的跟仓票建立的仓位；操盘手手动发布的信号或另一个策略的信号不动）：会员没有、策略持有的仓位（跟仓），会员持有、策略已经不再持有的仓位（清仓），以及当天成交后没有任何信号反映的仓位比例（因为失败或暂停）。它比较的是每只股票最后一次成交之后的比例，而不是今天收盘时的比例，所以价格变动不会产生信号。然后日志显示每只股票的比例与会员仓位的对比和当天的成交、本月到目前为止的情况（策略的收益与该档位月度账单的对比）以及当天的检查。
- **绝不影响策略**：不抛出任何异常。策略自己发布的信号或监控清单（`follow`、`add`、`reduce`、`clear`、`watch`）没有发布成功时返回 None，原因写在日志里；被服务器拒绝的，由收盘后的核对补上。
- **只管自己的仓位。** 盘中，如果某只股票在该档位是按操盘手（或另一个策略）的信号持有的，它的成交不会发布（只记日志）；服务器也会拒绝这样的信号（409 `not_its_position`）。
- **哪些运行会发布**：由 `runs` 决定，默认一个也没有：`"sim_trade"`（模拟盘），或者回测 `"simple_backtest"` 和 `"full_backtest"`（例如连接测试服务器时）。其他运行只在日志里记下它们会发布什么，维护自己的账本，不访问服务器；不认识的运行类型会在日志里列出。一个策略名应该只从一个运行中发布，否则会员会把每条信号收到两次。
- **暂停**：管理控制台的「信号」标签页在「量化策略」里列出各个策略，每个都有暂停开关（`PATCH /admin/strategies/{name}`）；暂停的策略发布新的信号和监控清单时都会得到 423，直到恢复为止，已经发布的保持不变。恢复后，下一次收盘会发布暂停期间的变化。
- 已经用一个模仿聚宽的策略对服务器做了测试（`tests/test_joinquant.py`：市价单和限价单、部分成交、没有动静的分钟、慢的和连不上的服务器、延迟的运行、暂停、资金档位、收盘核对）；还没有在聚宽上实际运行过。

<a id="1013-limitations-and-next-steps"></a>
## 10.13 局限与下一步

- 只在一部安卓手机上试过；JPush 还没有做过端到端测试（docs/zh/11_delivery.md）；鸿蒙上 App 关闭后收不到通知（没有接入 Push Kit）；在配置好 AppGallery Connect 的证书和 Profile 之前，鸿蒙 HAP 是未签名的（docs/zh/09_ci.md）。
- 验证码：邮件验证码通过腾讯云 SES 发送，短信验证码通过阿里云的短信认证发送（docs/zh/04_cloud.md、docs/zh/12_hosting.md；主人于 2026-12-18 用手机号注册；每条短信 0.05 元，从账户余额扣费，阿里云控制台里没有可设置的限额）。注册验证码只发给获批的申请；每天总共最多发送 100 条短信验证码和 500 封邮件验证码（docs/zh/05_security.md）；还没有图形验证码。
- 没有厂商通道的安卓：在小米、OPPO、vivo 和荣耀手机上，被划掉的 App 收不到通知（docs/zh/11_delivery.md）；2026-12-12 在主人的荣耀手机上观察到：服务器已把监控票交给 JPush（`1 pushed`，没有错误），但直到打开 App 才显示出来。要解决这个问题，需要在 JPush 中配置荣耀的推送通道（需要荣耀开发者账号，并在荣耀推送登记这个 App：尚未完成）。交易时段的前台服务（§10.10）覆盖当天打开过 App 且没有划掉它的手机；2026-12-12 已实现，还没有在手机上试过。
- 只有一个管理员令牌和一个内置的管理控制台账户，没有给每个操作人员单独的账户（量化系统和中间商使用限定范围的 API 密钥）。
- 付款由会员直接付给操盘手，操盘手逐笔确认订单；没有在线支付（docs/zh/03_payments.md）。
- 行情数据来自非官方的公开接口（没有授权，没有 SLA）；手动填写的价格是后备方案。商业行情源可以在同一接口后面替换 `market.py`。
- 单个服务器进程加 SQLite；足够支撑几千个会员，但无法横向扩展。
- 下一步：真机测试（在主人的小米手机上测试前台服务）、JPush 端到端测试、鸿蒙 Push Kit、在模拟盘策略中运行聚宽客户端、操作人员账户。
