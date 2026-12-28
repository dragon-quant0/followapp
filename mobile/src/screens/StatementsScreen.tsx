import { Pressable, Text, View } from "react-native";

import { zh } from "../core/i18n";
import type { Statement, StatementSummary } from "../core/types";
import { styles } from "../ui/styles";
import { StatementsList } from "./StatementsList";

export function StatementsScreen(props: {
  current: Statement | null; months: StatementSummary[]; loading: boolean;
  onOpen(month: string): void; onRefresh(): void; onBack(): void;
}) {
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Pressable onPress={props.onBack}>
          <Text style={styles.link}>‹ {zh.back}</Text>
        </Pressable>
        <Text style={[styles.title, { textAlign: "center" }]}>{zh.statements}</Text>
        <View style={{ width: 48 }} />
      </View>
      <StatementsList current={props.current} months={props.months} loading={props.loading}
        onOpen={props.onOpen} onRefresh={props.onRefresh} />
    </View>
  );
}
