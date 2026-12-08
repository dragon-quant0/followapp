import { useState } from "react";
import { Image, Pressable, RefreshControl, ScrollView, Text, TextInput, View } from "react-native";

import { devicesText, hasPending, orderText, priceText, termText } from "../core/billing";
import { zh } from "../core/i18n";
import type { Order, PlanList } from "../core/types";
import { colors, styles } from "../ui/styles";

interface Props {
  offer: PlanList | null;
  orders: Order[];
  busy: boolean;
  onBack(): void;
  onRefresh(): void;
  onOrder(tier: string, note: string): void;
  onCancel(id: number): void;
}

// The plans on sale with how to pay; after paying, the member files an order
// that the trader confirms.
export function PlansScreen({ offer, orders, busy, onBack, onRefresh, onOrder, onCancel }: Props) {
  const [tier, setTier] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const pending = hasPending(orders);
  const plans = offer?.plans ?? [];
  // the plan picked, while it is still on sale for this member
  const chosen = plans.find((plan) => plan.tier === tier && !plan.sold_out) ?? null;
  return (
    <View style={styles.screen}>
      <View style={styles.header}>
        <Pressable onPress={onBack}>
          <Text style={styles.link}>‹ {zh.back}</Text>
        </Pressable>
        <Text style={[styles.title, { textAlign: "center" }]}>{zh.plansTitle}</Text>
        <View style={{ width: 48 }} />
      </View>
      <ScrollView refreshControl={<RefreshControl refreshing={busy} onRefresh={onRefresh} />}>
        {offer && (offer.payment_note || offer.payment_qr || offer.contact) ? (
          <View style={styles.card}>
            <Text style={[styles.value, { marginBottom: 6 }]}>{zh.plansHowToPay}</Text>
            {offer.payment_note ? <Text style={styles.muted}>{offer.payment_note}</Text> : null}
            {offer.payment_qr ? (
              <Image source={{ uri: offer.payment_qr }} resizeMode="contain"
                style={{ width: 220, height: 220, alignSelf: "center", marginVertical: 10 }} />
            ) : null}
            {offer.contact ? <Text style={[styles.value, { marginTop: 4 }]}>{zh.contact}: {offer.contact}</Text> : null}
          </View>
        ) : null}
        {offer && !plans.length ? <Text style={[styles.muted, { textAlign: "center", margin: 24 }]}>{zh.plansNone}</Text> : null}
        {plans.map((plan) => {
          const picked = plan.tier === tier;
          return (
            <Pressable key={plan.tier} disabled={plan.sold_out} onPress={() => setTier(plan.tier)}
              style={[styles.card, { borderWidth: 2, borderColor: picked ? colors.primary : "transparent" },
                plan.sold_out && { opacity: 0.6 }]}>
              <View style={styles.row}>
                <Text style={[styles.value, { fontWeight: "600" }]}>{plan.label}</Text>
                <Text style={{ fontSize: 18, fontWeight: "600", color: colors.buy }}>{priceText(plan.price)}</Text>
              </View>
              <Text style={[styles.muted, { marginTop: 4 }]}>
                {termText(plan)} · {devicesText(plan)}{plan.note ? ` · ${plan.note}` : ""}
              </Text>
              {plan.sold_out ? <Text style={[styles.error, { marginTop: 6, marginBottom: 0 }]}>{zh.planSoldOut}</Text>
                : plan.seats_left !== null ? <Text style={[styles.muted, { marginTop: 4 }]}>{zh.seatsLeft(plan.seats_left)}</Text> : null}
              {plan.sold_out ? null : (
                <Text style={[styles.link, { marginTop: 6, paddingHorizontal: 0 }]}>{picked ? zh.plansPicked : zh.plansPick}</Text>
              )}
            </Pressable>
          );
        })}
        {plans.length ? (
          <View style={styles.card}>
            <TextInput style={styles.input} value={note} onChangeText={setNote} placeholder={zh.orderNote}
              maxLength={200} />
            <Pressable disabled={!chosen || busy || pending} onPress={() => chosen && onOrder(chosen.tier, note)}
              style={[styles.button, { marginTop: 10, opacity: !chosen || busy || pending ? 0.5 : 1 }]}>
              <Text style={styles.buttonText}>{zh.orderSubmit}</Text>
            </Pressable>
            {pending ? <Text style={[styles.muted, { marginTop: 8 }]}>{zh.orderPendingExists}</Text> : null}
            {offer?.sold_out ? <Text style={[styles.error, { marginTop: 8, marginBottom: 0 }]}>{zh.soldOut}</Text> : null}
            {offer?.grace_hours ? <Text style={[styles.muted, { marginTop: 8 }]}>{zh.graceNote(offer.grace_hours)}</Text> : null}
            <Text style={[styles.muted, { marginTop: 8 }]}>{zh.paymentNotice}</Text>
          </View>
        ) : null}
        {orders.length ? (
          <View style={styles.card}>
            <Text style={[styles.value, { marginBottom: 6 }]}>{zh.orders}</Text>
            {orders.map((order) => (
              <View key={order.id} style={[styles.row, { paddingVertical: 6 }]}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.value}>{order.label} · {priceText(order.price)}</Text>
                  <Text style={styles.muted}>{order.created_at.slice(0, 10)} · {orderText(order)}</Text>
                </View>
                {order.status === "pending" ? (
                  <Pressable hitSlop={10} onPress={() => onCancel(order.id)}>
                    <Text style={styles.link}>{zh.orderCancel}</Text>
                  </Pressable>
                ) : null}
              </View>
            ))}
          </View>
        ) : null}
      </ScrollView>
    </View>
  );
}
