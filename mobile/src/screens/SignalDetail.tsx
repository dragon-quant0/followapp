import { Pressable, ScrollView, Text, View } from "react-native";

import { actionLabel, displayCode, formatChange, formatTime, remainingText } from "../core/format";
import { zh } from "../core/i18n";
import type { Signal } from "../core/types";
import { actionColor, changeColor, styles } from "../ui/styles";

interface Props {
  signal: Signal;
  acked: boolean;
  now: number;
  onAck(): void;
  onBack(): void;
}

function Field({ label, value, color }: { label: string; value: string; color?: string }) {
  if (!value) {
    return null;
  }
  return (
    <View style={[styles.row, { paddingVertical: 8 }]}>
      <Text style={styles.label}>{label}</Text>
      <Text style={[styles.value, color ? { color, fontWeight: "700" } : null]}>{value}</Text>
    </View>
  );
}

export function SignalDetail({ signal, acked, now, onAck, onBack }: Props) {
  const isExit = signal.action === "reduce" || signal.action === "clear";
  const price = signal.price_ref ? signal.price_ref.toFixed(2) : "";
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Pressable onPress={onBack}>
          <Text style={styles.link}>‹ {zh.back}</Text>
        </Pressable>
      </View>
      <ScrollView>
        <View style={styles.card}>
          <Text style={{ fontSize: 22, fontWeight: "700", color: actionColor(signal.action), marginBottom: 8 }}>
            {actionLabel(signal)} {signal.name} {displayCode(signal.code)}
          </Text>
          {signal.retracted ? (
            <Text style={styles.error}>
              {zh.retracted}
              {signal.retract_reason ? `：${signal.retract_reason}` : ""}
            </Text>
          ) : null}
          {signal.action === "watch" ? (
            <Field
              label={zh.remaining}
              value={signal.converted_signal_id ? zh.followed : remainingText(signal.expires_at ?? "", now)}
            />
          ) : (
            <Field label={zh.targetPosition} value={`${signal.position_pct}%`} />
          )}
          <Field label={isExit ? zh.exitPrice : zh.referencePrice} value={price} />
          {isExit && signal.entry_price !== null ? (
            <Field label={zh.entryPrice} value={signal.entry_price.toFixed(2)} />
          ) : null}
          {signal.change_pct !== null ? (
            <Field label={zh.change} value={formatChange(signal.change_pct)} color={changeColor(signal.change_pct)} />
          ) : null}
          {signal.held_days !== null ? <Field label={zh.heldDays} value={`${signal.held_days} ${zh.days}`} /> : null}
          <Field label={zh.strategy} value={signal.strategy} />
          <Field label={zh.note} value={signal.note} />
          <Field label={zh.time} value={formatTime(signal.created_at)} />
        </View>
        {!signal.retracted ? (
          <Pressable
            style={[styles.button, { marginHorizontal: 12, marginTop: 12 }, acked && { opacity: 0.5 }]}
            disabled={acked}
            onPress={onAck}
          >
            <Text style={styles.buttonText}>{acked ? zh.acknowledged : zh.acknowledge}</Text>
          </Pressable>
        ) : null}
        <Text style={styles.disclaimer}>{zh.disclaimer}</Text>
      </ScrollView>
    </View>
  );
}
