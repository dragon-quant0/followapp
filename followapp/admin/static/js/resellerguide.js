// The reseller's guide to the signal API (中文, for the reseller): one HTML file the console
// saves when it makes a reseller's key, with the server, the key and its bands filled in, or
// without the key to send again. The only copy of it: docs/07_reseller-api.md points here.
import { esc } from "./ui.js";

const PYTHON = `import asyncio
import json
import os

import httpx
import websockets

BASE = os.environ["FOLLOW_BASE"]  # 服务器地址，见上文
KEY = os.environ["FOLLOW_KEY"]    # 密钥放在环境变量里，不写进代码

api = httpx.Client(base_url=BASE, headers={"Authorization": "Bearer " + KEY}, timeout=20)
seen = None  # 收到的最大编号


class KeyRefused(Exception):
    pass


def handle(ticket):
    """在这里把信号交给你自己的系统。ticket["band"] 是它的资金档位；撤回的票（retracted）作废。"""
    global seen
    seen = max(seen or 0, ticket["id"])
    state = "撤回" if ticket["retracted"] else ticket["action"]
    print(ticket["id"], ticket["band"], state, ticket["code"], ticket["name"], ticket["position_pct"])


async def keep_pinging(ws):
    while True:
        await asyncio.sleep(25)
        await ws.send("ping")


async def receive():
    global seen
    if api.get("/api/me").status_code == 401:
        raise KeyRefused()
    async with websockets.connect(BASE.replace("http", "ws", 1) + "/ws?token=" + KEY) as ws:
        hello = json.loads(await ws.recv())
        if seen is None:
            seen = hello["latest_id"]  # 第一次连接：从现在开始收
        else:
            missed = api.get("/api/signals", params={"since_id": seen, "limit": 500}).json()
            for ticket in reversed(missed):  # 断线期间的，旧的先处理
                handle(ticket)
        pinger = asyncio.create_task(keep_pinging(ws))
        try:
            async for text in ws:
                message = json.loads(text)
                if message["type"] in ("signal", "retract"):
                    handle(message["signal"])
                elif message["type"] == "signals":
                    for ticket in message["signals"]:
                        handle(ticket)
        finally:
            pinger.cancel()


async def main():
    delay = 1
    while True:
        try:
            await receive()
            delay = 1
        except KeyRefused:
            print("密钥无效或已被吊销")
            return
        except websockets.ConnectionClosed as closed:
            if closed.rcvd and closed.rcvd.code == 4401:
                print("密钥已被吊销")
                return
        except (OSError, websockets.WebSocketException, httpx.HTTPError):
            pass
        await asyncio.sleep(delay)
        delay = min(delay * 2, 60)


asyncio.run(main())
`;

const TICKET = `{
  "id": 1, "created_at": "2026-12-20T02:50:06Z", "action": "follow",
  "code": "600519.XSHG", "name": "贵州茅台", "position_pct": 20.0, "price_ref": 1500.0,
  "note": "", "strategy": "", "retracted": false, "retract_reason": "",
  "expires_at": null, "batch_id": null, "converted_signal_id": null,
  "entry_price": null, "change_pct": null, "held_days": null, "entry_signal_id": null,
  "band": "b1"
}`;

const STYLE = `body { font: 15px/1.65 -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; color: #1f2328; max-width: 920px; margin: 32px auto; padding: 0 20px; }
h1 { font-size: 24px; margin-bottom: 4px; } h2 { font-size: 19px; margin-top: 32px; border-bottom: 1px solid #e5e7eb; padding-bottom: 4px; }
table { border-collapse: collapse; width: 100%; margin: 10px 0; } th, td { border: 1px solid #d0d7de; padding: 6px 10px; text-align: left; vertical-align: top; }
th { background: #f6f8fa; } code { background: #f6f8fa; padding: 1px 4px; border-radius: 4px; font-size: 13px; }
.names td:first-child code { white-space: nowrap; } .facts td code { word-break: break-all; }
pre { background: #f6f8fa; padding: 12px; border-radius: 6px; overflow: auto; font-size: 13px; line-height: 1.45; }
pre code { background: none; padding: 0; } .muted { color: #59636e; } .facts th { width: 110px; }`;

function rows(list) {
  return list.map(cells => `<tr>${cells.map(cell => `<td>${cell}</td>`).join("")}</tr>`).join("");
}

// names: its first column holds short names, kept on one line
function table(head, list, names = false) {
  return `<table${names ? ' class="names"' : ""}><tr>${head.map(cell => `<th>${cell}</th>`).join("")}</tr>${rows(list)}</table>`;
}

// server: the members' address; key: the key, "" when it goes separately; bands: [[key, label]]
export function guideHtml({ server, key, bands, name, date }) {
  const c = text => `<code>${esc(text)}</code>`;
  const bandList = bands.map(([value, label]) => `${esc(label)}（${c(value)}）`).join("、");
  return `<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>信号接口说明</title><style>${STYLE}</style></head><body>
<h1>信号接口说明</h1>
<p class="muted">给 ${esc(name)} · ${esc(date)}</p>
<table class="facts">
<tr><th>服务器</th><td>${c(server)}</td></tr>
<tr><th>密钥</th><td>${key ? `${c(key)}<br><span class="muted">只给你一个人；请保存好，不要转发。</span>` : "管理员单独发给你（以 <code>fk_m_</code> 开头）"}</td></tr>
<tr><th>资金档位</th><td>${bandList}</td></tr>
</table>
<p>不用跟仓助手 App，也能把信号接进你自己的系统（交易软件、群机器人、自己的 App 或网站后台）。收到的信号和会员手机上的一样，一样快。</p>

<h2>密钥</h2>
<ul>
<li>密钥就是你的账户：拿到它的人就能读取你的信号。只放在你自己的服务器上，不要写进网页、手机 App 或公开的代码。</li>
<li>密钥读取上表里的资金档位的信号，每张票都带 <code>band</code> 字段，表明它属于哪个档位。</li>
<li>一个中间商只有一个有效密钥。要换资金档位，或者密钥泄露了，请管理员重新生成：新密钥生成的同时，旧密钥立即作废。</li>
<li>账户到期、暂停或停用期间，密钥不能用（HTTP 403，WebSocket 关闭码 4403）；续费或恢复以后，同一个密钥继续可用。</li>
</ul>

<h2>地址和认证</h2>
<table class="facts">${rows([
    ["HTTP", `请求头 ${c("Authorization: Bearer <密钥>")}`],
    ["实时推送", c(`${server.replace(/^http/, "ws")}/ws?token=<密钥>`)],
  ])}</table>
<p>服务器不接受跨域请求：请从你自己的服务器调用。时间都是 UTC（ISO 8601，以 <code>Z</code> 结尾），北京时间要加 8 小时。</p>
<p>推荐的接法：用 WebSocket 实时接收，断线重连后用 HTTP 补上断线期间的信号。不要用高频轮询代替推送；只用 HTTP 的话，间隔不要短于 30 秒。</p>

<h2>实时接收（WebSocket）</h2>
<ol>
<li>连上后服务器先发 <code>{"type": "hello", "latest_id": 123}</code>，<code>latest_id</code> 是目前最新的信号编号。</li>
<li>你每 25 秒发一次文本 <code>ping</code>，服务器回 <code>{"type": "pong"}</code>。服务器 90 秒收不到你的消息就断开（关闭码 4408）。</li>
<li>有新信号时服务器推送：</li>
</ol>
${table(["type", "什么时候", "内容"], [
    [c("signal"), "一张跟仓、加仓、减仓或清仓票", `${c("signal")}：这张票（字段见下文）`],
    [c("signals"), "一批监控池股票", `${c("signals")}：几张 ${c("watch")} 票，${c("batch_id")} 相同`],
    [c("retract"), "一张票被撤回", `${c("signal")}：被撤回的那张票，${c("retracted")} 为 ${c("true")}，${c("retract_reason")} 是原因；它作废了`],
    [c("denied"), "连接被拒，服务器随后关闭连接", "原因看关闭码"],
  ], true)}
${table(["关闭码", "原因", "怎么办"], [
    ["4401", "连接期间密钥被吊销（连接时密钥就无效的，握手直接被拒：HTTP 403）", "停止重连，联系管理员"],
    ["4403", "账户不在有效期（到期、暂停、停用）", "续费后再连；也可以每隔几分钟重试"],
    ["4408", "90 秒没有收到你的消息", `检查 ${c("ping")}，马上重连`],
    ["其他、网络断开", "服务器重启、网络问题", "等 1、2、4 …… 秒（最多 60 秒）后重连"],
  ])}
<p>重连以后，用 <code>GET /api/signals?since_id=&lt;你收到的最大编号&gt;&amp;limit=500</code> 补上断线期间的信号。</p>

<h2>HTTP 接口</h2>
${table(["接口", "内容"], [
    [c("GET /api/me"), `你的账户：${c("tier")}（${c("reseller")}）、${c("paid_until")} 到期日、${c("entitled")} 是否在有效期、${c("bands")} 密钥读取的资金档位`],
    [c("GET /api/signals?since_id=0&limit=100"), `信号，新的在前。${c("since_id")}：只要编号比它大的；${c("limit")} 最多 500；${c("with_open=true")}（${c("since_id")} 为 0 时）另外带上所有未平仓交易的全部票，不论多早`],
    [c("GET /api/watch"), "当前的监控池：没到期、没撤回、还没变成跟仓票的"],
    [c("GET /api/positions"), `当前持仓，每个档位分开：${c("band")}、${c("code")}、${c("name")}、${c("position_pct")} 仓位、${c("entry_price")} 平均建仓价、${c("opened_at")} 建仓时间、${c("signal_ids")} 这笔交易的票`],
    [c("GET /api/quotes"), `监控池和持仓股票的实时行情：${c("price")}、${c("prev_close")} 昨收、${c("change_pct")} 今日涨跌幅（%）、${c("time")}`],
    [c("GET /api/kline?code=600519.XSHG&days=120"), `一只信号股票的日 K（前复权，${c("days")} 20–250）和它的票所在的日期；只限信号里出现过的股票`],
    [`${c("GET /api/statements?band=b1")}、${c("/api/statements/current?band=b1")}、${c("/api/statements/2026-11?band=b1")}`, `一个资金档位的虚拟月度账单（交割单）：已保存的月份、本月到目前为止、某一个月；${c("band")} 不填就是第一个档位`],
    [c("POST /api/signals/{id}/ack"), "已读回执（可选）：告诉管理员你收到了这张票"],
  ])}

<h2>一张票</h2>
<pre><code>${esc(TICKET)}</code></pre>
${table(["字段", "含义"], [
    [c("id"), "编号，递增"],
    [c("created_at"), "发布时间（UTC）"],
    [c("action"), `${c("watch")} 监控池、${c("follow")} 跟仓（建仓）、${c("add")} 加仓、${c("reduce")} 减仓、${c("clear")} 清仓`],
    [`${c("code")}、${c("name")}`, `股票代码和名称。代码：${c("600519.XSHG")} 上交所、${c("000001.XSHE")} 深交所、${c("920019.BJ")} 北交所`],
    [c("position_pct"), `这张票之后的目标仓位，占账户资金的百分比；${c("clear")} 和 ${c("watch")} 为 0`],
    [c("price_ref"), "参考价：发布时的实时价，或发布者给的价格；可能为空"],
    [c("note"), "给会员的说明"],
    [c("strategy"), "发布它的量化策略的标签；手动发布的为空"],
    [`${c("retracted")}、${c("retract_reason")}`, "是否已撤回、撤回原因"],
    [c("expires_at"), "监控池股票的到期时间（某个交易日 15:00），其他票为空"],
    [c("batch_id"), "同一批监控池的票相同"],
    [c("converted_signal_id"), "监控池股票后来变成的跟仓票的编号"],
    [`${c("entry_price")}、${c("change_pct")}、${c("held_days")}、${c("entry_signal_id")}`, "减仓和清仓票上：平均建仓价、相对建仓价的涨跌幅（%）、持有天数（自然日）、建仓的那张跟仓票"],
    [c("band"), "资金档位"],
  ], true)}

<h2>错误</h2>
${table(["HTTP", "返回", "原因"], [
    ["401", c('{"detail": "invalid or expired token"}'), "密钥错误、已被吊销或已被新密钥取代"],
    ["403", c('{"detail": {"code": "not_entitled", "status": "paused", "paid_until": "2027-12-20"}}'), "账户到期、暂停或停用"],
    ["404", c('{"detail": {"code": "not_a_ticket_stock"}}'), "K 线只限信号里出现过的股票；账单的 band 不是密钥的档位"],
    ["422", "参数错误", `例如 ${c("limit")} 超过 500、股票代码不对`],
  ])}

<h2>例子</h2>
<pre><code>${esc(`KEY=fk_m_你的密钥\ncurl -H "Authorization: Bearer $KEY" "${server}/api/signals?limit=20"`)}</code></pre>
<p>一个完整的接收程序（Python 3.10+，<code>pip install httpx websockets</code>）：实时接收，每 25 秒 <code>ping</code>，断线后退避重连并补上漏掉的信号，密钥失效时停止。运行前设置环境变量 <code>FOLLOW_BASE=${esc(server)}</code> 和 <code>FOLLOW_KEY=你的密钥</code>。</p>
<pre><code>${esc(PYTHON)}</code></pre>
</body></html>
`;
}
