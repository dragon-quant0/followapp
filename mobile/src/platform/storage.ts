import * as SecureStore from "expo-secure-store";

const TOKEN_KEY = "followapp.token";
const LAST_SEEN_KEY = "followapp.lastSeenId";
const DEVICE_KEY = "followapp.deviceId";
const LOGIN_KEY = "followapp.loginKey";
const OFFERED_KEY = "followapp.biometricOffered";
const BACKGROUND_KEY = "followapp.backgroundReceiving";

// Receiving in the background during the session (src/platform/session.ts): on unless turned off.
export async function loadBackgroundEnabled(): Promise<boolean> {
  return (await SecureStore.getItemAsync(BACKGROUND_KEY)) !== "0";
}

export async function saveBackgroundEnabled(enabled: boolean): Promise<void> {
  await SecureStore.setItemAsync(BACKGROUND_KEY, enabled ? "1" : "0");
}

// The server's login key for this device and the account it belongs to
// (fingerprint login); the secure store keeps it in the phone's keystore.
export interface StoredLoginKey {
  account: string;
  key: string;
}

export async function loadLoginKey(): Promise<StoredLoginKey | null> {
  const raw = await SecureStore.getItemAsync(LOGIN_KEY);
  if (!raw) {
    return null;
  }
  try {
    const value = JSON.parse(raw) as Partial<StoredLoginKey>;
    return value.account && value.key ? { account: value.account, key: value.key } : null;
  } catch {
    return null;
  }
}

export async function saveLoginKey(value: StoredLoginKey | null): Promise<void> {
  if (value) {
    await SecureStore.setItemAsync(LOGIN_KEY, JSON.stringify(value));
  } else {
    await SecureStore.deleteItemAsync(LOGIN_KEY);
  }
}

// Fingerprint login is offered once after a password login, and again after the
// server ended the login key.
export async function biometricOffered(): Promise<boolean> {
  return (await SecureStore.getItemAsync(OFFERED_KEY)) === "1";
}

export async function markBiometricOffered(offered = true): Promise<void> {
  if (offered) {
    await SecureStore.setItemAsync(OFFERED_KEY, "1");
  } else {
    await SecureStore.deleteItemAsync(OFFERED_KEY);
  }
}

export async function loadToken(): Promise<string | null> {
  return SecureStore.getItemAsync(TOKEN_KEY);
}

export async function saveToken(token: string | null): Promise<void> {
  if (token) {
    await SecureStore.setItemAsync(TOKEN_KEY, token);
  } else {
    await SecureStore.deleteItemAsync(TOKEN_KEY);
  }
}

export async function loadLastSeenId(): Promise<number> {
  return Number((await SecureStore.getItemAsync(LAST_SEEN_KEY)) ?? 0) || 0;
}

export async function saveLastSeenId(id: number): Promise<void> {
  await SecureStore.setItemAsync(LAST_SEEN_KEY, String(id));
}

function randomId(): string {
  let id = Date.now().toString(16);
  while (id.length < 32) {
    id += Math.floor(Math.random() * 16).toString(16);
  }
  return id.slice(0, 32);
}

// Stable per installation; the server binds a membership to it.
export async function loadDeviceId(): Promise<string> {
  const existing = await SecureStore.getItemAsync(DEVICE_KEY);
  if (existing) {
    return existing;
  }
  const id = randomId();
  await SecureStore.setItemAsync(DEVICE_KEY, id);
  return id;
}
