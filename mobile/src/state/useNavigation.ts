import { useCallback, useEffect, useRef, useState } from "react";
import { BackHandler } from "react-native";

export type Route =
  | { name: "home" }
  | { name: "detail"; id: number }
  | { name: "account" }
  | { name: "plans" }
  | { name: "statement"; month: string };

const HOME: Route = { name: "home" };

// A stack of screens. The system back (Android's gesture or key, HarmonyOS's
// swipe) goes back one screen and leaves the app only from the home screen.
export function useNavigation() {
  const [stack, setStack] = useState<Route[]>([HOME]);
  const depth = useRef(1);
  depth.current = stack.length;

  const push = useCallback((route: Route) => setStack((current) => [...current, route]), []);
  const back = useCallback(() => setStack((current) => (current.length > 1 ? current.slice(0, -1) : current)), []);
  const reset = useCallback(() => setStack([HOME]), []);

  useEffect(() => {
    const subscription = BackHandler.addEventListener("hardwareBackPress", () => {
      if (depth.current > 1) {
        back();
        return true;
      }
      return false;
    });
    return () => subscription.remove();
  }, [back]);

  return { route: stack[stack.length - 1], push, back, reset };
}
