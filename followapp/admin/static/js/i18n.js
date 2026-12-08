// The console's language: English by default, Chinese for an admin who reads
// no English; the choice is kept in this browser. The markup's text is
// translated by its English wording when the page loads, the modules' text
// through t(); a word missing here stays English.
const KEY = "followapp.console.lang";
export const lang = localStorage.getItem(KEY) === "zh" ? "zh" : "en";

// Chinese on purpose: the trader reads it.
const ZH = {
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
  "no plan on sale": "没有在售套餐", "backup in sync": "备份已同步", "backup behind": "备份落后",
  "no cloud backup": "没有云备份", "rev": "数据版本",
  "{entitled}/{users} entitled": "可收信号 {entitled}/{users}", "{online} online": "在线 {online}",
  "Cloud backup: {object}, revision {revision} at {time}": "云备份：{object}，版本 {revision}，时间 {time}", "none": "无",
  "Server revision {revision}": "服务器数据版本 {revision}", "local backup revision {revision}": "本地备份版本 {revision}",
  "Backup directory: {dir}": "备份目录：{dir}", "Backed up": "已备份", "Back up now": "立即备份", "Close": "关闭",
  "The local backup is refreshed after every change. If the server is lost, start a new one with the same FOLLOWAPP_SECRET and restore the backup from the command line (followapp-admin restore).":
    "每次修改后都会更新本地备份。服务器丢失时，用相同的 FOLLOWAPP_SECRET 启动新服务器，再在命令行恢复备份（followapp-admin restore）。",
  "The server backs itself up, encrypted, to cloud storage after every change. Whoever runs the server restores a lost one from the command line.":
    "每次修改后，服务器会把数据加密备份到云存储。服务器丢失时，由负责运维的人在命令行恢复。",
  // signals
  "Watch pool (expires automatically)": "监控池（到期自动移出）",
  "1. Type a stock code or its pinyin initials and click the stock in the list. Add as many stocks as you like.": "1. 输入股票代码或拼音首字母，在弹出的列表里点击要选的股票；可以添加多只。",
  "2. Set how many days they stay in the pool, then publish them together.": "2. 设置在监控池里保留几天，然后一起发布。",
  "Add stock": "添加股票", "no stock added yet": "还没有添加股票", "Days in the pool": "监控天数",
  "Strategy (optional)": "策略（可不填）", "Publish watch list": "发布监控票",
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
  "Publish {action} {name} {code} {pct}% @ {price} to all paying members?": "向所有付费会员发布：{action} {name} {code}，仓位 {pct}%，价格 {price}？",
  "Ticket published": "票据已发布", "add at least one stock": "请至少添加一只股票",
  "Put {count} stocks into the watch pool for {days} days?": "把 {count} 只股票放进监控池 {days} 天？",
  "Watch list published": "监控票已发布", "Reason for the retraction (shown to members)?": "撤回原因（会员可见）？",
  "Retracted": "已撤回", "{acked} of {entitled} paying members acknowledged": "{entitled} 位付费会员中 {acked} 位已读",
  // quant strategies
  "Quant strategies": "量化策略",
  "The quant system publishes its tickets under a strategy name. Pause a strategy to stop its new tickets reaching the members at once; the tickets already published stay. Resumed, what changed in the meantime follows after the next close.":
    "量化系统按策略名发票。暂停某个策略后，它的新票立即不再发给会员；已经发出的票不受影响。恢复后，暂停期间的仓位变化会在下一次收盘后补发。",
  "Strategy": "策略", "Tickets": "票数", "Last ticket": "最近一张票", "State": "状态", "publishing": "推送中",
  "pause": "暂停推送", "resume": "恢复推送", "no strategy has published yet": "还没有量化策略发过票",
  "Pause {name}? Its new tickets stop reaching the members until you resume it.": "暂停策略 {name}？恢复之前，它的新票不会发给会员。",
  "Resume {name}? Its tickets reach the members again; what changed in the meantime follows after the next close.":
    "恢复策略 {name}？它的票会重新发给会员；暂停期间的仓位变化会在下一次收盘后补发。",
  "Strategy paused": "策略已暂停", "Strategy resumed": "策略已恢复",
  // users
  "Add a member": "添加会员",
  "Members also register themselves in the app (a trial); set their tier, expiry and devices in the table below.": "会员也可以在 app 里自己注册（试用）；在下面的表格里设置他们的等级、到期日和设备数。",
  "Phone": "手机号", "Email": "邮箱", "Name": "名称", "Tier": "等级", "Months": "月数", "tier default": "按等级默认",
  "or paid until": "或到期日", "Amount": "金额", "Start": "开始日期", "Referred by": "推荐人", "Devices (0 = any)": "设备数（0 = 不限）",
  "Address": "地址", "Add": "添加", "Members": "会员列表", "Account": "账号", "Status": "状态", "Paid until": "到期日",
  "Devices": "设备", "Access": "可收信号", "Onboarded": "上门安装", "Referral": "推荐人", "app": "app 注册",
  "active": "正常", "paused": "暂停", "disabled": "停用", "lifetime": "终身", "any": "不限", "yes": "是", "no": "否",
  "renew": "续费", "devices": "设备", "onboarded": "已上门", "password": "密码", "audit": "日志", "payments": "付款",
  "Devices of member {id}": "会员 {id} 的设备", "Device": "设备", "Platform": "系统", "Bound": "绑定时间", "Last seen": "最后在线",
  "Push": "推送", "unbind": "解绑", "Member added": "会员已添加", "Paid until (YYYY-MM-DD)": "到期日（YYYY-MM-DD）",
  "Expiry changed": "到期日已修改",
  "Device limit (0 = any number; lowering it keeps the most recently used devices)": "设备数上限（0 = 不限；调低后保留最近使用的设备）",
  "Device limit changed": "设备数已修改", "Renew by how many months?": "续费几个月？", "Amount received": "收到的金额",
  "Renewed": "已续费", "On-site installation done on (YYYY-MM-DD)": "上门安装日期（YYYY-MM-DD）", "Saved": "已保存",
  "New password (at least 6 characters); the member is logged out everywhere:": "新密码（至少 6 位）；会员会在所有设备上退出登录：",
  "Password changed": "密码已修改", "Audit trail of member {id}": "会员 {id} 的操作日志", "Actor": "操作者", "Detail": "详情",
  "Payments of member {id}": "会员 {id} 的付款", "Paid on": "付款日期", "Kind": "类型",
  "trial": "试用", "subscription": "开通", "renewal": "续费",
  "Unbind this device? It is logged out immediately.": "解绑这台设备？它会立即退出登录。", "Device unbound": "设备已解绑",
  "Status changed": "状态已修改", "Leaving lifetime: paid until (YYYY-MM-DD)?": "取消终身：到期日（YYYY-MM-DD）？",
  "Tier changed": "等级已修改",
  // partners
  "Add a partner": "添加合作方", "customer (existing member)": "老客户（已是会员）", "customer": "老客户", "team": "团队",
  "platform": "平台", "Member id": "会员编号", "Commission %": "佣金 %", "Contact": "联系方式", "Member": "会员",
  "Commission": "佣金", "report": "报表", "commission": "佣金", "Partner added": "合作方已添加",
  "From (YYYY-MM-DD, empty = all)": "开始日期（YYYY-MM-DD，不填 = 全部）", "To (YYYY-MM-DD, empty = all)": "结束日期（YYYY-MM-DD，不填 = 全部）",
  "{name}: revenue {revenue}, commission {commission} ({pct}%)": "{name}：收入 {revenue}，佣金 {commission}（{pct}%）",
  // plans, orders
  "Trial, devices and payment": "试用、设备与收款",
  "What the app shows a member who wants to buy or renew. Members pay you directly (a payment QR code or the instructions below), then file an order in the app; you confirm it under Orders once the money arrived.":
    "会员购买或续费时 app 里显示的内容。会员直接付款给你（收款码或下面的付款说明），然后在 app 里提交订单；钱到账后你在“订单”里确认。",
  "Trial days": "试用天数", "Phone changes / 30 days (0 = only you unbind)": "每 30 天可换手机次数（0 = 只能由你解绑）",
  "Paying members at most (0 = no limit)": "付费会员上限（0 = 不限）",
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
  "free": "免费", "by registration": "注册即得", "Settings saved": "设置已保存", "the QR code image is over 300 KB": "收款码图片超过 300 KB",
  "Plan {tier} saved": "套餐 {tier} 已保存", "Show": "显示", "pending": "待确认", "all": "全部", "Filed": "提交时间", "Plan": "套餐",
  "Member's note": "会员留言", "confirmed": "已确认", "rejected": "已拒绝", "cancelled": "已取消", "confirm": "确认", "reject": "拒绝",
  "no order": "没有订单", "{months} months": "{months} 个月",
  "Amount received for order {id} (empty = the price, {price})": "订单 {id} 收到的金额（不填 = 价格 {price}）",
  "Order confirmed, membership extended": "订单已确认，会员已延期", "Why (shown to the member)?": "原因（会员可见）？",
  "Order rejected": "订单已拒绝",
  // reports
  "Revenue per month": "每月收入",
  "The payments recorded: opening a membership, renewals and confirmed orders (trials count nothing), by the day they were paid. New: members who paid for the first time.":
    "已记录的收款：开通会员、续费和已确认的订单（试用不计），按付款日期统计。新会员：第一次付款的会员。",
  "Summary CSV": "导出汇总 CSV", "Payments of": "收款明细月份", "Payments CSV": "导出收款明细 CSV",
  "month": "月份", "revenue": "收入", "new members": "新会员", "tier {tier}": "等级 {tier}", "total": "合计",
  "number of payments": "付款笔数", "revenue summary": "收入汇总", "payments of the month": "收款明细",
  "paid on": "付款日期", "member": "会员", "account": "账号", "name": "姓名", "tier": "等级", "kind": "类型", "months": "月数",
  "amount": "金额",
  // keys
  "New API key": "新建 API 密钥",
  "publish: the quant system publishes tickets (nothing else). member: a reseller's own systems read the signals without a device. admin: everything the admin token does. A key is shown once.":
    "publish：量化系统发布票据（只能发票）。member：中间商自己的系统读取信号，不需要手机。admin：管理员令牌能做的一切。密钥只显示一次。",
  "Scope": "权限", "member (reseller)": "member（中间商）", "Reseller id": "中间商的会员编号", "Create": "创建", "Keys": "密钥列表",
  "Reseller": "中间商", "Prefix": "前缀", "Created": "创建时间", "Last used": "最后使用", "never": "从未", "revoked {time}": "已吊销 {time}",
  "revoke": "吊销", "no key yet": "还没有密钥", "API key {id} ({scope})": "API 密钥 {id}（{scope}）",
  "Copy it now; it is not shown again.": "现在就复制保存，之后不会再显示。", "Key created": "密钥已创建",
  "Revoke key {id}? Whatever uses it stops working at once.": "吊销密钥 {id}？用它的系统会立即停止工作。", "Key revoked": "密钥已吊销",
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
