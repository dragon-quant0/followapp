import { useCallback, useEffect, useState } from "react";
import { Platform } from "react-native";

import { ApiError, NetworkError, errorCode, isDeviceLimit, isNotEntitled, type DeviceInfo } from "../core/api";
import { LOGOUT_WAIT_MS } from "../core/constants";
import { zh } from "../core/i18n";
import type { AppConfig, CodePurpose, LoginResponse, User } from "../core/types";
import { biometricKind, confirmBiometric, type BiometricCheck, type BiometricKind } from "../platform/biometric";
import {
  biometricOffered, loadDeviceId, loadLoginKey, loadToken, markBiometricOffered, saveLoginKey, saveToken,
  type StoredLoginKey,
} from "../platform/storage";
import { api } from "./client";

export type Phase = "boot" | "login" | "home";

const ERROR_TEXT: Record<string, string> = {
  device_limit: zh.deviceLimit,
  account_exists: zh.accountExists,
  trial_used: zh.trialUsed,
  code_invalid: zh.codeInvalid,
  code_expired: zh.codeExpired,
  too_soon: zh.tooSoon,
  daily_limit: zh.tooManyAttempts,
  codes_exhausted: zh.codesExhausted,
  too_many_codes: zh.tooManyAttempts,
  too_many_registrations: zh.tooManyAttempts,
  too_many_applications: zh.tooManyAttempts,
  application_needed: zh.applicationNeeded,
  application_pending: zh.applicationPending,
  application_rejected: zh.applicationRejected,
  blocked: zh.blocked,
  band_full: zh.bandFull,
  band_invalid: zh.bandInvalid,
  send_failed: zh.sendFailed,
  channel_disabled: zh.channelDisabled,
  registration_disabled: zh.registrationDisabled,
  account_invalid: zh.accountInvalid,
  account_not_found: zh.accountNotFound,
  login_key_invalid: zh.biometricExpired,
};

// FastAPI's validation failure: [{loc: ["body", "password"], ...}]: the field it is about
function invalidField(detail: unknown): string {
  const first = Array.isArray(detail) ? (detail[0] as { loc?: unknown[] } | undefined) : undefined;
  const field = first?.loc?.[first.loc.length - 1];
  return field === "password" ? zh.passwordShort : field === "code" ? zh.codeInvalid
    : field === "account" ? zh.accountInvalid : zh.actionFailed;
}

export function failureText(error: unknown): string {
  if (isDeviceLimit(error)) {
    return zh.deviceLimit;
  }
  if (error instanceof ApiError) {
    const code = errorCode(error);
    if (code && ERROR_TEXT[code]) {
      return ERROR_TEXT[code];
    }
    // a wrong account or password is a 401; a field the server refused (422) names it
    return error.status === 401 ? zh.loginFailed : error.status === 429 ? zh.tooManyAttempts
      : error.status === 422 ? invalidField(error.detail) : zh.actionFailed;
  }
  return zh.networkError;
}

// what to tell after a fingerprint or face check that did not pass; "" when cancelled
function biometricText(check: BiometricCheck): string {
  if (check.ok || check.failure === "cancelled") {
    return "";
  }
  return check.failure === "lockout" ? zh.biometricLocked
    : check.failure === "not_enrolled" ? zh.biometricNotEnrolled : zh.biometricUnavailable;
}

// "harmony" is HarmonyOS under RNOH; react-native's types do not list it.
const OS = Platform.OS as string;

async function deviceInfo(): Promise<DeviceInfo> {
  const platform = OS === "ios" || OS === "android" || OS === "harmony" || OS === "web" ? OS : "other";
  return { id: await loadDeviceId(), name: `${OS} ${Platform.Version}`, platform };
}

function accountOf(user: User): string {
  return user.phone ?? user.email ?? "";
}

export interface SessionEvents {
  // after a logout or a token the server refused
  onLoggedOut(): void;
  // a question to the member: title, text, the button that accepts it, what it does
  ask(title: string, text: string, accept: string, onAccept: () => void): void;
  tell(title: string, text: string): void;
}

// Who is logged in on this phone and how: password, code, the device's login
// key behind the fingerprint, registration, logout.
export function useSession(events: SessionEvents) {
  const [phase, setPhase] = useState<Phase>("boot");
  const [user, setUser] = useState<User | null>(null);
  const [appConfig, setAppConfig] = useState<AppConfig | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [bioKind, setBioKind] = useState<BiometricKind | null>(null);
  const [loginKey, setLoginKey] = useState<StoredLoginKey | null>(null);
  // the fingerprint is asked for right away at app start, not after a logout
  const [biometricFirst, setBiometricFirst] = useState(true);
  const bioLabel = bioKind === "face" ? zh.faceLogin : zh.fingerprintLogin;

  useEffect(() => {
    api.appConfig().then(setAppConfig).catch(() => undefined);
    biometricKind().then(setBioKind).catch(() => undefined);
    loadLoginKey().then(setLoginKey).catch(() => undefined);
  }, []);

  // tellServer: the member logged out (the server stops pushing to this phone); not when the
  // server already refused the token
  const logout = useCallback(async (tellServer = true) => {
    setBiometricFirst(false);
    if (tellServer && api.token) {
      await Promise.race([api.logout(), new Promise((done) => setTimeout(done, LOGOUT_WAIT_MS))])
        .catch(() => undefined);
    }
    api.token = null;
    await saveToken(null);
    setUser(null);
    setPhase("login");
    events.onLoggedOut();
  }, [events]);

  const handleAuthError = useCallback(async (failure: unknown) => {
    if (failure instanceof ApiError && failure.status === 401) {
      await logout(false);
      setError(zh.loggedOut);
    } else if (isNotEntitled(failure)) {
      setUser(await api.me());
    }
  }, [logout]);

  const enter = useCallback(async (me: User) => {
    const stored = await loadLoginKey();
    if (stored && stored.account !== me.phone && stored.account !== me.email) {
      await saveLoginKey(null);
      setLoginKey(null);
    }
    setUser(me);
    setPhase("home");
  }, []);

  const signedIn = useCallback(async (result: LoginResponse) => {
    api.token = result.token;
    await saveToken(result.token);
    await enter(result.user);
  }, [enter]);

  useEffect(() => {
    let cancelled = false;
    let retry: ReturnType<typeof setTimeout> | null = null;
    const boot = async () => {
      api.token = await loadToken();
      if (!api.token) {
        setPhase("login");
        return;
      }
      try {
        const me = await api.me();
        if (!cancelled) {
          await enter(me);
        }
      } catch (failure) {
        if (failure instanceof NetworkError) {
          setError(zh.networkError);
          retry = setTimeout(boot, 5000);
        } else {
          await logout(false);
        }
      }
    };
    void boot();
    return () => {
      cancelled = true;
      if (retry) {
        clearTimeout(retry);
      }
    };
    // once, at start
  }, []);

  const enableBiometric = useCallback(async (me: User) => {
    const check = await confirmBiometric(zh.biometricEnablePrompt, zh.cancel);
    if (!check.ok) {
      const text = biometricText(check);
      if (text) {
        events.tell(bioLabel, text);
      }
      return;
    }
    try {
      const { login_key } = await api.createLoginKey();
      const stored = { account: accountOf(me), key: login_key };
      await saveLoginKey(stored);
      setLoginKey(stored);
    } catch (failure) {
      events.tell(bioLabel, failureText(failure));
    }
  }, [bioLabel, events]);

  const setBiometric = useCallback(async (enable: boolean) => {
    if (enable) {
      if (user) {
        await enableBiometric(user);
      }
      return;
    }
    await api.removeLoginKey().catch(() => undefined);
    await saveLoginKey(null);
    setLoginKey(null);
  }, [user, enableBiometric]);

  const login = useCallback(async (account: string, password: string) => {
    setBusy(true);
    setError("");
    try {
      const result = await api.login(account, password, await deviceInfo());
      await signedIn(result);
      if (bioKind && !(await loadLoginKey()) && !(await biometricOffered())) {
        await markBiometricOffered();
        events.ask(zh.biometricOfferTitle(bioLabel), zh.biometricOfferText, zh.biometricEnable,
          () => void enableBiometric(result.user));
      }
    } catch (failure) {
      setError(failureText(failure));
    } finally {
      setBusy(false);
    }
  }, [signedIn, bioKind, bioLabel, enableBiometric, events]);

  // the login screen moved on (another form): the last login's failure is not about it
  const clearError = useCallback(() => setError(""), []);

  // Each of these returns the text to show: an error, or "" when it worked.
  const attempt = useCallback(async (call: () => Promise<LoginResponse>) => {
    try {
      await signedIn(await call());
      return "";
    } catch (failure) {
      return failureText(failure);
    }
  }, [signedIn]);

  const loginWithCode = useCallback(async (account: string, code: string) =>
    attempt(async () => api.loginWithCode(account, code, await deviceInfo())), [attempt]);

  const register = useCallback(async (account: string, code: string, password: string, band?: string) =>
    attempt(async () => api.register(account, code, password, await deviceInfo(), band)), [attempt]);

  const biometricLogin = useCallback(async () => {
    const stored = await loadLoginKey();
    if (!stored) {
      return "";
    }
    const check = await confirmBiometric(zh.biometricPrompt, zh.cancel);
    if (!check.ok) {
      return biometricText(check);
    }
    const text = await attempt(async () => api.loginWithKey(stored.account, stored.key, await deviceInfo()));
    if (text === zh.biometricExpired) {
      // the server ended it: offered again after the next password login
      await saveLoginKey(null);
      await markBiometricOffered(false);
      setLoginKey(null);
    }
    return text;
  }, [attempt]);

  const sendCode = useCallback(async (account: string, purpose: CodePurpose) => {
    try {
      const sent = await api.sendCode(account, purpose);
      return { error: "", resendAfter: sent.resend_after, channel: sent.channel };
    } catch (failure) {
      const detail = failure instanceof ApiError ? (failure.detail as { retry_after?: number } | null) : null;
      return { error: failureText(failure), resendAfter: detail?.retry_after ?? 0 };
    }
  }, []);

  // "" when the application went in (the admin approves it; then the account registers)
  const apply = useCallback(async (account: string, name: string, note: string, band: string) => {
    try {
      await api.apply(account, name, note, band);
      return "";
    } catch (failure) {
      return failureText(failure);
    }
  }, []);

  // "" when the request went in (or was withdrawn: the member's own band)
  const requestBand = useCallback(async (band: string) => {
    try {
      setUser(await api.requestBand(band));
      return "";
    } catch (failure) {
      await handleAuthError(failure).catch(() => undefined);
      return failureText(failure);
    }
  }, [handleAuthError]);

  const resetPassword = useCallback(async (account: string, code: string, password: string) => {
    try {
      await api.resetPassword(account, code, password);
      return "";
    } catch (failure) {
      return failureText(failure);
    }
  }, []);

  // what the account screen shows after 刷新会员状态: refreshing, then when it was done
  const [refreshing, setRefreshing] = useState(false);
  const [refreshedAt, setRefreshedAt] = useState<number | null>(null);

  const refreshUser = useCallback(async () => {
    setRefreshing(true);
    try {
      setUser(await api.me());
      setRefreshedAt(Date.now());
    } catch (failure) {
      await handleAuthError(failure).catch(() => undefined);
    } finally {
      setRefreshing(false);
    }
  }, [handleAuthError]);

  return {
    phase, user, appConfig, busy, error, biometricFirst,
    biometric: bioKind ? { label: bioLabel, on: loginKey !== null, account: loginKey?.account ?? null } : null,
    login, loginWithCode, register, apply, requestBand, clearError, biometricLogin, sendCode, resetPassword, setBiometric, logout,
    refreshUser, refreshing, refreshedAt, handleAuthError,
  };
}

export type Session = ReturnType<typeof useSession>;
