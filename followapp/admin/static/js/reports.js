// The Reports tab: revenue per month from the server's report, and the CSV files
// (the summary, one month's payments) made here in the browser.
import { admin } from "./api.js";
import * as bands from "./bands.js";
import { t, tierName } from "./i18n.js";
import { data, reportMonths, statementBand } from "./store.js";
import { confirmed, esc, run, toast, when } from "./ui.js";

const $ = id => document.getElementById(id);
const KINDS = ["subscription", "renewal", "lifetime"];
const PAID = new Set(KINDS);
function tiersOf(months) {
  return [...new Set(months.flatMap(m => Object.keys(m.by_tier)))].sort();
}

function summaryRows() {
  const report = data.report;
  const tiers = tiersOf(report.months);
  const head = ["month", "revenue", "number of payments", "new members", ...KINDS].map(h => t(h))
    .concat(tiers.map(tier => t("tier {tier}", { tier: tierName(tier) })));
  const rows = report.months.map(m => [m.month, m.revenue, m.payments, m.new_members,
    ...KINDS.map(k => m.by_kind[k] || 0), ...tiers.map(tier => m.by_tier[tier] || 0)]);
  return [head, ...rows];
}

// the file name in the console's language: 收入汇总-2026-01-2026-12.csv
function fileName(kind, period) { return `${t(kind)}-${period}.csv`.replace(/\s+/g, "-"); }

export function render() {
  const report = data.report;
  const [head, ...rows] = summaryRows();
  const top = Math.max(1, ...report.months.map(m => m.revenue));
  $("report-head").innerHTML = `<tr>${head.map(h => `<th>${esc(h)}</th>`).join("")}</tr>`;
  $("report-rows").innerHTML = rows.map((row, i) => `<tr>${row.map((cell, j) => j === 1
    ? `<td><span class="bar" style="width:${Math.round(report.months[i].revenue / top * 120)}px"></span>${cell}</td>`
    : `<td>${esc(cell)}</td>`).join("")}</tr>`).join("") +
    `<tr><td><b>${t("total")}</b></td><td><b>${report.total}</b></td></tr>`;
  const select = $("report-month"), chosen = select.value;
  select.innerHTML = report.months.map(m => `<option ${m.month === chosen ? "selected" : ""}>${m.month}</option>`).join("");
  const band = $("statement-band").value || bands.list()[0].key;
  $("statement-band").innerHTML = bands.options(band);
  $("statement-rows").innerHTML = data.statements.map(s => `<tr><td>${esc(s.month)}</td>
    <td class="${s.return_pct >= 0 ? "up" : "down"}">${s.return_pct >= 0 ? "+" : ""}${s.return_pct.toFixed(2)}%</td>
    <td>${s.fills}</td><td>${s.closed}</td><td>${s.holdings}</td><td class="${s.stale ? "bad" : "muted"}">${s.stale || "—"}</td>
    <td class="date">${when(s.generated_at)}</td>
    <td class="actions-cell"><button class="act" data-remake="${esc(s.month)}">${t("make again")}</button></td></tr>`).join("")
    || `<tr><td colspan="8" class="muted">${t("no statement yet (made after each month's end)")}</td></tr>`;
}

function csv(rows) {
  // a member's name like =HYPERLINK(...) stays text in a spreadsheet, not a formula
  const text = value => typeof value === "string" && /^[=+\-@\t\r]/.test(value) ? "'" + value : String(value);
  const cell = value => /[",\n]/.test(text(value)) ? `"${text(value).replace(/"/g, '""')}"` : text(value);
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
  $("statement-band").onchange = event => statementBand(event.target.value).catch(error => toast(error.message, true));
  $("statement-rows").addEventListener("click", async event => {
    const month = event.target.dataset.remake, band = $("statement-band").value;
    if (month && await confirmed(t("Make the statement of {month} again?", { month }),
      t("{band}: its holdings at the closes of {month}'s last trading day; the members see the new one.", { band: bands.label(band), month }),
      { ok: t("make again") })) {
      run(() => admin("POST", `statements/${month}?band=${band}`), t("Statement made again"));
    }
  });
  $("reports-form").elements.namedItem("months").onchange = event =>
    reportMonths(Number(event.target.value)).catch(error => toast(error.message, true));
  $("report-csv").onclick = () => {
    const report = data.report;
    download(fileName("revenue summary", `${report.months.at(-1)?.month}-${report.months[0]?.month}`),
      csv([...summaryRows(), [t("total"), report.total]]));
  };
  $("payments-csv").onclick = async () => {
    const month = $("report-month").value;
    const payments = await admin("GET", "payments");
    const byId = new Map(data.users.map(u => [u.id, u]));
    const rows = payments.filter(p => p.paid_on.startsWith(month) && PAID.has(p.kind)).map(p => {
      const u = byId.get(p.user_id) || {};
      return [p.paid_on, p.user_id, u.phone || u.email || "", u.name || "", tierName(p.tier), t(p.kind), p.months ?? t("lifetime"), p.amount, p.note];
    });
    download(fileName("payments of the month", month),
      csv([["paid on", "member", "account", "name", "tier", "kind", "months", "amount", "note"].map(h => t(h)), ...rows]));
  };
}
