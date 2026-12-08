import { useMemo, useRef, type ReactNode } from "react";
import { PanResponder, Pressable, Text, View } from "react-native";

import { zh } from "../core/i18n";
import type { LiveStatus } from "../core/liveClient";
import { adjacent, isSideways, swipeStep } from "../core/swipe";
import { Tabs } from "../ui/components";
import { colors, styles } from "../ui/styles";

export const TABS = ["watch", "trades", "picks"] as const;
export type Tab = (typeof TABS)[number];

const LIVE_TEXT: Record<LiveStatus, string> = {
  online: zh.live,
  connecting: zh.connecting,
  offline: zh.offline,
  denied: zh.accessExpired,
};

// The home layout: title, live status, the menu, tabs; the tab's list is the child.
// A sideways swipe over the list moves to the tab next to it.
export function HomeScreen({ tab, live, onTab, onMenu, children }: {
  tab: Tab; live: LiveStatus; onTab(tab: Tab): void; onMenu(): void; children: ReactNode;
}) {
  // the responder is made once; it reads the current tab and handler from here
  const now = useRef({ tab, onTab });
  now.current = { tab, onTab };
  const swipe = useMemo(() => PanResponder.create({
    // taken from the list (its rows, its vertical scroll) only for a sideways move
    onMoveShouldSetPanResponderCapture: (_, gesture) => isSideways(gesture.dx, gesture.dy),
    onPanResponderRelease: (_, gesture) => {
      const step = swipeStep(gesture.dx, gesture.dy);
      if (step) {
        now.current.onTab(adjacent(TABS, now.current.tab, step));
      }
    },
  }), []);
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Text style={styles.title}>{zh.appName}</Text>
        <Text style={[styles.muted, { marginRight: 12, color: live === "online" ? colors.sell : colors.muted }]}>
          ● {LIVE_TEXT[live]}
        </Text>
        <Pressable hitSlop={10} onPress={onMenu} accessibilityLabel={zh.menu}>
          <Text style={[styles.link, { fontSize: 22 }]}>☰</Text>
        </Pressable>
      </View>
      <Tabs tabs={TABS} current={tab} labels={zh.tabs} onTab={onTab} />
      <View style={{ flex: 1 }} testID="home-tabs" {...swipe.panHandlers}>
        {children}
      </View>
    </View>
  );
}
