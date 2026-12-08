// No fingerprint login in the web app (a passkey could do it: not implemented yet).
export type BiometricKind = "fingerprint" | "face";

export type BiometricCheck =
  | { ok: true }
  | { ok: false; failure: "cancelled" | "lockout" | "not_enrolled" | "unavailable"; code: string };

export async function biometricKind(): Promise<BiometricKind | null> {
  return null;
}

export async function confirmBiometric(_promptMessage: string, _cancelLabel: string): Promise<BiometricCheck> {
  return { ok: false, failure: "unavailable", code: "web" };
}
