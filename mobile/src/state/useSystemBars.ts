// The room the phone's status bar and navigation bar (the gesture line or the buttons) take:
// Android draws the app edge to edge, under both, so the app measures them there and stays
// between them. iOS and HarmonyOS keep a fixed room at the top; the web app's page keeps
// clear of them itself (public/index.html).
import { useEffect, useState } from "react";
import { AppState, Platform } from "react-native";

import { android } from "../platform/android";

export interface SystemBars {
  top: number;
  bottom: number;
}

const FIXED: SystemBars = { top: Platform.OS === "web" ? 0 : 36, bottom: 0 };
// the window may not be laid out yet when the app starts
const TRIES = 10;
const RETRY_MS = 300;

export function useSystemBars(): SystemBars {
  const [bars, setBars] = useState(FIXED);
  useEffect(() => {
    const native = android;
    if (!native) {
      return undefined;
    }
    let timer: ReturnType<typeof setTimeout> | undefined;
    const measure = (tries: number) => {
      native.systemBars().then(({ top, bottom }) => {
        if (top === undefined || bottom === undefined) {
          if (tries > 1) {
            timer = setTimeout(() => measure(tries - 1), RETRY_MS);
          }
          return;
        }
        setBars((now) => (now.top === top && now.bottom === bottom ? now : { top, bottom }));
      }).catch(() => undefined);
    };
    measure(TRIES);
    // the navigation switched between gestures and buttons meanwhile
    const subscription = AppState.addEventListener("change", (state) => {
      if (state === "active") {
        measure(1);
      }
    });
    return () => {
      clearTimeout(timer);
      subscription.remove();
    };
  }, []);
  return bars;
}
