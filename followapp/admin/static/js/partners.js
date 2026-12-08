// The Partners tab: who brings members, their commission and revenue report.
import { admin } from "./api.js";
import { t } from "./i18n.js";
import { esc, formJson, modal, run, toast } from "./ui.js";

const $ = id => document.getElementById(id);

export async function refresh() {
  const partners = await admin("GET", "partners");
  $("partner-rows").innerHTML = partners.map(p => `
    <tr><td>${p.id}</td><td>${esc(p.name)}</td><td>${esc(t(p.kind))}</td><td>${p.user_id ?? ""}</td><td>${p.commission_pct}%</td><td>${esc(p.contact)}</td><td>${esc(p.note)}</td>
      <td><button class="act" data-report="${p.id}">${t("report")}</button><button class="act" data-commission="${p.id}">${t("commission")}</button></td></tr>`).join("");
}

export function bind() {
  $("partner-form").onsubmit = event => {
    event.preventDefault();
    const data = formJson(event.target, ["user_id", "commission_pct"]);
    run(() => admin("POST", "partners", data).then(() => event.target.reset()), t("Partner added"));
  };

  $("partners").addEventListener("click", async event => {
    const d = event.target.dataset;
    try {
      if (d.report) {
        const start = prompt(t("From (YYYY-MM-DD, empty = all)"), "") || "";
        const end = prompt(t("To (YYYY-MM-DD, empty = all)"), "") || "";
        const query = new URLSearchParams(Object.entries({ start, end }).filter(([, v]) => v)).toString();
        const r = await admin("GET", `partners/${d.report}/report${query ? "?" + query : ""}`);
        modal(`<h3>${t("{name}: revenue {revenue}, commission {commission} ({pct}%)", { name: esc(r.partner.name), revenue: r.revenue, commission: r.commission, pct: r.partner.commission_pct })}</h3>` +
          `<table><tr><th>${t("Member")}</th><th>${t("Paid on")}</th><th>${t("Kind")}</th><th>${t("Amount")}</th></tr>` +
          r.payments.map(p => `<tr><td>${p.user_id}</td><td>${p.paid_on}</td><td>${esc(t(p.kind))}</td><td>${p.amount}</td></tr>`).join("") + "</table>");
      } else if (d.commission) {
        const value = prompt(t("Commission %"), "");
        if (value !== null && value !== "") run(() => admin("PATCH", `partners/${d.commission}`, { commission_pct: Number(value) }), t("Saved"));
      }
    } catch (error) { if (!error.signedOut) toast(error.message, true); }
  });
}
