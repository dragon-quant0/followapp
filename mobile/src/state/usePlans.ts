import { useCallback, useState } from "react";

import { errorCode, errorDetail } from "../core/api";
import { priceText } from "../core/billing";
import { zh } from "../core/i18n";
import type { Order, Payment, PlanList } from "../core/types";
import { api } from "./client";

// What is on sale, how to pay, the member's orders and payments; loaded when the screen
// opens (the trader changes prices in the admin console at any time).
export function usePlans(onAuthError: (failure: unknown) => Promise<void>, tell: (title: string, text: string) => void) {
  const [offer, setOffer] = useState<PlanList | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [payments, setPayments] = useState<Payment[]>([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setBusy(true);
    try {
      const [plans, mine, paid] = await Promise.all([api.plans(), api.orders(), api.payments()]);
      setOffer(plans);
      setOrders(mine);
      setPayments(paid);
    } catch (failure) {
      await onAuthError(failure).catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }, [onAuthError]);

  // amount: the price the member saw and paid; the order states it
  const order = useCallback(async (tier: string, amount: number, note: string) => {
    setBusy(true);
    try {
      await api.createOrder(tier, amount, note.trim());
      tell(offer?.grace_hours ? zh.orderSubmittedGrace(offer.grace_hours) : zh.orderSubmitted, "");
    } catch (failure) {
      const code = errorCode(failure);
      tell(code === "price_changed" ? zh.orderPriceChanged(priceText(Number(errorDetail(failure).price)))
        : code === "pending_order" ? zh.orderPendingExists : code === "not_for_sale" ? zh.orderNotForSale
        : code === "sold_out" ? zh.orderSoldOut : code === "band_full" ? zh.bandFull : zh.orderFailed, "");
      await onAuthError(failure).catch(() => undefined);
    } finally {
      setBusy(false);
    }
    await load();
  }, [load, offer, onAuthError, tell]);

  const cancel = useCallback(async (id: number) => {
    try {
      await api.cancelOrder(id);
    } catch (failure) {
      await onAuthError(failure).catch(() => undefined);
    }
    await load();
  }, [load, onAuthError]);

  return { offer, orders, payments, busy, load, order, cancel };
}

export type Plans = ReturnType<typeof usePlans>;
