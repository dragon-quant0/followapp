import { FlatList, Pressable, RefreshControl, Text, View } from "react-native";

import { actionLabel, changeSince, displayCode, formatChange, formatTime, remainingText } from "../core/format";
import { zh } from "../core/i18n";
import type { LiveStatus } from "../core/liveClient";
import { byCategory } from "../core/signals";
import { buildTrades, hasUnread, type Trade } from "../core/trades";
import type { Position, Quote, Signal } from "../core/types";
import { actionColor, changeColor, colors, styles } from "./styles";

export type Tab = "watch" | "trades";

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
  // the ticket's detail with the receipt
  onOpen(signalId: number): void;
  // the stock's quote page
  onChart(code: string): void;
  onAccount(): void;
}

const LIVE_TEXT: Record<LiveStatus, string> = {
  online: zh.live,
  connecting: zh.connecting,
  offline: zh.offline,
  denied: zh.accessExpired,
};

const TABS: Tab[] = ["watch", "trades"];

function price(value: number | null | undefined): string {
  return value ? value.toFixed(2) : "";
}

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

function UnreadDot() {
  return <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: colors.buy, marginLeft: 8 }} />;
}

function Footer({ onDetail }: { onDetail(): void }) {
  return (
    <View style={[styles.row, { marginTop: 8 }]}>
      <Text style={styles.muted}>{zh.klineHint}</Text>
      <Pressable style={{ marginLeft: "auto" }} hitSlop={10} onPress={onDetail}>
        <Text style={styles.link}>{zh.details} ›</Text>
      </Pressable>
    </View>
  );
}

function WatchRow({ signal, quote, unread, now, onChart, onDetail }: {
  signal: Signal; quote?: Quote; unread: boolean; now: number; onChart(): void; onDetail(): void;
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
      <Footer onDetail={onDetail} />
    </Pressable>
  );
}

function Step({ label, color, time, value }: { label: string; color: string; time: string; value: string }) {
  return (
    <View style={[styles.row, { marginTop: 4 }]}>
      <Text style={{ color, fontWeight: "600", width: 44, fontSize: 13 }}>{label}</Text>
      <Text style={[styles.muted, { width: 92 }]}>{formatTime(time)}</Text>
      <Text style={styles.muted}>{value}</Text>
    </View>
  );
}

function TradeRow({ trade, position, quote, unread, onChart, onDetail }: {
  trade: Trade; position?: Position; quote?: Quote; unread: boolean; onChart(): void; onDetail(): void;
}) {
  const open = trade.closedAt === null;
  const entry = position?.entry_price ?? trade.entryPrice;
  const change = open ? changeSince(quote?.price, entry) : trade.changePct;
  return (
    <Pressable style={styles.card} onPress={onChart}>
      <View style={styles.row}>
        <Text style={[styles.value, { fontWeight: "600" }]}>
          {trade.name} {displayCode(trade.code)}
        </Text>
        {change !== null ? (
          <Text style={styles.muted}>
            {open ? zh.floating : zh.realized}{" "}
            <Text style={{ color: changeColor(change), fontWeight: "700", fontSize: 17 }}>{formatChange(change)}</Text>
          </Text>
        ) : null}
        {unread ? <UnreadDot /> : null}
      </View>
      <View style={[styles.row, { marginTop: 6, gap: 12 }]}>
        <Text style={{ color: open ? colors.buy : colors.muted, fontWeight: "600", fontSize: 13 }}>
          {open ? `${zh.holding} ${trade.positionPct}%` : zh.closed}
        </Text>
        {open && entry ? <Text style={styles.muted}>{zh.averagePrice} {price(entry)}</Text> : null}
        {open && quote ? <Text style={styles.muted}>{zh.livePrice} {quote.price}</Text> : null}
        {!open && trade.heldDays !== null ? (
          <Text style={styles.muted}>{zh.heldDays} {trade.heldDays} {zh.days}</Text>
        ) : null}
      </View>
      <View style={{ marginTop: 6 }}>
        {trade.tickets.map((ticket) => (
          <Step
            key={ticket.id}
            label={actionLabel(ticket)}
            color={actionColor(ticket.action)}
            time={ticket.created_at}
            value={ticket.action === "clear" ? price(ticket.price_ref)
              : `${ticket.position_pct}%  ${price(ticket.price_ref)}`}
          />
        ))}
      </View>
      <Footer onDetail={onDetail} />
    </Pressable>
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
  const byCode = new Map(positions.map((position) => [position.code, position]));
  return (
    <View style={styles.screen}>
      {header}
      {tab === "trades" ? (
        <FlatList
          data={buildTrades(signals)}
          keyExtractor={(item) => String(item.tickets[0].id)}
          renderItem={({ item }) => (
            <TradeRow
              trade={item}
              position={item.closedAt === null ? byCode.get(item.code) : undefined}
              quote={item.closedAt === null ? quotes[item.code] : undefined}
              unread={hasUnread(item, lastSeenId)}
              onChart={() => props.onChart(item.code)}
              onDetail={() => props.onOpen(item.latestId)}
            />
          )}
          refreshControl={refresh}
          ListEmptyComponent={<Text style={[styles.muted, { textAlign: "center", marginTop: 40 }]}>{zh.noTrades}</Text>}
          ListFooterComponent={footer}
        />
      ) : (
        <FlatList
          data={byCategory(signals, "watch", now)}
          keyExtractor={(item) => String(item.id)}
          renderItem={({ item }) => (
            <WatchRow
              signal={item}
              quote={quotes[item.code]}
              now={now}
              unread={item.id > lastSeenId}
              onChart={() => props.onChart(item.code)}
              onDetail={() => props.onOpen(item.id)}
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
