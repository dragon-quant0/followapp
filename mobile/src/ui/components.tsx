// Small pieces the screens share; display only.
import { Pressable, Text, View } from "react-native";

import { formatChange } from "../core/format";
import { zh } from "../core/i18n";
import { changeColor, colors, styles } from "./styles";

export function UnreadDot() {
  return <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: colors.buy, marginLeft: 8 }} />;
}

export function Change({ value, label, big }: { value: number | null; label?: string; big?: boolean }) {
  if (value === null) {
    return null;
  }
  return (
    <Text style={styles.muted}>
      {label ? `${label} ` : ""}
      <Text style={{ color: changeColor(value), fontWeight: big ? "700" : "600", fontSize: big ? 17 : 13 }}>
        {formatChange(value)}
      </Text>
    </Text>
  );
}

export function PickToggle({ picked, onToggle }: { picked: boolean; onToggle(): void }) {
  return (
    <Pressable hitSlop={10} onPress={onToggle}>
      <Text style={[styles.link, { fontSize: 13 }, picked && { color: colors.gold }]}>
        {picked ? zh.picked : zh.pick}
      </Text>
    </Pressable>
  );
}

// "tap for the K-line" on the left, the pick toggle and the ticket detail on the right
export function RowFooter({ picked, onPick, onDetail }: { picked?: boolean; onPick?(): void; onDetail(): void }) {
  return (
    <View style={[styles.row, { marginTop: 8, gap: 16 }]}>
      <Text style={[styles.muted, { flex: 1 }]}>{zh.klineHint}</Text>
      {onPick ? <PickToggle picked={Boolean(picked)} onToggle={onPick} /> : null}
      <Pressable hitSlop={10} onPress={onDetail}>
        <Text style={styles.link}>{zh.details} ›</Text>
      </Pressable>
    </View>
  );
}

export function Tabs<T extends string>({ tabs, current, labels, onTab }: {
  tabs: readonly T[]; current: T; labels: Record<T, string>; onTab(tab: T): void;
}) {
  return (
    <View style={[styles.row, { paddingHorizontal: 12, marginBottom: 6 }]}>
      {tabs.map((item) => (
        <Pressable key={item} style={[styles.tab, current === item && styles.tabActive]} onPress={() => onTab(item)}>
          <Text style={[styles.tabText, current === item && styles.tabTextActive]}>{labels[item]}</Text>
        </Pressable>
      ))}
    </View>
  );
}

export function Empty({ text }: { text: string }) {
  return <Text style={[styles.muted, { textAlign: "center", marginTop: 40, paddingHorizontal: 24 }]}>{text}</Text>;
}

export function SectionTitle({ text }: { text: string }) {
  return <Text style={[styles.label, { width: undefined, marginHorizontal: 16, marginTop: 12 }]}>{text}</Text>;
}
