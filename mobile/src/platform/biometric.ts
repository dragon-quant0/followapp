// The phone's own fingerprint or face check, before the app uses its login key
// (src/storage.ts). @expo-harmony/expo-local-authentication implements the
// same module on HarmonyOS.
import * as LocalAuthentication from "expo-local-authentication";

export type BiometricKind = "fingerprint" | "face";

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

export async function confirmBiometric(promptMessage: string, cancelLabel: string): Promise<boolean> {
  try {
    const result = await LocalAuthentication.authenticateAsync({
      promptMessage,
      cancelLabel,
      disableDeviceFallback: true,
    });
    return result.success;
  } catch {
    return false;
  }
}
