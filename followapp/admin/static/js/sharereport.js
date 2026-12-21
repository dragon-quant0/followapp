// A month of the revenue share as HTML (the server's report, followapp/shares.py): drawn in the
// console's Revenue share tab and on the read-only page of the people who share it (share.js).
import { lang, setTierLabels, t, tierName } from "./i18n.js";

export function esc(text) {
  return String(text == null ? "" : text).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function when(iso) { return iso ? new Date(iso).toLocaleString(lang === "zh" ? "zh-CN" : undefined) : ""; }

export function money(value) {
  return Number(value || 0).toLocaleString(lang === "zh" ? "zh-CN" : undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function table(head, rows, empty) {
  return `<table><thead><tr>${head.map(h => `<th>${esc(t(h))}</th>`).join("")}</tr></thead><tbody>` +
    (rows.length ? rows.join("") : `<tr><td colspan="${head.length}" class="muted">${esc(t(empty))}</td></tr>`) + "</tbody></table>";
}

function holders(split) {
  return split.holders.map(h => `${esc(h.name)} ${h.pct}%`).join(" · ");
}

function shown(value) { return value === null ? "—" : value === true ? t("yes") : value === false ? t("no") : value; }

function changes(values) {
  return Object.entries(values).map(([key, value]) => `${esc(t(key))}: ${esc(shown(value))}`).join("; ");
}

// the months to pick, newest first: this month and those with money received (a month without
// any has nothing to share)
export function months(report) {
  return report.summary.filter((m, i) => i === 0 || m.gross > 0 || m.month === report.month).map(m => m.month);
}

export function reportHtml(r) {
  setTierLabels(Object.entries(r.tiers || {}).map(([tier, label]) => ({ tier, label })));
  const f = r.figures, split = r.splits.find(s => s.id === f.split_id);
  // the months with money received
  const summary = r.summary.filter(m => m.gross > 0);
  const parts = f.holders.length
    ? table(["Name", "Share", "Amount"], f.holders.map(h => `<tr><td>${esc(h.name)}</td><td>${h.pct}%</td><td><b>${money(h.amount)}</b></td></tr>`), "")
    : `<p class="muted">${esc(t("No split for this month yet."))}</p>`;
  return `
    <div class="facts share-facts">
      <div><span class="muted">${esc(t("Received"))}</span><b>${money(f.gross)}</b><span class="muted">${esc(t("{count} payments", { count: f.payments }))}</span></div>
      <div><span class="muted">${esc(t("Partners' commissions"))}</span><b>${money(f.commission)}</b></div>
      <div><span class="muted">${esc(t("Running costs"))}</span><b>${money(f.costs)}</b>${f.outstanding ? `<span class="bad">${esc(t("{left} waiting", { left: money(f.outstanding) }))}</span>` : ""}</div>
      <div><span class="muted">${esc(t("Shared"))}</span><b>${money(f.shared)}</b>${split ? `<span class="muted">${esc(t("split of {since}", { since: split.since }))}</span>` : ""}</div>
    </div>
    ${parts}
    ${(r.cost_lines || []).length ? `<h4>${esc(t("Running costs of the month"))}</h4>
    ${table(["Name", "Due in", "Amount", "Paid this month", "Waiting"], r.cost_lines.map(c => `<tr><td>${esc(c.name)}</td><td>${esc(c.due)}</td>
      <td>${money(c.amount)}</td><td>${money(c.deducted)}</td><td>${c.left ? `<span class="bad">${money(c.left)}</span>` : "—"}</td></tr>`), "")}` : ""}
    <h4>${esc(t("Payments of the month"))}</h4>
    ${table(["Paid on", "Member", "Tier", "Kind", "Months", "Amount", "Commission", "Partner", "Order"],
      r.payments.map(p => `<tr><td class="date">${esc(p.paid_on)}</td><td>${esc(p.member)}</td><td>${esc(tierName(p.tier))}</td><td>${esc(t(p.kind))}</td>
        <td>${p.months ?? esc(t("lifetime"))}</td><td>${money(p.amount)}</td><td>${p.commission ? money(p.commission) : ""}</td><td>${esc(p.partner)}</td><td>${p.order_id ? "#" + p.order_id : esc(t("console"))}</td></tr>`),
      "no payment")}
    <h4>${esc(t("Opened or extended without a payment"))}</h4>
    ${table(["Date", "Member", "Tier", "Kind", "Months"],
      r.unpaid.map(p => `<tr><td class="date">${esc(p.paid_on)}</td><td>${esc(p.member)}</td><td>${esc(tierName(p.tier))}</td><td>${esc(t(p.kind))}</td><td>${p.months ?? esc(t("lifetime"))}</td></tr>`),
      "none")}
    <h4>${esc(t("Expiry or tier set directly"))}</h4>
    ${table(["Time", "Member", "Change"], r.edits.map(e => `<tr><td class="date">${when(e.at)}</td><td>${esc(e.member)}</td><td>${changes(e.changes)}</td></tr>`), "none")}
    <h4>${esc(t("Plan changes"))}</h4>
    ${table(["Time", "Tier", "Change"], r.plan_changes.map(c => `<tr><td class="date">${when(c.at)}</td><td>${esc(tierName(c.tier))}</td><td>${changes(c.changes)}</td></tr>`), "none")}
    <h4>${esc(t("Months with money received (the last 12)"))}</h4>
    ${table(["Month", "Received", "Partners' commissions", "Running costs", "Shared", "Parts"],
      summary.map(m => `<tr><td>${esc(m.month)}</td><td>${money(m.gross)}</td><td>${money(m.commission)}</td><td>${money(m.costs)}</td><td>${money(m.shared)}</td>
        <td>${m.holders.map(h => `${esc(h.name)} ${money(h.amount)}`).join(" · ")}</td></tr>`), "no money received yet")}`;
}

// every split, the newest first
export function historyHtml(splits) {
  return table(["Holds from", "Split", "Note", "Saved at"],
    [...splits].reverse().map(s => `<tr><td>${esc(s.since)}</td><td>${holders(s)}</td><td>${esc(s.note)}</td><td class="date">${when(s.created_at)}</td></tr>`),
    "No split yet.");
}
