// The Orders tab: members' orders after paying; confirming one extends the
// membership on the server (followapp/server/routes/admin_billing.py).
import { admin } from "./api.js";
import { t, tierName } from "./i18n.js";
import { esc, run, when } from "./ui.js";
import { memberName } from "./users.js";

const $ = id => document.getElementById(id);

// pending past the hours the trader takes to confirm (Plans & payment)
function overdue(order, hours) {
  return order.status === "pending" && hours > 0 && Date.now() - new Date(order.created_at).getTime() > hours * 3600e3;
}

export async function refresh() {
  const status = $("orders-filter").elements.namedItem("status").value;
  const [orders, pending, settings] = await Promise.all([
    admin("GET", "orders" + (status ? "?status=" + status : "")), admin("GET", "orders?status=pending"),
    admin("GET", "settings")]);
  const hours = settings.order_grace_hours;
  $("orders-badge").innerHTML = pending.length ? `<span class="badge">${pending.length}</span>` : "";
  $("order-rows").innerHTML = orders.map(o => `
    <tr class="${o.status !== "pending" ? "muted" : overdue(o, hours) ? "overdue" : ""}"><td>${o.id}</td><td>${when(o.created_at)}</td><td>${esc(memberName(o.user_id))}</td>
      <td>${esc(o.label)} (${esc(tierName(o.tier))}) ${o.months == null ? t("lifetime") : t("{months} months", { months: o.months })}</td><td>${o.price}</td>
      <td>${esc(o.member_note)}</td><td>${t(o.status)}${o.admin_note ? " · " + esc(o.admin_note) : ""}${o.decided_at ? "<br>" + when(o.decided_at) : ""}</td>
      <td>${o.status === "pending" ? `<button class="act" data-confirm="${o.id}" data-price="${o.price}">${t("confirm")}</button><button class="act" data-reject="${o.id}">${t("reject")}</button>` : ""}</td></tr>`).join("") ||
    `<tr><td colspan="8" class="muted">${t("no order")}</td></tr>`;
}

export function bind() {
  $("orders-filter").onchange = () => run(async () => {});
  $("orders").addEventListener("click", event => {
    const d = event.target.dataset;
    if (d.confirm) {
      const amount = prompt(t("Amount received for order {id} (empty = the price, {price})", { id: d.confirm, price: d.price }), "");
      if (amount === null) return;
      const body = { note: "" };
      if (amount !== "") body.amount = Number(amount);
      run(() => admin("POST", `orders/${d.confirm}/confirm`, body), t("Order confirmed, membership extended"));
    } else if (d.reject) {
      const note = prompt(t("Why (shown to the member)?"), "");
      if (note !== null) run(() => admin("POST", `orders/${d.reject}/reject`, { note }), t("Order rejected"));
    }
  });
}
