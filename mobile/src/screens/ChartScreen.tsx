import { useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, Text, View } from "react-native";

import { barChange } from "../core/chart";
import { displayCode, formatChange } from "../core/format";
import { zh } from "../core/i18n";
import type { Chart } from "../core/types";
import { Empty } from "../ui/components";
import { KLineChart } from "../ui/KLineChart";
import { actionColor, changeColor, styles } from "../ui/styles";

interface Props {
  code: string;
  // null: loading; "failed": no chart
  chart: Chart | "failed" | null;
  onBack(): void;
  onDetail(signalId: number): void;
  onExternal(): void;
}

export function ChartScreen({ code, chart, onBack, onDetail, onExternal }: Props) {
  const [selected, setSelected] = useState<number | null>(null);
  const loaded = chart && chart !== "failed" ? chart : null;
  const bars = loaded?.bars ?? [];
  const index = selected ?? bars.length - 1;
  const bar = bars[index];
  const change = bar ? barChange(bars, index) : null;
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Pressable onPress={onBack}>
          <Text style={styles.link}>‹ {zh.back}</Text>
        </Pressable>
        <Text style={[styles.title, { textAlign: "center" }]}>{loaded?.name ?? ""} {displayCode(code)}</Text>
        <View style={{ width: 48 }} />
      </View>
      <ScrollView>
        {chart === null ? <ActivityIndicator style={{ marginTop: 40 }} /> : null}
        {chart === "failed" || (loaded && !bars.length) ? <Empty text={zh.chartEmpty} /> : null}
        {bar ? (
          <View style={styles.card}>
            <View style={styles.row}>
              <Text style={[styles.value, { fontWeight: "600" }]}>{zh.chartTitle} · {bar.date}</Text>
              {change !== null ? <Text style={{ color: changeColor(change), fontWeight: "700" }}>{formatChange(change)}</Text> : null}
            </View>
            <Text style={[styles.muted, { marginVertical: 6 }]}>
              {zh.chartOpen} {bar.open.toFixed(2)}  {zh.chartHigh} {bar.high.toFixed(2)}  {zh.chartLow} {bar.low.toFixed(2)}  {zh.chartClose} {bar.close.toFixed(2)}
            </Text>
            <KLineChart key={code} bars={bars} marks={loaded?.marks ?? []} selected={selected} onSelect={setSelected} />
            <Text style={[styles.muted, { marginTop: 8 }]}>{zh.chartHint}</Text>
          </View>
        ) : null}
        {loaded && loaded.marks.length ? (
          <View style={styles.card}>
            <Text style={[styles.value, { marginBottom: 6 }]}>{zh.chartTickets}</Text>
            {[...loaded.marks].reverse().map((mark) => (
              <Pressable key={mark.signal_id} style={[styles.row, { paddingVertical: 6 }]} onPress={() => onDetail(mark.signal_id)}>
                <Text style={[styles.value, { color: actionColor(mark.action) }]}>{zh.actions[mark.action]}</Text>
                <Text style={styles.muted}>{mark.date}{mark.price !== null ? ` · ${mark.price.toFixed(2)}` : ""} ›</Text>
              </Pressable>
            ))}
          </View>
        ) : null}
        <Pressable style={{ alignItems: "center", padding: 16 }} onPress={onExternal}>
          <Text style={styles.link}>{zh.chartOpenExternal}</Text>
        </Pressable>
        <Text style={styles.disclaimer}>{zh.disclaimer}</Text>
      </ScrollView>
    </View>
  );
}
