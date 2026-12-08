import { FlatList, Pressable, RefreshControl, Text, View } from "react-native";

import { actionLabel, changeSince, displayCode, formatChange, formatTime, remainingText } from "../core/format";
import { zh } from "../core/i18n";
import type { LiveStatus } from "../core/liveClient";
import { byCategory } from "../core/signals";
import type { Category, Position, Quote, Signal } from "../core/types";
import { actionColor, changeColor, colors, styles } from "./styles";

export type Tab = Category | "positions";

interface Props {
  tab: Tab;
  signals: Signal[];
  positions: Position[];
  quotes: Record<string, Quote>;
  lastSeenId: number;
  live: LiveStatus;
  refreshing: boolean;
  now: number;
  onTab(tab: Tab): void;
  onRefresh(): void;
  onOpen(signal: Signal): void;
  onAccount(): void;
}

const LIVE_TEXT: Record<LiveStatus, string> = {
  online: zh.live,
  connecting: zh.connecting,
  offline: zh.offline,
  denied: zh.accessExpired,
};

const TABS: Tab[] = ["watch", "follow", "exit", "positions"];

function Change({ value, label }: { value: number | null; label: string }) {
  if (value === null) {
    return null;
  }
  return (
    <Text style={styles.muted}>
      {label} <Text style={{ color: changeColor(value), fontWeight: "600" }}>{formatChange(value)}</Text>
    </Text>
  );
}

function LiveLine({ quote, reference, label }: { quote?: Quote; reference: number | null; label: string }) {
  if (!quote) {
    return null;
  }
  return (
    <View style={[styles.row, { marginTop: 6, gap: 12 }]}>
      <Text style={styles.muted}>
        {zh.livePrice} <Text style={{ color: changeColor(quote.change_pct), fontWeight: "700" }}>{quote.price}</Text>
      </Text>
      <Change value={quote.change_pct} label={zh.today} />
      <Change value={changeSince(quote.price, reference)} label={label} />
    </View>
  );
}

function SignalRow({ signal, quote, unread, now, onOpen }: {
  signal: Signal; quote?: Quote; unread: boolean; now: number; onOpen(): void;
}) {
  let detail = "";
  if (signal.action === "watch") {
    detail = signal.converted_signal_id ? zh.followed : remainingText(signal.expires_at ?? "", now);
  } else if (signal.action === "reduce" || signal.action === "clear") {
    detail = `${zh.exitPrice} ${signal.price_ref?.toFixed(2) ?? ""}`;
  } else {
    detail = `${zh.targetPosition} ${signal.position_pct}%  ${zh.referencePrice} ${signal.price_ref?.toFixed(2) ?? ""}`;
  }
  return (
    <Pressable style={[styles.card, signal.retracted && { opacity: 0.5 }]} onPress={onOpen}>
      <View style={styles.row}>
        <Text style={{ color: actionColor(signal.action), fontWeight: "700", fontSize: 16, width: 52 }}>
          {actionLabel(signal)}
        </Text>
        <Text style={[styles.value, { fontWeight: "600" }]}>
          {signal.name} {displayCode(signal.code)}
        </Text>
        {signal.change_pct !== null ? (
          <Text style={{ color: changeColor(signal.change_pct), fontWeight: "700", fontSize: 16 }}>
            {formatChange(signal.change_pct)}
          </Text>
        ) : null}
        {unread ? <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: colors.buy, marginLeft: 8 }} /> : null}
      </View>
      <View style={[styles.row, { marginTop: 6 }]}>
        <Text style={styles.muted}>
          {detail}
          {signal.held_days !== null ? `  ${zh.heldDays} ${signal.held_days}` : ""}
          {signal.retracted ? `  ${zh.retracted}` : ""}
        </Text>
        <Text style={[styles.muted, { marginLeft: "auto" }]}>{formatTime(signal.created_at)}</Text>
      </View>
      {signal.action === "watch" && !signal.retracted && !signal.converted_signal_id ? (
        <LiveLine quote={quote} reference={signal.price_ref} label={zh.sinceWatch} />
      ) : null}
    </Pressable>
  );
}

function PositionRow({ position, quote }: { position: Position; quote?: Quote }) {
  return (
    <View style={styles.card}>
      <View style={styles.row}>
        <Text style={[styles.value, { fontWeight: "600" }]}>
          {position.name} {displayCode(position.code)}
        </Text>
        <Text style={{ fontWeight: "700", fontSize: 16 }}>{position.position_pct}%</Text>
      </View>
      <Text style={[styles.muted, { marginTop: 6 }]}>
        {zh.entryPrice} {position.entry_price.toFixed(2)}  {zh.opened} {formatTime(position.opened_at)}
      </Text>
      <LiveLine quote={quote} reference={position.entry_price} label={zh.floating} />
    </View>
  );
}

export function SignalsScreen(props: Props) {
  const { tab, signals, positions, quotes, lastSeenId, live, refreshing, now } = props;
  const header = (
    <View>
      <View style={styles.header}>
        <Text style={styles.title}>{zh.appName}</Text>
        <Text style={[styles.muted, { marginRight: 12, color: live === "online" ? colors.sell : colors.muted }]}>
          ● {LIVE_TEXT[live]}
        </Text>
        <Pressable onPress={props.onAccount}>
          <Text style={styles.link}>{zh.account}</Text>
        </Pressable>
      </View>
      <View style={[styles.row, { paddingHorizontal: 12, marginBottom: 6 }]}>
        {TABS.map((item) => (
          <Pressable key={item} style={[styles.tab, tab === item && styles.tabActive]} onPress={() => props.onTab(item)}>
            <Text style={[styles.tabText, tab === item && styles.tabTextActive]}>{zh.tabs[item]}</Text>
          </Pressable>
        ))}
      </View>
    </View>
  );
  const refresh = <RefreshControl refreshing={refreshing} onRefresh={props.onRefresh} />;
  const footer = <Text style={styles.disclaimer}>{zh.disclaimer}</Text>;
  return (
    <View style={styles.screen}>
      {header}
      {tab === "positions" ? (
        <FlatList
          data={positions}
          keyExtractor={(item) => item.code}
          renderItem={({ item }) => <PositionRow position={item} quote={quotes[item.code]} />}
          refreshControl={refresh}
          ListEmptyComponent={<Text style={[styles.muted, { textAlign: "center", marginTop: 40 }]}>{zh.noPositions}</Text>}
          ListFooterComponent={footer}
        />
      ) : (
        <FlatList
          data={byCategory(signals, tab, now)}
          keyExtractor={(item) => String(item.id)}
          renderItem={({ item }) => (
            <SignalRow
              signal={item}
              quote={quotes[item.code]}
              now={now}
              unread={item.id > lastSeenId && !item.retracted}
              onOpen={() => props.onOpen(item)}
            />
          )}
          refreshControl={refresh}
          ListEmptyComponent={<Text style={[styles.muted, { textAlign: "center", marginTop: 40 }]}>{zh.empty}</Text>}
          ListFooterComponent={footer}
        />
      )}
    </View>
  );
}
