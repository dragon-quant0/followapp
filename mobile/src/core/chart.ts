// Where each candle and each ticket's line goes on a chart of width x height.
import type { Bar, ChartMark, SignalAction } from "./types";

export interface Candle {
  x: number;
  width: number;
  bodyTop: number;
  bodyHeight: number;
  wickTop: number;
  wickHeight: number;
  up: boolean;
}

export interface MarkLine {
  x: number;
  action: SignalAction;
  index: number;
}

export interface ChartLayout {
  candles: Candle[];
  marks: MarkLine[];
  high: number;
  low: number;
}

// the bar of a ticket: its day, or the next trading day when it was published on a closed one
export function markIndex(bars: Bar[], date: string): number {
  return bars.findIndex((bar) => bar.date >= date);
}

export function chartLayout(bars: Bar[], marks: ChartMark[], width: number, height: number): ChartLayout {
  if (!bars.length || width <= 0 || height <= 0) {
    return { candles: [], marks: [], high: 0, low: 0 };
  }
  const high = Math.max(...bars.map((bar) => bar.high));
  const low = Math.min(...bars.map((bar) => bar.low));
  const span = high - low || 1;
  const step = width / bars.length;
  const body = Math.max(1, step * 0.7);
  const y = (price: number) => ((high - price) / span) * height;
  const candles = bars.map((bar, i) => {
    const top = y(Math.max(bar.open, bar.close));
    const bottom = y(Math.min(bar.open, bar.close));
    return {
      x: i * step + (step - body) / 2, width: body,
      bodyTop: top, bodyHeight: Math.max(1, bottom - top),
      wickTop: y(bar.high), wickHeight: Math.max(1, y(bar.low) - y(bar.high)),
      up: bar.close >= bar.open,
    };
  });
  const lines = marks.map((mark) => ({ action: mark.action, index: markIndex(bars, mark.date) }))
    .filter((mark) => mark.index >= 0)
    .map((mark) => ({ ...mark, x: mark.index * step + step / 2 }));
  return { candles, marks: lines, high, low };
}

export function barAt(count: number, width: number, x: number | undefined): number | null {
  if (!count || width <= 0 || x === undefined || !Number.isFinite(x)) {
    return null;
  }
  return Math.min(count - 1, Math.max(0, Math.floor((x / width) * count)));
}

// a bar's change against the close before it
export function barChange(bars: Bar[], index: number): number | null {
  const before = bars[index - 1];
  return before && before.close ? (bars[index].close / before.close - 1) * 100 : null;
}
