import { changeSince } from "./format";
import type { Position, Quote, Signal } from "./types";

// A follow ticket and what came after it on the same stock (add, reduce) up to
// the clear: one entry for the member instead of separate follow and exit tickets.
export interface Trade {
  code: string;
  name: string;
  // oldest first
  tickets: Signal[];
  openedAt: string;
  closedAt: string | null;
  positionPct: number;
  followPrice: number | null;
  // the average entry the server reported with the latest exit ticket
  entryPrice: number | null;
  exitPrice: number | null;
  changePct: number | null;
  heldDays: number | null;
  latestId: number;
}

export function buildTrades(signals: Signal[]): Trade[] {
  const open = new Map<string, Trade>();
  const trades: Trade[] = [];
  const tickets = signals
    .filter((signal) => signal.action !== "watch" && !signal.retracted)
    .sort((a, b) => a.id - b.id);
  for (const signal of tickets) {
    let trade = open.get(signal.code);
    if (!trade || signal.action === "follow") {
      trade = {
        code: signal.code, name: signal.name, tickets: [], openedAt: signal.created_at, closedAt: null,
        positionPct: 0, followPrice: signal.price_ref, entryPrice: signal.price_ref, exitPrice: null,
        changePct: null, heldDays: null, latestId: signal.id,
      };
      trades.push(trade);
      open.set(signal.code, trade);
    }
    trade.tickets.push(signal);
    trade.latestId = signal.id;
    trade.name = signal.name || trade.name;
    trade.positionPct = signal.position_pct;
    if (signal.entry_price !== null) {
      trade.entryPrice = signal.entry_price;
    }
    if (signal.action === "reduce" || signal.action === "clear") {
      trade.exitPrice = signal.price_ref;
    }
    if (signal.action === "clear") {
      trade.closedAt = signal.created_at;
      trade.changePct = signal.change_pct;
      trade.heldDays = signal.held_days;
      trade.positionPct = 0;
      open.delete(signal.code);
    }
  }
  // Open positions first; within each group the latest activity first.
  return trades.sort(
    (a, b) => Number(a.closedAt !== null) - Number(b.closedAt !== null) || b.latestId - a.latestId,
  );
}

// how long a cleared trade stays on the 跟仓 tab (and a pick of it on 自选); the earlier ones
// are in the monthly statements
export const RECENT_TRADE_DAYS = 15;

// The 跟仓 tab: the open trades and those cleared in the last RECENT_TRADE_DAYS days.
export function recentTrades(trades: Trade[], now: number): Trade[] {
  const since = now - RECENT_TRADE_DAYS * 24 * 3600 * 1000;
  return trades.filter((trade) => trade.closedAt === null || new Date(trade.closedAt).getTime() >= since);
}

export function hasUnread(trade: Trade, lastSeenId: number): boolean {
  return trade.tickets.some((ticket) => ticket.id > lastSeenId);
}

// The trade's return: an open one floats against the average entry at the live
// price, a closed one has its result.
export function tradeChange(trade: Trade, quote?: Quote, position?: Position): number | null {
  if (trade.closedAt !== null) {
    return trade.changePct;
  }
  return changeSince(quote?.price, position?.entry_price ?? trade.entryPrice);
}
