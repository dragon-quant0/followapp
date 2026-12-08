import { Pressable, Text, View } from "react-native";

import { accessText } from "../core/format";
import { zh } from "../core/i18n";
import type { User } from "../core/types";
import { styles } from "../ui/styles";

interface Props {
  user: User;
  server: string;
  contact: string;
  // "指纹登录" / "面容登录"; null: no fingerprint or face enrolled on this phone
  biometricLabel: string | null;
  biometricOn: boolean;
  onBiometric(enable: boolean): void;
  onBack?(): void;
  onRefresh(): void;
  onLogout(): void;
}

export function AccountScreen({
  user, server, contact, biometricLabel, biometricOn, onBiometric, onBack, onRefresh, onLogout,
}: Props) {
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
        {hint ? <Text style={styles.muted}>{hint}</Text> : null}
        {hint && contact ? <Text style={[styles.value, { marginTop: 4 }]}>{zh.contact}: {contact}</Text> : null}
        <Text style={[styles.muted, { marginTop: 12 }]}>
          {zh.server}: {server}
        </Text>
      </View>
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
      <Pressable style={[styles.button, { marginHorizontal: 12, marginTop: 12 }]} onPress={onRefresh}>
        <Text style={styles.buttonText}>↻</Text>
      </Pressable>
      <Pressable style={{ alignItems: "center", marginTop: 24 }} onPress={onLogout}>
        <Text style={styles.link}>{zh.logout}</Text>
      </Pressable>
    </View>
  );
}
