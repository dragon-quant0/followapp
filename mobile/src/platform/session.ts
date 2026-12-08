// Android's foreground service of the trading session (modules/followapp-session): the
// app's process, and so its live connection, keeps running while the phone is locked
// or another app is in front; a ticket that arrives meanwhile becomes a system
// notification. Not on iOS (the iPhone uses the web app), HarmonyOS or the web.
import { AppRegistry, PermissionsAndroid, Platform } from "react-native";

interface SessionModule {
  start(title: string, text: string): boolean;
  update(title: string, text: string): boolean;
  stop(): void;
  isRunning(): boolean;
  notify(id: number, title: string, text: string): boolean;
}

// Android 13 asks before an app shows notifications
const NOTIFICATIONS_SINCE = 33;

function load(): SessionModule | null {
  if (Platform.OS !== "android") {
    return null;
  }
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const core = require("expo-modules-core") as {
      requireOptionalNativeModule<T>(name: string): T | null;
    };
    return core.requireOptionalNativeModule<SessionModule>("FollowappSession");
  } catch {
    return null;
  }
}

const native = load();
let nextNotification = 1;
let askedNotifications = false;

export const backgroundAvailable = native !== null;

// the module's headless task: while it runs, React Native keeps the JavaScript timers going
// with the app off screen; it never ends by itself, the module ends it with the service
if (native) {
  AppRegistry.registerHeadlessTask("FollowappSession", () => () => new Promise<void>(() => undefined));
}

// false when Android refuses (the app is not in front, Android 12+) or there is no service
export async function startBackground(title: string, text: string): Promise<boolean> {
  if (!native) {
    return false;
  }
  // once per run: started again each time the app comes back on screen
  if (!askedNotifications && Number(Platform.Version) >= NOTIFICATIONS_SINCE) {
    askedNotifications = true;
    await PermissionsAndroid.request("android.permission.POST_NOTIFICATIONS").catch(() => undefined);
  }
  return native.start(title, text);
}

// the running service's text, also from the background; false when it does not run
export function updateBackground(title: string, text: string): boolean {
  return native ? native.update(title, text) : false;
}

export function stopBackground(): void {
  native?.stop();
}

export function notifyInBackground(title: string, text: string): boolean {
  return native ? native.notify(nextNotification++, title, text) : false;
}
