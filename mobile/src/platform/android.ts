// The app's own Android module (modules/followapp-session): the trading session's foreground
// service, the tickets' system notifications and the system bars' heights. null on iOS,
// HarmonyOS and the web.
import { Platform } from "react-native";

export interface AndroidModule {
  start(title: string, text: string): boolean;
  update(title: string, text: string): boolean;
  stop(): void;
  isRunning(): boolean;
  notify(id: number, title: string, text: string): boolean;
  // dp; empty before the window is laid out
  systemBars(): Promise<{ top?: number; bottom?: number }>;
}

function load(): AndroidModule | null {
  if (Platform.OS !== "android") {
    return null;
  }
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const core = require("expo-modules-core") as {
      requireOptionalNativeModule<T>(name: string): T | null;
    };
    return core.requireOptionalNativeModule<AndroidModule>("FollowappSession");
  } catch {
    return null;
  }
}

export const android = load();
