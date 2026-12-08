import { Fragment, useMemo, useState } from "react";
import { Pressable, Text, View } from "react-native";

import { barAt, chartLayout } from "../core/chart";
import { zh } from "../core/i18n";
import type { Bar, ChartMark } from "../core/types";
import { actionColor, colors, styles } from "./styles";

// Candles drawn with plain views (the same on Android, iOS, HarmonyOS and the
// web, no native module); a line for each ticket, a crosshair on the tapped day.
export function KLineChart({ bars, marks, selected, onSelect, height = 240 }: {
  bars: Bar[]; marks: ChartMark[]; selected: number | null; onSelect(index: number | null): void; height?: number;
}) {
  const [width, setWidth] = useState(0);
  const layout = useMemo(() => chartLayout(bars, marks, width, height), [bars, marks, width, height]);
  const picked = selected !== null ? layout.candles[selected] : undefined;
  return (
    <View>
      <View style={{ height: 16 }}>
        {layout.marks.map((mark, i) => (
          <Text key={i} style={{ position: "absolute", left: Math.min(width - 12, Math.max(0, mark.x - 6)), fontSize: 11, fontWeight: "700",
            color: actionColor(mark.action) }}>{zh.markLabels[mark.action]}</Text>
        ))}
      </View>
      <Pressable style={{ height }} onLayout={(event) => setWidth(event.nativeEvent.layout.width)}
        onPress={(event) => {
          // the web's press event has no locationX; offsetX is the same there (the layer above takes no touch)
          const native = event.nativeEvent as { locationX?: number; offsetX?: number };
          onSelect(barAt(bars.length, width, native.locationX ?? native.offsetX));
        }}>
        <View pointerEvents="none" style={{ position: "absolute", left: 0, top: 0, right: 0, bottom: 0 }}>
          {layout.marks.map((mark, i) => (
            <View key={i} style={{ position: "absolute", left: mark.x, top: 0, bottom: 0, width: 1,
              backgroundColor: actionColor(mark.action), opacity: 0.5 }} />
          ))}
          {layout.candles.map((candle, i) => {
            const color = candle.up ? colors.buy : colors.sell;
            return (
              <Fragment key={i}>
                <View style={{ position: "absolute", left: candle.x + candle.width / 2 - 0.5, top: candle.wickTop,
                  height: candle.wickHeight, width: 1, backgroundColor: color }} />
                <View style={{ position: "absolute", left: candle.x, top: candle.bodyTop, height: candle.bodyHeight,
                  width: candle.width, backgroundColor: color }} />
              </Fragment>
            );
          })}
          {picked ? (
            <View style={{ position: "absolute", left: picked.x + picked.width / 2, top: 0, bottom: 0, width: 1,
              backgroundColor: colors.text, opacity: 0.35 }} />
          ) : null}
        </View>
      </Pressable>
      <View style={[styles.row, { marginTop: 4 }]}>
        <Text style={[styles.muted, { flex: 1 }]}>{bars[0]?.date ?? ""}</Text>
        <Text style={styles.muted}>{layout.low ? `${layout.low.toFixed(2)} – ${layout.high.toFixed(2)}` : ""}</Text>
        <Text style={[styles.muted, { flex: 1, textAlign: "right" }]}>{bars[bars.length - 1]?.date ?? ""}</Text>
      </View>
    </View>
  );
}
