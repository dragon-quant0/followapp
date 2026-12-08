// JPush (极光推送) for notifications while the app is closed.  The native
// module only exists in a prebuilt Android or iOS app (docs/follow_app.md);
// in Expo Go and on HarmonyOS (JPush's HarmonyOS plugin is not integrated,
// metro.config.js empties the module) the app runs on the live WebSocket alone.

import { Platform } from "react-native";

import { config } from "./config";

// Where the server sends notifications for this device: a JPush registration
// in the app, a Web Push subscription in the web app (push.web.ts).
export type PushTarget =
  | { kind: "jpush"; registrationId: string }
  | { kind: "web"; endpoint: string; p256dh: string; auth: string; origin: string };

// native: the app's notifications need no step in the app; the others are the web app's
export type NotificationState = "native" | "unsupported" | "install" | "default" | "denied" | "granted";

interface JPushModule {
  init(options: { appKey: string; channel: string; production: boolean }): void;
  getRegistrationID(callback: (result: { registerID: string }) => void): void;
  setAlias(options: { sequence: number; alias: string }): void;
  deleteAlias(options: { sequence: number }): void;
  addNotificationListener(callback: (result: { notificationEventType: string; extras?: Record<string, unknown> }) => void): void;
}

function loadJPush(): JPushModule | null {
  if (!config.jpushAppKey || (Platform.OS as string) === "harmony") {
    return null;
  }
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const module = require("jpush-react-native") as { default?: JPushModule };
    return module.default ?? null;
  } catch {
    return null;
  }
}

const jpush = loadJPush();
let sequence = 1;

export const pushAvailable = jpush !== null;

export function startPush(onOpened: (signalId: number | null) => void): Promise<PushTarget | null> {
  if (!jpush) {
    return Promise.resolve(null);
  }
  jpush.init({ appKey: config.jpushAppKey, channel: config.jpushChannel, production: config.jpushProduction });
  jpush.addNotificationListener((result) => {
    if (result.notificationEventType === "notificationOpened") {
      const id = Number(result.extras?.signal_id);
      onOpened(Number.isFinite(id) ? id : null);
    }
  });
  return new Promise((resolve) => {
    jpush.getRegistrationID((result) =>
      resolve(result?.registerID ? { kind: "jpush", registrationId: result.registerID } : null));
  });
}

export function setPushAlias(alias: string | null): void {
  if (!jpush) {
    return;
  }
  if (alias) {
    jpush.setAlias({ sequence: sequence++, alias });
  } else {
    jpush.deleteAlias({ sequence: sequence++ });
  }
}

export async function notificationState(): Promise<NotificationState> {
  return "native";
}

// The web app asks for permission on a tap; the app has nothing to ask here.
export async function enableNotifications(_vapidPublicKey: string): Promise<PushTarget | null> {
  return null;
}
