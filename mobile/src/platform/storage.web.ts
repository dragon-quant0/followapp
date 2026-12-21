// The web app's storage: the browser's localStorage for this origin. A web page
// has no keystore; the token there is as safe as the browser profile.
const TOKEN_KEY = "followapp.token";
const LAST_SEEN_KEY = "followapp.lastSeenId";
const DEVICE_KEY = "followapp.deviceId";

export interface StoredLoginKey {
  account: string;
  key: string;
}

function get(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function set(key: string, value: string | null): void {
  try {
    if (value === null) {
      window.localStorage.removeItem(key);
    } else {
      window.localStorage.setItem(key, value);
    }
  } catch {
    // private browsing without storage: the session lasts until the page closes
  }
}

// No fingerprint login on the web (src/platform/biometric.web.ts).
export async function loadLoginKey(): Promise<StoredLoginKey | null> {
  return null;
}

export async function saveLoginKey(_value: StoredLoginKey | null): Promise<void> {}

export async function biometricOffered(): Promise<boolean> {
  return true;
}

export async function markBiometricOffered(_offered = true): Promise<void> {}

// No receiving in the background in a browser (src/platform/session.web.ts).
export async function loadBackgroundEnabled(): Promise<boolean> {
  return false;
}

export async function saveBackgroundEnabled(_enabled: boolean): Promise<void> {}

export async function loadToken(): Promise<string | null> {
  return get(TOKEN_KEY);
}

export async function saveToken(token: string | null): Promise<void> {
  set(TOKEN_KEY, token);
}

export async function loadLastSeenId(): Promise<number> {
  return Number(get(LAST_SEEN_KEY) ?? 0) || 0;
}

export async function saveLastSeenId(id: number): Promise<void> {
  set(LAST_SEEN_KEY, String(id));
}

// Stable per browser; the server binds a membership to it like to a phone.
export async function loadDeviceId(): Promise<string> {
  const existing = get(DEVICE_KEY);
  if (existing) {
    return existing;
  }
  const id = "web-" + window.crypto.randomUUID().replace(/-/g, "").slice(0, 28);
  set(DEVICE_KEY, id);
  return id;
}
