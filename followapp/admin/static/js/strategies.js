// The quant system's strategies (the strategy label of its tickets) and the switch that
// pauses one: the server refuses a paused strategy's new tickets until it is resumed.
import { admin } from "./api.js";
import { t } from "./i18n.js";
import { esc, run, when } from "./ui.js";

const $ = id => document.getElementById(id);

export async function refresh() {
  const rows = await admin("GET", "strategies");
  $("strategy-rows").innerHTML = rows.map(s => `
    <tr class="${s.paused ? "muted" : ""}"><td>${esc(s.name)}</td><td>${s.tickets}</td><td class="date">${when(s.last_at)}</td>
      <td>${s.paused ? `<b class="cat-exit">${t("paused")}</b>` : t("publishing")}</td>
      <td><button class="act" data-strategy="${esc(s.name)}" data-pause="${s.paused ? "" : "1"}">${s.paused ? t("resume") : t("pause")}</button></td></tr>`).join("") ||
    `<tr><td colspan="5" class="muted">${t("no strategy has published yet")}</td></tr>`;
}

export function bind() {
  $("strategy-rows").addEventListener("click", event => {
    const d = event.target.dataset;
    if (d.strategy === undefined) return;
    const paused = Boolean(d.pause);
    const question = paused ? "Pause {name}? Its new tickets stop reaching the members until you resume it."
      : "Resume {name}? Its tickets reach the members again; what changed in the meantime follows after the next close.";
    if (!confirm(t(question, { name: d.strategy }))) return;
    run(() => admin("PATCH", "strategies/" + encodeURIComponent(d.strategy), { paused }), t(paused ? "Strategy paused" : "Strategy resumed"));
  });
}
