import { Pressable, ScrollView, Text, View } from "react-native";

import { displayCode, formatChange, formatTime } from "../core/format";
import { zh } from "../core/i18n";
import type { Statement } from "../core/types";
import { Change, SectionTitle } from "../ui/components";
import { actionColor, changeColor, styles } from "../ui/styles";

function price(value: number | null | undefined): string {
  return value ? value.toFixed(2) : "--";
}

function Line({ left, middle, right, color }: { left: string; middle?: string; right: string; color?: string }) {
  return (
    <View style={[styles.row, { paddingVertical: 6 }]}>
      <Text style={[styles.value, { flex: 2 }]}>{left}</Text>
      {middle !== undefined ? <Text style={[styles.muted, { flex: 2 }]}>{middle}</Text> : null}
      <Text style={[styles.value, { flex: 1, textAlign: "right" }, color ? { color, fontWeight: "600" } : null]}>{right}</Text>
    </View>
  );
}

// One month's virtual statement, or this month so far (preview).
export function StatementScreen({ statement, onBack, onChart }: {
  statement: Statement | null; onBack(): void; onChart(code: string): void;
}) {
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Pressable onPress={onBack}>
          <Text style={styles.link}>‹ {zh.back}</Text>
        </Pressable>
      </View>
      {statement ? (
        <ScrollView>
          <View style={styles.card}>
            <Text style={styles.muted}>{statement.preview ? zh.statementCurrent : zh.statementMonth(statement.month)}</Text>
            <Text style={{ fontSize: 28, fontWeight: "700", marginVertical: 6, color: changeColor(statement.return_pct) }}>
              {formatChange(statement.return_pct)}
            </Text>
            <Text style={styles.muted}>{zh.monthReturn} · {formatTime(statement.generated_at)}</Text>
          </View>
          {statement.contributions.length ? <SectionTitle text={zh.contributions} /> : null}
          {statement.contributions.length ? (
            <View style={styles.card}>
              {statement.contributions.map((item) => (
                <Line key={item.code} left={`${item.name} ${displayCode(item.code)}`}
                  right={formatChange(item.contribution_pct)} color={changeColor(item.contribution_pct)} />
              ))}
            </View>
          ) : null}
          {statement.fills.length ? <SectionTitle text={zh.fills} /> : null}
          {statement.fills.length ? (
            <View style={styles.card}>
              {statement.fills.map((fill) => (
                <Line key={fill.id} left={`${formatTime(fill.time)} ${fill.name}`}
                  middle={`${zh.actions[fill.action]} ${zh.positionPct} ${fill.position_pct}%`}
                  right={price(fill.price)} color={actionColor(fill.action)} />
              ))}
            </View>
          ) : null}
          {statement.closed.length ? <SectionTitle text={zh.closedTrades} /> : null}
          {statement.closed.map((item) => (
            <Pressable key={`${item.code}-${item.closed_at}`} style={styles.card} onPress={() => onChart(item.code)}>
              <View style={styles.row}>
                <Text style={[styles.value, { fontWeight: "600" }]}>{item.name} {displayCode(item.code)}</Text>
                <Change value={item.change_pct} label={zh.realized} big />
              </View>
              <Text style={[styles.muted, { marginTop: 6 }]}>
                {zh.averagePrice} {price(item.entry_price)} → {zh.exitPrice} {price(item.exit_price)}
                {item.held_days !== null ? ` · ${zh.heldDays} ${item.held_days} ${zh.days}` : ""}
              </Text>
            </Pressable>
          ))}
          {statement.holdings.length ? (
            <SectionTitle text={statement.preview ? zh.holdingsNow : zh.holdingsAtEnd} />
          ) : null}
          {statement.holdings.map((item) => (
            <Pressable key={item.code} style={styles.card} onPress={() => onChart(item.code)}>
              <View style={styles.row}>
                <Text style={[styles.value, { fontWeight: "600" }]}>{item.name} {displayCode(item.code)}</Text>
                <Change value={item.change_pct} label={zh.floating} big />
              </View>
              <Text style={[styles.muted, { marginTop: 6 }]}>
                {zh.positionPct} {item.position_pct}% · {zh.averagePrice} {price(item.entry_price)} · {zh.closePrice}{" "}
                {item.close_price ? price(item.close_price) : zh.noClose}
              </Text>
            </Pressable>
          ))}
          <Text style={styles.disclaimer}>{zh.statementNote}</Text>
        </ScrollView>
      ) : (
        <Text style={[styles.muted, { textAlign: "center", marginTop: 40 }]}>{zh.loading}</Text>
      )}
    </View>
  );
}
