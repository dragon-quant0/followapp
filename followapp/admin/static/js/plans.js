// The Plans & payment tab: the run-time settings (trial, phone changes, contact,
// how to pay and the payment QR code) and each tier's plan. Unsaved edits
// survive the redraw that follows every action.
import { admin } from "./api.js";
import { t } from "./i18n.js";
import { esc, formJson, run, toast } from "./ui.js";

const $ = id => document.getElementById(id);
const MAX_QR_FILE = 300 * 1024;
let qr = "", settingsDirty = false;
const dirtyPlans = new Set();

function showQr() {
  $("qr-preview").hidden = !qr; $("qr-remove").hidden = !qr;
  if (qr) $("qr-preview").src = qr;
}

function fillSettings(settings) {
  const fields = $("settings-form").elements;
  for (const key of ["trial_days", "device_swaps_per_month", "member_capacity", "order_grace_hours", "contact", "payment_note"]) {
    fields.namedItem(key).value = settings[key];
  }
  qr = settings.payment_qr; showQr();
}

function planRow(p) {
  const trial = p.tier === "trial";
  const months = trial ? `<span class="muted">${t("trial days above")}</span>` : p.months == null ? t("lifetime") :
    `<input name="months" type="number" min="1" max="120" value="${p.months}">`;
  return `<tr data-plan="${p.tier}">
    <td>${p.tier}</td><td><input name="label" value="${esc(p.label)}" size="8"></td>
    <td>${trial ? `<span class="muted">${t("free")}</span>` : `<input name="price" type="number" min="0" step="0.01" value="${p.price}">`}</td>
    <td>${months}</td>
    <td><input name="device_limit" type="number" min="0" max="20" value="${p.device_limit}"></td>
    <td>${trial ? `<span class="muted">${t("by registration")}</span>` : `<input name="enabled" type="checkbox" ${p.enabled ? "checked" : ""}>`}</td>
    <td><input name="note" value="${esc(p.note)}" size="24"></td>
    <td><input name="sort" type="number" min="0" max="100" value="${p.sort}"></td>
    <td><button class="act" data-save-plan="${p.tier}">${t("save")}</button></td></tr>`;
}

export async function refresh() {
  const [settings, plans] = await Promise.all([admin("GET", "settings"), admin("GET", "plans")]);
  if (!settingsDirty) fillSettings(settings);
  if (!dirtyPlans.size) $("plan-rows").innerHTML = plans.map(planRow).join("");
}

function planFields(row) {
  const value = name => row.querySelector(`[name=${name}]`);
  const body = { label: value("label").value, device_limit: Number(value("device_limit").value),
                 note: value("note").value, sort: Number(value("sort").value) };
  if (value("price")) body.price = Number(value("price").value);
  if (value("months")) body.months = Number(value("months").value);
  if (value("enabled")) body.enabled = value("enabled").checked;
  return body;
}

export function bind() {
  const form = $("settings-form");
  form.addEventListener("input", () => (settingsDirty = true));
  form.onsubmit = event => {
    event.preventDefault();
    const data = formJson(form, ["trial_days", "device_swaps_per_month", "member_capacity", "order_grace_hours"]);
    const body = { trial_days: data.trial_days, device_swaps_per_month: data.device_swaps_per_month,
                   member_capacity: data.member_capacity, order_grace_hours: data.order_grace_hours,
                   contact: data.contact || "", payment_note: data.payment_note || "", payment_qr: qr };
    run(() => admin("PATCH", "settings", body).then(() => (settingsDirty = false)), t("Settings saved"));
  };
  $("qr-file").onchange = event => {
    const file = event.target.files[0];
    if (!file) return;
    if (file.size > MAX_QR_FILE) { event.target.value = ""; return toast(t("the QR code image is over 300 KB"), true); }
    const reader = new FileReader();
    reader.onload = () => { qr = reader.result; settingsDirty = true; showQr(); };
    reader.readAsDataURL(file);
  };
  $("qr-remove").onclick = () => { qr = ""; $("qr-file").value = ""; settingsDirty = true; showQr(); };

  $("plan-rows").addEventListener("input", event => dirtyPlans.add(event.target.closest("[data-plan]").dataset.plan));
  $("plan-rows").addEventListener("click", event => {
    const tier = event.target.dataset.savePlan;
    if (!tier) return;
    const body = planFields(event.target.closest("[data-plan]"));
    run(() => admin("PATCH", `plans/${tier}`, body).then(() => dirtyPlans.delete(tier)), t("Plan {tier} saved", { tier }));
  });
}
