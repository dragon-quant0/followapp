// Android's foreground service of the trading session (modules/followapp-session): the
// app's process, and so its live connection, keeps running while the phone is locked
// or another app is in front; a ticket that arrives meanwhile becomes a system
// notification. Not on iOS (the iPhone uses the web app), HarmonyOS or the web.
import { AppRegistry } from "react-native";

import { android as native } from "./android";
import { allowNotifications } from "./notifications";

const NOTIFICATION_IDS_FROM = 2000;
const NOTIFICATION_ID_SPAN = 1_000_000_000;

// a ticket's notification id: from the time, so a new run does not reuse (replace) the ids of
// notifications still in the shade, and above the service's own (1001)
let nextNotification = NOTIFICATION_IDS_FROM + (Math.floor(Date.now() / 1000) % NOTIFICATION_ID_SPAN);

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
  await allowNotifications();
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
