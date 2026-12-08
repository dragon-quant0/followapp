import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, Alert, AppState, Linking, Platform, Vibration, View } from "react-native";

import { biometricKind, confirmBiometric, type BiometricKind } from "./src/biometric";
import { config } from "./src/config";
import { ApiClient, ApiError, NetworkError, errorCode, isDeviceLimit, isNotEntitled, type DeviceInfo } from "./src/core/api";
import { ServerPool } from "./src/core/failover";
import { describeSignal, quotePageUrl, quotePollInterval } from "./src/core/format";
import { zh } from "./src/core/i18n";
import { LiveClient, type LiveStatus, type SocketLike } from "./src/core/liveClient";
import { applyLiveMessage, latestId, mergeSignals } from "./src/core/signals";
import type { AppConfig, CodePurpose, LiveMessage, Position, Quote, Signal, User } from "./src/core/types";
import { fetchWithTimeout } from "./src/http";
import { setPushAlias, startPush } from "./src/push";
import { AccountScreen } from "./src/screens/AccountScreen";
import { LoginScreen } from "./src/screens/LoginScreen";
import { SignalDetail } from "./src/screens/SignalDetail";
import { SignalsScreen, type Tab } from "./src/screens/SignalsScreen";
import { colors } from "./src/screens/styles";
import {
  biometricOffered, loadDeviceId, loadLastSeenId, loadLoginKey, loadToken, markBiometricOffered, saveLastSeenId,
  saveLoginKey, saveToken, type StoredLoginKey,
} from "./src/storage";

const pool = new ServerPool(config.servers);
const api = new ApiClient(pool, fetchWithTimeout);

type Screen = { name: "list" } | { name: "detail"; id: number } | { name: "account" };
type Phase = "boot" | "login" | "home";

const ERROR_TEXT: Record<string, string> = {
  device_limit: zh.deviceLimit,
  account_exists: zh.accountExists,
  trial_used: zh.trialUsed,
  code_invalid: zh.codeInvalid,
  code_expired: zh.codeExpired,
  too_soon: zh.tooSoon,
  daily_limit: zh.tooManyAttempts,
  too_many_codes: zh.tooManyAttempts,
  too_many_registrations: zh.tooManyAttempts,
  send_failed: zh.sendFailed,
  channel_disabled: zh.channelDisabled,
  registration_disabled: zh.registrationDisabled,
  account_invalid: zh.accountInvalid,
  account_not_found: zh.accountNotFound,
  login_key_invalid: zh.biometricExpired,
};

function failureText(error: unknown): string {
  if (isDeviceLimit(error)) {
    return zh.deviceLimit;
  }
  if (error instanceof ApiError) {
    const code = errorCode(error);
    if (code && ERROR_TEXT[code]) {
      return ERROR_TEXT[code];
    }
    return error.status === 429 ? zh.tooManyAttempts : error.status === 422 ? zh.accountInvalid : zh.loginFailed;
  }
  return zh.networkError;
}

// "harmony" is HarmonyOS under RNOH; react-native's types do not list it.
const OS = Platform.OS as string;

function accountOf(user: User): string {
  return user.phone ?? user.email ?? "";
}

async function deviceInfo(): Promise<DeviceInfo> {
  const platform = OS === "ios" || OS === "android" || OS === "harmony" ? OS : "other";
  return { id: await loadDeviceId(), name: `${OS} ${Platform.Version}`, platform };
}

export default function App() {
  const [phase, setPhase] = useState<Phase>("boot");
  const [user, setUser] = useState<User | null>(null);
  const [signals, setSignals] = useState<Signal[]>([]);
  const [positions, setPositions] = useState<Position[]>([]);
  const [quotes, setQuotes] = useState<Record<string, Quote>>({});
  const [screen, setScreen] = useState<Screen>({ name: "list" });
  const [tab, setTab] = useState<Tab>("trades");
  const [live, setLive] = useState<LiveStatus>("offline");
  const [refreshing, setRefreshing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [acked, setAcked] = useState<Set<number>>(new Set());
  const [lastSeenId, setLastSeenId] = useState(0);
  const [now, setNow] = useState(Date.now());
  const [appConfig, setAppConfig] = useState<AppConfig | null>(null);
  const [bioKind, setBioKind] = useState<BiometricKind | null>(null);
  const [loginKey, setLoginKey] = useState<StoredLoginKey | null>(null);
  // the fingerprint is asked for right away at app start, not after a logout
  const [biometricFirst, setBiometricFirst] = useState(true);
  const pendingOpen = useRef<number | null>(null);
  const bioLabel = bioKind === "face" ? zh.faceLogin : zh.fingerprintLogin;

  useEffect(() => {
    api.appConfig().then(setAppConfig).catch(() => undefined);
    biometricKind().then(setBioKind).catch(() => undefined);
    loadLoginKey().then(setLoginKey).catch(() => undefined);
  }, []);

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(timer);
  }, []);

  const logout = useCallback(async () => {
    setBiometricFirst(false);
    api.token = null;
    setPushAlias(null);
    await saveToken(null);
    setUser(null);
    setSignals([]);
    setPositions([]);
    setQuotes({});
    setScreen({ name: "list" });
    setPhase("login");
  }, []);

  const handleAuthError = useCallback(async (failure: unknown) => {
    if (failure instanceof ApiError && failure.status === 401) {
      await logout();
    } else if (isNotEntitled(failure)) {
      setUser(await api.me());
    }
  }, [logout]);

  const backfill = useCallback(async () => {
    try {
      const [fresh, open] = await Promise.all([api.signals(0, 200), api.positions()]);
      setSignals((current) => mergeSignals(current, fresh));
      setPositions(open);
      if (pendingOpen.current !== null) {
        setScreen({ name: "detail", id: pendingOpen.current });
        pendingOpen.current = null;
      }
    } catch (failure) {
      if (!(failure instanceof NetworkError)) {
        await handleAuthError(failure).catch(() => undefined);
      }
    }
  }, [handleAuthError]);

  const registerPush = useCallback(async () => {
    const registrationId = await startPush((signalId) => {
      pendingOpen.current = signalId;
      void backfill();
    });
    if (registrationId) {
      const { push_alias } = await api.registerPush(registrationId);
      setPushAlias(push_alias);
    }
  }, [backfill]);

  const enterHome = useCallback(async (me: User) => {
    const stored = await loadLoginKey();
    if (stored && stored.account !== me.phone && stored.account !== me.email) {
      await saveLoginKey(null);
      setLoginKey(null);
    }
    setUser(me);
    setLastSeenId(await loadLastSeenId());
    setPhase("home");
    registerPush().catch(() => undefined);
  }, [registerPush]);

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
          await enterHome(me);
        }
      } catch (failure) {
        if (failure instanceof NetworkError) {
          setError(zh.networkError);
          retry = setTimeout(boot, 5000);
        } else {
          await logout();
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
  }, [enterHome, logout]);

  const onLiveMessage = useCallback((message: LiveMessage) => {
    setSignals((current) => applyLiveMessage(current, message));
    if (message.type === "signal") {
      Vibration.vibrate();
      Alert.alert(zh.newSignal, describeSignal(message.signal));
      api.positions().then(setPositions).catch(() => undefined);
    } else if (message.type === "signals") {
      Vibration.vibrate();
      Alert.alert(zh.watchUpdate, message.signals.map(describeSignal).join("\n"));
    } else if (message.type === "retract") {
      Alert.alert(zh.retractedSignal, describeSignal(message.signal));
      api.positions().then(setPositions).catch(() => undefined);
    } else if (message.type === "denied") {
      api.me().then(setUser).catch(() => undefined);
    } else if (message.type === "hello") {
      void backfill();
    }
  }, [backfill]);

  useEffect(() => {
    if (phase !== "home" || !user?.entitled) {
      return;
    }
    const client = new LiveClient(
      () => api.liveUrl(),
      (url) => new WebSocket(url) as unknown as SocketLike,
      {
        onMessage: onLiveMessage,
        onStatus: setLive,
        onConnectFailed: (url) => pool.markBad(url.replace(/^ws/, "http").replace(/\/ws\?.*$/, "")),
      },
    );
    client.start();
    const subscription = AppState.addEventListener("change", (state) => {
      if (state === "active") {
        setNow(Date.now());
        client.start();
      } else {
        client.stop();
        setLive("offline");
      }
    });
    return () => {
      subscription.remove();
      client.stop();
    };
  }, [phase, user?.entitled, onLiveMessage]);

  const refreshQuotes = useCallback(async () => {
    try {
      const list = await api.quotes();
      setQuotes(Object.fromEntries(list.map((quote) => [quote.code, quote])));
    } catch {
      // The next poll retries; auth failures are handled by the signal refresh.
    }
  }, []);

  useEffect(() => {
    if (phase !== "home" || !user?.entitled) {
      return;
    }
    let timer: ReturnType<typeof setTimeout> | null = null;
    let running = false;
    let stopped = false;
    const poll = async () => {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      if (running || stopped) {
        return;
      }
      running = true;
      if (AppState.currentState === "active") {
        await refreshQuotes();
      }
      running = false;
      if (!stopped) {
        timer = setTimeout(poll, quotePollInterval(Date.now()));
      }
    };
    void poll();
    const subscription = AppState.addEventListener("change", (state) => {
      if (state === "active") {
        void poll();
      }
    });
    return () => {
      stopped = true;
      if (timer) {
        clearTimeout(timer);
      }
      subscription.remove();
    };
  }, [phase, user?.entitled, refreshQuotes]);

  useEffect(() => {
    if (screen.name === "list" && signals.length > 0) {
      const newest = latestId(signals);
      if (newest > lastSeenId) {
        const timer = setTimeout(() => {
          setLastSeenId(newest);
          void saveLastSeenId(newest);
        }, 3000);
        return () => clearTimeout(timer);
      }
    }
    return undefined;
  }, [screen, signals, lastSeenId]);

  const enableBiometric = useCallback(async (me: User) => {
    if (!(await confirmBiometric(zh.biometricEnablePrompt, zh.cancel))) {
      return;
    }
    try {
      const { login_key } = await api.createLoginKey();
      const stored = { account: accountOf(me), key: login_key };
      await saveLoginKey(stored);
      setLoginKey(stored);
    } catch (failure) {
      Alert.alert(bioLabel, failureText(failure));
    }
  }, [bioLabel]);

  const onBiometric = useCallback(async (enable: boolean) => {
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

  const onLogin = useCallback(async (phone: string, password: string) => {
    setBusy(true);
    setError("");
    try {
      const result = await api.login(phone, password, await deviceInfo());
      api.token = result.token;
      await saveToken(result.token);
      await enterHome(result.user);
      if (bioKind && !(await loadLoginKey()) && !(await biometricOffered())) {
        await markBiometricOffered();
        Alert.alert(zh.biometricOfferTitle(bioLabel), zh.biometricOfferText, [
          { text: zh.later, style: "cancel" },
          { text: zh.biometricEnable, onPress: () => void enableBiometric(result.user) },
        ]);
      }
    } catch (failure) {
      setError(failureText(failure));
    } finally {
      setBusy(false);
    }
  }, [enterHome, bioKind, bioLabel, enableBiometric]);

  const onBiometricLogin = useCallback(async () => {
    const stored = await loadLoginKey();
    if (!stored || !(await confirmBiometric(zh.biometricPrompt, zh.cancel))) {
      return "";
    }
    try {
      const result = await api.loginWithKey(stored.account, stored.key, await deviceInfo());
      api.token = result.token;
      await saveToken(result.token);
      await enterHome(result.user);
      return "";
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) {
        await saveLoginKey(null);
        setLoginKey(null);
      }
      return failureText(failure);
    }
  }, [enterHome]);

  const onChart = useCallback((code: string) => {
    Linking.openURL(quotePageUrl(code)).catch(() => Alert.alert(zh.openQuoteFailed));
  }, []);

  const onSendCode = useCallback(async (account: string, purpose: CodePurpose) => {
    try {
      const sent = await api.sendCode(account, purpose);
      return { error: "", resendAfter: sent.resend_after, channel: sent.channel };
    } catch (failure) {
      const detail = failure instanceof ApiError ? (failure.detail as { retry_after?: number } | null) : null;
      return { error: failureText(failure), resendAfter: detail?.retry_after ?? 0 };
    }
  }, []);

  const onLoginWithCode = useCallback(async (account: string, code: string) => {
    try {
      const result = await api.loginWithCode(account, code, await deviceInfo());
      api.token = result.token;
      await saveToken(result.token);
      await enterHome(result.user);
      return "";
    } catch (failure) {
      return failureText(failure);
    }
  }, [enterHome]);

  const onRegister = useCallback(async (account: string, code: string, password: string) => {
    try {
      const result = await api.register(account, code, password, await deviceInfo());
      api.token = result.token;
      await saveToken(result.token);
      await enterHome(result.user);
      return "";
    } catch (failure) {
      return failureText(failure);
    }
  }, [enterHome]);

  const onReset = useCallback(async (account: string, code: string, password: string) => {
    try {
      await api.resetPassword(account, code, password);
      return "";
    } catch (failure) {
      return failureText(failure);
    }
  }, []);

  const refreshUser = useCallback(async () => {
    try {
      setUser(await api.me());
    } catch (failure) {
      await handleAuthError(failure).catch(() => undefined);
    }
  }, [handleAuthError]);

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    setNow(Date.now());
    await Promise.all([backfill(), refreshQuotes()]);
    setRefreshing(false);
  }, [backfill, refreshQuotes]);

  const onAck = useCallback(async (signalId: number) => {
    try {
      await api.ack(signalId);
      setAcked((current) => new Set(current).add(signalId));
    } catch (failure) {
      await handleAuthError(failure).catch(() => undefined);
    }
  }, [handleAuthError]);

  let content;
  if (phase === "boot") {
    content = (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.background }}>
        <ActivityIndicator />
      </View>
    );
  } else if (phase === "login" || !user) {
    content = (
      <LoginScreen
        busy={busy}
        error={error}
        config={appConfig}
        onLogin={onLogin}
        onLoginWithCode={onLoginWithCode}
        onSendCode={onSendCode}
        onRegister={onRegister}
        onReset={onReset}
        biometric={bioKind && loginKey ? { label: bioLabel, account: loginKey.account } : null}
        biometricFirst={biometricFirst}
        onBiometricLogin={onBiometricLogin}
      />
    );
  } else if (!user.entitled || screen.name === "account") {
    content = (
      <AccountScreen
        user={user}
        server={pool.current()}
        contact={appConfig?.contact ?? ""}
        biometricLabel={bioKind ? bioLabel : null}
        biometricOn={loginKey !== null}
        onBiometric={(enable) => void onBiometric(enable)}
        onBack={user.entitled ? () => setScreen({ name: "list" }) : undefined}
        onRefresh={refreshUser}
        onLogout={logout}
      />
    );
  } else if (screen.name === "detail") {
    const signal = signals.find((item) => item.id === screen.id);
    content = signal ? (
      <SignalDetail
        signal={signal}
        now={now}
        acked={acked.has(signal.id)}
        onAck={() => onAck(signal.id)}
        onBack={() => setScreen({ name: "list" })}
      />
    ) : null;
  }
  if (!content) {
    content = (
      <SignalsScreen
        tab={tab}
        signals={signals}
        positions={positions}
        quotes={quotes}
        lastSeenId={lastSeenId}
        live={live}
        refreshing={refreshing}
        now={now}
        onTab={setTab}
        onRefresh={onRefresh}
        onOpen={(id) => setScreen({ name: "detail", id })}
        onChart={onChart}
        onAccount={() => setScreen({ name: "account" })}
      />
    );
  }
  return (
    <>
      <StatusBar style="dark" />
      {content}
    </>
  );
}
