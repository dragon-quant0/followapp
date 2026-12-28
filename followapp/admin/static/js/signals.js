// The Signals tab: the watch pool, follow and exit tickets, open positions and
// the recent signals. The API's strategy label is for the quant system, not set here.
// Each capital band is a portfolio of its own: the band bar on top picks the band worked on
// (its positions and tickets), which every ticket published here is for. A ticket a band's
// money can take, smaller accounts can take too: the forms also send it to the smaller bands
// ticked (a ticket each), never to a larger one (its money would move the price).
// Bands are in their sort order, the smallest accounts first.
import { admin } from "./api.js";
import * as bands from "./bands.js";
import { t } from "./i18n.js";
import { data } from "./store.js";
import { ask, chips, confirmed, esc, firstPage, formJson, limited, pct, run, toast, when } from "./ui.js";

const $ = id => document.getElementById(id);
const CATEGORY = { watch: "watch", follow: "follow", add: "follow", reduce: "exit", clear: "exit" };
// the position a new follow ticket suggests, % of the account
const FOLLOW_POSITION = 30;
// every band's open positions; the band worked on; the smaller bands each form also sends to
let allPositions = [], picked = null, watchItems = [], shown = "";
const ticked = { trade: new Set(), watch: new Set() };
const held = (code, band = shown) => allPositions.find(p => p.code === code && p.band === band);

function show(band) {
  shown = band;
  ticked.trade = new Set(); ticked.watch = new Set();
}

// the bands of smaller accounts than the one worked on
function smaller() {
  const list = bands.list(), at = list.findIndex(b => b.key === shown);
  return list.slice(0, Math.max(at, 0));
}

// the band worked on and the smaller ones ticked, smallest first
function targets(form) {
  return bands.list().filter(b => b.key === shown || ticked[form].has(b.key));
}

// the same rows in every band (the buttons stay where they are): the smallest says it has none
function renderBands() {
  $("signal-bands").innerHTML = chips(bands.list().map(b => [b.key, b.label, b.entitled]), shown);
  const band = bands.list().find(b => b.key === shown);
  $("band-audience").innerHTML = band && !band.entitled
    ? `<span class="bad">${t("Nobody in {band} gets tickets now: what you publish here only goes into the band's portfolio and statements.", { band: esc(band.label) })}</span>`
    : t("{count} members with access in {band}", { count: band ? band.entitled : 0, band: band ? esc(band.label) : "" });
  for (const form of ["trade", "watch"]) {
    const options = smaller();
    $(form + "-bands").innerHTML = options.map(b => `<label class="tick"><input type="checkbox" data-tick="${form}" value="${b.key}" ${ticked[form].has(b.key) ? "checked" : ""}> ${esc(b.label)}</label>`).join("")
      || `<span class="muted">${t("none: the smallest band")}</span>`;
  }
}

// "50–200万、50万以下" and the members with access they hold, for the question before publishing
function audience(form) {
  const chosen = targets(form).reverse();
  return { names: chosen.map(b => b.label).join(t(", ")), count: chosen.reduce((sum, b) => sum + b.entitled, 0) };
}

// the band worked on, from the console's data: a band switched draws again, nothing is asked
export function render() {
  if (!shown || !bands.list().some(b => b.key === shown)) show(bands.list()[0].key);
  renderBands();
  allPositions = data.positions;
  const positions = allPositions.filter(p => p.band === shown);
  $("position-rows").innerHTML = positions.map(p => `
    <tr><td>${esc(p.name)} ${esc(p.code)}</td><td>${p.position_pct}%</td><td>${p.entry_price.toFixed(3)}</td><td>${when(p.opened_at)}</td>
      <td class="actions-cell">${["add", "reduce", "clear"].map(a => `<button class="act" data-fill="${a}" data-code="${esc(p.code)}">${t(a)}</button>`).join("")}</td></tr>`).join("") ||
    `<tr><td colspan="5" class="muted">${t("no open position")}</td></tr>`;
  const rows = data.signals.filter(s => s.band === shown);
  const now = Date.now();
  $("signal-rows").innerHTML = limited("signals", rows.map(s => {
    const expired = s.action === "watch" && new Date(s.expires_at).getTime() < now;
    const state = s.retracted ? t("retracted") : s.converted_signal_id ? t("followed (#{id})", { id: s.converted_signal_id }) : expired ? t("expired") : "";
    const result = s.change_pct != null ? t("{change} vs {entry}, {days}d", { change: pct(s.change_pct), entry: s.entry_price.toFixed(2), days: s.held_days }) :
      s.action === "watch" ? t("until {time}", { time: when(s.expires_at) }) : "";
    return `<tr class="${state ? "muted" : ""}">
      <td>${s.id}</td><td class="date">${when(s.created_at)}</td><td><b class="cat-${CATEGORY[s.action]}">${esc(t(s.action))}</b> ${state ? "(" + esc(state) + ")" : ""}</td>
      <td>${esc(s.name)} ${esc(s.code)}</td><td>${s.action === "watch" ? "" : s.position_pct + "%"}</td><td>${s.price_ref ?? ""}</td>
      <td>${result}</td><td>${esc(s.note)}${s.retract_reason ? " / " + esc(s.retract_reason) : ""}</td>
      <td class="actions-cell"><button class="act" data-acks="${s.id}">${t("acks")}</button>${s.retracted ? "" : `<button class="act danger" data-retract="${s.id}">${t("retract")}</button>`}</td></tr>`;
  }), 9, t("no ticket yet"));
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

// the form as it opens: no stock, the default action and position (after a ticket is out)
function clearTrade() {
  picked = null;
  $("trade-form").reset();
  $("trade-search").value = "";
  $("trade-picked").classList.add("none");
  $("trade-picked").textContent = t("no stock picked");
  updatePreview();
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
  const position = held(code);
  ticked.trade = new Set(); renderBands();
  pickTrade({ code, name: position ? position.name : "", price: null, change_pct: null });
  const [quote] = await admin("GET", "quotes?codes=" + encodeURIComponent(code)).catch(() => []);
  if (quote && picked && picked.code === code) pickTrade({ code, name: position ? position.name : quote.name, price: quote.price, change_pct: quote.change_pct });
}



// the position field after a change of action or stock: a new follow at the usual size,
// add / reduce from what is held, clear at 0
function suggestPosition() {
  const fields = $("trade-form").elements;
  const action = fields.namedItem("action").value, code = fields.namedItem("code").value;
  const position = held(code);
  const value = action === "clear" ? 0 : action === "follow" || !position ? FOLLOW_POSITION : position.position_pct;
  fields.namedItem("position_pct").value = value;
}

function renderWatchItems() {
  $("watch-items").innerHTML = watchItems.map((item, i) => `
    <tr><td>✓ ${esc(item.name)} ${esc(item.code)}</td><td>${item.price ?? `<span class="muted">${t("no quote")}</span>`}</td>
      <td><input data-watch-note="${i}" placeholder="${esc(t("note"))}" value="${esc(item.note)}"></td>
      <td><button type="button" class="act" data-watch-remove="${i}">${t("remove")}</button></td></tr>`).join("") ||
    `<tr><td class="muted">${t("no stock added yet")}</td></tr>`;
}

// what each band ticked holds of the stock, and what an exit would bring there
function bandPreview(data, band) {
  const position = held(data.code, band);
  if (!position) return data.action === "follow" ? "" : t("not held: publish a follow ticket first");
  let text = t("held {pct}% at avg {price}", { pct: position.position_pct, price: position.entry_price.toFixed(3) });
  const price = data.price_ref || (picked && picked.code === data.code ? picked.price : null);
  if ((data.action === "reduce" || data.action === "clear") && price) {
    text += " → " + (data.price_ref ? t("exit {change}", { change: pct((price / position.entry_price - 1) * 100) })
      : t("exit {change} at the live price", { change: pct((price / position.entry_price - 1) * 100) }));
  }
  return text;
}

function updatePreview() {
  const data = formJson($("trade-form"), ["position_pct", "price_ref"]);
  const box = $("preview");
  if (!data.code) { box.innerHTML = ""; return; }
  const lines = targets("trade").reverse().map(b => [b.label, bandPreview(data, b.key)]);
  box.innerHTML = lines.length === 1 ? lines[0][1] : lines.map(([name, text]) => `${esc(name)}：${text || t("not held")}`).join("<br>");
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

  $("signal-bands").addEventListener("click", event => {
    const value = event.target.closest("[data-chip]")?.dataset.chip;
    if (value) { show(value); firstPage("signals"); render(); updatePreview(); }
  });
  $("signals").addEventListener("change", event => {
    const form = event.target.dataset.tick;
    if (!form) return;
    if (event.target.checked) ticked[form].add(event.target.value); else ticked[form].delete(event.target.value);
    if (form === "trade") { suggestPosition(); updatePreview(); }
  });
  $("trade-form").elements.namedItem("action").addEventListener("change", suggestPosition);
  $("trade-form").oninput = updatePreview;
  // a ticket sent again after a failure (the same one) keeps its id: the server publishes it once
  const sending = {};
  function clientId(form, body) {
    const key = JSON.stringify(body);
    if (sending[form]?.key !== key) sending[form] = { key, id: "console-" + crypto.randomUUID() };
    return sending[form].id;
  }
  $("trade-form").onsubmit = async event => {
    event.preventDefault();
    const data = formJson(event.target, ["position_pct", "price_ref"]);
    if (!data.code) return toast(t("pick a stock first"), true);
    if (data.action === "clear") data.position_pct = 0;
    data.bands = targets("trade").reverse().map(b => b.key);
    const price = data.price_ref ?? t("live price (now {price})", { price: picked && picked.price != null ? picked.price : "?" });
    const to = audience("trade");
    if (!(await confirmed(t("Publish this ticket?"), t("{action} {name} {code}, position {pct}%, price {price}\nTo: {bands} ({count} members with access)", {
      action: t(data.action), name: data.name || "", code: data.code, pct: data.position_pct, price, bands: to.names, count: to.count }),
    { ok: t("Publish") }))) return;
    data.client_id = clientId("trade", data);
    run(() => admin("POST", "signals", data).then(() => { delete sending.trade; clearTrade(); }), t("Ticket published"));
  };

  $("watch-form").onsubmit = async event => {
    event.preventDefault();
    const data = formJson(event.target, ["days"]);
    if (!watchItems.length) return toast(t("add at least one stock"), true);
    const items = watchItems.map(({ code, name, note }) => ({ code, name, note }));
    const to = audience("watch");
    if (!(await confirmed(t("Publish the watch list?"), t("{stocks}\n{days} days in the pool of {bands} ({members} members with access)", {
      stocks: watchItems.map(item => `${item.name} ${item.code}`).join(t(", ")), days: data.days, bands: to.names, members: to.count }),
    { ok: t("Publish watch list") }))) return;
    const wanted = targets("watch").reverse().map(b => b.key);
    const body = { items, days: data.days, bands: wanted };
    body.client_id = clientId("watch", body);
    run(() => admin("POST", "watch", body).then(() => {
      delete sending.watch; watchItems = []; renderWatchItems(); event.target.reset();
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
        const answer = await ask({ title: t("Retract ticket {id}?", { id: d.retract }),
          text: t("The members are told, and it drops out of the position."),
          fields: [{ name: "reason", label: t("Reason (shown to members)") }], ok: t("retract"), danger: true });
        if (answer) run(() => admin("POST", `signals/${d.retract}/retract`, { reason: answer.reason || "" }), t("Retracted"));
      } else if (d.acks) {
        const a = await admin("GET", `signals/${d.acks}/acks`);
        toast(t("{acked} of {entitled} paying members acknowledged", { acked: a.acked_users, entitled: a.entitled_users }));
      }
    } catch (error) { if (!error.signedOut) toast(error.message, true); }
  });
}
