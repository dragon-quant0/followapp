// The API keys tab: publish keys for the quant system, member keys for resellers.
import { admin } from "./api.js";
import { esc, formJson, modal, run, when } from "./ui.js";

const $ = id => document.getElementById(id);

export async function refresh() {
  const keys = await admin("GET", "keys");
  $("key-rows").innerHTML = keys.map(k => `
    <tr class="${k.revoked_at ? "muted" : ""}"><td>${k.id}</td><td>${esc(k.name)}</td><td>${esc(k.scope)}</td><td>${k.user_id ?? ""}</td><td><code>${esc(k.prefix)}…</code></td>
      <td>${when(k.created_at)}</td><td>${when(k.last_used_at) || "never"}</td>
      <td>${k.revoked_at ? "revoked " + when(k.revoked_at) : `<button class="act" data-revoke="${k.id}">revoke</button>`}</td></tr>`).join("") ||
    '<tr><td colspan="8" class="muted">no key yet</td></tr>';
}

export function bind() {
  $("key-form").onsubmit = event => {
    event.preventDefault();
    const data = formJson(event.target, ["user_id"]);
    run(() => admin("POST", "keys", data).then(created => {
      event.target.reset();
      modal(`<h3>API key ${created.api_key.id} (${esc(created.api_key.scope)})</h3><p>Copy it now; it is not shown again.</p><p><code>${esc(created.key)}</code></p>`);
    }), "Key created");
  };

  $("keys").addEventListener("click", event => {
    const d = event.target.dataset;
    if (d.revoke && confirm(`Revoke key ${d.revoke}? Whatever uses it stops working at once.`)) {
      run(() => admin("DELETE", `keys/${d.revoke}`), "Key revoked");
    }
  });
}
