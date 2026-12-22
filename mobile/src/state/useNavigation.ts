import { useCallback, useEffect, useRef, useState } from "react";

import { goBack, onSystemBack, screenPushed } from "../platform/back";

export type Route =
  | { name: "home" }
  | { name: "detail"; id: number }
  | { name: "account" }
  | { name: "plans" }
  | { name: "menu" }
  | { name: "about" }
  | { name: "guide" }
  | { name: "statements" }
  | { name: "statement"; month: string }
  | { name: "chart"; code: string };

const HOME: Route = { name: "home" };

// A stack of screens. The system back (Android's gesture or key, HarmonyOS's
// swipe, the browser's back button) goes back one screen and leaves the app only
// from the home screen (src/platform/back*.ts).
export function useNavigation() {
  const [stack, setStack] = useState<Route[]>([HOME]);
  const depth = useRef(1);
  depth.current = stack.length;

  const pop = useCallback(() => setStack((current) => (current.length > 1 ? current.slice(0, -1) : current)), []);
  const push = useCallback((route: Route) => {
    setStack((current) => [...current, route]);
    screenPushed();
  }, []);
  const back = useCallback(() => goBack(pop), [pop]);
  const reset = useCallback(() => setStack([HOME]), []);

  useEffect(() => onSystemBack(() => {
    if (depth.current > 1) {
      pop();
      return true;
    }
    return false;
  }), [pop]);

  return { route: stack[stack.length - 1], push, back, reset };
}
