import { Pressable, Text, View } from "react-native";

import { accessText, clockTime, formatTime } from "../core/format";
import { zh } from "../core/i18n";
import type { User } from "../core/types";
import type { NotificationState } from "../platform/push";
import { styles } from "../ui/styles";

interface Props {
  user: User;
  server: string;
  contact: string;
  // "指纹登录" / "面容登录"; null: no fingerprint or face enrolled on this phone
  biometricLabel: string | null;
  biometricOn: boolean;
  onBiometric(enable: boolean): void;
  // notifications while the app is closed: JPush in the app, Web Push in the web app
  notifications: NotificationState;
  onNotifications(): void;
  // receiving in the background during the session (the Android app); null: not available
  background: { enabled: boolean; running: boolean } | null;
  onBackground(enable: boolean): void;
  onGuide(): void;
  onBack?(): void;
  onPlans(): void;
  onRefresh(): void;
  // 刷新会员状态: running, and when it last loaded the account (ms), null before
  refreshing: boolean;
  refreshedAt: number | null;
  onLogout(): void;
}

export function AccountScreen({
  user, server, contact, biometricLabel, biometricOn, onBiometric, notifications, onNotifications, background,
  onBackground, onGuide, onBack, onPlans, onRefresh, refreshing, refreshedAt, onLogout,
}: Props) {
  const backgroundText = !background?.enabled ? zh.backgroundOff
    : background.running ? zh.backgroundRunning : zh.backgroundOn;
  const notificationText: Record<NotificationState, string> = {
    registered: zh.pushRegistered,
    pending: zh.pushPending,
    blocked: zh.pushDenied,
    unavailable: zh.pushUnavailable,
    granted: zh.notificationsOn,
    default: zh.notificationsOff,
    install: zh.notificationsInstall,
    denied: zh.notificationsDenied,
    unsupported: zh.notificationsUnsupported,
  };
  const hint = !user.entitled ? zh.renewHint : user.tier === "trial" ? zh.trialHint : "";
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        {onBack ? (
          <Pressable onPress={onBack}>
            <Text style={styles.link}>‹ {zh.back}</Text>
          </Pressable>
        ) : (
          <Text style={styles.title}>{zh.account}</Text>
        )}
      </View>
      <View style={styles.card}>
        <Text style={{ fontSize: 18, fontWeight: "600", marginBottom: 4 }}>
          {user.name || user.phone || user.email}
        </Text>
        {user.name ? <Text style={[styles.muted, { marginBottom: 4 }]}>{user.phone || user.email}</Text> : null}
        <Text style={[styles.muted, { marginBottom: 8 }]}>
          {user.tier_label}{user.device_limit === 0 ? ` · ${zh.deviceLimitAny}` : ""}
        </Text>
        <Text style={[styles.value, { marginBottom: 8 }]}>{accessText(user)}</Text>
        {user.provisional_until ? (
          <Text style={[styles.muted, { marginBottom: 8 }]}>{zh.provisional(formatTime(user.provisional_until))}</Text>
        ) : null}
        {hint ? <Text style={styles.muted}>{hint}</Text> : null}
        {hint && contact ? <Text style={[styles.value, { marginTop: 4 }]}>{zh.contact}: {contact}</Text> : null}
        {user.lifetime ? null : (
          <Pressable style={[styles.button, { marginTop: 12 }]} onPress={onPlans}>
            <Text style={styles.buttonText}>{zh.plansOpen}</Text>
          </Pressable>
        )}
        <Text style={[styles.muted, { marginTop: 12 }]}>
          {zh.server}: {server}
        </Text>
      </View>
      {notifications ? (
        <View style={[styles.card, styles.row]}>
          <View style={{ flex: 1 }}>
            <Text style={styles.value}>{zh.notifications}</Text>
            <Text style={[styles.muted, { marginTop: 4 }]}>{notificationText[notifications]}</Text>
          </View>
          {notifications === "default" ? (
            <Pressable hitSlop={10} onPress={onNotifications}>
              <Text style={styles.link}>{zh.notificationsEnable}</Text>
            </Pressable>
          ) : null}
        </View>
      ) : null}
      {background && user.entitled ? (
        <View style={styles.card}>
          <View style={styles.row}>
            <View style={{ flex: 1 }}>
              <Text style={styles.value}>{zh.backgroundReceiving}</Text>
              <Text style={[styles.muted, { marginTop: 4 }]}>{backgroundText}</Text>
            </View>
            <Pressable hitSlop={10} onPress={() => onBackground(!background.enabled)}>
              <Text style={styles.link}>{background.enabled ? zh.backgroundDisable : zh.backgroundEnable}</Text>
            </Pressable>
          </View>
          <Pressable hitSlop={10} onPress={onGuide} style={{ marginTop: 8 }}>
            <Text style={[styles.link, { paddingHorizontal: 0 }]}>{zh.backgroundGuide}</Text>
          </Pressable>
        </View>
      ) : null}
      {biometricLabel ? (
        <View style={[styles.card, styles.row]}>
          <View style={{ flex: 1 }}>
            <Text style={styles.value}>{biometricLabel}</Text>
            <Text style={[styles.muted, { marginTop: 4 }]}>{biometricOn ? zh.biometricOn : zh.biometricOff}</Text>
          </View>
          <Pressable hitSlop={10} onPress={() => onBiometric(!biometricOn)}>
            <Text style={styles.link}>{biometricOn ? zh.biometricDisable : zh.biometricEnable}</Text>
          </Pressable>
        </View>
      ) : null}
      <Pressable style={[styles.button, styles.buttonOutline, { marginHorizontal: 12, marginTop: 12 }, refreshing && { opacity: 0.6 }]}
        disabled={refreshing} onPress={onRefresh} testID="refresh-account">
        <Text style={styles.buttonOutlineText}>{refreshing ? zh.refreshingAccount : zh.refreshAccount}</Text>
      </Pressable>
      <Text style={[styles.muted, { marginHorizontal: 12, marginTop: 6, textAlign: "center" }]}>
        {refreshedAt !== null ? `${zh.refreshedAt(clockTime(refreshedAt))} · ` : ""}{zh.refreshAccountHint}
      </Text>
      <Pressable style={{ alignItems: "center", marginTop: 24 }} onPress={onLogout}>
        <Text style={styles.link}>{zh.logout}</Text>
      </Pressable>
    </View>
  );
}
