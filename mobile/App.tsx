// The composition: behaviour (src/state) wired to the screens (src/screens),
// which only display what they are given (data and logic: src/core).
import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ActivityIndicator, AppState, Text, View } from "react-native";

import { quotePageUrl } from "./src/core/format";
import { zh } from "./src/core/i18n";
import { pickRows, summarize } from "./src/core/picks";
import { byCategory } from "./src/core/signals";
import { buildTrades, recentTrades, tradeChange } from "./src/core/trades";
import { AboutScreen } from "./src/screens/AboutScreen";
import { AccountScreen } from "./src/screens/AccountScreen";
import { ChartScreen } from "./src/screens/ChartScreen";
import { GuideScreen } from "./src/screens/GuideScreen";
import { HomeScreen, type Tab } from "./src/screens/HomeScreen";
import { LoginScreen } from "./src/screens/LoginScreen";
import { MenuScreen, type MenuItem } from "./src/screens/MenuScreen";
import { PicksList } from "./src/screens/PicksList";
import { PlansScreen } from "./src/screens/PlansScreen";
import { SignalDetail } from "./src/screens/SignalDetail";
import { StatementScreen } from "./src/screens/StatementScreen";
import { StatementsScreen } from "./src/screens/StatementsScreen";
import { TradeList } from "./src/screens/TradeList";
import { WatchList } from "./src/screens/WatchList";
import { config } from "./src/platform/config";
import { ask, notice } from "./src/platform/dialog";
import { openExternal } from "./src/platform/external";
import { useBackground } from "./src/state/useBackground";
import { useChart } from "./src/state/useChart";
import { useNavigation } from "./src/state/useNavigation";
import { usePicks } from "./src/state/usePicks";
import { usePlans } from "./src/state/usePlans";
import { usePush } from "./src/state/usePush";
import { useSession } from "./src/state/useSession";
import { useSignals } from "./src/state/useSignals";
import { useStatements } from "./src/state/useStatements";
import { useSystemBars } from "./src/state/useSystemBars";
import { PositionDialog } from "./src/ui/PositionDialog";
import { colors } from "./src/ui/styles";

export default function App() {
  const nav = useNavigation();
  const [tab, setTab] = useState<Tab>("trades");
  const bars = useSystemBars();

  const sessionEvents = useMemo(() => ({
    onLoggedOut: nav.reset,
    ask: (title: string, text: string, accept: string, onAccept: () => void) => ask(title, text, zh.later, accept, onAccept),
    tell: (title: string, text: string) => notice(title, text),
  }), [nav.reset]);
  const session = useSession(sessionEvents);
  const home = session.phase === "home" && Boolean(session.user?.entitled);

  const background = useBackground(home);
  const signalEvents = useMemo(() => ({
    notice: (title: string, text: string) => {
      // off screen without the system notification (blocked): the unread row says it, not a
      // pile of dialogs waiting behind each other
      if (!background.notify(title, text) && AppState.currentState === "active") {
        notice(title, text, true);
      }
    },
    onAuthError: session.handleAuthError,
    onDenied: () => void session.refreshUser(),
  }), [background.notify, session.handleAuthError, session.refreshUser]);
  const signals = useSignals(home, signalEvents, background.running, session.user?.band ?? "");
  const picks = usePicks(home, session.handleAuthError, signals.refreshQuotes, sessionEvents.tell);
  const statements = useStatements(home, session.handleAuthError);
  const plans = usePlans(session.handleAuthError, sessionEvents.tell);
  const charts = useChart(session.handleAuthError);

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
  const onStatements = nav.route.name === "statements";
  useEffect(() => {
    if (home && onStatements) {
      void statements.load();
    }
  }, [home, onStatements, statements.load]);
  // opening a ticket is the receipt the trader sees (acks in the admin console)
  const detailId = nav.route.name === "detail" ? nav.route.id : null;
  useEffect(() => {
    if (detailId !== null && !signals.acked.has(detailId)
        && signals.signals.some((item) => item.id === detailId && !item.retracted)) {
      void signals.ack(detailId);
    }
  }, [detailId, signals.acked, signals.signals, signals.ack]);

  const openChart = useCallback((code: string) => {
    void charts.open(code);
    nav.push({ name: "chart", code });
  }, [charts.open, nav.push]);
  const openExternalChart = useCallback((code: string) => {
    openExternal(quotePageUrl(code)).catch(() => notice(zh.openQuoteFailed, ""));
  }, []);
  const openMenuItem = useCallback((item: MenuItem) => nav.push({ name: item }), [nav.push]);
  const openDetail = useCallback((id: number) => nav.push({ name: "detail", id }), [nav.push]);
  const openStatement = useCallback((month: string) => {
    if (month !== "current") {
      void statements.open(month);
    }
    nav.push({ name: "statement", month });
  }, [nav.push, statements.open]);

  // the 跟仓 tab and the averages: the open trades and those of the last 15 days (earlier: 交割单)
  const trades = useMemo(() => recentTrades(buildTrades(signals.signals), signals.now), [signals.signals, signals.now]);
  const positionByCode = useMemo(() => new Map(signals.positions.map((p) => [p.code, p])), [signals.positions]);

  const { user, phase } = session;
  if (phase === "boot") {
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.background }}>
        <ActivityIndicator />
        {session.error ? <Text style={{ color: colors.muted, marginTop: 12 }}>{session.error} · {zh.retrying}</Text> : null}
      </View>
    );
  }

  let content;
  if (phase === "login" || !user) {
    content = (
      <LoginScreen
        busy={session.busy}
        error={session.error}
        onClearError={session.clearError}
        config={session.appConfig}
        onLogin={session.login}
        onLoginWithCode={session.loginWithCode}
        onSendCode={session.sendCode}
        onRegister={session.register}
        onApply={session.apply}
        onReset={session.resetPassword}
        biometric={session.biometric?.account
          ? { label: session.biometric.label, account: session.biometric.account } : null}
        biometricFirst={session.biometricFirst}
        onBiometricLogin={session.biometricLogin}
      />
    );
  } else if (nav.route.name === "plans" && user.show_plans) {
    content = (
      <PlansScreen
        offer={plans.offer}
        orders={plans.orders}
        payments={plans.payments}
        busy={plans.busy}
        onBack={nav.back}
        onRefresh={() => {
          void plans.load();
          void session.refreshUser();
        }}
        onOrder={(tier, amount, note) => void plans.order(tier, amount, note)}
        onCancel={(id) => void plans.cancel(id)}
      />
    );
  } else if (nav.route.name === "guide") {
    content = <GuideScreen onBack={nav.back} />;
  } else if (!user.entitled || nav.route.name === "account") {
    content = (
      <AccountScreen
        user={user}
        contact={session.appConfig?.contact ?? ""}
        biometricLabel={session.biometric?.label ?? null}
        biometricOn={Boolean(session.biometric?.on)}
        onBiometric={(enable) => void session.setBiometric(enable)}
        notifications={push.state}
        onNotifications={() => void push.enable()}
        background={background.available ? { enabled: background.enabled, running: background.running } : null}
        onBackground={background.setEnabled}
        onGuide={() => nav.push({ name: "guide" })}
        showPlans={Boolean(user.show_plans)}
        onBack={user.entitled ? nav.back : undefined}
        onPlans={() => nav.push({ name: "plans" })}
        onRefresh={() => void session.refreshUser()}
        bands={session.appConfig?.bands ?? []}
        onRequestBand={session.requestBand}
        refreshing={session.refreshing}
        refreshedAt={session.refreshedAt}
        onLogout={() => ask(zh.logout, zh.logoutConfirm, zh.cancel, zh.logout, () => void session.logout())}
      />
    );
  } else if (nav.route.name === "menu") {
    content = <MenuScreen onBack={nav.back} onOpen={openMenuItem} showPlans={Boolean(user.show_plans)} />;
  } else if (nav.route.name === "about") {
    content = (
      <AboutScreen version={config.version} contact={session.appConfig?.contact ?? ""}
        onBack={nav.back} />
    );
  } else if (nav.route.name === "statements") {
    content = (
      <StatementsScreen current={statements.current} months={statements.months} loading={statements.loading}
        onOpen={openStatement} onRefresh={() => void statements.load()} onBack={nav.back} />
    );
  } else if (nav.route.name === "chart") {
    const code = nav.route.code;
    content = (
      <ChartScreen code={code} chart={charts.charts[code] ?? null} onBack={nav.back} onDetail={openDetail}
        onExternal={() => openExternalChart(code)} />
    );
  } else if (nav.route.name === "detail") {
    const id = nav.route.id;
    const signal = signals.signals.find((item) => item.id === id);
    content = signal ? (
      <SignalDetail signal={signal} onBack={nav.back} />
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
          lastSeenId={signals.lastSeenId} isPicked={picks.isPicked}
          onPick={picks.toggle} />
      );
    } else if (tab === "trades") {
      list = (
        <TradeList {...shared} trades={trades} positions={signals.positions} quotes={signals.quotes}
          lastSeenId={signals.lastSeenId} isPicked={picks.isPicked} onPick={picks.toggle} />
      );
    } else {
      const rows = pickRows(picks.picks, signals.signals, trades, signals.quotes, signals.positions, signals.now);
      list = (
        <PicksList {...shared} rows={rows}
          summary={summarize(rows.map((row) => row.changePct), rows.map((row) => row.positionPct))}
          all={summarize(trades.map((trade) => tradeChange(trade, signals.quotes[trade.code],
            positionByCode.get(trade.code))))}
          onPick={picks.toggle} onEditPosition={picks.editPosition} />
      );
    }
    content = (
      <HomeScreen tab={tab} live={signals.live} onTab={setTab} onMenu={() => nav.push({ name: "menu" })}>
        {list}
      </HomeScreen>
    );
  }
  return (
    <View style={{ flex: 1, paddingTop: bars.top, paddingBottom: bars.bottom, backgroundColor: colors.background }}>
      <StatusBar style="dark" />
      {content}
      <PositionDialog open={picks.question !== null} editing={Boolean(picks.question?.editing)}
        initial={picks.question?.initial ?? ""} error={picks.question?.error ?? ""}
        onAnswer={(text) => void picks.answer(text)} onDismiss={picks.dismiss} />
    </View>
  );
}
