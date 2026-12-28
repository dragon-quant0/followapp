// Web Push for the web app: a service worker (public/sw.js) shows the
// notifications the server sends while the page is closed. On an iPhone this
// works only for the web app added to the home screen (iOS 16.4+), and the
// permission can only be asked for on a tap.

export type PushTarget =
  | { kind: "jpush"; registrationId: string }
  | { kind: "web"; endpoint: string; p256dh: string; auth: string; origin: string };

export type NotificationState =
  | "registered" | "pending" | "blocked" | "unavailable"
  | "unsupported" | "install" | "default" | "denied" | "granted";

export const pushAvailable = "serviceWorker" in navigator && "PushManager" in window;

function standalone(): boolean {
  return window.matchMedia("(display-mode: standalone)").matches
    || (navigator as unknown as { standalone?: boolean }).standalone === true;
}

function iPhone(): boolean {
  return /iPhone|iPad|iPod/.test(navigator.userAgent);
}

function base64ToBytes(base64url: string): Uint8Array {
  const base64 = base64url.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (base64url.length % 4)) % 4);
  return Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
}

function bytesToBase64(buffer: ArrayBuffer | null): string {
  return buffer ? btoa(String.fromCharCode(...new Uint8Array(buffer)))
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "") : "";
}

function target(subscription: PushSubscription): PushTarget {
  return {
    kind: "web", endpoint: subscription.endpoint, p256dh: bytesToBase64(subscription.getKey("p256dh")),
    auth: bytesToBase64(subscription.getKey("auth")), origin: window.location.origin,
  };
}

async function registration(): Promise<ServiceWorkerRegistration | null> {
  if (!("serviceWorker" in navigator)) {
    return null;
  }
  try {
    return await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  } catch {
    return null;
  }
}

// A tapped notification opens /?signal=<id>; the page hands the id on once.
export async function startPush(onOpened: (signalId: number | null) => void): Promise<PushTarget | null> {
  const url = new URL(window.location.href);
  const opened = Number(url.searchParams.get("signal"));
  if (opened) {
    url.searchParams.delete("signal");
    window.history.replaceState(null, "", url.pathname + url.search);
    onOpened(opened);
  }
  const worker = await registration();
  if (!worker || !pushAvailable || Notification.permission !== "granted") {
    return null;
  }
  const subscription = await worker.pushManager.getSubscription();
  return subscription ? target(subscription) : null;
}

export async function notificationState(): Promise<NotificationState> {
  if (iPhone() && !standalone()) {
    return "install";
  }
  if (!pushAvailable || !("Notification" in window)) {
    return "unsupported";
  }
  return Notification.permission;
}

export async function enableNotifications(vapidPublicKey: string): Promise<PushTarget | null> {
  if (!vapidPublicKey || !pushAvailable) {
    return null;
  }
  if ((await Notification.requestPermission()) !== "granted") {
    return null;
  }
  const worker = await registration();
  if (!worker) {
    return null;
  }
  const subscription = await worker.pushManager.getSubscription()
    ?? await worker.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: base64ToBytes(vapidPublicKey) as BufferSource,
    });
  return target(subscription);
}

export function setPushAlias(_alias: string | null): void {}
