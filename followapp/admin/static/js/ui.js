// Shared presentation: messages, the panel and the dialog, formatting, forms, and run(),
// which does an action, says how it went and loads the data again for every tab.
import { lang, t } from "./i18n.js";
import { draw, load } from "./store.js";

const $ = id => document.getElementById(id);

// a long table shows ROWS rows a page and the buttons to turn them (the page kept per table
// until the console reloads; a filter changed goes back to the first, firstPage)
export const ROWS = 20;
const pages = {};

export function firstPage(key) { delete pages[key]; }

// the rows (HTML strings) of the table `key`, a page of them; empty: the empty text in a row
// of `columns` cells
export function limited(key, rows, columns, empty) {
  if (!rows.length) return `<tr><td colspan="${columns}" class="muted">${esc(empty)}</td></tr>`;
  if (rows.length <= ROWS) return rows.join("");
  const last = Math.ceil(rows.length / ROWS) - 1, page = Math.min(pages[key] || 0, last);
  pages[key] = page;
  const turn = (to, text, off) => `<button type="button" class="act" data-page="${key}:${to}"${off ? " disabled" : ""}>${text}</button>`;
  return rows.slice(page * ROWS, (page + 1) * ROWS).join("") +
    `<tr class="more"><td colspan="${columns}">${turn(0, "«", page === 0)}${turn(page - 1, "‹ " + t("previous"), page === 0)}
      <span class="muted">${t("page {page} of {pages}, {count} in all", { page: page + 1, pages: last + 1, count: rows.length })}</span>
      ${turn(page + 1, t("next") + " ›", page === last)}${turn(last, "»", page === last)}</td></tr>`;
}

document.addEventListener("click", event => {
  const value = event.target.dataset && event.target.dataset.page;
  if (!value) return;
  const at = value.lastIndexOf(":");
  pages[value.slice(0, at)] = Number(value.slice(at + 1));
  draw(true);
});

export function toast(message, bad) {
  const box = $("toast");
  box.textContent = message; box.style.background = bad ? "#cf222e" : "#333"; box.style.display = "block";
  clearTimeout(box.timer); box.timer = setTimeout(() => (box.style.display = "none"), 5000);
}

// The panel that shows something larger (a member, a report, a key): its title and × on top.
export function panel(title, html) {
  $("modal-title").textContent = title;
  $("modal-body").innerHTML = html;
  $("modal").classList.add("open");
}
export function closeModal() { $("modal").classList.remove("open"); }
export const panelOpen = () => $("modal").classList.contains("open");
$("modal-close").onclick = closeModal;

// The dialog that asks, the only one of the console (no browser prompt or confirm): a title, a
// text, fields, Cancel and the action on the right; Enter is the action, Esc or × cancels.
// fields: [{ name, label, type (text, number, date, select, textarea), value, options
// ([value, label]), required, min, max, step, placeholder }]; check(values): an error to show,
// "" when the values are fine. Resolves to the values (numbers as numbers, "" as null), or null.
let answer = null;

function field(f) {
  const value = esc(f.value ?? "");
  const extra = ["min", "max", "step", "placeholder"].filter(key => f[key] !== undefined).map(key => ` ${key}="${esc(f[key])}"`).join("")
    + (f.required ? " required" : "");
  const control = f.type === "select"
    ? `<select name="${f.name}"${extra}>${f.options.map(([v, label]) => `<option value="${esc(v)}" ${String(v) === String(f.value ?? "") ? "selected" : ""}>${esc(label)}</option>`).join("")}</select>`
    : f.type === "textarea" ? `<textarea name="${f.name}" rows="3"${extra}>${value}</textarea>`
      : `<input name="${f.name}" type="${f.type || "text"}" value="${value}"${extra}>`;
  return `<label>${esc(f.label)}${control}</label>`;
}

export function ask({ title, text = "", fields = [], ok = t("OK"), danger = false, check = null }) {
  if (answer) answer(null);
  $("dialog-title").textContent = title;
  $("dialog-text").textContent = text;
  $("dialog-fields").innerHTML = fields.map(field).join("");
  $("dialog-error").textContent = "";
  const button = $("dialog-ok");
  button.textContent = ok;
  button.classList.toggle("danger", danger);
  $("dialog").classList.add("open");
  ($("dialog-fields").querySelector("input, select, textarea") || button).focus();
  return new Promise(resolve => {
    answer = values => {
      if (values !== null && check) {
        const problem = check(values);
        if (problem) { $("dialog-error").textContent = problem; return; }
      }
      answer = null;
      $("dialog").classList.remove("open");
      resolve(values);
    };
    answer.fields = fields;
  });
}

// yes or no: whether the action was chosen
export async function confirmed(title, text = "", options = {}) {
  return (await ask({ title, text, ...options })) !== null;
}

$("dialog-form").onsubmit = event => {
  event.preventDefault();
  if (!answer) return;
  const values = {};
  for (const f of answer.fields) {
    const raw = event.target.elements.namedItem(f.name).value.trim();
    values[f.name] = raw === "" ? null : f.type === "number" ? Number(raw) : raw;
  }
  answer(values);
};
for (const id of ["dialog-cancel", "dialog-x"]) $(id).onclick = () => answer && answer(null);
document.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  if (answer) answer(null); else if (panelOpen()) closeModal();
});

// a file the browser saves, made here (a CSV, the reseller's guide)
export function saveFile(name, text, type = "text/csv;charset=utf-8") {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

export function esc(text) {
  return String(text == null ? "" : text).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

export function pct(value) {
  if (value == null) return "";
  return `<span class="${value >= 0 ? "up" : "down"}">${value >= 0 ? "+" : ""}${value.toFixed(2)}%</span>`;
}

export function when(iso) { return iso ? new Date(iso).toLocaleString(lang === "zh" ? "zh-CN" : undefined) : ""; }

// a day in this browser's time zone as YYYY-MM-DD, days from today
export function day(days = 0) { return new Date(Date.now() + days * 864e5).toLocaleDateString("sv-SE"); }

// one-of filter buttons, each [value, label, count]; a click's value is in data-chip
export function chips(items, current) {
  return items.map(([value, label, count]) => `<button type="button" class="chip${value === current ? " active" : ""}" data-chip="${esc(value)}">${esc(label)}${count == null ? "" : ` <span class="n">${count}</span>`}</button>`).join("");
}

// does any of the texts contain the search words (all of them, any case)
export function matches(query, ...texts) {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const haystack = texts.map(text => String(text ?? "")).join(" ").toLowerCase();
  return words.every(word => haystack.includes(word));
}

// Empty fields are left out so the server applies its defaults.
export function formJson(form, numbers) {
  const data = Object.fromEntries(new FormData(form).entries());
  for (const key of Object.keys(data)) if (data[key] === "") delete data[key];
  for (const key of numbers) if (key in data) data[key] = Number(data[key]);
  return data;
}

// a console signed out on the server shows the sign-in screen (login.js), not a message
function fail(error) { if (!error.signedOut) toast(error.message, true); }

export async function run(action, success) {
  try { await action(); if (success) toast(success); }
  catch (error) { fail(error); }
  await load(true).catch(fail);
}
