import { useCallback, useEffect, useRef, useState } from "react";
import { AppState } from "react-native";

import { NetworkError } from "../core/api";
import { EXPIRY_REDRAW_MS, MAX_TIMER_MS, SIGNALS_LOADED } from "../core/constants";
import { describeSignal, quotePollInterval } from "../core/format";
import { zh } from "../core/i18n";
import { LiveClient, type LiveStatus, type SocketLike } from "../core/liveClient";
import { applyLiveMessage, latestId, mergeSignals, nextExpiry } from "../core/signals";
import type { LiveMessage, Position, Quote, Signal } from "../core/types";
import { loadLastSeenId, saveLastSeenId } from "../platform/storage";
import { api } from "./client";

export interface SignalEvents {
  // a new ticket while connected (the app open, or off screen during the session): title and text
  notice(title: string, text: string): void;
  onAuthError(failure: unknown): Promise<void>;
  // the membership ended while connected
  onDenied(): void;
}

// The tickets of an entitled member: loaded, kept live over the WebSocket while
// the app is in the foreground (and off screen while Android's service of the
// trading session runs: offScreen, src/state/useBackground.ts), caught up after
// every reconnect; the quotes of what the member looks at; what has been seen and
// acknowledged.
// band: the member's capital band; another one is another portfolio, loaded afresh
export function useSignals(active: boolean, events: SignalEvents, offScreen = false, band = "") {
  const keepOffScreen = useRef(offScreen);
  keepOffScreen.current = offScreen;
  const liveClient = useRef<LiveClient | null>(null);
  const [signals, setSignals] = useState<Signal[]>([]);
  const [positions, setPositions] = useState<Position[]>([]);
  const [quotes, setQuotes] = useState<Record<string, Quote>>({});
  const [live, setLive] = useState<LiveStatus>("offline");
  const [refreshing, setRefreshing] = useState(false);
  const [acked, setAcked] = useState<Set<number>>(new Set());
  const [lastSeenId, setLastSeenId] = useState(0);
  const [now, setNow] = useState(Date.now());
  const [foreground, setForeground] = useState(AppState.currentState === "active");
  // the newest ticket the app holds, for what a reconnect brings that it missed
  const knownLatest = useRef(0);
  knownLatest.current = latestId(signals);

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 60_000);
    const subscription = AppState.addEventListener("change", (state) => setForeground(state === "active"));
    return () => {
      clearInterval(timer);
      subscription.remove();
    };
  }, []);

  // the watch pool drops an item the moment it expires, not at the next minute
  useEffect(() => {
    const next = nextExpiry(signals, now);
    if (next === null || next - Date.now() > MAX_TIMER_MS) {
      return undefined;
    }
    const timer = setTimeout(() => setNow(Date.now()), Math.max(0, next - Date.now()) + EXPIRY_REDRAW_MS);
    return () => clearTimeout(timer);
  }, [signals, now]);

  useEffect(() => {
    if (active) {
      loadLastSeenId().then(setLastSeenId).catch(() => undefined);
    } else {
      setSignals([]);
      setPositions([]);
      setQuotes({});
    }
  }, [active]);

  // the admin moved the member to another band: none of the tickets held are its
  const shownBand = useRef(band);
  useEffect(() => {
    if (shownBand.current === band) {
      return;
    }
    shownBand.current = band;
    setSignals([]);
    setPositions([]);
    if (active) {
      void backfill();
      void refreshQuotes();
    }
  }, [band]);

  // missed: after a reconnect off screen, the tickets that came while the connection was down
  // ring like live ones (the service's notification), not only as unread rows
  const backfill = useCallback(async (missed = false) => {
    const before = knownLatest.current;
    try {
      const [fresh, open] = await Promise.all([api.signals(0, SIGNALS_LOADED, true), api.positions()]);
      setSignals((current) => mergeSignals(current, fresh));
      setPositions(open);
      const gone = missed && before > 0 && AppState.currentState !== "active"
        ? fresh.filter((signal) => signal.id > before && !signal.retracted) : [];
      if (gone.length > 0) {
        events.notice(zh.newSignal, gone.map(describeSignal).join("\n"));
      }
    } catch (failure) {
      if (!(failure instanceof NetworkError)) {
        await events.onAuthError(failure).catch(() => undefined);
      }
    }
  }, [events]);

  const onLiveMessage = useCallback((message: LiveMessage) => {
    setSignals((current) => applyLiveMessage(current, message));
    if (message.type === "signal") {
      events.notice(zh.newSignal, describeSignal(message.signal));
      api.positions().then(setPositions).catch(() => undefined);
    } else if (message.type === "signals") {
      events.notice(zh.watchUpdate, message.signals.map(describeSignal).join("\n"));
    } else if (message.type === "retract") {
      events.notice(zh.retractedSignal, describeSignal(message.signal));
      api.positions().then(setPositions).catch(() => undefined);
    } else if (message.type === "denied") {
      events.onDenied();
    } else if (message.type === "hello") {
      void backfill(true);
    }
  }, [backfill, events]);

  useEffect(() => {
    if (!active) {
      return;
    }
    const client = new LiveClient(
      () => api.liveUrl(),
      (url) => new WebSocket(url) as unknown as SocketLike,
      {
        onMessage: onLiveMessage,
        onStatus: setLive,
        // the server refuses an ended login before the socket opens, like a server that is
        // down: a request tells which (401: logged out; a network error: the pool moves on)
        onConnectFailed: () => void backfill(),
      },
    );
    client.start();
    liveClient.current = client;
    const subscription = AppState.addEventListener("change", (state) => {
      if (state === "active") {
        setNow(Date.now());
        client.start();
      } else if (!keepOffScreen.current) {
        client.stop();
        setLive("offline");
      }
    });
    return () => {
      subscription.remove();
      client.stop();
      liveClient.current = null;
    };
  }, [active, onLiveMessage, backfill]);
  // the service stopped (the close) while the app is off screen: the connection closes as usual
  useEffect(() => {
    if (!offScreen && AppState.currentState !== "active") {
      liveClient.current?.stop();
      setLive("offline");
    }
  }, [offScreen]);

  const refreshQuotes = useCallback(async () => {
    try {
      const list = await api.quotes();
      setQuotes(Object.fromEntries(list.map((quote) => [quote.code, quote])));
    } catch {
      // The next poll retries; auth failures are handled by the signal refresh.
    }
  }, []);

  useEffect(() => {
    if (!active) {
      return;
    }
    let timer: ReturnType<typeof setTimeout> | null = null;
    let running = false;
    let stopped = false;
    const poll = async () => {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      if (running || stopped) {
        return;
      }
      running = true;
      if (AppState.currentState === "active") {
        await refreshQuotes();
      }
      running = false;
      if (!stopped) {
        timer = setTimeout(poll, quotePollInterval(Date.now()));
      }
    };
    void poll();
    const subscription = AppState.addEventListener("change", (state) => {
      if (state === "active") {
        void poll();
      }
    });
    return () => {
      stopped = true;
      if (timer) {
        clearTimeout(timer);
      }
      subscription.remove();
    };
  }, [active, refreshQuotes]);

  // What is on screen for three seconds counts as seen; not with the phone locked (the
  // service keeps the timers running off screen).
  const markSeen = useCallback(() => {
    const newest = latestId(signals);
    if (newest <= lastSeenId || !foreground) {
      return undefined;
    }
    const timer = setTimeout(() => {
      setLastSeenId(newest);
      void saveLastSeenId(newest);
    }, 3000);
    return () => clearTimeout(timer);
  }, [signals, lastSeenId, foreground]);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    setNow(Date.now());
    await Promise.all([backfill(), refreshQuotes()]);
    setRefreshing(false);
  }, [backfill, refreshQuotes]);

  const ack = useCallback(async (signalId: number) => {
    try {
      await api.ack(signalId);
      setAcked((current) => new Set(current).add(signalId));
    } catch (failure) {
      await events.onAuthError(failure).catch(() => undefined);
    }
  }, [events]);

  return {
    signals, positions, quotes, live, refreshing, acked, lastSeenId, now,
    refresh, refreshQuotes, backfill, markSeen, ack,
  };
}

export type Signals = ReturnType<typeof useSignals>;
