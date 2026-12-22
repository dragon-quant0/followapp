// Where each candle and each ticket's line goes on a chart of width x height,
// for the bars of a window that the member drags and zooms.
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

// the tickets of one day above the chart (one letter each), in the first row where
// they do not overlap a label to their left
export interface MarkLabel {
  x: number;
  row: number;
  actions: SignalAction[];
}

export interface ChartLayout {
  candles: Candle[];
  marks: MarkLine[];
  labels: MarkLabel[];
  rows: number;
  high: number;
  low: number;
  // the places across: the bars, and one more for tickets after the last bar
  slots: number;
}

// the bars on screen: [start, start + count) of all bars
export interface ChartWindow {
  start: number;
  count: number;
}

// how many bars the zoom shows; the chart opens on the latest DEFAULT_BARS
export const ZOOM_STEPS = [20, 30, 40, 60, 90, 120];
export const DEFAULT_BARS = 40;
// a label letter's width and the most rows of labels before they may overlap
export const LABEL_CHAR = 12;
export const LABEL_ROWS = 3;

// the bar of a ticket: its day, or the next trading day when it was published on a closed one
export function markIndex(bars: Bar[], date: string): number {
  return bars.findIndex((bar) => bar.date >= date);
}

export function clampWindow(total: number, start: number, count: number): ChartWindow {
  const size = Math.max(1, Math.min(total, Math.round(count)));
  return { start: Math.max(0, Math.min(total - size, Math.round(start))), count: size };
}

export function latestWindow(total: number, count = DEFAULT_BARS): ChartWindow {
  return clampWindow(total, total - count, count);
}

// dragging by dx pixels moves the bars with the finger: to the right shows earlier days
export function panWindow(from: ChartWindow, total: number, dx: number, width: number): ChartWindow {
  if (width <= 0) {
    return clampWindow(total, from.start, from.count);
  }
  return clampWindow(total, from.start - dx / (width / from.count), from.count);
}

// the next zoom step in (fewer bars, direction -1) or out (more, +1), keeping the last day on screen
export function zoomWindow(from: ChartWindow, total: number, direction: 1 | -1): ChartWindow {
  const steps = ZOOM_STEPS.filter((step) => step < total).concat(total);
  const at = steps.findIndex((step) => step >= from.count);
  const next = steps[Math.max(0, Math.min(steps.length - 1, (at < 0 ? steps.length - 1 : at) + direction))];
  return clampWindow(total, from.start + from.count - next, next);
}

export function labelRows(marks: MarkLine[], charWidth = LABEL_CHAR, maxRows = LABEL_ROWS): MarkLabel[] {
  const byIndex = new Map<number, MarkLabel>();
  for (const mark of marks) {
    const label = byIndex.get(mark.index);
    if (!label) {
      byIndex.set(mark.index, { x: mark.x, row: 0, actions: [mark.action] });
    } else if (!label.actions.includes(mark.action)) {
      label.actions.push(mark.action);
    }
  }
  const ends: number[] = [];
  return [...byIndex.values()].sort((a, b) => a.x - b.x).map((label) => {
    const half = (label.actions.length * charWidth) / 2;
    let row = ends.findIndex((end) => end <= label.x - half);
    if (row < 0) {
      row = ends.length < maxRows ? ends.length : ends.indexOf(Math.min(...ends));
    }
    ends[row] = label.x + half + 2;
    return { ...label, row };
  });
}

export function chartLayout(bars: Bar[], marks: ChartMark[], width: number, height: number,
  window: ChartWindow = { start: 0, count: bars.length }): ChartLayout {
  const shown = bars.slice(window.start, window.start + window.count);
  if (!shown.length || width <= 0 || height <= 0) {
    return { candles: [], marks: [], labels: [], rows: 0, high: 0, low: 0, slots: 0 };
  }
  const high = Math.max(...shown.map((bar) => bar.high));
  const low = Math.min(...shown.map((bar) => bar.low));
  const span = high - low || 1;
  // a ticket after the last bar (published while the market is closed, its trading day still
  // to come) has a place of its own right of the last candle, while that candle is on screen
  const last = bars[bars.length - 1].date;
  const pending = window.start + shown.length === bars.length && marks.some((mark) => mark.date > last);
  const slots = shown.length + (pending ? 1 : 0);
  const step = width / slots;
  const body = Math.max(1, step * 0.7);
  const y = (price: number) => ((high - price) / span) * height;
  const candles = shown.map((bar, i) => {
    const top = y(Math.max(bar.open, bar.close));
    const bottom = y(Math.min(bar.open, bar.close));
    return {
      x: i * step + (step - body) / 2, width: body,
      bodyTop: top, bodyHeight: Math.max(1, bottom - top),
      wickTop: y(bar.high), wickHeight: Math.max(1, y(bar.low) - y(bar.high)),
      up: bar.close >= bar.open,
    };
  });
  const lines = marks.map((mark) => ({ action: mark.action, index: mark.date > last ? bars.length : markIndex(bars, mark.date) }))
    .filter((mark) => mark.index >= window.start && mark.index < window.start + slots)
    .map((mark) => ({ ...mark, x: (mark.index - window.start) * step + step / 2 }));
  const labels = labelRows(lines);
  const rows = labels.length ? Math.max(...labels.map((label) => label.row)) + 1 : 0;
  return { candles, marks: lines, labels, rows, high, low, slots };
}

// the bar (an index into all bars) under x on a chart of the window's bars in slots places
// (the place after the last bar: that bar)
export function barAt(window: ChartWindow, width: number, x: number | undefined, slots = window.count): number | null {
  if (!window.count || width <= 0 || x === undefined || !Number.isFinite(x)) {
    return null;
  }
  return window.start + Math.min(window.count - 1, Math.max(0, Math.floor((x / width) * Math.max(slots, window.count))));
}

// a bar's change against the close before it
export function barChange(bars: Bar[], index: number): number | null {
  const before = bars[index - 1];
  return before && before.close ? (bars[index].close / before.close - 1) * 100 : null;
}
