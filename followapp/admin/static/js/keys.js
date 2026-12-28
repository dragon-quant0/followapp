// The API keys tab, only in the local console (the admin token): every key made so far
// (publish keys for the quant system, admin keys, resellers' keys, the revenue share's
// read-only links) with who made it, and the members added in the last 30 days: what to
// look over, and undo, when the console's password may have leaked; new publish and admin keys.
import { admin } from "./api.js";
import * as bands from "./bands.js";
import { t, tierName } from "./i18n.js";
import { data } from "./store.js";
import { confirmed, esc, formJson, panel, run, when } from "./ui.js";
import { madeBy, memberName, openMember } from "./users.js";

const $ = id => document.getElementById(id);
const RECENT_DAYS = 30;

// whom a key serves: a reseller and its bands, a person with the revenue share's link
function serves(k) {
  if (k.scope === "member") return `${esc(memberName(k.user_id))}<br><span class="muted">${k.bands.map(b => esc(bands.label(b))).join("、")}</span>`;
  if (k.scope === "share") return t("revenue share, read only");
  return "";
}

export function render() {
  const keys = [...(data.keys || [])].reverse();
  $("key-rows").innerHTML = keys.map(k => `
    <tr class="${k.revoked_at ? "muted" : ""}"><td>${k.id}</td><td>${esc(k.name)}</td><td>${esc(k.scope)}</td><td>${serves(k)}</td><td>${esc(madeBy(k.created_by))}</td><td><code>${esc(k.prefix)}…</code></td>
      <td>${when(k.created_at)}</td><td>${when(k.last_used_at) || t("never")}</td>
      <td class="actions-cell">${k.revoked_at ? t("revoked {time}", { time: when(k.revoked_at) }) : `<button class="act danger" data-revoke="${k.id}">${t("revoke")}</button>`}</td></tr>`).join("") ||
    `<tr><td colspan="9" class="muted">${t("no key yet")}</td></tr>`;
  const since = new Date(Date.now() - RECENT_DAYS * 86400000).toISOString();
  const recent = (data.users || []).filter(u => u.created_at >= since).sort((a, b) => b.id - a.id);
  $("recent-member-rows").innerHTML = recent.map(u => `
    <tr><td>${when(u.created_at)}</td><td>${u.id}</td><td>${esc(u.phone || u.email || "")}</td><td>${esc(u.name)}</td><td>${esc(tierName(u.tier))}</td>
      <td>${esc(madeBy(u.registered_via))}</td><td>${u.entitled ? `<span class="ok">${t("yes")}</span>` : `<span class="bad">${t("no")}</span>`}</td>
      <td class="actions-cell"><button class="act" data-manage-member="${u.id}">${t("manage")}</button></td></tr>`).join("") ||
    `<tr><td colspan="8" class="muted">${t("no member added in these days")}</td></tr>`;
}

export function bind() {
  $("key-form").onsubmit = event => {
    event.preventDefault();
    const data = formJson(event.target, []);
    run(() => admin("POST", "keys", data).then(created => {
      event.target.reset();
      panel(t("API key {id} ({scope})", { id: created.api_key.id, scope: created.api_key.scope }),
        `<p>${t("Copy it now; it is not shown again.")}</p><p><code>${esc(created.key)}</code></p>`);
    }), t("Key created"));
  };

  $("keys").addEventListener("click", async event => {
    const d = event.target.dataset;
    if (d.manageMember) openMember(d.manageMember);
    if (d.revoke && await confirmed(t("Revoke key {id}?", { id: d.revoke }), t("Whatever uses it stops working at once."),
      { ok: t("revoke"), danger: true })) run(() => admin("DELETE", `keys/${d.revoke}`), t("Key revoked"));
  });
}
