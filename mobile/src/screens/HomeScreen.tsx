import type { ReactNode } from "react";
import { Pressable, Text, View } from "react-native";

import { zh } from "../core/i18n";
import type { LiveStatus } from "../core/liveClient";
import { Tabs } from "../ui/components";
import { colors, styles } from "../ui/styles";

export const TABS = ["watch", "trades", "picks", "statements"] as const;
export type Tab = (typeof TABS)[number];

const LIVE_TEXT: Record<LiveStatus, string> = {
  online: zh.live,
  connecting: zh.connecting,
  offline: zh.offline,
  denied: zh.accessExpired,
};

// The home layout: title, live status, account link, tabs; the tab's list is the child.
export function HomeScreen({ tab, live, onTab, onAccount, children }: {
  tab: Tab; live: LiveStatus; onTab(tab: Tab): void; onAccount(): void; children: ReactNode;
}) {
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Text style={styles.title}>{zh.appName}</Text>
        <Text style={[styles.muted, { marginRight: 12, color: live === "online" ? colors.sell : colors.muted }]}>
          ● {LIVE_TEXT[live]}
        </Text>
        <Pressable onPress={onAccount}>
          <Text style={styles.link}>{zh.account}</Text>
        </Pressable>
      </View>
      <Tabs tabs={TABS} current={tab} labels={zh.tabs} onTab={onTab} />
      {children}
    </View>
  );
}
