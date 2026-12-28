// The Orders tab: members' orders after paying, filtered by state and words; confirming one
// extends the membership on the server (followapp/server/routes/admin_billing.py).
import { admin } from "./api.js";
import { t, tierName } from "./i18n.js";
import { windowButton } from "./applications.js";
import { data, showAll, windows } from "./store.js";
import { ask, chips, esc, firstPage, limited, matches, run, toast, when } from "./ui.js";
import { memberName } from "./users.js";

const $ = id => document.getElementById(id);
const STATES = ["pending", "confirmed", "rejected", "cancelled", "all"];
const view = { state: "pending", query: "" };

// pending past the hours the trader takes to confirm (Plans & payment)
function overdue(order) {
  const hours = data.settings.order_grace_hours;
  return order.status === "pending" && hours > 0 && Date.now() - new Date(order.created_at).getTime() > hours * 3600e3;
}

export function render() {
  const orders = data.orders;
  const pending = orders.filter(o => o.status === "pending").length;
  $("orders-badge").innerHTML = pending ? `<span class="badge">${pending}</span>` : "";
  const narrowed = orders.filter(o => matches(view.query, o.id, memberName(o.user_id), o.label, o.member_note, o.admin_note));
  $("order-states").innerHTML = chips(STATES.map(s => [s, t(s), s === "all" ? narrowed.length : narrowed.filter(o => o.status === s).length]), view.state)
    + windowButton("orders");
  const shown = view.state === "all" ? narrowed : narrowed.filter(o => o.status === view.state);
  $("order-rows").innerHTML = limited("orders", shown.map(o => `
    <tr class="${o.status !== "pending" ? "muted" : overdue(o) ? "overdue" : ""}"><td>${o.id}</td><td>${when(o.created_at)}</td><td>${esc(memberName(o.user_id))}</td>
      <td>${esc(o.label)} (${esc(tierName(o.tier))}) ${o.months == null ? t("lifetime") : t("{months} months", { months: o.months })}</td><td>${o.price}</td>
      <td>${esc(o.member_note)}</td><td>${t(o.status)}${o.admin_note ? " · " + esc(o.admin_note) : ""}${o.decided_at ? "<br>" + when(o.decided_at) : ""}</td>
      <td class="actions-cell">${o.status === "pending" ? `<button class="act primary" data-confirm="${o.id}" data-price="${o.price}">${t("confirm")}</button><button class="act" data-reject="${o.id}">${t("reject")}</button>` : ""}</td></tr>`), 8, t("no order"));
}

export function bind() {
  $("order-states").addEventListener("click", event => {
    const value = event.target.closest("[data-chip]")?.dataset.chip;
    if (value) { view.state = value; firstPage("orders"); render(); }
    const name = event.target.dataset.window;
    if (name) showAll(name, windows[name] !== 0).catch(error => toast(error.message, true));
  });
  $("order-search").oninput = event => { view.query = event.target.value; firstPage("orders"); render(); };
  $("orders").addEventListener("click", async event => {
    const d = event.target.dataset;
    const o = data.orders.find(order => order.id === Number(d.confirm || d.reject));
    if (d.confirm) {
      const answer = await ask({ title: t("Confirm order {id}", { id: o.id }),
        text: t("{member}: {plan}, {price} as the member's order states. Confirmed, the membership is extended by the plan and the payment of {price} recorded.",
          { member: memberName(o.user_id), plan: o.label, price: o.price }),
        fields: [{ name: "note", label: t("Note (only you see it)") }], ok: t("confirm") });
      if (answer) run(() => admin("POST", `orders/${o.id}/confirm`, { note: answer.note || "" }),
        t("Order confirmed, membership extended"));
    } else if (d.reject) {
      const answer = await ask({ title: t("Reject order {id}", { id: o.id }), text: memberName(o.user_id),
        fields: [{ name: "note", label: t("Why (shown to the member)") }], ok: t("reject"), danger: true });
      if (answer) run(() => admin("POST", `orders/${o.id}/reject`, { note: answer.note || "" }), t("Order rejected"));
    }
  });
}
