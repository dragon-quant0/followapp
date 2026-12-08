// The Users tab: adding members, their tier, status, expiry, devices, payments
// and audit trail. The tiers and their labels come from the server's plans.
import { admin } from "./api.js";
import { setTierLabels, t, tierName } from "./i18n.js";
import { closeModal, esc, formJson, modal, run, toast, when } from "./ui.js";

const $ = id => document.getElementById(id);
let users = [], tiers = [];

export async function refresh() {
  let partners, plans;
  [users, partners, plans] = await Promise.all([admin("GET", "users"), admin("GET", "partners"), admin("GET", "plans")]);
  setTierLabels(plans);
  tiers = plans.map(p => p.tier);
  const select = $("tier-select"), chosen = select.value || "mid";
  select.innerHTML = plans.map(p => `<option value="${p.tier}" ${p.tier === chosen ? "selected" : ""}>${esc(tierName(p.tier))}</option>`).join("");
  const partnerName = id => (partners.find(p => p.id === id) || {}).name || "";
  $("partner-select").innerHTML = '<option value="">—</option>' + partners.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("");
  $("user-rows").innerHTML = users.map(u => `
    <tr>
      <td>${u.id}</td><td>${esc(u.phone || "")}${u.phone && u.email ? "<br>" : ""}${esc(u.email || "")}${u.registered_via === "app" ? ` <span class="muted">(${t("app")})</span>` : ""}</td><td>${esc(u.name)}</td>
      <td><select data-tier="${u.id}">${tiers.map(tier => `<option value="${tier}" ${tier === u.tier ? "selected" : ""}>${esc(tierName(tier))}</option>`).join("")}</select></td>
      <td><select data-status="${u.id}">${["active", "paused", "disabled"].map(s => `<option value="${s}" ${s === u.status ? "selected" : ""}>${t(s)}</option>`).join("")}</select></td>
      <td class="date">${u.lifetime ? t("lifetime") : `<a href="#" data-expiry="${u.id}" data-current="${u.paid_until}">${u.paid_until}</a>`}</td>
      <td><a href="#" data-limit="${u.id}" data-current="${u.device_limit}">${u.device_limit || t("any")}</a></td>
      <td>${u.entitled ? `<span class="ok">${t("yes")}</span>` : `<span class="bad">${t("no")}</span>`}</td>
      <td class="date">${u.onboarded_on || ""}</td><td>${esc(partnerName(u.referred_by))}</td>
      <td>${u.lifetime ? "" : `<button class="act" data-renew="${u.id}">${t("renew")}</button>`}
          <button class="act" data-devices="${u.id}">${t("devices")}</button><button class="act" data-onboard="${u.id}">${t("onboarded")}</button>
          <button class="act" data-password="${u.id}">${t("password")}</button><button class="act" data-audit="${u.id}">${t("audit")}</button><button class="act" data-payments="${u.id}">${t("payments")}</button></td>
    </tr>`).join("");
}

export function memberName(id) {
  const u = users.find(user => user.id === id);
  return u ? `${u.id} ${u.phone || u.email || ""} ${u.name || ""}` : String(id);
}

async function showDevices(userId) {
  const devices = await admin("GET", `users/${userId}/devices`);
  modal(`<h3>${t("Devices of member {id}", { id: userId })}</h3><table><tr><th>${t("Device")}</th><th>${t("Platform")}</th><th>${t("Bound")}</th><th>${t("Last seen")}</th><th>${t("Push")}</th><th></th></tr>` +
    devices.map(x => `<tr><td>${esc(x.device_name)}<br><span class="muted">${esc(x.device_id)}</span></td><td>${esc(x.platform)}</td><td>${when(x.bound_at)}</td><td>${when(x.last_seen)}</td><td>${x.push_registered ? t("yes") : t("no")}</td>
      <td><button class="act" data-unbind="${userId}" data-device="${esc(x.device_id)}">${t("unbind")}</button></td></tr>`).join("") + "</table>");
}

export function bind() {
  $("user-form").onsubmit = event => {
    event.preventDefault();
    const data = formJson(event.target, ["months", "amount", "device_limit", "referred_by"]);
    run(() => admin("POST", "users", data).then(() => event.target.reset()), t("Member added"));
  };

  $("users").addEventListener("click", async event => {
    const d = event.target.dataset;
    try {
      if (d.expiry) {
        event.preventDefault();
        const day = prompt(t("Paid until (YYYY-MM-DD)"), d.current);
        if (day) run(() => admin("PATCH", `users/${d.expiry}`, { paid_until: day }), t("Expiry changed"));
      } else if (d.limit) {
        event.preventDefault();
        const value = prompt(t("Device limit (0 = any number; lowering it keeps the most recently used devices)"), d.current);
        if (value !== null && value !== "") run(() => admin("PATCH", `users/${d.limit}`, { device_limit: Number(value) }), t("Device limit changed"));
      } else if (d.renew) {
        const months = Number(prompt(t("Renew by how many months?"), "1"));
        if (!months) return;
        const amount = Number(prompt(t("Amount received"), "0") || 0);
        run(() => admin("POST", `users/${d.renew}/renew`, { months, amount }), t("Renewed"));
      } else if (d.devices) {
        await showDevices(d.devices);
      } else if (d.onboard) {
        const day = prompt(t("On-site installation done on (YYYY-MM-DD)"), new Date().toISOString().slice(0, 10));
        if (day) run(() => admin("PATCH", `users/${d.onboard}`, { onboarded_on: day }), t("Saved"));
      } else if (d.password) {
        const password = prompt(t("New password (at least 6 characters); the member is logged out everywhere:"));
        if (password) run(() => admin("PATCH", `users/${d.password}`, { password }), t("Password changed"));
      } else if (d.audit) {
        const rows = await admin("GET", `audit?user_id=${d.audit}&limit=200`);
        modal(`<h3>${t("Audit trail of member {id}", { id: d.audit })}</h3><table><tr><th>${t("Time")}</th><th>${t("Actor")}</th><th>${t("Action")}</th><th>${t("Detail")}</th><th>IP</th></tr>` +
          rows.map(r => `<tr><td>${when(r.at)}</td><td>${esc(r.actor)}</td><td>${esc(r.action)}</td><td><code>${esc(JSON.stringify(r.detail))}</code></td><td>${esc(r.ip)}</td></tr>`).join("") + "</table>");
      } else if (d.payments) {
        const rows = await admin("GET", `payments?user_id=${d.payments}`);
        modal(`<h3>${t("Payments of member {id}", { id: d.payments })}</h3><table><tr><th>${t("Paid on")}</th><th>${t("Kind")}</th><th>${t("Tier")}</th><th>${t("Months")}</th><th>${t("Amount")}</th><th>${t("Note")}</th></tr>` +
          rows.map(r => `<tr><td class="date">${r.paid_on}</td><td>${esc(t(r.kind))}</td><td>${esc(tierName(r.tier))}</td><td>${r.months ?? t("lifetime")}</td><td>${r.amount}</td><td>${esc(r.note)}</td></tr>`).join("") + "</table>");
      }
    } catch (error) { if (!error.signedOut) toast(error.message, true); }
  });

  // the device list is in the dialog, outside the tab
  $("modal").addEventListener("click", async event => {
    const d = event.target.dataset;
    if (!d.unbind || !confirm(t("Unbind this device? It is logged out immediately."))) return;
    try {
      await admin("DELETE", `users/${d.unbind}/devices?device_id=${encodeURIComponent(d.device)}`);
      closeModal(); toast(t("Device unbound"));
    } catch (error) { if (!error.signedOut) toast(error.message, true); }
  });

  $("users").addEventListener("change", event => {
    const d = event.target.dataset;
    if (d.status) run(() => admin("PATCH", `users/${d.status}`, { status: event.target.value }), t("Status changed"));
    if (d.tier) {
      const tier = event.target.value, body = { tier };
      if (tier !== "vvip" && users.find(u => u.id === Number(d.tier)).lifetime) {
        body.paid_until = prompt(t("Leaving lifetime: paid until (YYYY-MM-DD)?"));
        if (!body.paid_until) return refresh();
      }
      run(() => admin("PATCH", `users/${d.tier}`, body), t("Tier changed"));
    }
  });
}
