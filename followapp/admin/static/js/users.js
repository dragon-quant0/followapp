// The Users tab: adding members; the members filtered by state, tier, capital band and words,
// a row each with what matters at a glance and one button that opens the member: its profile
// (contact, tier, status, expiry, devices allowed, referral, on-site installation), renewal,
// devices, payments and audit trail, a reseller's API keys, with blacklisting and deleting
// set apart; a member's
// request to move to another band shows in its row; the blacklist. All from the console's
// data (js/store.js); every question in the console's own dialog (js/ui.js ask).
import { admin, hosted } from "./api.js";
import * as bands from "./bands.js";
import { t, tierName } from "./i18n.js";
import { guideHtml } from "./resellerguide.js";
import { data } from "./store.js";
import { ask, chips, closeModal, confirmed, day, esc, firstPage, formJson, limited, matches, panel, panelOpen, run, saveFile, toast, when } from "./ui.js";

const $ = id => document.getElementById(id);
let ordering = new Set();
const users = () => data.users || [];
const tiers = () => (data.plans || []).map(p => p.tier);
const plan = tier => (data.plans || []).find(p => p.tier === tier) || {};
// a tier that never expires (its plan has no months)
const lifetime = tier => plan(tier).months === null;
// the filter: a state below, a tier and a band ("" all), search words; kept across redraws
const view = { state: "all", tier: "", band: "", query: "" };
// the member open in the panel, and its tab
let open = null;
const TABS = { profile: "Profile", renew: "Renewal", devices: "Devices", payments: "Payments", audit: "Audit trail", keys: "API keys" };

const STATES = [
  ["all", "all", () => true],
  ["trial", "in trial", u => u.tier === "trial" && !u.expired && u.status === "active"],
  ["paid", "paid, valid", u => u.tier !== "trial" && !u.expired && u.status === "active"],
  ["expiring", "expiring in 7 days", u => !u.lifetime && !u.expired && u.paid_until <= day(7) && u.status === "active"],
  ["lapsed", "paid, expired", u => u.tier !== "trial" && u.expired && !u.blocked],
  ["trial-over", "trial over", u => u.tier === "trial" && u.expired && !u.blocked],
  ["order", "order to confirm", u => ordering.has(u.id)],
  ["band-request", "asks for another band", u => Boolean(u.band_request)],
  ["off", "paused or disabled", u => u.status !== "active" && !u.blocked],
  ["blocked", "on the blacklist", u => u.blocked],
];

function partnerOptions(current) {
  return '<option value="">—</option>' + data.partners.map(p => `<option value="${p.id}" ${p.id === current ? "selected" : ""}>${esc(p.name)}</option>`).join("");
}

export function render() {
  ordering = new Set(data.orders.filter(o => o.status === "pending").map(o => o.user_id));
  const select = $("tier-select"), chosen = select.value || "mid";
  select.innerHTML = data.plans.map(p => `<option value="${p.tier}" ${p.tier === chosen ? "selected" : ""}>${esc(tierName(p.tier))}</option>`).join("");
  const bandSelect = $("band-select"), band = bandSelect.value || bands.list()[0].key;
  bandSelect.innerHTML = bands.options(band, true);
  $("partner-select").innerHTML = partnerOptions(Number($("partner-select").value) || null);
  paidChoice();
  members();
}

// the add form: a payment is of the tier's plan, its price and term (the months then rest)
function paidChoice() {
  const form = $("user-form"), paid = $("paid-select").value === "yes", p = plan($("tier-select").value);
  for (const name of ["months", "paid_until"]) form.elements.namedItem(name).disabled = paid;
  $("paid-select").options[1].textContent = t("the plan's price") + (p.price !== undefined ? ` (${p.price})` : "");
}

// the members' part, drawn again when a filter changes
function members() {
  $("member-tier").innerHTML = `<option value="">${t("every tier")}</option>` + tiers().map(tier => `<option value="${tier}" ${tier === view.tier ? "selected" : ""}>${esc(tierName(tier))}</option>`).join("");
  $("member-band").innerHTML = `<option value="">${t("every band")}</option>` + bands.options(view.band);
  // the counts are of the members the tier, the band and the words leave
  const narrowed = users().filter(u => (!view.tier || u.tier === view.tier) && (!view.band || u.band === view.band)
    && matches(view.query, u.id, u.phone, u.email, u.name, u.note, u.address));
  $("member-states").innerHTML = chips(STATES.map(([value, label, test]) => [value, t(label), narrowed.filter(test).length]), view.state);
  const shown = narrowed.filter(STATES.find(([value]) => value === view.state)[2]);
  $("user-rows").innerHTML = limited("members", shown.map(row), 10, t("no member matches"));
  $("block-rows").innerHTML = limited("blacklist", data.blocklist.map(b => `
    <tr><td class="date">${when(b.created_at)}</td><td>${esc(b.account)}</td><td>${b.user_id ?? ""}</td><td>${esc(b.note)}</td>
      <td class="actions-cell"><button class="act" data-unblock="${b.id}">${t("take off the blacklist")}</button></td></tr>`), 5, t("nobody on the blacklist"));
}

function row(u) {
  const tags = (u.registered_via === "app" ? ` <span class="tag">${t("app")}</span>` : "")
    + (u.password_set ? "" : ` <span class="tag">${t("no password yet")}</span>`)
    + (u.blocked ? ` <span class="tag bad">${t("blacklisted")}</span>` : "")
    + (ordering.has(u.id) ? ` <span class="tag bad">${t("order to confirm")}</span>` : "");
  const request = u.band_request ? `<div><span class="tag bad">${t("asks for {band}", { band: esc(bands.label(u.band_request)) })}</span>
      <button class="act" data-band-approve="${u.id}">${t("approve")}</button><button class="act" data-band-reject="${u.id}">${t("reject")}</button></div>` : "";
  const status = u.blocked ? `<span class="bad">${t("blacklisted")}</span>` : u.status === "active" ? t("active") : `<span class="bad">${t(u.status)}</span>`;
  return `
    <tr data-member="${u.id}">
      <td>${u.id}</td><td>${esc(u.phone || "")}${u.phone && u.email ? "<br>" : ""}${esc(u.email || "")}${tags}</td><td>${esc(u.name)}</td>
      <td>${esc(tierName(u.tier))}</td><td>${esc(bands.label(u.band))}${request}</td><td>${status}</td>
      <td class="date${u.expired ? " bad" : ""}">${u.lifetime ? t("lifetime") : u.paid_until}</td>
      <td>${u.device_limit || t("any")}</td>
      <td>${u.entitled ? `<span class="ok">${t("yes")}</span>` : `<span class="bad">${t("no")}</span>`}</td>
      <td class="actions-cell"><button class="act" data-manage="${u.id}">${t("manage")}</button></td>
    </tr>`;
}

// the members asking for another band, a key each (the badge of the tab: js/applications.js)
export function bandRequests() { return users().filter(u => u.band_request).map(u => `b${u.id}:${u.band_request}`); }

export function memberName(id) {
  const u = users().find(user => user.id === id);
  return u ? `${u.id} ${u.phone || u.email || ""} ${u.name || ""}` : t("{id} (deleted)", { id });
}

function member(id) { return users().find(u => u.id === Number(id)); }

// ---- the member's panel ----
export function openMember(id, tab = "profile") {
  open = { id: Number(id), tab };
  const u = member(id);
  if (!u) { open = null; closeModal(); return; }
  if (tab === "keys" && !u.reseller) tab = open.tab = "profile";
  const tabs = Object.entries(TABS).filter(([name]) => name !== "keys" || u.reseller);
  panel(`${t("Member {id}", { id: u.id })} · ${u.phone || u.email}${u.name ? " · " + u.name : ""}`,
    `<div class="tabs">${tabs.map(([name, label]) => `<button type="button" data-member-tab="${name}" class="${name === tab ? "active" : ""}">${t(label)}</button>`).join("")}</div>` +
    `<div id="member-tab">${tab === "profile" ? profile(u) : tab === "renew" ? renewal(u) : `<p class="muted">${t("loading…")}</p>`}</div>`);
  if (["devices", "payments", "audit", "keys"].includes(tab)) fill(u, tab);
}

function field(name, label, value, type = "text", extra = "") {
  return `<label${type === "wide" ? ' class="wide"' : ""}>${t(label)}<input name="${name}" type="${type === "wide" ? "text" : type}" value="${esc(value ?? "")}"${extra}></label>`;
}

function profile(u) {
  const facts = [
    [t("Access"), u.entitled ? `<span class="ok">${t("yes")}</span>` : `<span class="bad">${t("no")}</span>`],
    [t("Capital band"), esc(bands.label(u.band)) + (u.band_request ? ` <span class="tag bad">${t("asks for {band}", { band: esc(bands.label(u.band_request)) })}</span>` : "")],
    [t("Account"), madeBy(u.registered_via) + (u.password_set ? "" : " · " + t("no password yet"))],
    [t("Since"), when(u.created_at)],
  ];
  return `<div class="facts">${facts.map(([label, value]) => `<div><span>${label}</span>${value}</div>`).join("")}</div>
    <form id="member-form" class="grid">
      ${field("phone", "Phone", u.phone)}${field("email", "Email", u.email, "email")}${field("name", "Name", u.name)}
      <label>${t("Tier")}<select name="tier">${tiers().map(tier => `<option value="${tier}" ${tier === u.tier ? "selected" : ""}>${esc(tierName(tier))}</option>`).join("")}</select></label>
      <label>${t("Status")}<select name="status" ${u.blocked ? "disabled" : ""}>${["active", "paused", "disabled"].map(s => `<option value="${s}" ${s === u.status ? "selected" : ""}>${t(s)}</option>`).join("")}</select></label>
      ${field("paid_until", "Paid until", u.paid_until, "date", u.lifetime ? " disabled" : "")}
      ${field("device_limit", "Devices (0 = any)", u.device_limit, "number", ' min="0" max="20"')}
      <label>${t("Referred by")}<select name="referred_by">${partnerOptions(u.referred_by)}</select></label>
      ${field("onboarded_on", "On-site installation on", u.onboarded_on, "date")}
      ${field("address", "Address", u.address, "wide")}${field("note", "Note", u.note, "wide")}
      <div class="actions"><span class="muted">${t("Fewer devices keep the most recently used; a phone number or email emptied is removed (one stays).")}</span>
        <button type="submit" class="primary">${t("Save")}</button></div>
    </form>
    <div class="danger-zone"><span class="muted">${t("Blacklisting logs the member out for good; deleting cannot be undone.")}</span>
      ${u.blocked ? `<button type="button" data-unblock-member="${u.id}">${t("take off the blacklist")}</button>`
        : `<button type="button" class="danger" data-block-member="${u.id}">${t("blacklist")}</button>`}
      <button type="button" class="danger" data-delete-member="${u.id}">${t("Delete member")}</button>
    </div>`;
}

function renewal(u) {
  if (u.lifetime) return `<p class="muted">${t("A lifetime member needs no renewal.")}</p>`;
  const p = plan(u.tier);
  return `<p>${t("Paid until {date}. A renewal counts from the later of today and that day.", { date: u.paid_until })}</p>
    <p class="muted">${p.months ? t("Paid: terms of the {label} plan, {months} months for {price} each, go into the reports and the revenue share. Not paid: months added with no money, shown in the revenue share.", { label: p.label, months: p.months, price: p.price }) : t("The {label} plan has no term: add months without a payment.", { label: p.label })}</p>
    <form id="renew-form" class="grid">
      <label>${t("Payment")}<select name="mode">${p.months ? `<option value="periods">${t("paid terms of the plan")}</option>` : ""}<option value="months">${t("months without a payment")}</option></select></label>
      ${p.months ? field("periods", "Terms", 1, "number", ' min="1" max="12"') : ""}
      ${field("months", "Months", p.months || 1, "number", ` min="1" max="120"${p.months ? " disabled" : ""}`)}
      ${field("note", "Note", "", "wide")}
      <div class="actions"><button type="submit" class="primary">${t("renew")}</button></div>
    </form>`;
}

async function fill(u, tab) {
  let html;
  if (tab === "devices") {
    const devices = await admin("GET", `users/${u.id}/devices`);
    const everywhere = Boolean(data.settings.plans_in_app), listed = new Set(data.settings.plans_devices || []);
    const plansCell = x => everywhere ? `<span class="muted">${t("shown on every device")}</span>`
      : `${listed.has(x.device_id) ? t("shown") : t("hidden")} <button class="act" data-plans-device="${esc(x.device_id)}">${listed.has(x.device_id) ? t("hide") : t("show")}</button>`;
    html = `<table><thead><tr><th>${t("Device")}</th><th>${t("Platform")}</th><th>${t("Bound")}</th><th>${t("Last seen")}</th><th>${t("Push")}</th><th>开通 / 续费</th><th></th></tr></thead><tbody>` +
      (devices.map(x => `<tr><td>${esc(x.device_name)}<br><span class="muted">${esc(x.device_id)}</span></td><td>${esc(x.platform)}</td><td>${when(x.bound_at)}</td><td>${when(x.last_seen)}</td><td>${x.push_registered ? t("yes") : t("no")}</td>
        <td>${plansCell(x)}</td><td class="actions-cell"><button class="act danger" data-unbind="${esc(x.device_id)}">${t("unbind")}</button></td></tr>`).join("")
        || `<tr><td colspan="7" class="muted">${t("no device bound")}</td></tr>`) + "</tbody></table>";
  } else if (tab === "payments") {
    const rows = await admin("GET", `payments?user_id=${u.id}`);
    html = `<p class="hint">${t("Where they come from: the member's confirmed orders (the amount each states), and the plan's price when the member was added or renewed with a payment. Openings and extensions without a payment, and trials, show 0.")}</p>
      <table><thead><tr><th>${t("Paid on")}</th><th>${t("Kind")}</th><th>${t("Tier")}</th><th>${t("Months")}</th><th>${t("Amount")}</th><th>${t("Note")}</th></tr></thead><tbody>` +
      (rows.map(r => `<tr><td class="date">${r.paid_on}</td><td>${esc(t(r.kind))}</td><td>${esc(tierName(r.tier))}</td><td>${r.months ?? t("lifetime")}</td><td>${r.amount}</td><td>${esc(r.note)}</td></tr>`).join("")
        || `<tr><td colspan="6" class="muted">${t("no payment")}</td></tr>`) + "</tbody></table>";
  } else if (tab === "keys") {
    const keys = (await admin("GET", `users/${u.id}/keys`)).reverse();
    const live = keys.find(k => !k.revoked_at), chosen = new Set(live ? live.bands : [u.band]);
    html = `<p class="hint">${t("With the key the reseller's own systems read the signals of the bands ticked here, without a phone. A reseller has one key: a new one (for other bands, or when it leaked) replaces it at once. It stops while the member is not entitled or no longer a reseller. The guide says how to use it; it names no address but the members'.")}</p>
      <form id="member-key-form" class="grid"><div class="ticks">${bands.list().map(b => `<label class="tick"><input type="checkbox" name="band" value="${esc(b.key)}" ${chosen.has(b.key) ? "checked" : ""}> ${esc(b.label)}</label>`).join("")}</div>
        <div class="actions"><button type="button" data-reseller-guide>${t("Download the guide (without the key)")}</button>
          <button type="submit" class="primary">${live ? t("New key for the bands ticked") : t("Create a key")}</button></div></form>
      <table><thead><tr><th>${t("Bands")}</th><th>${t("Prefix")}</th><th>${t("Created")}</th><th>${t("Made by")}</th><th>${t("Last used")}</th><th></th></tr></thead><tbody>` +
      (keys.map(k => `<tr class="${k.revoked_at ? "muted" : ""}"><td>${k.bands.map(b => esc(bands.label(b))).join("、")}</td><td><code>${esc(k.prefix)}…</code></td><td>${when(k.created_at)}</td><td>${esc(madeBy(k.created_by))}</td><td>${when(k.last_used_at) || t("never")}</td>
        <td class="actions-cell">${k.revoked_at ? t("revoked {time}", { time: when(k.revoked_at) }) : `<button class="act danger" data-revoke-member-key="${k.id}">${t("revoke")}</button>`}</td></tr>`).join("")
        || `<tr><td colspan="6" class="muted">${t("no key yet")}</td></tr>`) + "</tbody></table>";
  } else {
    const rows = await admin("GET", `audit?user_id=${u.id}&limit=200`);
    html = `<table><thead><tr><th>${t("Time")}</th><th>${t("Actor")}</th><th>${t("Action")}</th><th>${t("Detail")}</th><th>IP</th></tr></thead><tbody>` +
      rows.map(r => `<tr><td class="date">${when(r.at)}</td><td>${esc(r.actor)}</td><td>${esc(r.action)}</td><td class="detail">${auditDetail(r.detail)}</td><td>${esc(r.ip)}</td></tr>`).join("") + "</tbody></table>";
  }
  if (open && open.id === u.id && open.tab === tab) $("member-tab").innerHTML = html;
}

// an audit entry's detail: short ones as they are, a longer one as a line that opens to all of it
function auditDetail(detail) {
  const entries = Object.entries(detail || {});
  if (!entries.length) return "";
  const line = entries.map(([key, value]) => `${key}: ${value !== null && typeof value === "object" ? JSON.stringify(value) : value}`).join(" · ");
  if (line.length <= 90) return esc(line);
  return `<details class="audit-detail"><summary>${esc(line.slice(0, 90))}…</summary><pre>${esc(JSON.stringify(detail, null, 1))}</pre></details>`;
}

// a change the member's panel made: done, the panel shows the member again (on that tab),
// unless the admin closed it meanwhile
async function change(action, success, tab = open.tab) {
  const id = open.id;
  let done = false;
  await run(async () => { await action(); done = true; }, success);
  if (done && open && open.id === id && panelOpen()) openMember(id, tab);
}

function saveProfile(form) {
  const u = member(open.id), body = {}, value = name => form.elements.namedItem(name);
  for (const name of ["phone", "email", "name", "address", "note"]) {
    const text = value(name).value.trim();
    if (text !== (u[name] || "")) body[name] = text === "" && (name === "phone" || name === "email") ? null : text;
  }
  if (value("tier").value !== u.tier) body.tier = value("tier").value;
  if (!value("status").disabled && value("status").value !== u.status) body.status = value("status").value;
  const paid = value("paid_until");
  if (!paid.disabled && (paid.value || null) !== (u.paid_until || null)) body.paid_until = paid.value || null;
  if (u.lifetime && body.tier && !lifetime(body.tier) && !paid.value) return toast(t("Leaving lifetime needs a paid-until date."), true);
  if (Number(value("device_limit").value) !== u.device_limit) body.device_limit = Number(value("device_limit").value);
  const partner = value("referred_by").value ? Number(value("referred_by").value) : null;
  if (partner !== u.referred_by) body.referred_by = partner;
  if ((value("onboarded_on").value || null) !== (u.onboarded_on || null)) body.onboarded_on = value("onboarded_on").value || null;
  if (!Object.keys(body).length) return toast(t("Nothing changed."));
  change(() => admin("PATCH", `users/${u.id}`, body), t("Saved"));
}

async function remove(u) {
  const paid = (await admin("GET", `payments?user_id=${u.id}`)).reduce((sum, p) => sum + p.amount, 0);
  const answer = await ask({ title: t("Delete member {id}?", { id: u.id }),
    text: t("{account}: the account, its devices and its trial applications go; the phone may apply again. Payments stay in the revenue report.", { account: u.phone || u.email })
      + (paid > 0 ? "\n" + t("It paid {amount} in all; its payments stay in the reports and the revenue share.", { amount: paid }) : ""),
    fields: [{ name: "number", label: t("This cannot be undone. Type the member number {id} to delete it", { id: u.id }) }],
    ok: t("delete"), danger: true,
    check: values => String(values.number ?? "").trim() === String(u.id) ? "" : t("The number does not match.") });
  if (!answer) return;
  await run(() => admin("DELETE", `users/${u.id}`), t("Member deleted"));
  open = null;
  closeModal();
}

// who made a key or opened a member (its registered_via): the console, the admin token (the
// local console, the command line), the app's registration
export function madeBy(actor) {
  if (actor === "console") return t("the web console");
  if (actor === "admin" || actor.startsWith("key:")) return t("the admin token (local console)");
  if (actor === "app") return t("registered in the app");
  return actor || t("not recorded");
}

// the members' address, which the guide names (never the console's)
function appAddress() {
  const state = data.state || {};
  return (state.overview && state.overview.app_url) || (hosted ? location.origin : state.server_url);
}

function guide(u, key, bandKeys) {
  const name = u.name || u.phone || u.email;
  const date = new Date().toLocaleDateString("sv-SE");
  saveFile(`${t("signal API guide")}-${name}-${date}.html`,
    guideHtml({ server: appAddress(), key, name, date, bands: bandKeys.map(b => [b, bands.label(b)]) }),
    "text/html;charset=utf-8");
}

async function makeKey(u, bandKeys) {
  if (!bandKeys.length) return toast(t("Tick at least one band."), true);
  const live = (await admin("GET", `users/${u.id}/keys`)).find(k => !k.revoked_at);
  if (live && !await confirmed(t("A new key for member {id}?", { id: u.id }),
    t("Its key now stops at once: its systems need the new one."), { ok: t("New key"), danger: true })) return;
  let made;
  await change(async () => { made = await admin("POST", `users/${u.id}/keys`, { bands: bandKeys }); }, t("Key created"), "keys");
  if (!made) return;
  const answer = await ask({ title: t("The key for {name}", { name: u.name || u.phone || u.email }),
    text: t("Shown only now. Send it to the reseller with the guide: OK saves the guide with the key, the address and the bands in it."),
    fields: [{ name: "key", label: t("API key"), value: made.key }], ok: t("Save the guide") });
  if (answer) guide(u, made.key, made.api_key.bands);
}

async function block(u) {
  const answer = await ask({ title: t("Put member {id} on the blacklist?", { id: u.id }),
    text: t("It is logged out, its pending order rejected, and its phone and email may not log in, apply, register or order again."),
    fields: [{ name: "note", label: t("Reason (only you see it)") }], ok: t("blacklist"), danger: true });
  if (answer) change(() => admin("POST", "blocklist", { user_id: u.id, note: answer.note || "" }), t("On the blacklist"));
}

async function unblock(entryId, after) {
  if (await confirmed(t("Take this off the blacklist?"), t("A member is active again and logs in anew."), { ok: t("take off the blacklist") })) {
    after(() => admin("DELETE", `blocklist/${entryId}`), t("Taken off the blacklist"));
  }
}

export function bind() {
  $("user-form").onsubmit = event => {
    event.preventDefault();
    const values = formJson(event.target, ["months", "device_limit", "referred_by"]);
    values.paid = values.paid === "yes";
    if (values.paid) { delete values.months; delete values.paid_until; }
    run(() => admin("POST", "users", values).then(() => { event.target.reset(); paidChoice(); }), t("Member added"));
  };
  $("block-form").onsubmit = async event => {
    event.preventDefault();
    const values = formJson(event.target, []);
    if (await confirmed(t("Put {account} on the blacklist?", { account: values.account }),
      t("If it is a member's, the member is disabled and logged out."), { ok: t("blacklist"), danger: true })) {
      run(() => admin("POST", "blocklist", values).then(() => event.target.reset()), t("On the blacklist"));
    }
  };

  $("member-states").addEventListener("click", event => {
    const value = event.target.closest("[data-chip]")?.dataset.chip;
    if (value) { view.state = value; firstPage("members"); members(); }
  });
  $("member-tier").onchange = event => { view.tier = event.target.value; firstPage("members"); members(); };
  $("member-band").onchange = event => { view.band = event.target.value; firstPage("members"); members(); };
  $("member-search").oninput = event => { view.query = event.target.value; firstPage("members"); members(); };

  $("users").addEventListener("click", async event => {
    const d = event.target.dataset;
    if (d.manage) {
      openMember(d.manage);
    } else if (d.bandApprove || d.bandReject) {
      const u = member(d.bandApprove || d.bandReject), approve = Boolean(d.bandApprove);
      if (await confirmed(t(approve ? "Move member {id} to {to}?" : "Keep member {id} in {from}?", { id: u.id, from: bands.label(u.band), to: bands.label(u.band_request) }),
        t(approve ? "From then on it gets the tickets of {to} only (it was in {from})." : "It asked for {to}; it stays in {from}.",
          { from: bands.label(u.band), to: bands.label(u.band_request) }), { ok: t(approve ? "approve" : "reject"), danger: !approve })) {
        run(() => admin("POST", `users/${u.id}/band-request`, { approve }), t(approve ? "Band changed" : "Request rejected"));
      }
    } else if (d.unblock) {
      unblock(d.unblock, run);
    }
  });

  // the member's panel (in the dialog box outside the tab)
  $("modal").addEventListener("click", async event => {
    const d = event.target.dataset;
    if (!open) return;
    const u = member(open.id);
    try {
      if (d.memberTab) {
        openMember(open.id, d.memberTab);
      } else if (d.plansDevice) {
        const listed = new Set(data.settings.plans_devices || []);
        if (listed.has(d.plansDevice)) listed.delete(d.plansDevice); else listed.add(d.plansDevice);
        change(() => admin("PATCH", "settings", { plans_devices: [...listed] }),
          t(listed.has(d.plansDevice) ? "开通 / 续费 shown on this device" : "开通 / 续费 hidden on this device"));
      } else if (d.unbind) {
        if (await confirmed(t("Unbind this device?"), t("It is logged out immediately."), { ok: t("unbind"), danger: true })) {
          change(() => admin("DELETE", `users/${u.id}/devices?device_id=${encodeURIComponent(d.unbind)}`), t("Device unbound"));
        }
      } else if ("resellerGuide" in d) {
        const live = (await admin("GET", `users/${u.id}/keys`)).find(k => !k.revoked_at);
        guide(u, "", live ? live.bands : [u.band]);
      } else if (d.revokeMemberKey) {
        if (await confirmed(t("Revoke this key?"), t("The reseller's systems using it stop at once."), { ok: t("revoke"), danger: true })) {
          change(() => admin("DELETE", `users/${u.id}/keys/${d.revokeMemberKey}`), t("Key revoked"));
        }
      } else if (d.blockMember) {
        await block(u);
      } else if (d.unblockMember) {
        const entry = data.blocklist.find(b => b.user_id === u.id);
        if (entry) unblock(entry.id, change);
      } else if (d.deleteMember) {
        await remove(u);
      }
    } catch (error) { if (!error.signedOut) toast(error.message, true); }
  });
  $("paid-select").onchange = paidChoice;
  $("tier-select").addEventListener("change", paidChoice);
  $("modal").addEventListener("change", event => {
    if (event.target.name === "mode" && event.target.form?.id === "renew-form") {
      const form = event.target.form, paid = event.target.value === "periods";
      form.elements.namedItem("periods").disabled = !paid;
      form.elements.namedItem("months").disabled = paid;
    }
    // a lifetime tier has no expiry; leaving it needs one
    if (event.target.name === "tier" && event.target.form?.id === "member-form") {
      event.target.form.elements.namedItem("paid_until").disabled = lifetime(event.target.value);
    }
  });
  $("modal").addEventListener("submit", event => {
    if (!open) return;
    if (event.target.id === "member-form") {
      event.preventDefault();
      saveProfile(event.target);
    } else if (event.target.id === "renew-form") {
      event.preventDefault();
      const values = formJson(event.target, ["periods", "months"]);
      const body = values.mode === "periods" ? { periods: values.periods, note: values.note } : { months: values.months, note: values.note };
      change(() => admin("POST", `users/${open.id}/renew`, body), t("Renewed"));
    } else if (event.target.id === "member-key-form") {
      event.preventDefault();
      makeKey(member(open.id), [...event.target.querySelectorAll("[name=band]:checked")].map(box => box.value));
    }
  });
}
