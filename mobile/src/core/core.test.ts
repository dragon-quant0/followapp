import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiClient, ApiError, NetworkError, accountKind, errorCode, isDeviceLimit, isNotEntitled, type HttpRequest } from "./api";
import { devicesText, hasPending, orderText, priceText, termText } from "./billing";
import { barAt, barChange, chartLayout, labelRows, latestWindow, markIndex, panWindow, zoomWindow } from "./chart";
import { ServerPool } from "./failover";
import { PICK_DEFAULT_POSITION, PICK_MAX_ACTIVE, SWIPE_MIN_DISTANCE } from "./constants";
import {
  accessText, changeSince, chinaMonthStart, clockTime, describeSignal, displayCode, formatChange, formatTime,
  quotePageUrl, quotePollInterval, remainingText,
} from "./format";
import { LiveClient, reconnectDelay, type SocketLike, type Timers } from "./liveClient";
import { applyLiveMessage, byCategory, categoryOf, latestId, mergeSignals, nextExpiry, unreadCount } from "./signals";
import { activePicks, canPickMore, parsePosition, pickRows, summarize } from "./picks";
import { keepsReceiving, nextPhaseChange, sessionPhase, type SessionPhase } from "./session";
import { adjacent, isSideways, swipeStep } from "./swipe";
import { buildTrades, hasUnread, monthTrades, tradeChange } from "./trades";
import type { LiveMessage, Order, Signal, User } from "./types";

function signal(id: number, extra: Partial<Signal> = {}): Signal {
  return {
    id, created_at: "2026-11-04T06:35:00+00:00", action: "follow", code: "600519.XSHG",
    name: "贵州茅台", position_pct: 20, price_ref: 1500, note: "", strategy: "", retracted: false,
    retract_reason: "", expires_at: null, batch_id: null, converted_signal_id: null, entry_price: null,
    change_pct: null, held_days: null, entry_signal_id: null, ...extra,
  };
}

test("signals merge newest first and replace retracted copies", () => {
  const merged = mergeSignals([signal(1), signal(2)], [signal(3), signal(1, { retracted: true })]);
  assert.deepEqual(merged.map((s) => s.id), [3, 2, 1]);
  assert.equal(merged[2].retracted, true);
  assert.equal(latestId(merged), 3);
  assert.equal(unreadCount(merged, 1), 2);
  const live = applyLiveMessage(merged, { type: "signal", signal: signal(4) });
  assert.equal(live[0].id, 4);
  assert.equal(applyLiveMessage(merged, { type: "pong" }), merged);
  const batch = applyLiveMessage([], { type: "signals", signals: [signal(8, { action: "watch" }), signal(9, { action: "watch" })] });
  assert.deepEqual(batch.map((s) => s.id), [9, 8]);
});

test("live change and quote polling follow the trading session", () => {
  assert.equal(changeSince(110, 100)?.toFixed(2), "10.00");
  assert.equal(changeSince(110, null), null);
  assert.equal(changeSince(undefined, 100), null);
  // Thursday 2026-11-05 10:00 and 20:00 China time, Saturday 10:00
  assert.equal(quotePollInterval(Date.parse("2026-11-05T02:00:00Z")), 15_000);
  assert.equal(quotePollInterval(Date.parse("2026-11-05T12:00:00Z")), 300_000);
  assert.equal(quotePollInterval(Date.parse("2026-11-07T02:00:00Z")), 300_000);
});

test("the background receiving runs from the opening through lunch until the close", () => {
  // Thursday 2026-11-05, China time = UTC + 8
  const at = (utc: string) => Date.parse(`2026-11-05T${utc}:00Z`);
  assert.equal(sessionPhase(at("00:30")), "before");
  assert.equal(sessionPhase(at("01:15")), "session");
  assert.equal(sessionPhase(at("03:30")), "lunch");
  assert.equal(sessionPhase(at("04:59")), "lunch");
  assert.equal(sessionPhase(at("05:00")), "session");
  assert.equal(sessionPhase(at("07:04")), "session");
  assert.equal(sessionPhase(at("07:05")), "after");
  assert.equal(sessionPhase(Date.parse("2026-11-07T02:00:00Z")), "closed");
  assert.deepEqual(["before", "session", "lunch"].map((p) => keepsReceiving(p as SessionPhase)), [true, true, true]);
  assert.equal(keepsReceiving("after"), false);
  assert.equal(keepsReceiving("closed"), false);
  // the next change: 9:15, 11:30, 13:00, 15:05, then the next midnight (China time)
  assert.equal(nextPhaseChange(at("00:30")), at("01:15"));
  assert.equal(nextPhaseChange(at("01:15")), at("03:30"));
  assert.equal(nextPhaseChange(at("04:00")), at("05:00"));
  assert.equal(nextPhaseChange(at("06:00")), at("07:05"));
  assert.equal(nextPhaseChange(at("07:05")), at("16:00"));
  assert.equal(nextPhaseChange(at("15:59")), at("16:00"));
});

test("categories and the watch pool expire with time", () => {
  const now = Date.parse("2026-11-04T06:00:00Z");
  const list = [
    signal(1),
    signal(2, { action: "clear", position_pct: 0, change_pct: 10, entry_price: 1400, held_days: 5 }),
    signal(3, { action: "watch", expires_at: "2026-11-06T07:00:00+00:00" }),
    signal(4, { action: "watch", expires_at: "2026-11-03T07:00:00+00:00" }),
    signal(5, { action: "watch", expires_at: "2026-11-06T07:00:00+00:00", retracted: true }),
  ];
  assert.deepEqual(list.map(categoryOf), ["follow", "exit", "watch", "watch", "watch"]);
  assert.deepEqual(byCategory(list, "watch", now).map((s) => s.id), [3]);
  assert.deepEqual(byCategory(list, "exit", now).map((s) => s.id), [2]);
  assert.equal(remainingText("2026-11-06T07:00:00+00:00", now), "剩余 2 天");
  assert.equal(remainingText("2026-11-04T09:30:00+00:00", now), "剩余 4 小时");
  assert.equal(remainingText("2026-11-03T07:00:00+00:00", now), "已到期");
  assert.equal(formatChange(10), "+10.00%");
  assert.equal(formatChange(-3.456), "-3.46%");
  assert.equal(describeSignal(list[1]), "清仓 贵州茅台 600519 涨跌幅 +10.00%");
  assert.equal(describeSignal(list[2]), "监控 贵州茅台 600519");
});

test("formatting uses China time and strips exchange suffixes", () => {
  assert.equal(formatTime("2026-11-04T06:35:00+00:00"), "11-04 14:35");
  assert.equal(displayCode("600519.XSHG"), "600519");
  assert.equal(describeSignal(signal(1)), "跟仓 贵州茅台 600519 目标仓位 20%");
  assert.equal(describeSignal(signal(1, { action: "clear", position_pct: 0 })), "清仓 贵州茅台 600519");
  const user: User = {
    id: 1, phone: "1", email: null, name: "", tier: "high", tier_label: "高端用户", status: "active",
    paid_until: "2026-12-31", lifetime: false, entitled: true, device_limit: 1, created_at: "", updated_at: "",
    band: "b1", band_label: "50万以下", band_request: "",
  };
  assert.equal(accessText(user), "订阅有效期至 2026-12-31");
  assert.equal(accessText({ ...user, entitled: false }), "订阅已到期（2026-12-31）");
  assert.equal(accessText({ ...user, status: "paused" }), "账户已暂停");
  assert.equal(accessText({ ...user, tier: "vvip", paid_until: null, lifetime: true }), "永久有效");
});

test("server pool prefers the last good server and skips failed ones", () => {
  let now = 0;
  const pool = new ServerPool(["https://a", "https://b"], 1000, () => now);
  assert.deepEqual(pool.ordered(), ["https://a", "https://b"]);
  pool.markBad("https://a");
  assert.deepEqual(pool.ordered(), ["https://b", "https://a"]);
  pool.markGood("https://b");
  now = 5000;
  assert.deepEqual(pool.ordered(), ["https://b", "https://a"]);
});

function response(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

test("api client fails over on network errors and 5xx, not on 4xx", async () => {
  const calls: string[] = [];
  const fetchImpl = async (url: string) => {
    calls.push(url);
    if (url.startsWith("https://a")) {
      throw new TypeError("network down");
    }
    if (url.includes("/api/me")) {
      return response(401, { detail: "invalid or expired token" });
    }
    if (url.includes("/api/watch")) {
      return response(409, { detail: { code: "device_limit", message: "bound" } });
    }
    if (url.includes("/api/signals")) {
      return response(403, { detail: { code: "not_entitled", status: "active", paid_until: "2026-01-01" } });
    }
    return response(200, { token: "t", user: { id: 1 } });
  };
  const api = new ApiClient(new ServerPool(["https://a", "https://b"]), fetchImpl);
  const login = await api.login("13800000001", "secret123", { id: "device-0001", name: "test", platform: "android" });
  assert.equal(login.token, "t");
  assert.deepEqual(calls, ["https://a/api/login", "https://b/api/login"]);
  api.token = "t";
  await assert.rejects(api.me(), (error: unknown) => error instanceof ApiError && error.status === 401);
  await assert.rejects(api.signals(), (error: unknown) => isNotEntitled(error));
  await assert.rejects(api.watch(), (error: unknown) => isDeviceLimit(error));
  assert.equal(api.liveUrl(), "wss://b/ws?token=t");

  const down = new ApiClient(new ServerPool(["https://a"]), async () => response(503, {}));
  await assert.rejects(down.me(), (error: unknown) => error instanceof NetworkError);
});

test("registration sends the account, the code and this device", async () => {
  const bodies: Record<string, unknown>[] = [];
  const api = new ApiClient(new ServerPool(["https://a"]), async (url, init) => {
    bodies.push({ url, ...JSON.parse(init.body ?? "{}") });
    if (url.endsWith("/api/codes")) {
      return { status: 202, ok: true, json: async () => ({ channel: "email", expires_in: 600, resend_after: 60 }) };
    }
    if (url.endsWith("/api/register") && JSON.parse(init.body ?? "{}").code !== "123456") {
      return { status: 400, ok: false, json: async () => ({ detail: { code: "code_invalid" } }) };
    }
    return { status: 200, ok: true, json: async () => ({ token: "t", user: { id: 2, tier: "trial" } }) };
  });
  const device = { id: "device-0001", name: "Mate 70", platform: "harmony" as const };
  assert.equal((await api.sendCode("a@example.com", "register")).resend_after, 60);
  await assert.rejects(api.register("a@example.com", "000000", "secret123", device),
    (error: unknown) => errorCode(error) === "code_invalid");
  assert.equal((await api.register("a@example.com", "123456", "secret123", device)).user.tier, "trial");
  assert.deepEqual(bodies[2], {
    url: "https://a/api/register", account: "a@example.com", code: "123456", password: "secret123",
    device_id: "device-0001", device_name: "Mate 70", platform: "harmony",
  });
  await api.resetPassword("13800000001", "654321", "brand-new-1");
  assert.deepEqual(bodies[3], { url: "https://a/api/password/reset", account: "13800000001", code: "654321",
    password: "brand-new-1" });
  await api.loginWithCode("13800000001", "112233", device);
  assert.deepEqual(bodies[4], { url: "https://a/api/login/code", account: "13800000001", code: "112233",
    device_id: "device-0001", device_name: "Mate 70", platform: "harmony" });
  assert.equal(accountKind("a@example.com"), "email");
  assert.equal(accountKind("+86 138 0000 0001"), "phone");
});

test("api client hands headers, body and timeout to the injected transport", async () => {
  const seen: HttpRequest[] = [];
  const api = new ApiClient(new ServerPool(["https://a"]), async (_url, init) => {
    seen.push(init);
    return { status: 409, ok: false, json: async () => ({ detail: { code: "code_invalid" } }) };
  }, 2500);
  api.token = "t";
  await assert.rejects(api.request("POST", "/api/register", { account: "x" }),
    (error: unknown) => errorCode(error) === "code_invalid");
  assert.deepEqual(seen, [{
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: "Bearer t" },
    body: JSON.stringify({ account: "x" }),
    timeoutMs: 2500,
  }]);
});

class FakeSocket implements SocketLike {
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  sent: string[] = [];
  closed = false;
  constructor(readonly url: string) {}
  send(data: string) { this.sent.push(data); }
  close() { this.closed = true; }
}

function manualTimers() {
  const pending: { callback: () => void; ms: number; interval: boolean }[] = [];
  const timers: Timers = {
    setTimeout: (callback, ms) => { const t = { callback, ms, interval: false }; pending.push(t); return t; },
    clearTimeout: (handle) => { pending.splice(pending.indexOf(handle as never), 1); },
    setInterval: (callback, ms) => { const t = { callback, ms, interval: true }; pending.push(t); return t; },
    clearInterval: (handle) => { pending.splice(pending.indexOf(handle as never), 1); },
  };
  return { timers, pending };
}

test("live client reconnects with backoff, pings, and stops when denied", () => {
  assert.deepEqual([0, 1, 2, 10].map(reconnectDelay), [1000, 2000, 4000, 30000]);
  const sockets: FakeSocket[] = [];
  const messages: LiveMessage[] = [];
  const failed: string[] = [];
  const { timers, pending } = manualTimers();
  const client = new LiveClient(() => "wss://b/ws?token=t", (url) => {
    const socket = new FakeSocket(url);
    sockets.push(socket);
    return socket;
  }, { onMessage: (m) => messages.push(m), onConnectFailed: (url) => failed.push(url) }, timers, 25_000);

  client.start();
  sockets[0].onclose?.();
  assert.deepEqual(failed, ["wss://b/ws?token=t"]);
  assert.equal(pending[0].ms, 1000);
  pending[0].callback();
  pending.splice(0, 1);
  const socket = sockets[1];
  socket.onopen?.();
  assert.equal(pending.find((t) => t.interval)?.ms, 25_000);
  pending.find((t) => t.interval)?.callback();
  assert.deepEqual(socket.sent, ["ping"]);
  socket.onmessage?.({ data: JSON.stringify({ type: "signal", signal: signal(7) }) });
  socket.onmessage?.({ data: "not json" });
  socket.onmessage?.({ data: JSON.stringify({ type: "denied", status: "active", paid_until: "2026-01-01" }) });
  assert.deepEqual(messages.map((m) => m.type), ["signal", "denied"]);
  assert.equal(socket.closed, true);
  assert.equal(pending.length, 0);
});

test("live client drops a connection that stopped answering and ignores replaced sockets", () => {
  const sockets: FakeSocket[] = [];
  const statuses: string[] = [];
  const { timers, pending } = manualTimers();
  const client = new LiveClient(() => "wss://b/ws?token=t", (url) => {
    const socket = new FakeSocket(url);
    sockets.push(socket);
    return socket;
  }, { onMessage: () => undefined, onStatus: (s) => statuses.push(s) }, timers, 25_000);
  client.start();
  sockets[0].onopen?.();
  const beat = () => pending.find((t) => t.interval)?.callback();
  beat();
  sockets[0].onmessage?.({ data: JSON.stringify({ type: "pong" }) });
  beat();
  assert.deepEqual(sockets[0].sent, ["ping", "ping"]);
  // no pong to the second ping by the third: closed, and a reconnect is scheduled
  beat();
  assert.equal(sockets[0].closed, true);
  assert.equal(statuses.at(-1), "offline");
  assert.ok(pending.some((t) => !t.interval && t.ms === 1000));
  // stopped while connecting (the app left the screen): a late open changes nothing
  pending.find((t) => !t.interval)?.callback();
  client.stop();
  sockets[1].onopen?.();
  assert.equal(statuses.at(-1), "connecting");
  assert.equal(pending.filter((t) => t.interval).length, 0);
});

test("follow, add, reduce and clear of one stock become one trade", () => {
  const trades = buildTrades([
    signal(1, { action: "follow", position_pct: 20, price_ref: 1500, created_at: "2026-11-04T02:00:00Z" }),
    signal(2, { action: "watch", code: "300750.XSHE" }),
    signal(3, { action: "follow", code: "300750.XSHE", name: "宁德时代", price_ref: 200 }),
    signal(4, { action: "add", position_pct: 30, price_ref: 1530 }),
    signal(5, { action: "reduce", position_pct: 10, price_ref: 1600, entry_price: 1510 }),
    signal(6, { action: "follow", code: "000001.XSHE", name: "平安银行", price_ref: 11 }),
    signal(7, { action: "retract" as Signal["action"], retracted: true }),
    signal(8, { action: "clear", position_pct: 0, price_ref: 1680, entry_price: 1510, change_pct: 11.26,
      held_days: 6, created_at: "2026-11-10T02:00:00Z" }),
    signal(9, { action: "follow", price_ref: 1650 }),
    signal(10, { action: "add", code: "000001.XSHE", position_pct: 20, retracted: true }),
  ]);
  assert.deepEqual(trades.map((t) => [t.code, t.tickets.map((x) => x.id)]), [
    ["600519.XSHG", [9]], ["000001.XSHE", [6]], ["300750.XSHE", [3]], ["600519.XSHG", [1, 4, 5, 8]],
  ]);
  const closed = trades[3];
  assert.equal(closed.closedAt, "2026-11-10T02:00:00Z");
  assert.equal(closed.openedAt, "2026-11-04T02:00:00Z");
  assert.deepEqual([closed.followPrice, closed.entryPrice, closed.exitPrice], [1500, 1510, 1680]);
  assert.deepEqual([closed.changePct, closed.heldDays, closed.positionPct, closed.latestId], [11.26, 6, 0, 8]);
  assert.deepEqual([trades[1].closedAt, trades[1].positionPct, trades[1].entryPrice], [null, 20, 11]);
  assert.equal(hasUnread(closed, 7), true);
  assert.equal(hasUnread(trades[2], 7), false);
});

test("the quote page of a stock on each exchange", () => {
  assert.equal(quotePageUrl("600519.XSHG"), "https://wap.eastmoney.com/quote/stock/1.600519.html");
  assert.equal(quotePageUrl("300750.XSHE"), "https://wap.eastmoney.com/quote/stock/0.300750.html");
  assert.equal(quotePageUrl("920019.BJ"), "https://wap.eastmoney.com/quote/stock/0.920019.html");
  assert.equal(quotePageUrl("688981"), "https://wap.eastmoney.com/quote/stock/1.688981.html");
});

test("picks: a trade floats against the average entry, a watch item against its pool price", () => {
  const now = Date.parse("2026-11-05T02:00:00Z");
  const signals = [
    signal(1, { action: "follow", position_pct: 20, price_ref: 100 }),
    signal(2, { action: "watch", code: "300750.XSHE", name: "宁德时代", price_ref: 200,
      expires_at: "2026-11-06T07:00:00+00:00" }),
    signal(3, { action: "watch", code: "000001.XSHE", name: "平安银行", price_ref: 10,
      expires_at: "2026-11-04T07:00:00+00:00" }),
    signal(4, { action: "follow", code: "688981.XSHG", name: "中芯国际", price_ref: 50 }),
    signal(5, { action: "clear", code: "688981.XSHG", position_pct: 0, price_ref: 60, change_pct: 20 }),
  ];
  const trades = buildTrades(signals);
  const quote = (code: string, price: number) => ({ code, name: "", price, prev_close: price, change_pct: 0, time: "" });
  const quotes = { "600519.XSHG": quote("600519.XSHG", 110), "300750.XSHE": quote("300750.XSHE", 190) };
  const positions = [{ code: "600519.XSHG", name: "", position_pct: 20, entry_price: 104, opened_at: "", signal_ids: [1], strategy: "" }];
  const picks = [1, 2, 3, 4, 99].map((id) => ({ signal_id: id, created_at: "2026-11-04T03:00:00Z",
    position_pct: id === 1 ? 10 : PICK_DEFAULT_POSITION, state: id === 4 ? "kept" as const : "active" as const }));
  const rows = pickRows(picks, signals, trades, quotes, positions, now);
  // the expired watch item (3) is gone like in the watch pool
  assert.deepEqual(rows.map((row) => [row.signalId, row.kind, row.state, row.positionPct, row.changePct?.toFixed(2) ?? null]), [
    [1, "trade", "following", 10, "5.77"],
    [2, "watch", "watching", 30, "-5.00"],
    [4, "trade", "closed", 30, "20.00"],
  ]);
  assert.equal(tradeChange(trades.find((t) => t.code === "600519.XSHG")!, quotes["600519.XSHG"])?.toFixed(2), "10.00");
  const summary = summarize(rows.map((row) => row.changePct));
  assert.deepEqual([summary.count, summary.measured, summary.up, summary.down], [3, 3, 2, 1]);
  assert.equal(summary.averagePct?.toFixed(2), "6.92");
  // weighted by the positions: (5.77 * 10 - 5 * 30 + 20 * 30) / 70
  const weighted = summarize(rows.map((row) => row.changePct), rows.map((row) => row.positionPct));
  assert.equal(weighted.averagePct?.toFixed(2), "7.25");
  assert.equal(summarize([]).averagePct, null);
  // four active picks fill the limit; a kept (closed) one does not count
  assert.equal(PICK_MAX_ACTIVE, 4);
  assert.equal(activePicks(picks), 4);
  assert.equal(canPickMore(picks), false);
  assert.equal(canPickMore(picks.slice(1)), true);
  assert.equal(parsePosition("", PICK_DEFAULT_POSITION), 30);
  assert.equal(parsePosition(" 15% ", PICK_DEFAULT_POSITION), 15);
  assert.equal(parsePosition("0", PICK_DEFAULT_POSITION), null);
  assert.equal(parsePosition("120", PICK_DEFAULT_POSITION), null);
  assert.equal(parsePosition("abc", PICK_DEFAULT_POSITION), null);
});

test("the 跟仓 tab keeps open trades and this month's, the pool drops items at their expiry", () => {
  const now = Date.parse("2026-12-11T02:00:00Z");
  const signals = [
    signal(1, { action: "follow", code: "600519.XSHG", created_at: "2026-11-03T02:00:00+00:00" }),
    signal(2, { action: "follow", code: "300750.XSHE", created_at: "2026-11-03T02:00:00+00:00" }),
    // cleared on 1 December 07:30 China time, this month
    signal(3, { action: "clear", code: "300750.XSHE", position_pct: 0, created_at: "2026-11-30T23:30:00+00:00" }),
    signal(4, { action: "follow", code: "000001.XSHE", created_at: "2026-11-03T02:00:00+00:00" }),
    // cleared on 30 November 23:00 China time, last month
    signal(5, { action: "clear", code: "000001.XSHE", position_pct: 0, created_at: "2026-11-30T15:00:00+00:00" }),
    signal(6, { action: "watch", code: "601318.XSHG", expires_at: "2026-12-11T07:00:00+00:00" }),
    signal(7, { action: "watch", code: "600036.XSHG", expires_at: "2026-12-12T07:00:00+00:00" }),
  ];
  assert.deepEqual(monthTrades(buildTrades(signals), now).map((trade) => trade.code).sort(), ["300750.XSHE", "600519.XSHG"]);
  assert.equal(chinaMonthStart(now), Date.parse("2026-11-30T16:00:00Z"));
  assert.equal(nextExpiry(signals, now), Date.parse("2026-12-11T07:00:00Z"));
  assert.equal(nextExpiry(signals, Date.parse("2026-12-12T08:00:00Z")), null);
  assert.equal(clockTime(Date.parse("2026-12-11T02:03:04Z")), "10:03:04");
});

test("a sideways swipe moves one tab, an up-and-down one does not", () => {
  const tabs = ["watch", "trades", "picks"] as const;
  assert.equal(swipeStep(-(SWIPE_MIN_DISTANCE + 1), 5), 1);
  assert.equal(swipeStep(SWIPE_MIN_DISTANCE + 1, 5), -1);
  assert.equal(swipeStep(SWIPE_MIN_DISTANCE - 1, 0), 0);
  assert.equal(swipeStep(SWIPE_MIN_DISTANCE + 1, SWIPE_MIN_DISTANCE), 0);
  assert.equal(isSideways(30, 5), true);
  assert.equal(isSideways(30, 20), false);
  assert.equal(adjacent(tabs, "trades", 1), "picks");
  assert.equal(adjacent(tabs, "trades", -1), "watch");
  assert.equal(adjacent(tabs, "picks", 1), "picks");
  assert.equal(adjacent(tabs, "watch", -1), "watch");
});

test("plans and orders read as the member sees them", async () => {
  assert.equal(priceText(399), "¥399");
  assert.equal(priceText(99.5), "¥99.50");
  assert.equal(termText({ months: 3 }), "3 个月");
  assert.equal(termText({ months: 24 }), "2 年");
  assert.equal(termText({ months: null }), "永久");
  assert.equal(devicesText({ device_limit: 0 }), "设备数不限");
  const order: Order = { id: 1, tier: "high", label: "高端用户", months: 3, price: 399, status: "rejected",
    member_note: "", admin_note: "未收到款", created_at: "2026-12-09T08:00:00+00:00", decided_at: null };
  assert.equal(orderText(order), "未通过：未收到款");
  assert.equal(hasPending([order, { ...order, status: "pending" }]), true);
  assert.equal(hasPending([order]), false);

  const calls: { method: string; url: string; body: unknown }[] = [];
  const api = new ApiClient(new ServerPool(["https://a"]), async (url, init) => {
    calls.push({ method: init.method, url, body: init.body ? JSON.parse(init.body) : null });
    return { status: 200, ok: true, json: async () => ({}) };
  });
  await api.createOrder("high", 399, "张三 1234");
  await api.cancelOrder(7);
  assert.deepEqual(calls, [
    { method: "POST", url: "https://a/api/orders", body: { tier: "high", amount: 399, note: "张三 1234" } },
    { method: "DELETE", url: "https://a/api/orders/7", body: null },
  ]);
});

test("the chart puts each candle and each ticket's line in place", () => {
  const bars = [
    { date: "2026-11-02", open: 10, close: 12, high: 13, low: 9, volume: 1 },
    { date: "2026-11-03", open: 12, close: 11, high: 12, low: 10, volume: 1 },
    { date: "2026-11-05", open: 11, close: 13, high: 13, low: 11, volume: 1 },
  ];
  const marks = [
    { date: "2026-11-02", action: "follow" as const, price: 10, signal_id: 1 },
    // published on the 4th, a closed day: on the next trading day's bar
    { date: "2026-11-04", action: "clear" as const, price: 12, signal_id: 2 },
  ];
  const layout = chartLayout(bars, marks, 300, 40);
  assert.equal(layout.high, 13);
  assert.equal(layout.low, 9);
  assert.deepEqual(layout.candles.map((c) => c.up), [true, false, true]);
  assert.equal(layout.candles[0].wickTop, 0);
  assert.equal(layout.candles[0].wickHeight, 40);
  assert.equal(layout.candles[0].bodyTop, 10);
  assert.deepEqual(layout.marks.map((m) => [m.index, m.x]), [[0, 50], [2, 250]]);
  assert.equal(markIndex(bars, "2026-11-04"), 2);
  const all = { start: 0, count: 3 };
  assert.equal(barAt(all, 300, 299), 2);
  assert.equal(barAt(all, 300, -5), 0);
  assert.equal(barAt({ start: 0, count: 0 }, 300, 10), null);
  assert.equal(barAt(all, 300, Number.NaN), null);
  assert.equal(barAt(all, 300, undefined), null);
  assert.equal(barChange(bars, 0), null);
  assert.equal(Number(barChange(bars, 2)?.toFixed(2)), 18.18);
  assert.deepEqual(chartLayout([], marks, 300, 40).candles, []);
  // the last two bars only: the first ticket's line is off screen, the scale is theirs
  const right = chartLayout(bars, marks, 200, 40, { start: 1, count: 2 });
  assert.deepEqual([right.candles.length, right.high, right.low], [2, 13, 10]);
  assert.deepEqual(right.marks.map((m) => [m.index, m.x]), [[2, 150]]);
  assert.equal(barAt({ start: 1, count: 2 }, 200, 10), 1);
  // published after the last bar (a weekend): a place of its own right of the last candle
  const later = chartLayout(bars, [...marks, { date: "2026-12-19", action: "follow" as const, price: 13, signal_id: 3 }], 400, 40);
  assert.equal(later.slots, 4);
  assert.deepEqual(later.marks.map((m) => [m.index, m.x]), [[0, 50], [2, 250], [3, 350]]);
  assert.equal(barAt(all, 400, 390, later.slots), 2);
  // not while the last bar is off screen
  assert.equal(chartLayout(bars, [...marks, { date: "2026-12-19", action: "follow" as const, price: 13, signal_id: 3 }], 200, 40,
    { start: 0, count: 2 }).slots, 2);
});

test("the chart's window drags, zooms and keeps ticket labels apart", () => {
  assert.deepEqual(latestWindow(120), { start: 80, count: 40 });
  assert.deepEqual(latestWindow(25), { start: 0, count: 25 });
  // a finger dragged right by a quarter of the width shows ten earlier days
  assert.deepEqual(panWindow({ start: 80, count: 40 }, 120, 75, 300), { start: 70, count: 40 });
  assert.deepEqual(panWindow({ start: 80, count: 40 }, 120, -300, 300), { start: 80, count: 40 });
  assert.deepEqual(panWindow({ start: 5, count: 40 }, 120, 300, 300), { start: 0, count: 40 });
  assert.deepEqual(zoomWindow({ start: 80, count: 40 }, 120, -1), { start: 90, count: 30 });
  assert.deepEqual(zoomWindow({ start: 80, count: 40 }, 120, 1), { start: 60, count: 60 });
  assert.deepEqual(zoomWindow({ start: 0, count: 120 }, 120, 1), { start: 0, count: 120 });
  assert.deepEqual(zoomWindow({ start: 0, count: 50 }, 50, -1), { start: 10, count: 40 });
  assert.deepEqual(zoomWindow({ start: 90, count: 20 }, 120, -1), { start: 90, count: 20 });
  // tickets on following days (8 px apart) go to a second row; the same day shares one label
  const rows = labelRows([
    { x: 4, action: "watch", index: 0 }, { x: 4, action: "follow", index: 0 },
    { x: 12, action: "add", index: 1 }, { x: 20, action: "reduce", index: 2 },
    { x: 100, action: "clear", index: 12 },
  ]);
  assert.deepEqual(rows.map((label) => [label.actions.join("+"), label.row]),
    [["watch+follow", 0], ["add", 1], ["reduce", 2], ["clear", 0]]);
  assert.equal(labelRows([1, 2, 3, 4].map((i) => ({ x: i * 2, action: "add" as const, index: i }))).at(-1)?.row, 0);
});
