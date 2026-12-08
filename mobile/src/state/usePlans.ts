import { useCallback, useState } from "react";

import { errorCode } from "../core/api";
import { zh } from "../core/i18n";
import type { Order, PlanList } from "../core/types";
import { api } from "./client";

// What is on sale, how to pay, and the member's orders; loaded when the screen
// opens (the trader changes prices in the admin console at any time).
export function usePlans(onAuthError: (failure: unknown) => Promise<void>, tell: (title: string, text: string) => void) {
  const [offer, setOffer] = useState<PlanList | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setBusy(true);
    try {
      const [plans, mine] = await Promise.all([api.plans(), api.orders()]);
      setOffer(plans);
      setOrders(mine);
    } catch (failure) {
      await onAuthError(failure).catch(() => undefined);
    } finally {
      setBusy(false);
    }
  }, [onAuthError]);

  const order = useCallback(async (tier: string, note: string) => {
    setBusy(true);
    try {
      await api.createOrder(tier, note.trim());
      tell(offer?.grace_hours ? zh.orderSubmittedGrace(offer.grace_hours) : zh.orderSubmitted, "");
    } catch (failure) {
      const code = errorCode(failure);
      tell(code === "pending_order" ? zh.orderPendingExists : code === "not_for_sale" ? zh.orderNotForSale
        : code === "sold_out" ? zh.orderSoldOut : zh.orderFailed, "");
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

  return { offer, orders, busy, load, order, cancel };
}

export type Plans = ReturnType<typeof usePlans>;
