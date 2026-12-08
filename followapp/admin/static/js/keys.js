// The API keys tab: publish keys for the quant system, member keys for resellers.
import { admin } from "./api.js";
import { t } from "./i18n.js";
import { data } from "./store.js";
import { confirmed, esc, formJson, panel, run, when } from "./ui.js";

const $ = id => document.getElementById(id);

export function render() {
  const keys = data.keys || [];
  $("key-rows").innerHTML = keys.map(k => `
    <tr class="${k.revoked_at ? "muted" : ""}"><td>${k.id}</td><td>${esc(k.name)}</td><td>${esc(k.scope)}</td><td>${k.user_id ?? ""}</td><td><code>${esc(k.prefix)}…</code></td>
      <td>${when(k.created_at)}</td><td>${when(k.last_used_at) || t("never")}</td>
      <td class="actions-cell">${k.revoked_at ? t("revoked {time}", { time: when(k.revoked_at) }) : `<button class="act danger" data-revoke="${k.id}">${t("revoke")}</button>`}</td></tr>`).join("") ||
    `<tr><td colspan="8" class="muted">${t("no key yet")}</td></tr>`;
}

export function bind() {
  $("key-form").onsubmit = event => {
    event.preventDefault();
    const data = formJson(event.target, ["user_id"]);
    run(() => admin("POST", "keys", data).then(created => {
      event.target.reset();
      panel(t("API key {id} ({scope})", { id: created.api_key.id, scope: created.api_key.scope }),
        `<p>${t("Copy it now; it is not shown again.")}</p><p><code>${esc(created.key)}</code></p>`);
    }), t("Key created"));
  };

  $("keys").addEventListener("click", async event => {
    const d = event.target.dataset;
    if (d.revoke && await confirmed(t("Revoke key {id}?", { id: d.revoke }), t("Whatever uses it stops working at once."),
      { ok: t("revoke"), danger: true })) run(() => admin("DELETE", `keys/${d.revoke}`), t("Key revoked"));
  });
}
