import { changeSince } from "./format";
import { isActiveWatch } from "./signals";
import { tradeChange, type Trade } from "./trades";
import type { Pick, Position, Quote, Signal } from "./types";

// A member's pick with its return so far: a watch item since it entered the
// pool, a trade since its follow ticket. A simulation; no broker account.
export interface PickRow {
  signalId: number;
  kind: "watch" | "trade";
  code: string;
  name: string;
  pickedAt: string;
  // watching / following: still moving; closed: the trade's result is final
  state: "watching" | "expired" | "following" | "closed";
  changePct: number | null;
}

export interface PickSummary {
  count: number;
  // the rows with a return
  measured: number;
  averagePct: number | null;
  up: number;
  down: number;
}

export function pickRows(
  picks: Pick[], signals: Signal[], trades: Trade[], quotes: Record<string, Quote>,
  positions: Position[], now: number,
): PickRow[] {
  const signalById = new Map(signals.map((signal) => [signal.id, signal]));
  const tradeByFollow = new Map(trades.map((trade) => [trade.tickets[0].id, trade]));
  const positionByCode = new Map(positions.map((position) => [position.code, position]));
  const rows: PickRow[] = [];
  for (const pick of picks) {
    const trade = tradeByFollow.get(pick.signal_id);
    if (trade) {
      rows.push({
        signalId: pick.signal_id, kind: "trade", code: trade.code, name: trade.name, pickedAt: pick.created_at,
        state: trade.closedAt === null ? "following" : "closed",
        changePct: tradeChange(trade, quotes[trade.code], positionByCode.get(trade.code)),
      });
      continue;
    }
    const signal = signalById.get(pick.signal_id);
    if (signal && signal.action === "watch") {
      rows.push({
        signalId: pick.signal_id, kind: "watch", code: signal.code, name: signal.name, pickedAt: pick.created_at,
        state: isActiveWatch(signal, now) ? "watching" : "expired",
        changePct: changeSince(quotes[signal.code]?.price, signal.price_ref),
      });
    }
  }
  return rows;
}

export function summarize(changes: (number | null)[]): PickSummary {
  const measured = changes.filter((change): change is number => change !== null);
  return {
    count: changes.length,
    measured: measured.length,
    averagePct: measured.length ? measured.reduce((sum, change) => sum + change, 0) / measured.length : null,
    up: measured.filter((change) => change > 0).length,
    down: measured.filter((change) => change < 0).length,
  };
}
