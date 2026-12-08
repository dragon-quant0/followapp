import { Pressable, Text, View } from "react-native";

import { zh } from "../core/i18n";
import { styles } from "../ui/styles";

export type MenuItem = "statements" | "account" | "plans" | "about";

const ITEMS: MenuItem[] = ["account", "statements", "plans", "about"];

export function MenuScreen({ onBack, onOpen }: { onBack(): void; onOpen(item: MenuItem): void }) {
  const labels: Record<MenuItem, string> = {
    statements: zh.statements, account: zh.account, plans: zh.plansOpen, about: zh.about,
  };
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Pressable onPress={onBack}>
          <Text style={styles.link}>‹ {zh.back}</Text>
        </Pressable>
        <Text style={[styles.title, { textAlign: "center" }]}>{zh.menu}</Text>
        <View style={{ width: 48 }} />
      </View>
      {ITEMS.map((item) => (
        <Pressable key={item} style={[styles.card, styles.row]} onPress={() => onOpen(item)} testID={`menu-${item}`}>
          <Text style={styles.value}>{labels[item]}</Text>
          <Text style={styles.link}>›</Text>
        </Pressable>
      ))}
    </View>
  );
}
