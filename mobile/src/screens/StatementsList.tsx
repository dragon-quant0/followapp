import { FlatList, Pressable, RefreshControl, Text, View } from "react-native";

import { formatChange } from "../core/format";
import { zh } from "../core/i18n";
import type { Statement, StatementSummary } from "../core/types";
import { Empty } from "../ui/components";
import { changeColor, styles } from "../ui/styles";

interface Props {
  current: Statement | null;
  months: StatementSummary[];
  loading: boolean;
  // "current" opens this month so far
  onOpen(month: string): void;
  onRefresh(): void;
}

function MonthRow({ title, returnPct, detail, onPress }: {
  title: string; returnPct: number; detail: string; onPress(): void;
}) {
  return (
    <Pressable style={styles.card} onPress={onPress}>
      <View style={styles.row}>
        <Text style={[styles.value, { fontWeight: "600" }]}>{title}</Text>
        <Text style={{ color: changeColor(returnPct), fontWeight: "700", fontSize: 17 }}>{formatChange(returnPct)}</Text>
      </View>
      <View style={[styles.row, { marginTop: 6 }]}>
        <Text style={[styles.muted, { flex: 1 }]}>{detail}</Text>
        <Text style={styles.link}>›</Text>
      </View>
    </Pressable>
  );
}

export function StatementsList({ current, months, loading, onOpen, onRefresh }: Props) {
  const header = current ? (
    <MonthRow
      title={zh.statementCurrent}
      returnPct={current.return_pct}
      detail={`${zh.fills} ${current.fills.length} · ${zh.holdingsNow} ${current.holdings.length}`}
      onPress={() => onOpen("current")}
    />
  ) : null;
  return (
    <FlatList
      data={months}
      keyExtractor={(item) => item.month}
      ListHeaderComponent={header}
      renderItem={({ item }) => (
        <MonthRow
          title={zh.statementMonth(item.month)}
          returnPct={item.return_pct}
          detail={`${zh.fills} ${item.fills} · ${zh.closedTrades} ${item.closed} · ${zh.holdingsAtEnd} ${item.holdings}`}
          onPress={() => onOpen(item.month)}
        />
      )}
      refreshControl={<RefreshControl refreshing={loading} onRefresh={onRefresh} />}
      ListEmptyComponent={<Empty text={zh.statementsEmpty} />}
      ListFooterComponent={<Text style={styles.disclaimer}>{zh.statementNote}</Text>}
    />
  );
}
