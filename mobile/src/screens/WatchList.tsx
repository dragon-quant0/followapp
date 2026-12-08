import { FlatList, Pressable, RefreshControl, Text, View } from "react-native";

import { changeSince, displayCode, remainingText } from "../core/format";
import { zh } from "../core/i18n";
import type { Quote, Signal } from "../core/types";
import { Change, Empty, RowFooter, UnreadDot } from "../ui/components";
import { changeColor, styles } from "../ui/styles";

interface Props {
  items: Signal[];
  quotes: Record<string, Quote>;
  lastSeenId: number;
  now: number;
  refreshing: boolean;
  isPicked(signalId: number): boolean;
  onPick(signalId: number): void;
  onChart(code: string): void;
  onDetail(signalId: number): void;
  onRefresh(): void;
}

function WatchRow({ signal, quote, unread, now, picked, onPick, onChart, onDetail }: {
  signal: Signal; quote?: Quote; unread: boolean; now: number; picked: boolean;
  onPick(): void; onChart(): void; onDetail(): void;
}) {
  return (
    <Pressable style={styles.card} onPress={onChart}>
      <View style={styles.row}>
        <Text style={[styles.value, { fontWeight: "600" }]}>
          {signal.name} {displayCode(signal.code)}
        </Text>
        {quote ? (
          <Text style={{ color: changeColor(quote.change_pct), fontWeight: "700", fontSize: 16 }}>{quote.price}</Text>
        ) : null}
        {unread ? <UnreadDot /> : null}
      </View>
      <View style={[styles.row, { marginTop: 6, gap: 12 }]}>
        <Text style={styles.muted}>{signal.converted_signal_id ? zh.followed : remainingText(signal.expires_at ?? "", now)}</Text>
        {quote ? <Change value={quote.change_pct} label={zh.today} /> : null}
        {quote ? <Change value={changeSince(quote.price, signal.price_ref)} label={zh.sinceWatch} /> : null}
      </View>
      {signal.note ? <Text style={[styles.muted, { marginTop: 6 }]}>{signal.note}</Text> : null}
      <RowFooter picked={picked} onPick={onPick} onDetail={onDetail} />
    </Pressable>
  );
}

export function WatchList(props: Props) {
  return (
    <FlatList
      data={props.items}
      keyExtractor={(item) => String(item.id)}
      renderItem={({ item }) => (
        <WatchRow
          signal={item}
          quote={props.quotes[item.code]}
          now={props.now}
          unread={item.id > props.lastSeenId}
          picked={props.isPicked(item.id)}
          onPick={() => props.onPick(item.id)}
          onChart={() => props.onChart(item.code)}
          onDetail={() => props.onDetail(item.id)}
        />
      )}
      refreshControl={<RefreshControl refreshing={props.refreshing} onRefresh={props.onRefresh} />}
      ListEmptyComponent={<Empty text={zh.empty} />}
      ListFooterComponent={<Text style={styles.disclaimer}>{zh.disclaimer}</Text>}
    />
  );
}
