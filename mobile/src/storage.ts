import * as SecureStore from "expo-secure-store";

const TOKEN_KEY = "followapp.token";
const LAST_SEEN_KEY = "followapp.lastSeenId";
const DEVICE_KEY = "followapp.deviceId";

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
