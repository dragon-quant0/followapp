// The capital bands (followapp/bands.py): each a portfolio of its own. The other tabs name
// bands and list them through this module; the Plans & payment tab edits them (name, order,
// capacity, offered to new members; one save for every row changed), adds and deletes them.
// Unsaved edits survive a redraw.
import { admin } from "./api.js";
import { t } from "./i18n.js";
import { data } from "./store.js";
import { confirmed, esc, formJson, run } from "./ui.js";

const $ = id => document.getElementById(id);
const dirty = new Set();

// the save button says how many rows wait to be saved
function changed() {
  $("bands-save").disabled = !dirty.size;
  $("bands-dirty").textContent = dirty.size ? t("{count} changed, not saved yet", { count: dirty.size }) : "";
}

export function render() {
  changed();
  if (dirty.size) return;
  $("band-rows").innerHTML = list().map(b => `
    <tr data-band="${b.key}"><td>${esc(b.key)}</td><td><input name="label" value="${esc(b.label)}" size="12"></td>
      <td><input name="sort" type="number" min="0" max="100" value="${b.sort}"></td>
      <td><input name="capacity" type="number" min="0" max="100000" value="${b.capacity}"></td>
      <td>${b.taken}${b.left === null ? "" : ` / ${b.capacity}`}</td><td>${b.members}</td>
      <td><input name="enabled" type="checkbox" ${b.enabled ? "checked" : ""}></td>
      <td class="actions-cell"><button class="act danger" data-delete-band="${b.key}">${t("delete")}</button></td></tr>`).join("");
}

// smallest accounts first
export function list() { return data.bands || []; }

export function label(key) { return (list().find(b => b.key === key) || {}).label || key; }

// a select of the bands; current: the chosen one; only: the enabled ones (a new member's choice)
export function options(current, only = false) {
  return list().filter(b => !only || b.enabled || b.key === current)
    .map(b => `<option value="${b.key}" ${b.key === current ? "selected" : ""}>${esc(b.label)}</option>`).join("");
}

export function bind() {
  $("band-form").onsubmit = event => {
    event.preventDefault();
    run(() => admin("POST", "bands", formJson(event.target, ["sort", "capacity"])).then(() => event.target.reset()), t("Band added"));
  };
  for (const kind of ["input", "change"]) {
    $("band-rows").addEventListener(kind, event => { dirty.add(event.target.closest("[data-band]").dataset.band); changed(); });
  }
  $("bands-save").onclick = () => {
    const rows = [...dirty].map(key => [key, $("band-rows").querySelector(`[data-band="${key}"]`)]);
    run(async () => {
      for (const [key, row] of rows) {
        const field = name => row.querySelector(`[name=${name}]`);
        await admin("PATCH", `bands/${key}`, { label: field("label").value.trim(), sort: Number(field("sort").value),
          capacity: Number(field("capacity").value), enabled: field("enabled").checked });
        dirty.delete(key);
      }
    }, t("Bands saved"));
  };
  $("band-rows").addEventListener("click", async event => {
    const remove = event.target.dataset.deleteBand;
    // the server deletes only a band nothing uses (409 with what does) and not the default one
    if (!remove || !(await confirmed(t("Delete band {label}?", { label: label(remove) }),
      t("Only a band without members, applications, tickets and statements can go; close one in use to new members instead (untick Offered)."),
      { ok: t("delete"), danger: true }))) return;
    run(() => admin("DELETE", `bands/${remove}`).catch(error => {
      if (error.code !== "band_in_use") throw error;
      const uses = Object.entries(error.detail.uses).map(([what, count]) => `${t("in use: " + what)} ${count}`).join(t(", "));
      throw new Error(t("{label} is in use: {uses}", { label: label(remove), uses }));
    }), t("Band deleted"));
  });
}
