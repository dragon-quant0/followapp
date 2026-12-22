// The console's language: English by default, Chinese for an admin who reads
// no English; the choice is kept in this browser. The markup's text is
// translated by its English wording when the page loads, the modules' text
// through t(); a word missing here stays English.
const KEY = "followapp.console.lang";
// a page in Chinese (the revenue share's read-only page) is read in Chinese unless chosen otherwise
export const lang = (localStorage.getItem(KEY) || (document.documentElement.lang.startsWith("zh") ? "zh" : "en")) === "zh" ? "zh" : "en";

// Chinese on purpose: the trader reads it.
const ZH = {
  // the dialog and the panel (js/ui.js)
  "OK": "确定", "Cancel": "取消", "Save changes": "保存修改", "{count} changed, not saved yet": "{count} 项已修改，尚未保存",
  "loading…": "加载中…", "Nothing changed.": "没有修改。", "Show": "显示", "Explanation": "说明",
  // the member's panel
  "manage": "管理", "Member {id}": "会员 {id}", "Profile": "资料", "Renewal": "续费", "Payments": "付款记录",
  "Audit trail": "操作日志", "registered in the app": "App 注册", "Since": "创建时间",
  "Fewer devices keep the most recently used; a phone number or email emptied is removed (one stays).":
    "设备数调低后保留最近使用的设备；清空的手机号或邮箱会被移除（至少保留一个）。",
  "Blacklisting logs the member out for good; deleting cannot be undone.": "拉黑会让会员立即退出且无法再登录；删除无法撤销。",
  "Delete member": "删除会员", "A lifetime member needs no renewal.": "终身会员无需续费。",
  "no device bound": "没有绑定设备", "no payment": "没有付款记录", "Leaving lifetime needs a paid-until date.": "取消终身需要填写到期日。",
  "Delete member {id}?": "删除会员 {id}？",
  "{account}: the account, its devices and its trial applications go; the phone may apply again. Payments stay in the revenue report.":
    "{account}：账号、设备和试用申请都会删除，这部手机可以重新申请试用；付款记录保留在收入报表里。",
  "This cannot be undone. Type the member number {id} to delete it": "此操作无法撤销。输入会员编号 {id} 确认删除",
  "The number does not match.": "编号不一致。", "Put member {id} on the blacklist?": "把会员 {id} 加入黑名单？",
  "It is logged out, its pending order rejected, and its phone and email may not log in, apply, register or order again.":
    "会员会立即退出登录，待确认的订单被拒绝，其手机号和邮箱以后无法登录、申请、注册或下单。",
  "Take this off the blacklist?": "移出黑名单？", "A member is active again and logs in anew.": "如果是会员，会恢复正常，需要重新登录。",
  "Put {account} on the blacklist?": "把 {account} 加入黑名单？", "If it is a member's, the member is disabled and logged out.": "如果是会员的账号，该会员会被停用并退出登录。",
  "Its application is rejected and it may not apply or register again.": "它的试用申请会被拒绝，以后无法再申请或注册。",
  "Move member {id} to {to}?": "把会员 {id} 调整到「{to}」？", "Keep member {id} in {from}?": "保持会员 {id} 在「{from}」？",
  "From then on it gets the tickets of {to} only (it was in {from}).": "之后只收到「{to}」的票（原来在「{from}」）。",
  "It asked for {to}; it stays in {from}.": "他申请调整到「{to}」，将继续留在「{from}」。",
  "Unbind this device?": "解绑这台设备？", "It is logged out immediately.": "它会立即退出登录。",
  // applications, orders, partners, strategies, keys, bands, tickets
  "Approve application {id}?": "批准申请 {id}？",
  "{account}, capital band {band}. The applicant can then register for the trial. A wrong band: reject it, they apply again.":
    "{account}，资金规模「{band}」。批准后申请人可以注册并开始尝鲜。资金规模不对就拒绝，让他重新申请。",
  "Confirm order {id}": "确认订单 {id}",
  "Note (only you see it)": "备注（仅你可见）", "Reject order {id}": "拒绝订单 {id}", "Why (shown to the member)": "原因（会员可见）",
  "Report of {name}": "{name} 的报表", "Leave a date empty for all the time.": "日期留空表示不限。", "From": "开始日期", "To": "结束日期",
  "Revenue {revenue}, commission {commission} ({pct}%)": "收入 {revenue}，佣金 {commission}（{pct}%）", "Edit partner {name}": "编辑合作方「{name}」",
  "Pause {name}?": "暂停策略 {name}？", "Resume {name}?": "恢复策略 {name}？",
  "Its new tickets stop reaching the members until you resume it; those published stay.": "恢复之前，它的新票不会发给会员；已经发出的票不受影响。",
  "Its tickets reach the members again; what changed in the meantime follows after the next close.": "它的票会重新发给会员；暂停期间的仓位变化会在下一次收盘后补发。",
  "Each strategy publishes to the one capital band its code names (band=\"b2\" in the JoinQuant client, docs/02_follow_app.md §10.12); it moves to another only once it holds nothing in its band.":
    "每个策略只发给一个资金档位，档位写在策略代码里（聚宽客户端的 band=\"b2\"）；策略在原档位还有持仓时不能换档位。",
  "Revoke key {id}?": "吊销密钥 {id}？", "Whatever uses it stops working at once.": "用它的系统会立即停止工作。",
  "Bands saved": "档位已保存", "Plans saved": "套餐已保存", "Delete band {label}?": "删除档位「{label}」？",
  "Only a band without members, applications, tickets and statements can go; close one in use to new members instead (untick Offered).":
    "只有没有会员、申请、票据和对账单的档位才能删除；正在使用的档位请取消勾选「开放申请」，不再接收新会员。",
  "Publish this ticket?": "发布这张票？", "{action} {name} {code}, position {pct}%, price {price}\nTo: {bands} ({count} members with access)":
    "{action} {name} {code}，仓位 {pct}%，价格 {price}\n发给：{bands}（可收信号的会员 {count} 位）",
  "Publish the watch list?": "发布监控票？", "{stocks}\n{days} days in the pool of {bands} ({members} members with access)":
    "{stocks}\n放进 {bands} 的监控池 {days} 天（可收信号的会员 {members} 位）",
  "Retract ticket {id}?": "撤回票据 {id}？", "The members are told, and it drops out of the position.": "会员会收到撤回通知，这张票不再计入持仓。",
  "Reason (shown to members)": "原因（会员可见）",
  // header, sign-in
  "followapp admin": "跟仓助手 管理后台", "Signals": "信号", "Users": "会员", "Partners": "合作方",
  "Plans & payment": "套餐与收款", "Orders": "订单", "Reports": "报表", "API keys": "API 密钥", "Backup": "备份",
  "Language": "语言", "Sign out": "退出登录", "User": "用户名", "Password": "密码", "Sign in": "登录",
  "One person at a time: signing in here signs the console out everywhere else.": "同一时间只能在一处登录：在这里登录后，其他地方的后台会自动退出。",
  "Signed out: the console was signed in somewhere else at {time}.": "已退出：后台于 {time} 在别处登录。",
  "Signed out: the console was signed in somewhere else.": "已退出：后台在别处登录了。",
  "Signed out after a long time without use. Please sign in again.": "长时间没有操作，已自动退出，请重新登录。",
  "The session before (from {ip}, last used {time}) was signed out.": "之前的登录（来自 {ip}，最后使用 {time}）已被退出。",
  "Wrong user or password.": "用户名或密码错误。",
  "Too many failed attempts. Try again in {minutes} minutes.": "失败次数太多，请 {minutes} 分钟后再试。",
  // header line, backup
  "push off": "推送关闭", ", {left}/{limit} left this minute": "，本分钟剩余 {left}/{limit}",
  "push error {code} at {time}": "推送错误 {code}（{time}）", "push on (last {time})": "推送开启（最近 {time}）",
  "push on": "推送开启", "{paying} paying": "付费 {paying} 人", "{tier} {left} of {capacity} seats left": "{tier} 名额剩余 {left}/{capacity}",
  "no plan on sale": "没有在售套餐",
  "codes today": "今日验证码", "SMS {sent}/{cap}": "短信 {sent}/{cap}", "email {sent}/{cap}": "邮件 {sent}/{cap}",
  "no cloud backup": "没有云备份", "none": "无", "local backup revision {revision}": "本地备份版本 {revision}",
  "Backup directory: {dir}": "备份目录：{dir}", "Backed up": "已备份", "Back up now": "立即备份", "Close": "关闭",
  "The local backup is refreshed after every change. If the server is lost, start a new one with the same FOLLOWAPP_SECRET and restore the backup from the command line (followapp-admin restore).":
    "每次修改后都会更新本地备份。服务器丢失时，用相同的 FOLLOWAPP_SECRET 启动新服务器，再在命令行恢复备份（followapp-admin restore）。",
  // signals
  "Watch pool (expires automatically)": "监控池（到期自动移出）",
  "1. Type a stock code or its pinyin initials and click the stock in the list. Add as many stocks as you like.": "1. 输入股票代码或拼音首字母，在弹出的列表里点击要选的股票；可以添加多只。",
  "2. Set how many days they stay in the pool, then publish them together.": "2. 设置在监控池里保留几天，然后一起发布。",
  "Add stock": "添加股票", "no stock added yet": "还没有添加股票", "Trading days": "监控交易日数",
  "Publish watch list": "发布监控票",
  "A stock leaves the pool by itself at 15:00 on its last day; a follow ticket on it marks it as followed.": "到期当天 15:00 股票自动移出监控池；之后对它发跟仓票，会标记为已跟仓。",
  "Follow / exit ticket": "跟仓票 / 出仓票",
  "1. Type a stock code or its pinyin initials and click the stock in the list.": "1. 输入股票代码或拼音首字母，在弹出的列表里点击要选的股票。",
  "2. Choose the action and the position the account holds after it, then publish. An empty price means the live price.": "2. 选择操作，填写操作后的仓位，然后发布。价格不填就按实时价。",
  "Stock": "股票", "no stock picked": "还没有选股票", "Action": "操作", "follow: open a position": "跟仓：建仓",
  "add: raise the position": "加仓：提高仓位", "reduce: lower the position": "减仓：降低仓位", "clear: sell all": "清仓：全部卖出",
  "Position after it, % of the account": "操作后仓位（占账户的 %）", "Price": "价格", "live price": "实时价",
  "Note for members (optional)": "给会员的备注（可不填）", "Publish": "发布",
  "For example: follow 30 opens a position of 30% of the account, add 50 raises it to 50%, reduce 10 lowers it to 10%, clear sells all.":
    "举例：跟仓 30 表示建仓到账户的 30%；加仓 50 表示加到 50%；减仓 10 表示减到 10%；清仓表示全部卖出。",
  "Open positions": "跟仓中", "Position": "仓位", "Avg entry": "平均成本", "Opened": "建仓时间", "Recent signals": "最近的票据",
  "Time": "时间", "Type": "类型", "Result": "结果", "Note": "备注",
  "watch": "监控", "follow": "跟仓", "add": "加仓", "reduce": "减仓", "clear": "清仓", "exit": "出仓",
  "no open position": "没有持仓", "retracted": "已撤回", "followed (#{id})": "已跟仓（#{id}）", "expired": "已到期",
  "{change} vs {entry}, {days}d": "{change}，成本 {entry}，持有 {days} 天", "until {time}": "到 {time}",
  "acks": "已读人数", "retract": "撤回", "searching…": "搜索中…", "no stock matches {query}": "没有和“{query}”匹配的股票",
  "live": "实时", "no live quote, enter the price": "没有实时价，请填写价格", "no quote": "无报价", "note": "备注", "remove": "移除",
  "not held: publish a follow ticket first": "没有持仓：请先发跟仓票", "held {pct}% at avg {price}": "持仓 {pct}%，平均成本 {price}",
  "exit {change}": "出仓 {change}", "exit {change} at the live price": "按实时价出仓 {change}", "pick a stock first": "请先选择股票",
  "live price (now {price})": "实时价（现在 {price}）",
  "Ticket published": "票据已发布", "add at least one stock": "请至少添加一只股票",
  "Watch list published": "监控票已发布", "Retracted": "已撤回", "{acked} of {entitled} paying members acknowledged": "{entitled} 位付费会员中 {acked} 位已读",
  // capital bands
  "Capital band": "资金档位", "Capital bands": "资金档位", "Band": "档位", "Also to the smaller bands": "同时发给更小的档位", ", ": "、",
  "Each band is a portfolio of its own: its tickets, positions and statements reach only its members. Pick the band you work on: the tickets published here are for it. What a band's money can take, smaller accounts can take too, so a ticket may also go to the smaller bands ticked (a ticket each), never to a larger one. The number: its members with access.":
    "每个资金档位是一个独立的组合：它的票、持仓和对账单只发给该档位的会员。先点选要操作的档位，这里发布的票就是为这个档位准备的。大资金能承接的票，小资金也能做，所以可以勾选同时发给更小的档位（每个档位各生成一张票）；反过来绝不会发给更大的档位。数字：该档位可收信号的会员数。",
  "not held": "未持有",
  "Nobody in {band} gets tickets now: what you publish here only goes into the band's portfolio and statements.":
    "「{band}」目前没有可收信号的会员：这里发布的票只记入该档位的组合和对账单，暂时没有人会收到。",
  "{count} members with access in {band}": "「{band}」可收信号的会员 {count} 位", "none: the smallest band": "无（已是最小的档位）",
  "Monthly statements": "月度账单", "Return": "收益", "Fills": "成交", "Closed": "平仓", "Holdings": "持仓",
  "Without a close": "缺收盘价", "Made": "生成时间", "make again": "重新生成", "no statement yet (made after each month's end)": "还没有账单（每月结束后生成）",
  "Make the statement of {month} again?": "重新生成 {month} 的账单？",
  "{band}: its holdings at the closes of {month}'s last trading day; the members see the new one.": "{band}：持仓按 {month} 最后一个交易日的收盘价计算；会员看到的是新生成的账单。",
  "Statement made again": "账单已重新生成",
  "Each capital band's virtual statement of a finished month, what its members see under 月度账单: the return, the trades, and the holdings at the month's last close (from the daily bars). A holding that had no close (no market data then) is counted; the server makes the month again every 10 minutes for 7 days until it has one, and Make again here does it now.":
    "每个资金档位已结束月份的虚拟账单，也就是会员在「月度账单」里看到的：收益、成交和持仓，持仓按当月最后一个收盘价（取自日 K 线）计算。当时取不到收盘价的持仓会计数；服务器在 7 天内每 10 分钟重新生成一次，直到取到为止，也可以在这里点「重新生成」立即重做。",
  "previous": "上一页", "next": "下一页", "page {page} of {pages}, {count} in all": "第 {page} / {pages} 页，共 {count} 条",
  "only the last {days} days": "只看最近 {days} 天", "show all, also older": "显示全部（含更早的）", "no ticket yet": "还没有票据",
  "Members choose a band when they apply and move only with your approval. Each band is a portfolio of its own (Signals). Seats: members at most (0 = no limit); taken: members paid up and approved applications; when it is full, no new member joins it. Unticked: not offered to new members.":
    "会员申请试用时选择资金档位，之后调整需要你批准。每个档位是一个独立的组合（见“信号”页）。名额：该档位最多容纳的会员数（0 = 不限）；已占用：有效期内的会员加上已批准未注册的申请；满额后不再接收新会员。不勾选“开放申请”：新会员不能选择该档位。",
  "Key": "编号", "Members of the band": "会员数", "Offered": "开放申请", "New band": "新档位", "Seats": "名额",
  "{label} is in use: {uses}": "「{label}」正在使用：{uses}", "in use: members": "会员", "in use: tickets": "票据",
  "in use: statements": "对账单", "in use: applications": "申请",
  "Band added": "档位已添加", "Band deleted": "档位已删除",
  "every band": "全部档位", "asks for another band": "申请调整档位", "asks for {band}": "申请调整为 {band}",
  "Band changed": "档位已调整", "Request rejected": "已拒绝申请",
  // trial applications
  "Trial applications": "试用申请",
  "People apply in the app with the phone number or email they will register with. Approve one and its applicant can register for the trial with a code; nobody gets a code before.":
    "用户在 App 里用以后注册的手机号或邮箱申请试用。批准后，申请人就能用验证码注册并开始尝鲜；未批准的不会收到验证码。",
  "Phone / email": "手机号 / 邮箱", "approve": "批准", "no application": "暂无试用申请",
  "application pending": "待审核", "application approved": "已批准", "application rejected": "已拒绝", "application registered": "已注册",
  "Reject application {id}?": "拒绝申请 {id}？", "Application approved": "申请已批准", "Application rejected": "申请已拒绝",
  "Members also register themselves in the app (a trial, once their application is approved); set their tier, expiry and devices in the table below.":
    "会员也可以在 App 里自己注册（试用申请批准后）；在下面的表格里设置他们的等级、到期日和设备数。",
  // quant strategies
  "Quant strategies": "量化策略",
  "The quant system publishes its tickets under a strategy name. Pause a strategy to stop its new tickets reaching the members at once; the tickets already published stay. Resumed, what changed in the meantime follows after the next close.":
    "量化系统按策略名发票。暂停某个策略后，它的新票立即不再发给会员；已经发出的票不受影响。恢复后，暂停期间的仓位变化会在下一次收盘后补发。",
  "Strategy": "策略", "Tickets": "票数", "Last ticket": "最近一张票", "State": "状态", "publishing": "推送中",
  "pause": "暂停推送", "resume": "恢复推送", "no strategy has published yet": "还没有量化策略发过票",
  "Strategy paused": "策略已暂停", "Strategy resumed": "策略已恢复",
  // users
  "Add a member": "添加会员",
  "Phone": "手机号", "Email": "邮箱", "Name": "名称", "Tier": "等级", "Months": "月数", "tier default": "按等级默认",
  "or paid until": "或到期日", "Amount": "金额", "Start": "开始日期", "Referred by": "推荐人", "Devices (0 = any)": "设备数（0 = 不限）",
  "Address": "地址", "Add": "添加", "Members": "会员列表", "Account": "账号", "Status": "状态", "Paid until": "到期日",
  "Devices": "设备", "Access": "可收信号", "app": "app 注册", "On-site installation on": "上门安装日期",
  "active": "正常", "paused": "暂停", "disabled": "停用", "lifetime": "终身", "any": "不限", "yes": "是", "no": "否",
  "renew": "续费", "devices": "设备", "audit": "日志", "payments": "付款",
  "Device": "设备", "Platform": "系统", "Bound": "绑定时间", "Last seen": "最后在线",
  "Push": "推送", "unbind": "解绑", "Member added": "会员已添加",
  "Renewed": "已续费", "Saved": "已保存",
  "Actor": "操作者", "Detail": "详情",
  "Paid on": "付款日期", "Kind": "类型",
  "trial": "试用", "subscription": "开通", "renewal": "续费",
  "Device unbound": "设备已解绑",
  "No password here: the member sets it in the app. Tell them to tap 已通过审核？注册 with this phone number or email, get a code and choose a password; logging in by code works too.":
    "这里不设密码，由会员自己在 App 里设置：让他点「已通过审核？注册」，填这个手机号或邮箱，收到验证码后设置密码；也可以直接用验证码登录。",
  // members: filters, edit, blacklist, delete
  "search: phone, email, name, note": "搜索：手机号、邮箱、名称、备注", "every tier": "全部等级",
  "in trial": "试用中", "paid, valid": "付费有效", "expiring in 7 days": "7 天内到期", "paid, expired": "付费已过期",
  "trial over": "试用已结束", "order to confirm": "有待确认订单", "paused or disabled": "暂停 / 停用", "on the blacklist": "黑名单",
  "no member matches": "没有符合条件的会员", "no password yet": "未设密码", "blacklisted": "已拉黑",
  "edit": "编辑", "blacklist": "拉黑", "take off the blacklist": "移出黑名单", "delete": "删除", "{id} (deleted)": "{id}（已删除）",
  "Member deleted": "会员已删除",
  "On the blacklist": "已加入黑名单", "Taken off the blacklist": "已移出黑名单",
  "Blacklist": "黑名单", "Add to the blacklist": "加入黑名单", "Phone or email": "手机号或邮箱",
  "Reason (only you see it)": "原因（仅你可见）", "Reason": "原因", "nobody on the blacklist": "黑名单为空",
  "A phone number or email on the blacklist may not apply for the trial, get a registration code or register; a member on it is disabled and logged out, and stays out after being deleted. Members and applications have a blacklist button of their own.":
    "黑名单里的手机号或邮箱无法申请试用、收不到注册验证码、也无法注册；会员被拉黑后会被停用并退出登录，删除后也进不来。会员和试用申请旁边也有「拉黑」按钮。",
  // partners
  "Add a partner": "添加合作方", "customer (existing member)": "老客户（已是会员）", "customer": "老客户", "team": "团队",
  "platform": "平台", "Member id": "会员编号", "Commission %": "佣金 %", "Contact": "联系方式", "Member": "会员",
  "Commission": "佣金", "report": "报表", "commission": "佣金", "Partner added": "合作方已添加",
  "search: name, contact, note": "搜索：名称、联系方式、备注", "no partner": "没有合作方",
  "Delete partner {name}?": "删除合作方「{name}」？", "Partner deleted": "合作方已删除",
  "The {count} members it referred are referred by nobody from then on; their payments stay.": "它推荐的 {count} 位会员会变成没有推荐人，付款记录保留。",
  // plans, orders
  "Trial, devices and payment": "试用、设备与收款",
  "What the app shows a member who wants to buy or renew. Members pay you directly (a payment QR code or the instructions below), then file an order in the app; you confirm it under Orders once the money arrived.":
    "会员购买或续费时 app 里显示的内容。会员直接付款给你（收款码或下面的付款说明），然后在 app 里提交订单；钱到账后你在“订单”里确认。",
  "Trial days": "试用天数", "Phone changes / 30 days (0 = only you unbind)": "每 30 天可换手机次数（0 = 只能由你解绑）",
  "Hours to confirm an order, tickets meanwhile (0 = none)": "确认订单的时限（小时），期间先收信号（0 = 不给）",
  "WeChat: ...": "微信：...", "How to pay": "付款说明",
  "Payment QR code (a picture or a screenshot; made smaller by itself)": "收款码（图片或截图都可以，会自动缩小）",
  "the picture is too large even after scaling it down": "图片缩小后仍然太大",
  "this file is not a picture the browser can open": "这个文件不是浏览器能打开的图片",
  "QR code ready; save to use it": "收款码已就绪，点“保存”后生效",
  "remove QR code": "删除收款码", "Save": "保存", "save": "保存", "Plans": "套餐",
  "A plan is on sale in the app once enabled. An order keeps the price and term it was filed with. Seats: how many paying members the tier takes at most (0 = no limit); when it is full, new buyers are refused and its members still renew.":
    "套餐勾选“在售”后会出现在 app 里。订单按提交时的价格和期限执行。名额：这个等级最多容纳多少付费会员（0 = 不限）；满额后新买家会被拒绝，已是这个等级的会员仍可续费。",
  "Seats (0 = no limit)": "名额（0 = 不限）", "Taken": "已占用",
  "Label": "显示名称", "On sale": "在售", "Note for members": "给会员的说明", "Sort": "排序", "trial days above": "见上方试用天数",
  "free": "免费", "by registration": "注册即得", "Settings saved": "设置已保存", "pending": "待确认", "all": "全部", "Filed": "提交时间", "Plan": "套餐",
  "Member's note": "会员留言", "confirmed": "已确认", "rejected": "已拒绝", "cancelled": "已取消", "confirm": "确认", "reject": "拒绝",
  "no order": "没有订单", "search: member, plan, note": "搜索：会员、套餐、备注", "{months} months": "{months} 个月",
  "Order confirmed, membership extended": "订单已确认，会员已延期", "Order rejected": "订单已拒绝",
  // reports
  "Revenue per month": "每月收入",
  "Summary CSV": "导出汇总 CSV", "Payments of": "收款明细月份", "Payments CSV": "导出收款明细 CSV",
  "month": "月份", "revenue": "收入", "new members": "新会员", "tier {tier}": "等级 {tier}", "total": "合计",
  "number of payments": "付款笔数", "revenue summary": "收入汇总", "payments of the month": "收款明细",
  "paid on": "付款日期", "member": "会员", "account": "账号", "name": "姓名", "tier": "等级", "kind": "类型", "months": "月数",
  "amount": "金额",
  // keys
  "New API key": "新建 API 密钥",
  "Keys are for programs, not people (the console's sign-in is not a key). publish: the quant system (the JoinQuant strategy; make cloud-key makes one) publishes tickets and nothing else. admin: everything the admin token does, backups included; rarely needed. A reseller's key is made in its panel (Members), a read-only link of the revenue share in that tab. A key is shown once.":
    "密钥是给程序用的，不是给人用的（后台的登录账户不是密钥）。publish：量化系统（聚宽策略，用 make cloud-key 生成）只能发布信号，别的都做不了。admin：管理令牌能做的一切，包括备份和恢复，很少需要。中间商的密钥在「会员」里他的面板中生成，收益分成的只读链接在「收益分成」里生成。密钥只显示一次。",
  "Only here, with the admin token: every key made so far and the members added lately, with who made them. If the console's password may have leaked, change it (make cloud-rotate ROTATE=console: the web console signs out at once), then revoke here the keys and delete or blacklist in Members what you do not recognise.":
    "只在这里（用管理令牌）能看到：到目前为止生成的所有密钥，以及最近新增的会员，并注明是谁添加的。如果后台密码可能泄露了，先换密码（make cloud-rotate ROTATE=console：网页后台立即退出），再在这里吊销不认识的密钥，在「会员」里删除或拉黑不认识的会员。",
  "For": "用途", "Made by": "生成方", "Added": "添加时间", "Added by": "添加方", "Members added in the last 30 days": "最近 30 天新增的会员",
  "no member added in these days": "这段时间没有新增会员", "revenue share, read only": "收益分成只读链接",
  "The console was updated: reload the page": "后台已更新，请刷新页面",
  "The app's 开通 / 续费 page (the plans, the prices, how to pay) is hidden until you show it: on every device here, or on one device in a member's Devices. Hidden, a member whose time ran out is told to contact you.":
    "App 里的「开通 / 续费」页面（套餐、价格、付款方式）默认不显示，要显示时：在这里对所有设备打开，或者在会员的「设备」里对某一台设备打开。不显示时，会员到期后会看到「续费请联系我们」。",
  "Show 开通 / 续费 in the app on every device": "在所有设备的 App 里显示「开通 / 续费」",
  "shown on every device": "所有设备都显示", "shown": "显示", "hidden": "不显示", "show": "显示", "hide": "隐藏",
  "开通 / 续费 shown on this device": "这台设备会显示「开通 / 续费」", "开通 / 续费 hidden on this device": "这台设备不再显示「开通 / 续费」",
  "The server holds another database than this backup (it was reset, or it is a new server). Back up now asks what to do.": "服务器上是另一份数据库，不是这份备份对应的那份（服务器被重置过，或者换了新服务器）。点「立即备份」会问你怎么处理。",
  "The backup of the database before: {dir} (revision {revision}, {users} members)": "之前那份数据库的备份：{dir}（修订号 {revision}，{users} 个会员）",
  "local backup of another database": "本地备份是另一份数据库", "The server holds another database": "服务器上是另一份数据库",
  "On the server: revision {sr}, {su} members. In this backup: revision {br}, {bu} members.\nReset on purpose: back up the server's database; this backup moves into previous/ and stays.\nNot on purpose (the server lost its data): do not back up; put this backup back from the command line with followapp-admin restore.":
    "服务器上：修订号 {sr}，{su} 个会员。这份备份：修订号 {br}，{bu} 个会员。\n服务器是你有意重置的：就备份服务器上的这份，这份旧备份移到 previous/ 里保留。\n不是有意的（服务器丢了数据）：不要备份，在命令行用 followapp-admin restore 把这份备份恢复到服务器。",
  "Back up the server's database": "备份服务器上的这份", "the web console": "网页后台", "the admin token (local console)": "管理令牌（本地后台）", "not recorded": "未记录",
  "Scope": "权限", "member (reseller)": "member（中间商）", "Reseller id": "中间商的会员编号", "Create": "创建", "Keys": "密钥列表",
  "Reseller": "中间商", "Prefix": "前缀", "Created": "创建时间", "Last used": "最后使用", "never": "从未", "revoked {time}": "已吊销 {time}",
  "revoke": "吊销", "no key yet": "还没有密钥", "API key {id} ({scope})": "API 密钥 {id}（{scope}）",
  "Copy it now; it is not shown again.": "现在就复制保存，之后不会再显示。", "Key created": "密钥已创建",
  "Key revoked": "密钥已吊销",
  // a reseller's keys, in the member's panel
  "With the key the reseller's own systems read the signals of the bands ticked here, without a phone. A reseller has one key: a new one (for other bands, or when it leaked) replaces it at once. It stops while the member is not entitled or no longer a reseller. The guide says how to use it; it names no address but the members'.":
    "凭这个密钥，中间商自己的系统不用手机就能读取这里勾选的资金档位的信号。一个中间商只有一个密钥：重新生成（换档位，或密钥泄露了）会立即取代旧的。会员不在有效期或不再是中间商时，密钥停用。接入说明讲怎么用，里面只出现会员用的服务器地址。",
  "Bands": "资金档位", "Create a key": "生成密钥", "New key for the bands ticked": "按勾选的档位重新生成密钥", "New key": "重新生成",
  "Download the guide (without the key)": "下载接入说明（不含密钥）", "signal API guide": "信号接口说明", "Tick at least one band.": "请至少勾选一个资金档位。",
  "A new key for member {id}?": "给会员 {id} 重新生成密钥？", "Its key now stops at once: its systems need the new one.": "现在的密钥会立即失效，中间商的系统要换成新密钥。",
  "The key for {name}": "给 {name} 的密钥", "API key": "密钥", "Save the guide": "保存接入说明",
  "Shown only now. Send it to the reseller with the guide: OK saves the guide with the key, the address and the bands in it.": "密钥只显示这一次。请连同接入说明一起发给中间商：点「保存接入说明」会保存一份写好了密钥、服务器地址和资金档位的说明。",
  "Revoke this key?": "吊销这个密钥？", "The reseller's systems using it stop at once.": "中间商用这个密钥的系统会立即停止。",
  // the console's guide (About)
  "How to use the console": "后台使用说明",
  "The console runs the service: the members, their payments, the signals they get. Every change is saved on the server at once and backed up.": "后台管理整个服务：会员、他们的付款、他们收到的信号。每次修改都立即保存在服务器上，并自动备份。",
  "Every day": "每天", "Members and resellers": "会员与中间商", "Money": "收款与分成", "Signing in": "登录",
  "Orders: a member who paid files an order with the amount. Check that the money arrived, then confirm it (the membership is extended) or reject it with a reason. The tab's number counts the orders waiting; red ones are past the hours to confirm.": "订单：会员付款后提交订单，写明金额。核对款项到账后点「确认」（会员资格随即延长），或者填写原因「拒绝」。标签上的数字是待确认的订单数，红色的已超过确认时限。",
  "Members: the trial applications are on top. Approve or reject them; an approved visitor registers in the app and starts the trial.": "会员：最上面是试用申请，批准或拒绝；批准后访客在 App 里注册，就能开始试用。",
  "A member's request to move to another capital band shows in its row: approve or reject it.": "会员申请调整资金档位时，会显示在他那一行：批准或拒绝。",
  "First pick at the top the capital band you publish for; a ticket can also go to the smaller bands ticked.": "先在顶部选要发布的资金档位；一张票也可以同时发给勾选的更小档位。",
  "Watch pool: add stocks (a code or the pinyin initials) and the trading days they stay, then publish. Follow / exit ticket: a stock, the action, the position after it and the price (empty: the live price), then publish. The members' phones get it at once.": "监控池：加入股票（代码或拼音首字母），填写保留的交易日数，然后发布。跟仓票：选股票、操作、操作后的仓位和价格（不填就用实时价），然后发布。会员手机立即收到。",
  "A wrong ticket: retract it in Recent signals (a stock's latest only); the members are told.": "发错了：在「最近的信号」里撤回（只能撤回一只股票最新的那张），会员会收到撤回通知。",
  "Quant strategies publish by themselves; one can be paused in Quant strategies.": "量化策略会自己发布；需要时可以在「量化策略」里暂停。",
  "Manage opens a member: profile (tier, status, expiry, devices allowed), renewal (paid terms of its plan, or months without a payment), devices (unbind a lost phone), payments and audit trail.": "点「管理」打开一个会员：资料（等级、状态、到期日、允许的设备数）、续费（按套餐收款，或不收款赠送月数）、设备（手机丢了就解绑）、付款记录和操作日志。",
  "Blacklisting logs a member out for good and keeps its phone and email from coming back; deleting cannot be undone (its payments stay in the reports).": "拉黑会让会员永久退出，他的手机号和邮箱也不能再回来；删除无法撤销（付款仍保留在报表里）。",
  "Resellers: set the tier to reseller, then in the member's API keys tick the bands and create the key. Save the guide offered with it and send both to the reseller. A new key replaces the old one at once.": "中间商：把等级改成中间商，再在他的「API 密钥」里勾选资金档位、生成密钥。保存随密钥给出的接入说明，连同密钥一起发给中间商。重新生成会立即取代旧密钥。",
  "Plans & payment: the prices, the seats, the payment QR code, the contact and the hours to confirm an order.": "套餐与收款：价格、名额、收款码、联系方式、确认订单的时限。",
  "Reports: each month's revenue by kind and tier; both tables export to CSV.": "报表：每月按类型和等级统计的收入；两张表都能导出 CSV。",
  "Revenue share: who shares the revenue and by how much, from this month on (the months before keep their split). A read-only link lets one of them see the report without the console; revoke it when it is no longer needed, and it no longer opens.": "收益分成：谁参与分成、各占多少，从本月起生效（之前的月份保持原来的比例）。只读链接让分成的人不登录后台也能查看报表；不需要时吊销，链接就打不开了。",
  "One sign-in at a time: signing in somewhere else signs this browser out and says so. Sign out when you are done on a computer that is not yours.": "同一时间只能在一个地方登录：在别处登录会让这里退出，并提示你。在别人的电脑上用完请退出登录。",
  "Keep the password to yourself; if it may have leaked, have it changed at once: the sign-in with the old one ends immediately.": "密码不要告诉别人；怀疑泄露时请立即更换，用旧密码的登录会马上失效。",
  "Changes from elsewhere (an order, an application, a quant ticket) show here within a second.": "别处的变化（新订单、新申请、量化策略的票）一秒内就会显示在这里。",
  // the revenue share, orders at the member's amount, payments by plan
  "Revenue share": "收益分成",
  "Payment": "收款",
  "the plan's price": "按套餐价",
  "Payment: the plan's price records a payment of the tier's plan at its price and term (the months fields are not used then); none opens the membership for the months given, with no money, and shows it in the revenue share.": "收款：选「按套餐价」时，按该等级套餐的价格和期限记入收款（此时不用填月数和到期日）；选「无」时按填写的月数开通，不记金额，并列入收益分成的「未收款的开通与续期」。",
  "Members file orders in the app (开通 / 续费): they choose a plan, pay you the amount it shows as Plans & payment says, and file the order with that amount and a note on how they paid. When the money has arrived, confirm it: the membership is extended by the plan and the payment recorded at the order's amount, which goes into the reports and the revenue share. Otherwise reject it with a reason the member sees. A member who paid without filing an order: renew them on the Users tab, by terms of their plan.": "会员在 App 里下单（开通 / 续费）：选择套餐，按「套餐与收款」的说明付款套餐所示的金额，再提交带有该金额和付款说明的订单。款项到账后点「确认」：按套餐延长会员期，并按订单金额记入收款，计入报表和收益分成。未到账则「拒绝」并写明原因（会员可见）。会员付款但没有下单的，在会员页按其套餐期数续期。",
  "The payments recorded: members' confirmed orders, and memberships opened or renewed with a payment of their plan (trials count nothing), by the day they were recorded. New: members who paid for the first time.": "已记录的收款：会员已确认的订单，以及按套餐收款开通或续期的会员（试用不计），按记录日期统计。新会员：首次付款的会员。",
  "Each month's payments, less the partners' commissions and the running costs, are shared by the split that holds for the month. The amounts are those of the members' orders and of the plans' prices when paid. The people who share the revenue see this same report through their read-only links.": "每月收款减去合作方佣金和固定支出，按当月适用的分成比例分配。金额来自会员订单金额和收款时的套餐价。参与分成的人通过各自的只读链接看到同样的报表。",
  "Split": "分成比例",
  "Names and shares adding up to 100%. Saving makes a new split from this month on; the months before keep theirs, and every split stays in the list below.": "填写姓名和比例，合计 100%。保存后从本月起生效，此前的月份保持原比例；每一次保存都保留在下方列表里。",
  "+ Add a person": "+ 添加一人", "no money received yet": "还没有收款",
  "Save the split": "保存分成比例",
  "Read-only links": "只读链接",
  "For the people who share the revenue: the link opens the report of any month, read only, without the console's password. It is shown once; revoke it when it is no longer needed.": "发给参与分成的人：打开链接即可查看任意月份的分成报表（只读），不需要后台密码。链接只显示一次；不再需要时撤销。",
  "Create a link": "生成链接",
  "Last opened": "最近打开",
  "Splits": "分成比例记录",
  "Each month's payments, less the partners' commissions and the running costs, are shared by the split that holds for the month. The amounts are those of the members' orders and of the plans' prices when paid; this page only reads them.": "每月收款减去合作方佣金和固定支出，按当月适用的分成比例分配。金额来自会员订单金额和收款时的套餐价；本页只读。",
  // running costs
  "Running costs": "固定支出",
  "What the service costs to run (the server, the storage bucket) comes out of the revenue before it is shared. A monthly cost is due every month until it is ended; a prepaid one (a year of the server) once. Each month's revenue pays what is due, in the order it fell due; what it cannot pay waits for the next months, so a prepaid year is recovered over as many months as it takes and then no longer deducted. A cost counts from this month on; the months before keep their figures.":
    "运行服务的花费（服务器、存储桶）先从收入里扣除，剩下的再分成。每月支出在结束前每个月都要扣；一次付清的支出（如包年服务器）只计一次。每个月的收入按支出发生的先后扣除；当月不够扣的留到之后的月份，所以包年费用会分几个月扣完，扣完后就不再扣。支出从本月起计入，之前的月份保持原样。",
  "From month": "起始月份", "Last month": "结束月份", "Recovered": "已扣回",
  "every month": "每月", "prepaid once": "一次付清", "server (a year)": "服务器（包年）",
  "{left} waiting": "待扣 {left}", "end it this month": "本月后结束", "No running cost yet.": "还没有固定支出。",
  "Cost added": "已添加支出", "End this cost?": "结束这项支出？", "This month is the last it is due.": "本月是最后一个扣除的月份。", "Cost ended": "已结束",
  "Delete this cost?": "删除这项支出？", "It was added this month; no finished month counts it.": "它是本月添加的，已结束的月份都没有计入它。", "Cost deleted": "已删除支出",
  "Running costs of the month": "本月的固定支出", "Due in": "所属月份", "Paid this month": "本月扣除", "Waiting": "待扣",
  "Month": "月份",
  "Share": "比例",
  "No split for this month yet.": "本月还没有分成比例。",
  "Received": "收款",
  "{count} payments": "{count} 笔",
  "Partners' commissions": "合作方佣金",
  "Shared": "分成基数",
  "split of {since}": "{since} 起的比例",
  "Payments of the month": "本月收款",
  "Partner": "合作方",
  "Order": "订单",
  "console": "后台录入",
  "Opened or extended without a payment": "未收款的开通与续期",
  "Date": "日期",
  "Expiry or tier set directly": "直接修改的到期日或等级",
  "Change": "变动",
  "Plan changes": "套餐变动",
  "Months with money received (the last 12)": "有收款的月份（最近 12 个月内）",
  "Parts": "各人所得",
  "Holds from": "生效月份",
  "Saved at": "保存时间",
  "No split yet.": "还没有分成比例。",
  "price": "价格",
  "label": "名称",
  "enabled": "在售",
  "device_limit": "设备数",
  "capacity": "名额",
  "paid_until": "到期日",
  "This link has no key: ask for the link again.": "链接不完整，请重新索取链接。",
  "This link no longer opens the report: ask for a new one.": "链接已失效，请索取新链接。",
  "as of {time}": "更新于 {time}",
  "{sum}% in all": "合计 {sum}%",
  "revoked": "已撤销",
  "No link yet.": "还没有链接。",
  "Save this split?": "保存这个分成比例？",
  "It holds from {month} on; the months before keep theirs.": "从 {month} 起生效，此前的月份保持原比例。",
  "Split saved": "分成比例已保存",
  "Link created": "链接已生成",
  "The link for {name}": "{name} 的链接",
  "Send it to {name}: it opens the revenue share, read only. It is shown only now.": "发给 {name}：打开即可查看收益分成（只读）。链接只显示这一次。",
  "Link": "链接",
  "Done": "完成",
  "Revoke this link?": "撤销这个链接？",
  "It no longer opens the report.": "撤销后将无法再打开报表。",
  "Link revoked": "链接已撤销",
  "{member}: {plan}, {price} as the member's order states. Confirmed, the membership is extended by the plan and the payment of {price} recorded.": "{member}：{plan}，会员订单金额 {price}。确认后按套餐延长会员期，并记入收款 {price}。",
  "Paid until {date}. A renewal counts from the later of today and that day.": "到期日 {date}。续期从今天与到期日中较晚的一天起算。",
  "Paid: terms of the {label} plan, {months} months for {price} each, go into the reports and the revenue share. Not paid: months added with no money, shown in the revenue share.": "收款：按「{label}」套餐，每期 {months} 个月、{price}，计入报表和收益分成。不收款：只增加月数，不记金额，并列入收益分成。",
  "The {label} plan has no term: add months without a payment.": "「{label}」套餐没有期限：只能不收款增加月数。",
  "paid terms of the plan": "按套餐收款",
  "months without a payment": "不收款延期",
  "Terms": "期数",
  "Where they come from: the member's confirmed orders (the amount each states), and the plan's price when the member was added or renewed with a payment. Openings and extensions without a payment, and trials, show 0.": "来源：会员已确认的订单（按订单金额），以及按套餐收款开通或续期时的套餐价。未收款的开通、延期和试用显示为 0。",
  "It paid {amount} in all; its payments stay in the reports and the revenue share.": "该会员累计付款 {amount}；这些收款仍保留在报表和收益分成中。",
  // the About tab
  "About": "关于",
  "Backup on this computer": "本机备份",
  "Version": "版本",
  "Server": "服务器",
  "Members with access": "可收信号的会员",
  "{entitled} of {users}": "{entitled} / 共 {users} 人",
  "Paying members": "付费会员",
  "Plans on sale": "在售套餐",
  "none on sale": "没有在售套餐",
  "Codes today": "今日验证码",
  "Online now": "在线",
  "Cloud backup": "云备份",
  "Data revision": "数据修订号",
  "{revision} (each saved change adds one; the app and the console refresh by it)": "{revision}（每保存一次修改加 1，App 和后台据此刷新）",
  "automatic, encrypted, to the storage bucket": "自动加密备份到云存储桶",
  "last at {time}, revision {revision}": "最近一次 {time}，修订号 {revision}",
  "not yet": "还没有",
  "the latest change goes up within minutes": "最新的修改几分钟内备份",
  "push failing": "推送失败",
  "cloud backup failing": "云备份失败",
  "The server and what it uses. The header shows only what needs a look (no plan on sale, the day's codes nearly used up, push or backup failing); the details are here. The server backs itself up, encrypted, to the cloud storage bucket after every change; whoever runs the server restores it.": "服务器及其使用的服务。页面顶部只显示需要处理的情况（没有在售套餐、当天验证码快用完、推送或备份失败），详细情况都在这里。服务器每次修改后都会自动加密备份到云存储桶，由运维服务器的人负责恢复。",
};

// a tier by the console's language: its English name, or in Chinese the plan's label
// (the trader's wording, what members see in the app; setTierLabels from the plans)
const TIER_EN = { trial: "Trial", mid: "Mid", high: "High", vip: "VIP", vvip: "VVIP (lifetime)", reseller: "Reseller" };
let tierLabels = {};

export function setTierLabels(plans) { tierLabels = Object.fromEntries(plans.map(p => [p.tier, p.label])); }

export function tierName(tier) {
  return lang === "zh" && tierLabels[tier] ? tierLabels[tier] : TIER_EN[tier] || tier;
}

export function t(text, values) {
  const out = lang === "zh" && ZH[text] !== undefined ? ZH[text] : text;
  return values ? out.replace(/\{(\w+)\}/g, (all, name) => (name in values ? String(values[name]) : all)) : out;
}

export function translatePage(doc) {
  doc.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  doc.title = t(doc.title);
  if (lang !== "zh") return;
  const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const text = node.nodeValue.trim();
    if (text && ZH[text] !== undefined) node.nodeValue = node.nodeValue.replace(text, () => ZH[text]);
  }
  for (const el of doc.querySelectorAll("[placeholder], [title]")) {
    for (const name of ["placeholder", "title"]) {
      const value = el.getAttribute(name);
      if (value && ZH[value] !== undefined) el.setAttribute(name, ZH[value]);
    }
  }
}

export function bindLanguage(select) {
  select.value = lang;
  select.onchange = () => { localStorage.setItem(KEY, select.value); location.reload(); };
}
