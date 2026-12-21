// The Partners tab: who brings members, filtered by kind and words, their commission and
// revenue report.
import { admin } from "./api.js";
import { t } from "./i18n.js";
import { data } from "./store.js";
import { ask, chips, confirmed, esc, firstPage, formJson, limited, matches, panel, run, toast } from "./ui.js";

const $ = id => document.getElementById(id);
const KINDS = ["all", "customer", "team", "platform"];
const view = { kind: "all", query: "" };

export function render() {
  const narrowed = data.partners.filter(p => matches(view.query, p.id, p.name, p.contact, p.note, p.user_id));
  $("partner-kinds").innerHTML = chips(KINDS.map(k => [k, t(k), k === "all" ? narrowed.length : narrowed.filter(p => p.kind === k).length]), view.kind);
  const shown = view.kind === "all" ? narrowed : narrowed.filter(p => p.kind === view.kind);
  $("partner-rows").innerHTML = limited("partners", shown.map(p => `
    <tr><td>${p.id}</td><td>${esc(p.name)}</td><td>${esc(t(p.kind))}</td><td>${p.user_id ?? ""}</td><td>${p.commission_pct}%</td><td>${esc(p.contact)}</td><td>${esc(p.note)}</td>
      <td class="actions-cell"><button class="act" data-report="${p.id}">${t("report")}</button><button class="act" data-edit-partner="${p.id}">${t("edit")}</button><button class="act danger" data-delete-partner="${p.id}">${t("delete")}</button></td></tr>`), 8, t("no partner"));
}

export function bind() {
  $("partner-form").onsubmit = event => {
    event.preventDefault();
    const data = formJson(event.target, ["user_id", "commission_pct"]);
    run(() => admin("POST", "partners", data).then(() => event.target.reset()), t("Partner added"));
  };
  $("partner-kinds").addEventListener("click", event => {
    const value = event.target.closest("[data-chip]")?.dataset.chip;
    if (value) { view.kind = value; render(); }
  });
  $("partner-search").oninput = event => { view.query = event.target.value; firstPage("partners"); render(); };

  $("partners").addEventListener("click", async event => {
    const d = event.target.dataset;
    try {
      const p = data.partners.find(row => row.id === Number(d.report || d.editPartner || d.deletePartner));
      if (d.report) {
        const period = await ask({ title: t("Report of {name}", { name: p.name }), text: t("Leave a date empty for all the time."),
          fields: [{ name: "start", label: t("From"), type: "date" }, { name: "end", label: t("To"), type: "date" }], ok: t("Show") });
        if (!period) return;
        const query = new URLSearchParams(Object.entries(period).filter(([, v]) => v)).toString();
        const r = await admin("GET", `partners/${p.id}/report${query ? "?" + query : ""}`);
        panel(t("Report of {name}", { name: p.name }),
          `<p>${t("Revenue {revenue}, commission {commission} ({pct}%)", { revenue: r.revenue, commission: r.commission, pct: r.partner.commission_pct })}</p>` +
          `<table><thead><tr><th>${t("Member")}</th><th>${t("Paid on")}</th><th>${t("Kind")}</th><th>${t("Amount")}</th></tr></thead><tbody>` +
          (r.payments.map(row => `<tr><td>${row.user_id}</td><td>${row.paid_on}</td><td>${esc(t(row.kind))}</td><td>${row.amount}</td></tr>`).join("")
            || `<tr><td colspan="4" class="muted">${t("no payment")}</td></tr>`) + "</tbody></table>");
      } else if (d.editPartner) {
        const answer = await ask({ title: t("Edit partner {name}", { name: p.name }), fields: [
          { name: "name", label: t("Name"), value: p.name, required: true },
          { name: "commission_pct", label: t("Commission %"), type: "number", value: p.commission_pct, min: 0, max: 100, step: 0.1, required: true },
          { name: "contact", label: t("Contact"), value: p.contact }, { name: "note", label: t("Note"), value: p.note }], ok: t("Save") });
        if (answer) run(() => admin("PATCH", `partners/${p.id}`, { ...answer, contact: answer.contact || "", note: answer.note || "" }), t("Saved"));
      } else if (d.deletePartner) {
        const referred = data.users.filter(u => u.referred_by === p.id).length;
        if (await confirmed(t("Delete partner {name}?", { name: p.name }),
          referred ? t("The {count} members it referred are referred by nobody from then on; their payments stay.", { count: referred }) : "",
          { ok: t("delete"), danger: true })) run(() => admin("DELETE", `partners/${p.id}`), t("Partner deleted"));
      }
    } catch (error) { if (!error.signedOut) toast(error.message, true); }
  });
}
