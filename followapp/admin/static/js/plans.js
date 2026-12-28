// The Plans & payment tab: the run-time settings (trial, phone changes, contact,
// how to pay and the payment QR code) and each tier's plan with its seats (one save for
// every plan changed). Unsaved edits survive the redraw that follows every action.
import { admin } from "./api.js";
import { t, tierName } from "./i18n.js";
import { data } from "./store.js";
import { esc, formJson, run, toast } from "./ui.js";

const $ = id => document.getElementById(id);
// what the server takes (followapp/plans.py MAX_QR_BYTES), with room to spare
const MAX_QR_CHARS = 380_000;
// a QR code stays readable at this size; larger pictures are scaled down to it
const QR_SIDE = 600;
const JPEG_QUALITY = 0.85;
let qr = "", settingsDirty = false;
const dirtyPlans = new Set();

function showQr() {
  $("qr-preview").hidden = !qr; $("qr-remove").hidden = !qr;
  if (qr) $("qr-preview").src = qr;
}

function fillSettings(settings) {
  const fields = $("settings-form").elements;
  for (const key of ["trial_days", "device_swaps_per_month", "order_grace_hours", "contact", "payment_note"]) {
    fields.namedItem(key).value = settings[key];
  }
  qr = settings.payment_qr; showQr();
  fields.namedItem("plans_in_app").checked = Boolean(settings.plans_in_app);
}

function planRow(p, seats) {
  const trial = p.tier === "trial";
  const months = trial ? `<span class="muted">${t("trial days above")}</span>` : p.months == null ? t("lifetime") :
    `<input name="months" type="number" min="1" max="120" value="${p.months}">`;
  const taken = seats ? seats.paying + seats.pending : 0;
  return `<tr data-plan="${p.tier}">
    <td>${esc(tierName(p.tier))}</td><td><input name="label" value="${esc(p.label)}" size="8"></td>
    <td>${trial ? `<span class="muted">${t("free")}</span>` : `<input name="price" type="number" min="0" step="0.01" value="${p.price}">`}</td>
    <td>${months}</td>
    <td><input name="device_limit" type="number" min="0" max="20" value="${p.device_limit}"></td>
    <td>${trial ? "" : `<input name="capacity" type="number" min="0" max="100000" value="${p.capacity}">`}</td>
    <td>${trial ? "" : p.capacity ? `${taken} / ${p.capacity}` : String(taken)}</td>
    <td>${trial ? `<span class="muted">${t("by registration")}</span>` : `<input name="enabled" type="checkbox" ${p.enabled ? "checked" : ""}>`}</td>
    <td><input name="note" value="${esc(p.note)}" size="24"></td>
    <td><input name="sort" type="number" min="0" max="100" value="${p.sort}"></td></tr>`;
}

// the save button says how many plans wait to be saved
function changed() {
  $("plans-save").disabled = !dirtyPlans.size;
  $("plans-dirty").textContent = dirtyPlans.size ? t("{count} changed, not saved yet", { count: dirtyPlans.size }) : "";
}

export function render() {
  changed();
  if (!settingsDirty) fillSettings(data.settings);
  if (!dirtyPlans.size) $("plan-rows").innerHTML = data.plans.map(p => planRow(p, data.state.overview.seats[p.tier])).join("");
}

function planFields(row) {
  const value = name => row.querySelector(`[name=${name}]`);
  const body = { label: value("label").value, device_limit: Number(value("device_limit").value),
                 note: value("note").value, sort: Number(value("sort").value) };
  if (value("price")) body.price = Number(value("price").value);
  if (value("months")) body.months = Number(value("months").value);
  if (value("capacity")) body.capacity = Number(value("capacity").value);
  if (value("enabled")) body.enabled = value("enabled").checked;
  return body;
}

// Any picture the browser can open (PNG, JPEG, WebP, GIF, BMP, a screenshot), as a PNG of
// at most QR_SIDE pixels, or a JPEG when that PNG is still too large for the server.
function shrink(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.onload = () => {
      URL.revokeObjectURL(url);
      const scale = Math.min(1, QR_SIDE / Math.max(image.naturalWidth, image.naturalHeight));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(image.naturalWidth * scale);
      canvas.height = Math.round(image.naturalHeight * scale);
      const context = canvas.getContext("2d");
      context.fillStyle = "#fff";
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      const png = canvas.toDataURL("image/png");
      const out = png.length <= MAX_QR_CHARS ? png : canvas.toDataURL("image/jpeg", JPEG_QUALITY);
      if (out.length > MAX_QR_CHARS) reject(new Error(t("the picture is too large even after scaling it down")));
      else resolve(out);
    };
    image.onerror = () => { URL.revokeObjectURL(url); reject(new Error(t("this file is not a picture the browser can open"))); };
    image.src = url;
  });
}

export function bind() {
  const form = $("settings-form");
  form.addEventListener("input", () => (settingsDirty = true));
  form.onsubmit = event => {
    event.preventDefault();
    const data = formJson(form, ["trial_days", "device_swaps_per_month", "order_grace_hours"]);
    const body = { trial_days: data.trial_days, device_swaps_per_month: data.device_swaps_per_month,
                   order_grace_hours: data.order_grace_hours,
                   contact: data.contact || "", payment_note: data.payment_note || "", payment_qr: qr,
                   plans_in_app: form.elements.namedItem("plans_in_app").checked };
    run(() => admin("PATCH", "settings", body).then(() => (settingsDirty = false)), t("Settings saved"));
  };
  $("qr-file").onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    try {
      qr = await shrink(file); settingsDirty = true; showQr();
      toast(t("QR code ready; save to use it"));
    } catch (error) {
      event.target.value = "";
      toast(error.message, true);
    }
  };
  $("qr-remove").onclick = () => { qr = ""; $("qr-file").value = ""; settingsDirty = true; showQr(); };

  for (const kind of ["input", "change"]) {
    $("plan-rows").addEventListener(kind, event => { dirtyPlans.add(event.target.closest("[data-plan]").dataset.plan); changed(); });
  }
  $("plans-save").onclick = () => {
    const rows = [...dirtyPlans].map(tier => [tier, planFields($("plan-rows").querySelector(`[data-plan="${tier}"]`))]);
    run(async () => {
      for (const [tier, body] of rows) {
        await admin("PATCH", `plans/${tier}`, body);
        dirtyPlans.delete(tier);
      }
    }, t("Plans saved"));
  };
}
