// The composition: behaviour (src/state) wired to the screens (src/screens),
// which only display what they are given (data and logic: src/core).
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ActivityIndicator, Linking, View } from "react-native";

import { quotePageUrl } from "./src/core/format";
import { zh } from "./src/core/i18n";
import { pickRows, summarize } from "./src/core/picks";
import { byCategory } from "./src/core/signals";
import { buildTrades, tradeChange } from "./src/core/trades";
import { AccountScreen } from "./src/screens/AccountScreen";
import { HomeScreen, type Tab } from "./src/screens/HomeScreen";
import { LoginScreen } from "./src/screens/LoginScreen";
import { PicksList } from "./src/screens/PicksList";
import { PlansScreen } from "./src/screens/PlansScreen";
import { SignalDetail } from "./src/screens/SignalDetail";
import { StatementScreen } from "./src/screens/StatementScreen";
import { StatementsList } from "./src/screens/StatementsList";
import { TradeList } from "./src/screens/TradeList";
import { WatchList } from "./src/screens/WatchList";
import { ask, notice } from "./src/platform/dialog";
import { pool } from "./src/state/client";
import { useNavigation } from "./src/state/useNavigation";
import { usePicks } from "./src/state/usePicks";
import { usePlans } from "./src/state/usePlans";
import { usePush } from "./src/state/usePush";
import { useSession } from "./src/state/useSession";
import { useSignals } from "./src/state/useSignals";
import { useStatements } from "./src/state/useStatements";
import { colors } from "./src/ui/styles";

export default function App() {
  const nav = useNavigation();
  const [tab, setTab] = useState<Tab>("trades");

  const sessionEvents = useMemo(() => ({
    onLoggedOut: nav.reset,
    ask: (title: string, text: string, accept: string, onAccept: () => void) => ask(title, text, zh.later, accept, onAccept),
    tell: (title: string, text: string) => notice(title, text),
  }), [nav.reset]);
  const session = useSession(sessionEvents);
  const home = session.phase === "home" && Boolean(session.user?.entitled);

  const signalEvents = useMemo(() => ({
    notice: (title: string, text: string) => notice(title, text, true),
    onAuthError: session.handleAuthError,
    onDenied: () => void session.refreshUser(),
  }), [session.handleAuthError, session.refreshUser]);
  const signals = useSignals(home, signalEvents);
  const picks = usePicks(home, session.handleAuthError, signals.refreshQuotes);
  const statements = useStatements(home, session.handleAuthError);
  const plans = usePlans(session.handleAuthError, sessionEvents.tell);

  const push = usePush(session.phase === "home", session.appConfig?.vapid_public_key ?? "", (signalId) => {
    void signals.backfill();
    if (signalId !== null) {
      nav.push({ name: "detail", id: signalId });
    }
  });

  const onHome = nav.route.name === "home";
  useEffect(() => (onHome ? signals.markSeen() : undefined), [onHome, signals.markSeen]);
  const onPlans = nav.route.name === "plans";
  useEffect(() => {
    if (onPlans) {
      void plans.load();
    }
  }, [onPlans, plans.load]);
  useEffect(() => {
    if (home && tab === "statements") {
      void statements.load();
    }
  }, [home, tab, statements.load]);

  const openChart = useCallback((code: string) => {
    Linking.openURL(quotePageUrl(code)).catch(() => notice(zh.openQuoteFailed, ""));
  }, []);
  const openDetail = useCallback((id: number) => nav.push({ name: "detail", id }), [nav.push]);
  const openStatement = useCallback((month: string) => {
    if (month !== "current") {
      void statements.open(month);
    }
    nav.push({ name: "statement", month });
  }, [nav.push, statements.open]);

  const trades = useMemo(() => buildTrades(signals.signals), [signals.signals]);
  const positionByCode = useMemo(() => new Map(signals.positions.map((p) => [p.code, p])), [signals.positions]);

  const { user, phase } = session;
  if (phase === "boot") {
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.background }}>
        <ActivityIndicator />
      </View>
    );
  }

  let content;
  if (phase === "login" || !user) {
    content = (
      <LoginScreen
        busy={session.busy}
        error={session.error}
        config={session.appConfig}
        onLogin={session.login}
        onLoginWithCode={session.loginWithCode}
        onSendCode={session.sendCode}
        onRegister={session.register}
        onReset={session.resetPassword}
        biometric={session.biometric?.account
          ? { label: session.biometric.label, account: session.biometric.account } : null}
        biometricFirst={session.biometricFirst}
        onBiometricLogin={session.biometricLogin}
      />
    );
  } else if (nav.route.name === "plans") {
    content = (
      <PlansScreen
        offer={plans.offer}
        orders={plans.orders}
        busy={plans.busy}
        onBack={nav.back}
        onRefresh={() => {
          void plans.load();
          void session.refreshUser();
        }}
        onOrder={(tier, note) => void plans.order(tier, note)}
        onCancel={(id) => void plans.cancel(id)}
      />
    );
  } else if (!user.entitled || nav.route.name === "account") {
    content = (
      <AccountScreen
        user={user}
        server={pool.current()}
        contact={session.appConfig?.contact ?? ""}
        biometricLabel={session.biometric?.label ?? null}
        biometricOn={Boolean(session.biometric?.on)}
        onBiometric={(enable) => void session.setBiometric(enable)}
        notifications={push.state}
        onNotifications={() => void push.enable()}
        onBack={user.entitled ? nav.back : undefined}
        onPlans={() => nav.push({ name: "plans" })}
        onRefresh={session.refreshUser}
        onLogout={session.logout}
      />
    );
  } else if (nav.route.name === "detail") {
    const id = nav.route.id;
    const signal = signals.signals.find((item) => item.id === id);
    content = signal ? (
      <SignalDetail
        signal={signal}
        now={signals.now}
        acked={signals.acked.has(signal.id)}
        onAck={() => void signals.ack(signal.id)}
        onBack={nav.back}
      />
    ) : <StatementScreen statement={null} onBack={nav.back} onChart={openChart} />;
  } else if (nav.route.name === "statement") {
    content = <StatementScreen statement={statements.detail(nav.route.month)} onBack={nav.back} onChart={openChart} />;
  } else {
    const shared = {
      refreshing: signals.refreshing,
      onRefresh: () => void signals.refresh(),
      onChart: openChart,
      onDetail: openDetail,
    };
    let list;
    if (tab === "watch") {
      list = (
        <WatchList {...shared} items={byCategory(signals.signals, "watch", signals.now)} quotes={signals.quotes}
          lastSeenId={signals.lastSeenId} now={signals.now} isPicked={picks.isPicked}
          onPick={(id) => void picks.toggle(id)} />
      );
    } else if (tab === "trades") {
      list = (
        <TradeList {...shared} trades={trades} positions={signals.positions} quotes={signals.quotes}
          lastSeenId={signals.lastSeenId} isPicked={picks.isPicked} onPick={(id) => void picks.toggle(id)} />
      );
    } else if (tab === "picks") {
      const rows = pickRows(picks.picks, signals.signals, trades, signals.quotes, signals.positions, signals.now);
      list = (
        <PicksList {...shared} rows={rows} summary={summarize(rows.map((row) => row.changePct))}
          all={summarize(trades.map((trade) => tradeChange(trade, signals.quotes[trade.code],
            positionByCode.get(trade.code))))}
          onPick={(id) => void picks.toggle(id)} />
      );
    } else {
      list = (
        <StatementsList current={statements.current} months={statements.months} loading={statements.loading}
          onOpen={openStatement} onRefresh={() => void statements.load()} />
      );
    }
    content = (
      <HomeScreen tab={tab} live={signals.live} onTab={setTab} onAccount={() => nav.push({ name: "account" })}>
        {list}
      </HomeScreen>
    );
  }
  return (
    <>
      <StatusBar style="dark" />
      {content}
    </>
  );
}
