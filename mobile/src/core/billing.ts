// How plans and orders read in the app.
import { zh } from "./i18n";
import type { Order, Plan } from "./types";

export function priceText(price: number): string {
  return `¥${Number.isInteger(price) ? price : price.toFixed(2)}`;
}

export function termText(plan: Pick<Plan, "months">): string {
  if (plan.months === null) {
    return zh.planLifetime;
  }
  return plan.months % 12 === 0 ? zh.planYears(plan.months / 12) : zh.planMonths(plan.months);
}

export function devicesText(plan: Pick<Plan, "device_limit">): string {
  return plan.device_limit === 0 ? zh.deviceLimitAny : zh.planDevices(plan.device_limit);
}

export function orderText(order: Order): string {
  const state = { pending: zh.orderPending, confirmed: zh.orderConfirmed, rejected: zh.orderRejected,
                  cancelled: zh.orderCancelled }[order.status];
  return order.admin_note ? `${state}：${order.admin_note}` : state;
}

export function hasPending(orders: Order[]): boolean {
  return orders.some((order) => order.status === "pending");
}
