// Android 13+ shows an app's notifications only after the person allowed them. One question
// per run, shared by JPush (push.ts) and the session's service (session.ts): two at once get
// the second answered as refused. The answer is the permission's state after it.
import { PermissionsAndroid, Platform } from "react-native";

const ASKED_SINCE = 33;
const PERMISSION = "android.permission.POST_NOTIFICATIONS";
let asked: Promise<unknown> | null = null;

export async function allowNotifications(): Promise<boolean> {
  if (Platform.OS !== "android" || Number(Platform.Version) < ASKED_SINCE) {
    return true;
  }
  asked ??= PermissionsAndroid.request(PERMISSION).catch(() => undefined);
  await asked;
  return PermissionsAndroid.check(PERMISSION).catch(() => false);
}
