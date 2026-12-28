import { Fragment, useMemo, useRef, useState } from "react";
import { PanResponder, Pressable, Text, View } from "react-native";

import { barAt, chartLayout, latestWindow, panWindow, zoomWindow, type ChartWindow, LABEL_CHAR } from "../core/chart";
import { zh } from "../core/i18n";
import type { Bar, ChartMark } from "../core/types";
import { actionColor, colors, styles } from "./styles";

const LABEL_ROW = 15;
// a touch that moves less than this is a tap on a day, not a drag
const TAP_SLOP = 6;

// Candles drawn with plain views (the same on Android, iOS, HarmonyOS and the
// web, no native module); a line for each ticket, a crosshair on the tapped day.
// The latest days first; a drag moves through the earlier ones, the buttons zoom.
export function KLineChart({ bars, marks, selected, onSelect, height = 240 }: {
  bars: Bar[]; marks: ChartMark[]; selected: number | null; onSelect(index: number | null): void; height?: number;
}) {
  const [width, setWidth] = useState(0);
  const [view, setView] = useState<ChartWindow>(() => latestWindow(bars.length));
  const shown = view.start + view.count <= bars.length ? view : latestWindow(bars.length, view.count);
  const layout = useMemo(() => chartLayout(bars, marks, width, height, shown), [bars, marks, width, height, shown]);
  const picked = selected !== null && selected >= shown.start && selected < shown.start + shown.count
    ? layout.candles[selected - shown.start] : undefined;

  // the responder is made once; it reads the current values from here
  const now = useRef({ shown, width, total: bars.length, onSelect, slots: layout.slots });
  now.current = { shown, width, total: bars.length, onSelect, slots: layout.slots };
  const drag = useRef({ from: shown, x: 0, moved: false });
  const responder = useMemo(() => PanResponder.create({
    onStartShouldSetPanResponder: () => true,
    onMoveShouldSetPanResponder: (_, gesture) => Math.abs(gesture.dx) > Math.abs(gesture.dy),
    onPanResponderGrant: (event) => {
      // the web's responder events carry locationX too; offsetX is the fallback
      const native = event.nativeEvent as { locationX?: number; offsetX?: number };
      drag.current = { from: now.current.shown, x: native.locationX ?? native.offsetX ?? 0, moved: false };
    },
    onPanResponderMove: (_, gesture) => {
      if (!drag.current.moved && Math.abs(gesture.dx) < TAP_SLOP) {
        return;
      }
      drag.current.moved = true;
      setView(panWindow(drag.current.from, now.current.total, gesture.dx, now.current.width));
    },
    onPanResponderRelease: () => {
      if (!drag.current.moved) {
        now.current.onSelect(barAt(now.current.shown, now.current.width, drag.current.x, now.current.slots));
      }
    },
    // a vertical scroll of the screen may take over until the chart is being dragged
    onPanResponderTerminationRequest: () => !drag.current.moved,
  }), []);

  const zoom = (direction: 1 | -1) => setView(zoomWindow(shown, bars.length, direction));
  const first = bars[shown.start];
  const last = bars[shown.start + shown.count - 1];
  return (
    <View>
      <View style={{ height: Math.max(1, layout.rows) * LABEL_ROW }}>
        {layout.labels.map((label, i) => {
          const wide = label.actions.length * LABEL_CHAR;
          return (
            <View key={i} style={{ position: "absolute", top: label.row * LABEL_ROW, flexDirection: "row",
              left: Math.min(width - wide, Math.max(0, label.x - wide / 2)) }}>
              {label.actions.map((action) => (
                <Text key={action} style={{ width: LABEL_CHAR, fontSize: 11, lineHeight: LABEL_ROW, fontWeight: "700",
                  textAlign: "center", color: actionColor(action) }}>{zh.markLabels[action]}</Text>
              ))}
            </View>
          );
        })}
      </View>
      <View style={{ height }} testID="kline" onLayout={(event) => setWidth(event.nativeEvent.layout.width)}
        {...responder.panHandlers}>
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
      </View>
      <View style={[styles.row, { marginTop: 4 }]}>
        <Text style={[styles.muted, { flex: 1 }]} testID="kline-first-day">{first?.date ?? ""}</Text>
        <Text style={styles.muted}>{layout.low ? `${layout.low.toFixed(2)} – ${layout.high.toFixed(2)}` : ""}</Text>
        <Text style={[styles.muted, { flex: 1, textAlign: "right" }]}>{last?.date ?? ""}</Text>
      </View>
      <View style={[styles.row, { marginTop: 8, justifyContent: "flex-end" }]}>
        <Pressable hitSlop={8} onPress={() => zoom(1)} style={{ paddingHorizontal: 10 }}>
          <Text style={styles.link}>{zh.chartZoomOut}</Text>
        </Pressable>
        <Pressable hitSlop={8} onPress={() => zoom(-1)} style={{ paddingHorizontal: 10 }}>
          <Text style={styles.link}>{zh.chartZoomIn}</Text>
        </Pressable>
        <Pressable hitSlop={8} onPress={() => setView(latestWindow(bars.length, shown.count))} style={{ paddingLeft: 10 }}>
          <Text style={styles.link}>{zh.chartLatest}</Text>
        </Pressable>
      </View>
    </View>
  );
}
