import { useCallback, useEffect, useRef, useState } from "react";
import { AppState } from "react-native";

import { MAX_TIMER_MS } from "../core/constants";
import { zh } from "../core/i18n";
import { keepsReceiving, nextPhaseChange, sessionPhase } from "../core/session";
import {
  backgroundAvailable, notifyInBackground, startBackground, stopBackground, updateBackground,
} from "../platform/session";
import { loadBackgroundEnabled, saveBackgroundEnabled } from "../platform/storage";

// Receiving in the background during the trading session (the Android app): the service
// starts when the app is opened (Android does not let it start from the background) and
// runs, through the lunch break, until the close; its notification says the phase. While
// it runs the live connection stays open off screen and a ticket becomes a system
// notification. Off on the web app, iOS and HarmonyOS (backgroundAvailable).
export function useBackground(active: boolean) {
  const [enabled, setEnabledState] = useState(backgroundAvailable);
  const [now, setNow] = useState(() => Date.now());
  const [foreground, setForeground] = useState(AppState.currentState === "active");

  useEffect(() => {
    if (backgroundAvailable) {
      loadBackgroundEnabled().then(setEnabledState).catch(() => undefined);
    }
  }, []);
  useEffect(() => {
    const subscription = AppState.addEventListener("change", (state) => {
      setForeground(state === "active");
      setNow(Date.now());
    });
    return () => subscription.remove();
  }, []);
  // the phase again when it changes (the timers run while the service does)
  useEffect(() => {
    const timer = setTimeout(() => setNow(Date.now()), Math.min(nextPhaseChange(now) - now, MAX_TIMER_MS));
    return () => clearTimeout(timer);
  }, [now]);

  const phase = sessionPhase(now);
  const wanted = active && enabled && backgroundAvailable && keepsReceiving(phase);
  const [running, setRunning] = useState(false);
  const runningNow = useRef(running);
  runningNow.current = running;
  useEffect(() => {
    if (!wanted) {
      stopBackground();
      setRunning(false);
    } else if (foreground) {
      startBackground(zh.backgroundTitle, zh.backgroundText[phase])
        .then(setRunning)
        .catch(() => setRunning(false));
    } else {
      setRunning(updateBackground(zh.backgroundTitle, zh.backgroundText[phase]));
    }
  }, [wanted, foreground, phase]);
  useEffect(() => () => stopBackground(), []);

  const setEnabled = useCallback((value: boolean) => {
    setEnabledState(value);
    saveBackgroundEnabled(value).catch(() => undefined);
  }, []);

  // a ticket: a system notification when the app is off screen; false when on screen
  // (the app shows it itself) or there is no service
  const notify = useCallback((title: string, text: string) => (
    AppState.currentState !== "active" && runningNow.current && notifyInBackground(title, text)
  ), []);

  return { available: backgroundAvailable, enabled, setEnabled, phase, running, notify };
}
