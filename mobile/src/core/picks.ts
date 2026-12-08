import { PICK_MAX_ACTIVE, PICK_MAX_POSITION, PICK_MIN_POSITION } from "./constants";
import { changeSince } from "./format";
import { isActiveWatch } from "./signals";
import { tradeChange, type Trade } from "./trades";
import type { Pick, Position, Quote, Signal } from "./types";

// A member's pick with its position and its return so far: a watch item since it
// entered the pool, a trade since its follow ticket. A simulation; no broker account.
export interface PickRow {
  signalId: number;
  kind: "watch" | "trade";
  code: string;
  name: string;
  pickedAt: string;
  // % of the account the member put in
  positionPct: number;
  // watching / following: still moving and counted towards the limit; closed: the result is final
  state: "watching" | "following" | "closed";
  changePct: number | null;
}

export interface PickSummary {
  count: number;
  // the rows with a return
  measured: number;
  // weighted by the positions when they are given
  averagePct: number | null;
  up: number;
  down: number;
}

// The picks the member sees: an expired watch item is gone, like in the watch pool.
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
        positionPct: pick.position_pct, state: trade.closedAt === null ? "following" : "closed",
        changePct: tradeChange(trade, quotes[trade.code], positionByCode.get(trade.code)),
      });
      continue;
    }
    const signal = signalById.get(pick.signal_id);
    if (signal && signal.action === "watch" && isActiveWatch(signal, now)) {
      rows.push({
        signalId: pick.signal_id, kind: "watch", code: signal.code, name: signal.name, pickedAt: pick.created_at,
        positionPct: pick.position_pct, state: "watching",
        changePct: changeSince(quotes[signal.code]?.price, signal.price_ref),
      });
    }
  }
  return rows;
}

// the picks that count towards PICK_MAX_ACTIVE: in the pool or open
export function activePicks(picks: Pick[]): number {
  return picks.filter((pick) => pick.state === "active").length;
}

export function canPickMore(picks: Pick[]): boolean {
  return activePicks(picks) < PICK_MAX_ACTIVE;
}

// a typed position: a number within the allowed range, null otherwise ("" is the default)
export function parsePosition(text: string, fallback: number): number | null {
  if (!text.trim()) {
    return fallback;
  }
  const value = Number(text.trim().replace(/%$/, ""));
  return Number.isFinite(value) && value >= PICK_MIN_POSITION && value <= PICK_MAX_POSITION ? value : null;
}

export function summarize(changes: (number | null)[], weights?: number[]): PickSummary {
  const measured = changes.map((change, i) => ({ change, weight: weights ? weights[i] : 1 }))
    .filter((item): item is { change: number; weight: number } => item.change !== null);
  const total = measured.reduce((sum, item) => sum + item.weight, 0);
  return {
    count: changes.length,
    measured: measured.length,
    averagePct: measured.length && total ? measured.reduce((sum, item) => sum + item.change * item.weight, 0) / total : null,
    up: measured.filter((item) => item.change > 0).length,
    down: measured.filter((item) => item.change < 0).length,
  };
}
