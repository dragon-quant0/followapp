// The Revenue share tab: a month's report (followapp/shares.py, drawn by sharereport.js), the
// split (a new one holds from this month on, the months before keep theirs), and the
// read-only links of the people who share the revenue.
import { admin, hosted } from "./api.js";
import { t } from "./i18n.js";
import { historyHtml, months, reportHtml } from "./sharereport.js";
import { data, shareMonth } from "./store.js";
import { ask, confirmed, esc, run, toast, when } from "./ui.js";

const $ = id => document.getElementById(id);
// the split being edited (a redraw keeps it until it is saved)
let editing = false;

function latest() {
  const splits = data.shares.splits;
  return splits.length ? splits[splits.length - 1].holders : [{ name: "", pct: 100 }];
}

function rowsHtml(rows) {
  return rows.map((h, i) => `<div class="share-row">
    <input name="holder" value="${esc(h.name)}" placeholder="${esc(t("Name"))}" maxlength="50" required>
    <input name="pct" type="number" min="0.01" max="100" step="0.01" value="${h.pct ?? ""}" required><span>%</span>
    <button type="button" class="act" data-remove-row="${i}">${t("remove")}</button></div>`).join("");
}

function rows() {
  return [...$("share-rows").querySelectorAll(".share-row")].map(row => ({
    name: row.querySelector("[name=holder]").value.trim(), pct: Number(row.querySelector("[name=pct]").value) }));
}

function total() {
  const sum = Math.round(rows().reduce((all, h) => all + (h.pct || 0), 0) * 100) / 100;
  $("share-total").textContent = t("{sum}% in all", { sum });
  $("share-total").className = sum === 100 ? "ok" : "bad";
  $("share-save").disabled = sum !== 100;
}

export function render() {
  const report = data.sharereport;
  $("share-month").innerHTML = months(report).map(m => `<option ${m === report.month ? "selected" : ""}>${m}</option>`).join("");
  $("share-report").innerHTML = reportHtml(report);
  $("share-history").innerHTML = historyHtml(data.shares.splits);
  if (!editing) $("share-rows").innerHTML = rowsHtml(latest());
  total();
  $("viewer-rows").innerHTML = data.shares.viewers.map(v => `<tr class="${v.revoked_at ? "muted" : ""}"><td>${esc(v.name)}</td>
    <td>${when(v.created_at)}</td><td>${when(v.last_used_at) || "—"}</td>
    <td class="actions-cell">${v.revoked_at ? t("revoked") : `<button class="act danger" data-revoke-viewer="${v.id}">${t("revoke")}</button>`}</td></tr>`).join("")
    || `<tr><td colspan="4" class="muted">${t("No link yet.")}</td></tr>`;
}

export function bind() {
  $("share-month").onchange = event => shareMonth(event.target.value).catch(error => toast(error.message, true));
  $("share-rows").addEventListener("input", () => { editing = true; total(); });
  $("share-add").onclick = () => {
    editing = true;
    $("share-rows").innerHTML = rowsHtml([...rows(), { name: "", pct: "" }]);
    total();
  };
  $("share-rows").addEventListener("click", event => {
    const index = event.target.dataset.removeRow;
    if (index === undefined) return;
    editing = true;
    $("share-rows").innerHTML = rowsHtml(rows().filter((_, i) => i !== Number(index)));
    total();
  });
  $("share-form").onsubmit = async event => {
    event.preventDefault();
    const holders = rows(), note = event.target.elements.namedItem("note").value.trim();
    const month = new Date().toLocaleDateString("sv-SE").slice(0, 7);
    if (await confirmed(t("Save this split?"), holders.map(h => `${h.name} ${h.pct}%`).join(" · ") + "\n" +
      t("It holds from {month} on; the months before keep theirs.", { month }), { ok: t("Save the split") })) {
      run(() => admin("POST", "shares", { holders, note }).then(() => { editing = false; event.target.reset(); }), t("Split saved"));
    }
  };
  $("viewer-form").onsubmit = async event => {
    event.preventDefault();
    const name = event.target.elements.namedItem("name").value.trim();
    let created;
    await run(async () => { created = await admin("POST", "shares/viewers", { name }); event.target.reset(); }, t("Link created"));
    if (!created) return;
    const origin = hosted ? location.origin : data.state.server_url;
    await ask({ title: t("The link for {name}", { name }),
      text: t("Send it to {name}: it opens the revenue share, read only. It is shown only now.", { name }),
      fields: [{ name: "link", label: t("Link"), value: `${origin}/console/share#k=${created.key}` }], ok: t("Done") });
  };
  $("viewer-rows").addEventListener("click", async event => {
    const id = event.target.dataset.revokeViewer;
    if (id && await confirmed(t("Revoke this link?"), t("It no longer opens the report."), { ok: t("revoke"), danger: true })) {
      run(() => admin("DELETE", `shares/viewers/${id}`), t("Link revoked"));
    }
  });
}
