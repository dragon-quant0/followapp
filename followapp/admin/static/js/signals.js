// The Signals tab: the watch pool, follow and exit tickets, open positions and
// the recent signals.
import { admin } from "./api.js";
import { esc, formJson, pct, run, toast, when } from "./ui.js";

const $ = id => document.getElementById(id);
const CATEGORY = { watch: "watch", follow: "follow", add: "follow", reduce: "exit", clear: "exit" };
let positions = [], picked = null, watchItems = [];

export async function refresh() {
  positions = await admin("GET", "positions");
  $("position-rows").innerHTML = positions.map(p => `
    <tr><td>${esc(p.name)} ${esc(p.code)}</td><td>${p.position_pct}%</td><td>${p.entry_price.toFixed(3)}</td><td>${when(p.opened_at)}</td>
      <td>${["add", "reduce", "clear"].map(a => `<button class="act" data-fill="${a}" data-code="${esc(p.code)}">${a}</button>`).join("")}</td></tr>`).join("") ||
    '<tr><td colspan="5" class="muted">no open position</td></tr>';
  const rows = await admin("GET", "signals?limit=200");
  const now = Date.now();
  $("signal-rows").innerHTML = rows.map(s => {
    const expired = s.action === "watch" && new Date(s.expires_at).getTime() < now;
    const state = s.retracted ? "retracted" : s.converted_signal_id ? `followed (#${s.converted_signal_id})` : expired ? "expired" : "";
    const result = s.change_pct != null ? `${pct(s.change_pct)} vs ${s.entry_price.toFixed(2)}, ${s.held_days}d` :
      s.action === "watch" ? `until ${when(s.expires_at)}` : "";
    return `<tr class="${state ? "muted" : ""}">
      <td>${s.id}</td><td>${when(s.created_at)}</td><td>${CATEGORY[s.action]} · ${esc(s.action)} ${state ? "(" + esc(state) + ")" : ""}</td>
      <td>${esc(s.name)} ${esc(s.code)}</td><td>${s.action === "watch" ? "" : s.position_pct + "%"}</td><td>${s.price_ref ?? ""}</td>
      <td>${result}</td><td>${esc(s.note)}${s.retract_reason ? " / " + esc(s.retract_reason) : ""}</td>
      <td><button class="act" data-acks="${s.id}">acks</button>${s.retracted ? "" : `<button class="act" data-retract="${s.id}">retract</button>`}</td></tr>`;
  }).join("");
}

// Search box with suggestions from the server's stock lookup (code / pinyin initials / name).
function attachSearch(input, box, onPick) {
  let hits = [], active = 0, timer = null, seq = 0;
  const render = () => {
    box.innerHTML = hits.map((h, i) => `<div data-i="${i}" class="${i === active ? "active" : ""}">${esc(h.code)} <b>${esc(h.name)}</b> <span class="muted">${esc(h.pinyin)}</span> ${h.price ?? ""} ${pct(h.change_pct)}</div>`).join("");
    box.style.display = hits.length ? "block" : "none";
  };
  const pick = i => { const hit = hits[i]; hits = []; render(); if (hit) { input.value = ""; onPick(hit); } };
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const query = input.value.trim(), mine = ++seq;
    if (!query) { hits = []; render(); return; }
    timer = setTimeout(async () => {
      try {
        const found = await admin("GET", "stocks?q=" + encodeURIComponent(query));
        if (mine === seq) { hits = found; active = 0; render(); }
      } catch (error) { toast(error.message, true); }
    }, 200);
  });
  input.addEventListener("keydown", event => {
    if (event.key === "ArrowDown") { active = Math.min(active + 1, hits.length - 1); render(); event.preventDefault(); }
    else if (event.key === "ArrowUp") { active = Math.max(active - 1, 0); render(); event.preventDefault(); }
    else if (event.key === "Enter") { event.preventDefault(); pick(active); }
    else if (event.key === "Escape") { hits = []; render(); }
  });
  box.addEventListener("mousedown", event => {
    const row = event.target.closest("[data-i]");
    if (row) { event.preventDefault(); pick(Number(row.dataset.i)); }
  });
  input.addEventListener("blur", () => setTimeout(() => { hits = []; render(); }, 150));
}

function pickTrade(stock) {
  picked = stock;
  const fields = $("trade-form").elements;
  fields.namedItem("code").value = stock.code;
  fields.namedItem("name").value = stock.name || "";
  $("trade-picked").innerHTML = `${esc(stock.name)} ${esc(stock.code)} ` +
    (stock.price != null ? `· live ${stock.price} ${pct(stock.change_pct)}` : '<span class="muted">· no live quote, enter the price</span>');
  updatePreview();
}

async function pickHeld(code) {
  const held = positions.find(p => p.code === code);
  pickTrade({ code, name: held ? held.name : "", price: null, change_pct: null });
  const [quote] = await admin("GET", "quotes?codes=" + encodeURIComponent(code)).catch(() => []);
  if (quote && picked && picked.code === code) pickTrade({ code, name: held ? held.name : quote.name, price: quote.price, change_pct: quote.change_pct });
}

function renderWatchItems() {
  $("watch-items").innerHTML = watchItems.map((item, i) => `
    <tr><td>${esc(item.name)} ${esc(item.code)}</td><td>${item.price ?? '<span class="muted">no quote</span>'}</td>
      <td><input data-watch-note="${i}" placeholder="note" value="${esc(item.note)}"></td>
      <td><button type="button" class="act" data-watch-remove="${i}">remove</button></td></tr>`).join("") ||
    '<tr><td class="muted">no stock added yet</td></tr>';
}

function updatePreview() {
  const data = formJson($("trade-form"), ["position_pct", "price_ref"]);
  const held = positions.find(p => p.code === data.code);
  const box = $("preview");
  if (!data.code) { box.innerHTML = ""; return; }
  if (!held) { box.innerHTML = data.action === "follow" ? "" : "not held: publish a follow ticket first"; return; }
  let text = `held ${held.position_pct}% at avg ${held.entry_price.toFixed(3)}`;
  const price = data.price_ref || (picked && picked.code === data.code ? picked.price : null);
  if ((data.action === "reduce" || data.action === "clear") && price) {
    text += ` → exit ${pct((price / held.entry_price - 1) * 100)}${data.price_ref ? "" : " at the live price"}`;
  }
  box.innerHTML = text;
}

export function bind() {
  attachSearch($("trade-search"), $("trade-suggest"), pickTrade);
  attachSearch($("watch-search"), $("watch-suggest"), stock => {
    if (!watchItems.some(item => item.code === stock.code)) watchItems.push({ code: stock.code, name: stock.name, price: stock.price, note: "" });
    renderWatchItems();
  });
  $("watch-items").addEventListener("input", event => {
    const i = event.target.dataset.watchNote;
    if (i !== undefined) watchItems[Number(i)].note = event.target.value;
  });

  $("trade-form").oninput = updatePreview;
  $("trade-form").onsubmit = event => {
    event.preventDefault();
    const data = formJson(event.target, ["position_pct", "price_ref"]);
    if (!data.code) return toast("pick a stock first", true);
    if (data.action === "clear") data.position_pct = 0;
    const price = data.price_ref ?? `live price (now ${picked && picked.price != null ? picked.price : "?"})`;
    if (!confirm(`Publish ${data.action} ${data.name || ""} ${data.code} ${data.position_pct}% @ ${price} to all paying members?`)) return;
    run(() => admin("POST", "signals", data), "Ticket published");
  };

  $("watch-form").onsubmit = event => {
    event.preventDefault();
    const data = formJson(event.target, ["days"]);
    if (!watchItems.length) return toast("add at least one stock", true);
    const items = watchItems.map(({ code, name, note }) => ({ code, name, note }));
    if (!confirm(`Put ${items.length} stocks into the watch pool for ${data.days} days?`)) return;
    run(() => admin("POST", "watch", { items, days: data.days, strategy: data.strategy || "" }).then(() => {
      watchItems = []; renderWatchItems(); event.target.reset();
    }), "Watch list published");
  };

  $("signals").addEventListener("click", async event => {
    const d = event.target.dataset;
    try {
      if (d.fill) {
        const fields = $("trade-form").elements, held = positions.find(p => p.code === d.code);
        fields.namedItem("action").value = d.fill;
        fields.namedItem("position_pct").value = d.fill === "clear" ? 0 : held.position_pct;
        fields.namedItem("price_ref").value = "";
        await pickHeld(d.code);
      } else if (d.watchRemove !== undefined) {
        watchItems.splice(Number(d.watchRemove), 1); renderWatchItems();
      } else if (d.retract) {
        const reason = prompt("Reason for the retraction (shown to members)?", "");
        if (reason !== null) run(() => admin("POST", `signals/${d.retract}/retract`, { reason }), "Retracted");
      } else if (d.acks) {
        const a = await admin("GET", `signals/${d.acks}/acks`);
        toast(`${a.acked_users} of ${a.entitled_users} paying members acknowledged`);
      }
    } catch (error) { toast(error.message, true); }
  });
}
