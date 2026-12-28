// The quant system's strategies (the strategy label of its tickets) with the capital band
// their code publishes to, and the switch that pauses one: the server refuses a paused
// strategy's new tickets until it is resumed.
import { admin } from "./api.js";
import * as bands from "./bands.js";
import { t } from "./i18n.js";
import { data } from "./store.js";
import { confirmed, esc, run, when } from "./ui.js";

const $ = id => document.getElementById(id);

export function render() {
  const rows = data.strategies;
  $("strategy-rows").innerHTML = rows.map(s => `
    <tr class="${s.paused ? "muted" : ""}"><td>${esc(s.name)}</td><td>${esc(bands.label(s.band))}</td>
      <td>${s.tickets}</td><td class="date">${when(s.last_at)}</td>
      <td>${s.paused ? `<b class="cat-exit">${t("paused")}</b>` : t("publishing")}</td>
      <td class="actions-cell"><button class="act" data-strategy="${esc(s.name)}" data-pause="${s.paused ? "" : "1"}">${s.paused ? t("resume") : t("pause")}</button></td></tr>`).join("") ||
    `<tr><td colspan="6" class="muted">${t("no strategy has published yet")}</td></tr>`;
}

export function bind() {
  $("strategy-rows").addEventListener("click", async event => {
    const d = event.target.dataset;
    if (d.strategy === undefined) return;
    const paused = Boolean(d.pause);
    if (!(await confirmed(t(paused ? "Pause {name}?" : "Resume {name}?", { name: d.strategy }),
      t(paused ? "Its new tickets stop reaching the members until you resume it; those published stay."
        : "Its tickets reach the members again; what changed in the meantime follows after the next close."),
      { ok: t(paused ? "pause" : "resume"), danger: paused }))) return;
    run(() => admin("PATCH", "strategies/" + encodeURIComponent(d.strategy), { paused }), t(paused ? "Strategy paused" : "Strategy resumed"));
  });
}
