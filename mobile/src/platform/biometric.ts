// The phone's own fingerprint or face check, before the app uses its login key
// (src/storage.ts). @expo-harmony/expo-local-authentication implements the
// same module on HarmonyOS.
import * as LocalAuthentication from "expo-local-authentication";

export type BiometricKind = "fingerprint" | "face";

// why the check did not pass: cancelled (nothing to tell), too many tries, nothing
// enrolled, or the system could not do it (code: expo-local-authentication's error)
export type BiometricCheck =
  | { ok: true }
  | { ok: false; failure: "cancelled" | "lockout" | "not_enrolled" | "unavailable"; code: string };

const CANCELLED = new Set(["user_cancel", "system_cancel", "app_cancel", "user_fallback"]);

// null: no fingerprint or face enrolled on this phone.
export async function biometricKind(): Promise<BiometricKind | null> {
  try {
    if (!(await LocalAuthentication.hasHardwareAsync()) || !(await LocalAuthentication.isEnrolledAsync())) {
      return null;
    }
    const types = await LocalAuthentication.supportedAuthenticationTypesAsync();
    const face = types.includes(LocalAuthentication.AuthenticationType.FACIAL_RECOGNITION);
    const finger = types.includes(LocalAuthentication.AuthenticationType.FINGERPRINT);
    return face && !finger ? "face" : "fingerprint";
  } catch {
    return null;
  }
}

export async function confirmBiometric(promptMessage: string, cancelLabel: string): Promise<BiometricCheck> {
  try {
    const result = await LocalAuthentication.authenticateAsync({
      promptMessage,
      cancelLabel,
      disableDeviceFallback: true,
    });
    if (result.success) {
      return { ok: true };
    }
    const code = String(result.error ?? "unknown");
    const failure = CANCELLED.has(code) ? "cancelled" : code === "lockout" ? "lockout"
      : code === "not_enrolled" || code === "passcode_not_set" ? "not_enrolled" : "unavailable";
    return { ok: false, failure, code };
  } catch (error) {
    return { ok: false, failure: "unavailable", code: error instanceof Error ? error.message : "error" };
  }
}
