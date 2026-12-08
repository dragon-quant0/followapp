// The Users tab: adding members, their tier, status, expiry, devices, payments
// and audit trail. The tiers and their labels come from the server's plans.
import { admin } from "./api.js";
import { closeModal, esc, formJson, modal, run, toast, when } from "./ui.js";

const $ = id => document.getElementById(id);
let users = [], tiers = [];

export async function refresh() {
  let partners, plans;
  [users, partners, plans] = await Promise.all([admin("GET", "users"), admin("GET", "partners"), admin("GET", "plans")]);
  tiers = plans.map(p => p.tier);
  const select = $("tier-select"), chosen = select.value || "mid";
  select.innerHTML = plans.map(p => `<option value="${p.tier}" ${p.tier === chosen ? "selected" : ""}>${p.tier} · ${esc(p.label)}</option>`).join("");
  const partnerName = id => (partners.find(p => p.id === id) || {}).name || "";
  $("partner-select").innerHTML = '<option value="">—</option>' + partners.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("");
  $("user-rows").innerHTML = users.map(u => `
    <tr>
      <td>${u.id}</td><td>${esc(u.phone || "")}${u.phone && u.email ? "<br>" : ""}${esc(u.email || "")}${u.registered_via === "app" ? ' <span class="muted">(app)</span>' : ""}</td><td>${esc(u.name)}</td>
      <td><select data-tier="${u.id}">${tiers.map(t => `<option value="${t}" ${t === u.tier ? "selected" : ""}>${t}</option>`).join("")}</select> ${esc(u.tier_label)}</td>
      <td><select data-status="${u.id}">${["active", "paused", "disabled"].map(s => `<option ${s === u.status ? "selected" : ""}>${s}</option>`).join("")}</select></td>
      <td>${u.lifetime ? "lifetime" : `<a href="#" data-expiry="${u.id}" data-current="${u.paid_until}">${u.paid_until}</a>`}</td>
      <td><a href="#" data-limit="${u.id}" data-current="${u.device_limit}">${u.device_limit || "any"}</a></td>
      <td>${u.entitled ? '<span class="ok">yes</span>' : '<span class="bad">no</span>'}</td>
      <td>${u.onboarded_on || ""}</td><td>${esc(partnerName(u.referred_by))}</td>
      <td>${u.lifetime ? "" : `<button class="act" data-renew="${u.id}">renew</button>`}
          <button class="act" data-devices="${u.id}">devices</button><button class="act" data-onboard="${u.id}">onboarded</button>
          <button class="act" data-password="${u.id}">password</button><button class="act" data-audit="${u.id}">audit</button><button class="act" data-payments="${u.id}">payments</button></td>
    </tr>`).join("");
}

export function memberName(id) {
  const u = users.find(user => user.id === id);
  return u ? `${u.id} ${u.phone || u.email || ""} ${u.name || ""}` : String(id);
}

async function showDevices(userId) {
  const devices = await admin("GET", `users/${userId}/devices`);
  modal(`<h3>Devices of member ${userId}</h3><table><tr><th>Device</th><th>Platform</th><th>Bound</th><th>Last seen</th><th>Push</th><th></th></tr>` +
    devices.map(x => `<tr><td>${esc(x.device_name)}<br><span class="muted">${esc(x.device_id)}</span></td><td>${esc(x.platform)}</td><td>${when(x.bound_at)}</td><td>${when(x.last_seen)}</td><td>${x.push_registered ? "yes" : "no"}</td>
      <td><button class="act" data-unbind="${userId}" data-device="${esc(x.device_id)}">unbind</button></td></tr>`).join("") + "</table>");
}

export function bind() {
  $("user-form").onsubmit = event => {
    event.preventDefault();
    const data = formJson(event.target, ["months", "amount", "device_limit", "referred_by"]);
    run(() => admin("POST", "users", data).then(() => event.target.reset()), "Member added");
  };

  $("users").addEventListener("click", async event => {
    const d = event.target.dataset;
    try {
      if (d.expiry) {
        event.preventDefault();
        const day = prompt("Paid until (YYYY-MM-DD)", d.current);
        if (day) run(() => admin("PATCH", `users/${d.expiry}`, { paid_until: day }), "Expiry changed");
      } else if (d.limit) {
        event.preventDefault();
        const value = prompt("Device limit (0 = any number; lowering it keeps the most recently used devices)", d.current);
        if (value !== null && value !== "") run(() => admin("PATCH", `users/${d.limit}`, { device_limit: Number(value) }), "Device limit changed");
      } else if (d.renew) {
        const months = Number(prompt("Renew by how many months?", "1"));
        if (!months) return;
        const amount = Number(prompt("Amount received", "0") || 0);
        run(() => admin("POST", `users/${d.renew}/renew`, { months, amount }), "Renewed");
      } else if (d.devices) {
        await showDevices(d.devices);
      } else if (d.onboard) {
        const day = prompt("On-site installation done on (YYYY-MM-DD)", new Date().toISOString().slice(0, 10));
        if (day) run(() => admin("PATCH", `users/${d.onboard}`, { onboarded_on: day }), "Saved");
      } else if (d.password) {
        const password = prompt("New password (at least 6 characters); the member is logged out everywhere:");
        if (password) run(() => admin("PATCH", `users/${d.password}`, { password }), "Password changed");
      } else if (d.audit) {
        const rows = await admin("GET", `audit?user_id=${d.audit}&limit=200`);
        modal(`<h3>Audit trail of member ${d.audit}</h3><table><tr><th>Time</th><th>Actor</th><th>Action</th><th>Detail</th><th>IP</th></tr>` +
          rows.map(r => `<tr><td>${when(r.at)}</td><td>${esc(r.actor)}</td><td>${esc(r.action)}</td><td><code>${esc(JSON.stringify(r.detail))}</code></td><td>${esc(r.ip)}</td></tr>`).join("") + "</table>");
      } else if (d.payments) {
        const rows = await admin("GET", `payments?user_id=${d.payments}`);
        modal(`<h3>Payments of member ${d.payments}</h3><table><tr><th>Paid on</th><th>Kind</th><th>Tier</th><th>Months</th><th>Amount</th><th>Note</th></tr>` +
          rows.map(r => `<tr><td>${r.paid_on}</td><td>${esc(r.kind)}</td><td>${esc(r.tier)}</td><td>${r.months ?? "lifetime"}</td><td>${r.amount}</td><td>${esc(r.note)}</td></tr>`).join("") + "</table>");
      }
    } catch (error) { toast(error.message, true); }
  });

  // the device list is in the dialog, outside the tab
  $("modal").addEventListener("click", async event => {
    const d = event.target.dataset;
    if (!d.unbind || !confirm("Unbind this device? It is logged out immediately.")) return;
    try {
      await admin("DELETE", `users/${d.unbind}/devices?device_id=${encodeURIComponent(d.device)}`);
      closeModal(); toast("Device unbound");
    } catch (error) { toast(error.message, true); }
  });

  $("users").addEventListener("change", event => {
    const d = event.target.dataset;
    if (d.status) run(() => admin("PATCH", `users/${d.status}`, { status: event.target.value }), "Status changed");
    if (d.tier) {
      const tier = event.target.value, body = { tier };
      if (tier !== "vvip" && users.find(u => u.id === Number(d.tier)).lifetime) {
        body.paid_until = prompt("Leaving lifetime: paid until (YYYY-MM-DD)?");
        if (!body.paid_until) return refresh();
      }
      run(() => admin("PATCH", `users/${d.tier}`, body), "Tier changed");
    }
  });
}
