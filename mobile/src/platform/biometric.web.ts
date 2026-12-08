// No fingerprint login in the web app (a passkey could do it: not implemented yet).
export type BiometricKind = "fingerprint" | "face";

export async function biometricKind(): Promise<BiometricKind | null> {
  return null;
}

export async function confirmBiometric(_promptMessage: string, _cancelLabel: string): Promise<boolean> {
  return false;
}
