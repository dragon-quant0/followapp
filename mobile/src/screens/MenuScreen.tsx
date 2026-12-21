import { Pressable, Text, View } from "react-native";

import { zh } from "../core/i18n";
import { styles } from "../ui/styles";

export type MenuItem = "statements" | "account" | "plans" | "about";

const ITEMS: MenuItem[] = ["account", "statements", "plans", "about"];

// showPlans: this device shows 开通 / 续费 (the console decides)
export function MenuScreen({ onBack, onOpen, showPlans }: { onBack(): void; onOpen(item: MenuItem): void; showPlans: boolean }) {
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
      {ITEMS.filter((item) => item !== "plans" || showPlans).map((item) => (
        <Pressable key={item} style={[styles.card, styles.row]} onPress={() => onOpen(item)} testID={`menu-${item}`}>
          <Text style={styles.value}>{labels[item]}</Text>
          <Text style={styles.link}>›</Text>
        </Pressable>
      ))}
    </View>
  );
}
