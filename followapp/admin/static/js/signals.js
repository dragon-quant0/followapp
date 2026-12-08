// The Signals tab: the watch pool, follow and exit tickets, open positions and
// the recent signals. The API's strategy label is for the quant system, not set here.
import { admin } from "./api.js";
import { t } from "./i18n.js";
import { esc, formJson, pct, run, toast, when } from "./ui.js";

const $ = id => document.getElementById(id);
const CATEGORY = { watch: "watch", follow: "follow", add: "follow", reduce: "exit", clear: "exit" };
// the position a new follow ticket suggests, % of the account
const FOLLOW_POSITION = 30;
let positions = [], picked = null, watchItems = [];

export async function refresh() {
  positions = await admin("GET", "positions");
  $("position-rows").innerHTML = positions.map(p => `
    <tr><td>${esc(p.name)} ${esc(p.code)}</td><td>${p.position_pct}%</td><td>${p.entry_price.toFixed(3)}</td><td>${when(p.opened_at)}</td>
      <td>${["add", "reduce", "clear"].map(a => `<button class="act" data-fill="${a}" data-code="${esc(p.code)}">${t(a)}</button>`).join("")}</td></tr>`).join("") ||
    `<tr><td colspan="5" class="muted">${t("no open position")}</td></tr>`;
  const rows = await admin("GET", "signals?limit=200");
  const now = Date.now();
  $("signal-rows").innerHTML = rows.map(s => {
    const expired = s.action === "watch" && new Date(s.expires_at).getTime() < now;
    const state = s.retracted ? t("retracted") : s.converted_signal_id ? t("followed (#{id})", { id: s.converted_signal_id }) : expired ? t("expired") : "";
    const result = s.change_pct != null ? t("{change} vs {entry}, {days}d", { change: pct(s.change_pct), entry: s.entry_price.toFixed(2), days: s.held_days }) :
      s.action === "watch" ? t("until {time}", { time: when(s.expires_at) }) : "";
    return `<tr class="${state ? "muted" : ""}">
      <td>${s.id}</td><td class="date">${when(s.created_at)}</td><td><b class="cat-${CATEGORY[s.action]}">${esc(t(s.action))}</b> ${state ? "(" + esc(state) + ")" : ""}</td>
      <td>${esc(s.name)} ${esc(s.code)}</td><td>${s.action === "watch" ? "" : s.position_pct + "%"}</td><td>${s.price_ref ?? ""}</td>
      <td>${result}</td><td>${esc(s.note)}${s.retract_reason ? " / " + esc(s.retract_reason) : ""}</td>
      <td><button class="act" data-acks="${s.id}">${t("acks")}</button>${s.retracted ? "" : `<button class="act" data-retract="${s.id}">${t("retract")}</button>`}</td></tr>`;
  }).join("");
}

// Search box with suggestions from the server's stock lookup (code / pinyin initials / name),
// like a broker app's: click a stock (or arrow keys + Enter) to pick it.
function attachSearch(input, box, onPick) {
  let hits = [], active = 0, timer = null, seq = 0, note = "";
  const render = () => {
    box.innerHTML = hits.length
      ? hits.map((h, i) => `<div data-i="${i}" class="${i === active ? "active" : ""}">${esc(h.code)} <b>${esc(h.name)}</b> <span class="muted">${esc(h.pinyin)}</span> ${h.price ?? ""} ${pct(h.change_pct)}</div>`).join("")
      : note ? `<div class="empty">${esc(note)}</div>` : "";
    box.style.display = hits.length || note ? "block" : "none";
  };
  const clear = () => { hits = []; note = ""; render(); };
  const pick = i => { const hit = hits[i]; clear(); if (hit) { input.value = ""; onPick(hit); } };
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const query = input.value.trim(), mine = ++seq;
    if (!query) { clear(); return; }
    timer = setTimeout(async () => {
      if (mine === seq) { hits = []; note = t("searching…"); render(); }
      try {
        const found = await admin("GET", "stocks?q=" + encodeURIComponent(query));
        if (mine === seq) { hits = found; active = 0; note = found.length ? "" : t("no stock matches {query}", { query }); render(); }
      } catch (error) {
        if (mine === seq) { hits = []; note = error.signedOut ? "" : error.message; render(); }
      }
    }, 200);
  });
  input.addEventListener("keydown", event => {
    if (event.key === "ArrowDown") { active = Math.min(active + 1, hits.length - 1); render(); event.preventDefault(); }
    else if (event.key === "ArrowUp") { active = Math.max(active - 1, 0); render(); event.preventDefault(); }
    else if (event.key === "Enter") { event.preventDefault(); pick(active); }
    else if (event.key === "Escape") { clear(); }
  });
  box.addEventListener("mousedown", event => {
    const row = event.target.closest("[data-i]");
    if (row) { event.preventDefault(); pick(Number(row.dataset.i)); }
  });
  input.addEventListener("blur", () => setTimeout(clear, 150));
}

function pickTrade(stock) {
  picked = stock;
  const fields = $("trade-form").elements;
  fields.namedItem("code").value = stock.code;
  fields.namedItem("name").value = stock.name || "";
  $("trade-picked").classList.remove("none");
  $("trade-picked").innerHTML = `✓ ${esc(stock.name)} ${esc(stock.code)} ` +
    (stock.price != null ? `· ${t("live")} ${stock.price} ${pct(stock.change_pct)}` : `<span class="muted">· ${t("no live quote, enter the price")}</span>`);
  suggestPosition();
  updatePreview();
}

async function pickHeld(code) {
  const held = positions.find(p => p.code === code);
  pickTrade({ code, name: held ? held.name : "", price: null, change_pct: null });
  const [quote] = await admin("GET", "quotes?codes=" + encodeURIComponent(code)).catch(() => []);
  if (quote && picked && picked.code === code) pickTrade({ code, name: held ? held.name : quote.name, price: quote.price, change_pct: quote.change_pct });
}

// the position field after a change of action or stock: a new follow at the usual size,
// add / reduce from what is held, clear at 0
function suggestPosition() {
  const fields = $("trade-form").elements;
  const action = fields.namedItem("action").value, code = fields.namedItem("code").value;
  const held = positions.find(p => p.code === code);
  const value = action === "clear" ? 0 : action === "follow" || !held ? FOLLOW_POSITION : held.position_pct;
  fields.namedItem("position_pct").value = value;
}

function renderWatchItems() {
  $("watch-items").innerHTML = watchItems.map((item, i) => `
    <tr><td>✓ ${esc(item.name)} ${esc(item.code)}</td><td>${item.price ?? `<span class="muted">${t("no quote")}</span>`}</td>
      <td><input data-watch-note="${i}" placeholder="${esc(t("note"))}" value="${esc(item.note)}"></td>
      <td><button type="button" class="act" data-watch-remove="${i}">${t("remove")}</button></td></tr>`).join("") ||
    `<tr><td class="muted">${t("no stock added yet")}</td></tr>`;
}

function updatePreview() {
  const data = formJson($("trade-form"), ["position_pct", "price_ref"]);
  const held = positions.find(p => p.code === data.code);
  const box = $("preview");
  if (!data.code) { box.innerHTML = ""; return; }
  if (!held) { box.innerHTML = data.action === "follow" ? "" : t("not held: publish a follow ticket first"); return; }
  let text = t("held {pct}% at avg {price}", { pct: held.position_pct, price: held.entry_price.toFixed(3) });
  const price = data.price_ref || (picked && picked.code === data.code ? picked.price : null);
  if ((data.action === "reduce" || data.action === "clear") && price) {
    text += " → " + (data.price_ref ? t("exit {change}", { change: pct((price / held.entry_price - 1) * 100) })
      : t("exit {change} at the live price", { change: pct((price / held.entry_price - 1) * 100) }));
  }
  box.innerHTML = text;
}

export function bind() {
  attachSearch($("trade-search"), $("trade-suggest"), pickTrade);
  attachSearch($("watch-search"), $("watch-suggest"), stock => {
    if (!watchItems.some(item => item.code === stock.code)) watchItems.push({ code: stock.code, name: stock.name, price: stock.price, note: "" });
    renderWatchItems();
  });
  renderWatchItems();
  $("trade-picked").classList.add("none");
  $("watch-items").addEventListener("input", event => {
    const i = event.target.dataset.watchNote;
    if (i !== undefined) watchItems[Number(i)].note = event.target.value;
  });

  $("trade-form").elements.namedItem("action").addEventListener("change", suggestPosition);
  $("trade-form").oninput = updatePreview;
  $("trade-form").onsubmit = event => {
    event.preventDefault();
    const data = formJson(event.target, ["position_pct", "price_ref"]);
    if (!data.code) return toast(t("pick a stock first"), true);
    if (data.action === "clear") data.position_pct = 0;
    const price = data.price_ref ?? t("live price (now {price})", { price: picked && picked.price != null ? picked.price : "?" });
    if (!confirm(t("Publish {action} {name} {code} {pct}% @ {price} to all paying members?", {
      action: t(data.action), name: data.name || "", code: data.code, pct: data.position_pct, price }))) return;
    run(() => admin("POST", "signals", data), t("Ticket published"));
  };

  $("watch-form").onsubmit = event => {
    event.preventDefault();
    const data = formJson(event.target, ["days"]);
    if (!watchItems.length) return toast(t("add at least one stock"), true);
    const items = watchItems.map(({ code, name, note }) => ({ code, name, note }));
    if (!confirm(t("Put {count} stocks into the watch pool for {days} days?", { count: items.length, days: data.days }))) return;
    run(() => admin("POST", "watch", { items, days: data.days }).then(() => {
      watchItems = []; renderWatchItems(); event.target.reset();
    }), t("Watch list published"));
  };

  $("signals").addEventListener("click", async event => {
    const d = event.target.dataset;
    try {
      if (d.fill) {
        const fields = $("trade-form").elements;
        fields.namedItem("action").value = d.fill;
        fields.namedItem("price_ref").value = "";
        await pickHeld(d.code);
      } else if (d.watchRemove !== undefined) {
        watchItems.splice(Number(d.watchRemove), 1); renderWatchItems();
      } else if (d.retract) {
        const reason = prompt(t("Reason for the retraction (shown to members)?"), "");
        if (reason !== null) run(() => admin("POST", `signals/${d.retract}/retract`, { reason }), t("Retracted"));
      } else if (d.acks) {
        const a = await admin("GET", `signals/${d.acks}/acks`);
        toast(t("{acked} of {entitled} paying members acknowledged", { acked: a.acked_users, entitled: a.entitled_users }));
      }
    } catch (error) { if (!error.signedOut) toast(error.message, true); }
  });
}
