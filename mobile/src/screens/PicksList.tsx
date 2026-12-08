import { FlatList, Pressable, RefreshControl, Text, View } from "react-native";

import { displayCode, formatChange, formatTime } from "../core/format";
import { zh } from "../core/i18n";
import type { PickRow, PickSummary } from "../core/picks";
import { Change, Empty, RowFooter } from "../ui/components";
import { changeColor, colors, styles } from "../ui/styles";

interface Props {
  rows: PickRow[];
  summary: PickSummary;
  // every trade, to compare with
  all: PickSummary;
  refreshing: boolean;
  onPick(signalId: number): void;
  onChart(code: string): void;
  onDetail(signalId: number): void;
  onRefresh(): void;
}

const STATE_TEXT: Record<PickRow["state"], string> = {
  watching: zh.watching,
  expired: zh.watchExpired,
  following: zh.following,
  closed: zh.closed,
};

function Average({ label, summary }: { label: string; summary: PickSummary }) {
  return (
    <View style={{ flex: 1 }}>
      <Text style={styles.muted}>{label}</Text>
      <Text style={{
        fontSize: 22, fontWeight: "700", marginVertical: 4,
        color: summary.averagePct === null ? colors.muted : changeColor(summary.averagePct),
      }}>
        {summary.averagePct === null ? "--" : formatChange(summary.averagePct)}
      </Text>
      <Text style={styles.muted}>{zh.pickCount(summary.count, summary.up, summary.down)}</Text>
    </View>
  );
}

export function PicksList(props: Props) {
  const header = !props.rows.length ? <Empty text={zh.picksEmpty} /> : (
    <View>
      <View style={[styles.card, styles.row]}>
        <Average label={zh.pickAverage} summary={props.summary} />
        <Average label={zh.allAverage} summary={props.all} />
      </View>
      <Text style={[styles.muted, { marginHorizontal: 16, marginVertical: 6 }]}>{zh.picksIntro}</Text>
    </View>
  );
  return (
    <FlatList
      data={props.rows}
      keyExtractor={(item) => String(item.signalId)}
      ListHeaderComponent={header}
      renderItem={({ item }) => (
        <Pressable style={styles.card} onPress={() => props.onChart(item.code)}>
          <View style={styles.row}>
            <Text style={[styles.value, { fontWeight: "600" }]}>{item.name} {displayCode(item.code)}</Text>
            <Change value={item.changePct} big />
          </View>
          <Text style={[styles.muted, { marginTop: 6 }]}>
            {STATE_TEXT[item.state]} · {zh.pickedAt} {formatTime(item.pickedAt)}
          </Text>
          <RowFooter picked onPick={() => props.onPick(item.signalId)} onDetail={() => props.onDetail(item.signalId)} />
        </Pressable>
      )}
      refreshControl={<RefreshControl refreshing={props.refreshing} onRefresh={props.onRefresh} />}
      ListFooterComponent={<Text style={styles.disclaimer}>{zh.disclaimer}</Text>}
    />
  );
}
