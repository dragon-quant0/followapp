import type { Category, LiveMessage, Signal } from "./types";

const CATEGORIES: Record<Signal["action"], Category> = {
  watch: "watch",
  follow: "follow",
  add: "follow",
  reduce: "exit",
  clear: "exit",
};

export function categoryOf(signal: Signal): Category {
  return CATEGORIES[signal.action];
}

// Newest first; a signal seen again (e.g. retracted) replaces the old copy.
export function mergeSignals(current: Signal[], incoming: Signal[]): Signal[] {
  const byId = new Map<number, Signal>();
  for (const signal of current) {
    byId.set(signal.id, signal);
  }
  for (const signal of incoming) {
    byId.set(signal.id, signal);
  }
  return [...byId.values()].sort((a, b) => b.id - a.id);
}

export function applyLiveMessage(current: Signal[], message: LiveMessage): Signal[] {
  if (message.type === "signal" || message.type === "retract") {
    return mergeSignals(current, [message.signal]);
  }
  if (message.type === "signals") {
    return mergeSignals(current, message.signals);
  }
  return current;
}

export function isActiveWatch(signal: Signal, now: number): boolean {
  return (
    signal.action === "watch" &&
    !signal.retracted &&
    signal.expires_at !== null &&
    new Date(signal.expires_at).getTime() > now
  );
}

// when the next watch item in the pool expires (ms), null when none will
export function nextExpiry(signals: Signal[], now: number): number | null {
  const times = signals.filter((signal) => isActiveWatch(signal, now))
    .map((signal) => new Date(signal.expires_at as string).getTime());
  return times.length ? Math.min(...times) : null;
}

export function byCategory(signals: Signal[], category: Category, now: number): Signal[] {
  if (category === "watch") {
    return signals.filter((signal) => isActiveWatch(signal, now));
  }
  return signals.filter((signal) => categoryOf(signal) === category);
}

export function latestId(signals: Signal[]): number {
  return signals.reduce((max, signal) => Math.max(max, signal.id), 0);
}

export function unreadCount(signals: Signal[], lastSeenId: number): number {
  return signals.filter((signal) => signal.id > lastSeenId && !signal.retracted).length;
}
