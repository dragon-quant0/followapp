import { FlatList, Pressable, RefreshControl, Text, View } from "react-native";

import { actionLabel, displayCode, formatTime } from "../core/format";
import { zh } from "../core/i18n";
import { hasUnread, tradeChange, type Trade } from "../core/trades";
import type { Position, Quote } from "../core/types";
import { Change, Empty, RowFooter, UnreadDot } from "../ui/components";
import { actionColor, colors, styles } from "../ui/styles";

interface Props {
  trades: Trade[];
  positions: Position[];
  quotes: Record<string, Quote>;
  lastSeenId: number;
  refreshing: boolean;
  isPicked(signalId: number): boolean;
  onPick(signalId: number): void;
  onChart(code: string): void;
  onDetail(signalId: number): void;
  onRefresh(): void;
}

function price(value: number | null | undefined): string {
  return value ? value.toFixed(2) : "";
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

function TradeRow({ trade, position, quote, unread, picked, onPick, onChart, onDetail }: {
  trade: Trade; position?: Position; quote?: Quote; unread: boolean; picked: boolean;
  onPick(): void; onChart(): void; onDetail(): void;
}) {
  const open = trade.closedAt === null;
  const entry = position?.entry_price ?? trade.entryPrice;
  return (
    <Pressable style={styles.card} onPress={onChart}>
      <View style={styles.row}>
        <Text style={[styles.value, { fontWeight: "600" }]}>
          {trade.name} {displayCode(trade.code)}
        </Text>
        <Change value={tradeChange(trade, quote, position)} label={open ? zh.floating : zh.realized} big />
        {unread ? <UnreadDot /> : null}
      </View>
      <View style={[styles.row, { marginTop: 6, gap: 12 }]}>
        <Text style={{ color: open ? colors.buy : colors.muted, fontWeight: "600", fontSize: 13 }}>
          {open ? `${zh.following} · ${zh.positionPct} ${trade.positionPct}%` : zh.closed}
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
      <RowFooter picked={picked} onPick={onPick} onDetail={onDetail} />
    </Pressable>
  );
}

export function TradeList(props: Props) {
  const byCode = new Map(props.positions.map((position) => [position.code, position]));
  return (
    <FlatList
      data={props.trades}
      keyExtractor={(item) => String(item.tickets[0].id)}
      renderItem={({ item }) => {
        const open = item.closedAt === null;
        return (
          <TradeRow
            trade={item}
            position={open ? byCode.get(item.code) : undefined}
            quote={open ? props.quotes[item.code] : undefined}
            unread={hasUnread(item, props.lastSeenId)}
            picked={props.isPicked(item.tickets[0].id)}
            onPick={() => props.onPick(item.tickets[0].id)}
            onChart={() => props.onChart(item.code)}
            onDetail={() => props.onDetail(item.latestId)}
          />
        );
      }}
      refreshControl={<RefreshControl refreshing={props.refreshing} onRefresh={props.onRefresh} />}
      ListEmptyComponent={<Empty text={zh.noTrades} />}
      ListFooterComponent={<Text style={styles.disclaimer}>{zh.disclaimer}</Text>}
    />
  );
}
