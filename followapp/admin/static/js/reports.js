// The Reports tab: revenue per month from the server's report, and the CSV files
// (the summary, one month's payments) made here in the browser.
import { admin } from "./api.js";
import { t, tierName } from "./i18n.js";
import { esc } from "./ui.js";

const $ = id => document.getElementById(id);
const KINDS = ["subscription", "renewal", "lifetime"];
const PAID = new Set(KINDS);
let report = { months: [], total: 0 };

function tiersOf(months) {
  return [...new Set(months.flatMap(m => Object.keys(m.by_tier)))].sort();
}

function summaryRows() {
  const tiers = tiersOf(report.months);
  const head = ["month", "revenue", "number of payments", "new members", ...KINDS].map(h => t(h))
    .concat(tiers.map(tier => t("tier {tier}", { tier: tierName(tier) })));
  const rows = report.months.map(m => [m.month, m.revenue, m.payments, m.new_members,
    ...KINDS.map(k => m.by_kind[k] || 0), ...tiers.map(tier => m.by_tier[tier] || 0)]);
  return [head, ...rows];
}

// the file name in the console's language: 收入汇总-2026-01-2026-12.csv
function fileName(kind, period) { return `${t(kind)}-${period}.csv`.replace(/\s+/g, "-"); }

export async function refresh() {
  const months = Number($("reports-form").elements.namedItem("months").value);
  report = await admin("GET", `reports/revenue?months=${months}`);
  const [head, ...rows] = summaryRows();
  const top = Math.max(1, ...report.months.map(m => m.revenue));
  $("report-head").innerHTML = `<tr>${head.map(h => `<th>${esc(h)}</th>`).join("")}</tr>`;
  $("report-rows").innerHTML = rows.map((row, i) => `<tr>${row.map((cell, j) => j === 1
    ? `<td><span class="bar" style="width:${Math.round(report.months[i].revenue / top * 120)}px"></span>${cell}</td>`
    : `<td>${esc(cell)}</td>`).join("")}</tr>`).join("") +
    `<tr><td><b>${t("total")}</b></td><td><b>${report.total}</b></td></tr>`;
  const select = $("report-month"), chosen = select.value;
  select.innerHTML = report.months.map(m => `<option ${m.month === chosen ? "selected" : ""}>${m.month}</option>`).join("");
}

function csv(rows) {
  const cell = value => /[",\n]/.test(String(value)) ? `"${String(value).replace(/"/g, '""')}"` : String(value);
  return "\ufeff" + rows.map(row => row.map(cell).join(",")).join("\n") + "\n";
}

function download(name, text) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

export function bind() {
  $("reports-form").elements.namedItem("months").onchange = () => refresh();
  $("report-csv").onclick = () => download(fileName("revenue summary", `${report.months.at(-1)?.month}-${report.months[0]?.month}`),
    csv([...summaryRows(), [t("total"), report.total]]));
  $("payments-csv").onclick = async () => {
    const month = $("report-month").value;
    const [payments, users] = await Promise.all([admin("GET", "payments"), admin("GET", "users")]);
    const byId = new Map(users.map(u => [u.id, u]));
    const rows = payments.filter(p => p.paid_on.startsWith(month) && PAID.has(p.kind)).map(p => {
      const u = byId.get(p.user_id) || {};
      return [p.paid_on, p.user_id, u.phone || u.email || "", u.name || "", tierName(p.tier), t(p.kind), p.months ?? t("lifetime"), p.amount, p.note];
    });
    download(fileName("payments of the month", month),
      csv([["paid on", "member", "account", "name", "tier", "kind", "months", "amount", "note"].map(h => t(h)), ...rows]));
  };
}
