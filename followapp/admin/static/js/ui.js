// Shared presentation: messages, the dialog, formatting, forms, and run(), which
// does an action, says how it went and redraws every tab.
import { lang } from "./i18n.js";

const $ = id => document.getElementById(id);
let refreshAll = async () => {};

export function setRefresher(refresh) { refreshAll = refresh; }

export function toast(message, bad) {
  const box = $("toast");
  box.textContent = message; box.style.background = bad ? "#cf222e" : "#333"; box.style.display = "block";
  clearTimeout(box.timer); box.timer = setTimeout(() => (box.style.display = "none"), 5000);
}

export function modal(html) { $("modal-body").innerHTML = html; $("modal").style.display = "flex"; }
export function closeModal() { $("modal").style.display = "none"; }
$("modal-close").onclick = closeModal;

export function esc(text) {
  return String(text == null ? "" : text).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

export function pct(value) {
  if (value == null) return "";
  return `<span class="${value >= 0 ? "up" : "down"}">${value >= 0 ? "+" : ""}${value.toFixed(2)}%</span>`;
}

export function when(iso) { return iso ? new Date(iso).toLocaleString(lang === "zh" ? "zh-CN" : undefined) : ""; }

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
  await refreshAll().catch(fail);
}
