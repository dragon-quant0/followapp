// The header line (server, members, push, backup) and the Backup tab.
import { api } from "./api.js";
import { esc, run, when } from "./ui.js";

const $ = id => document.getElementById(id);

function pushText(o) {
  const push = o.push || { enabled: o.push_enabled };
  if (!push.enabled) return "push off";
  const limit = push.rate_limit ? `, ${push.rate_limit.remaining}/${push.rate_limit.limit} left this minute` : "";
  if (push.last_error && (!push.last_ok || push.last_error.at > push.last_ok)) {
    return `<span class="bad" title="${esc(push.last_error.message)}">push error ${esc(push.last_error.code ?? push.last_error.status ?? "")} at ${when(push.last_error.at)}</span>${limit}`;
  }
  return `push on${push.last_ok ? " (last " + when(push.last_ok) + ")" : ""}${limit}`;
}

export async function refresh() {
  try {
    const state = await api("GET", "/local/state");
    const o = state.overview;
    const tiers = Object.entries(o.tiers).map(([tier, count]) => `${tier} ${count}`).join(" / ");
    const seats = o.seats ? `${o.seats.paying} paying${o.seats.capacity ? `, ${o.seats.left} of ${o.seats.capacity} seats left` : ""}` : "";
    const sale = o.plans_on_sale === 0 ? ' · <span class="bad">no plan on sale</span>' : "";
    $("status").innerHTML =
      `${esc(state.server_url)} · rev ${o.revision} · ${o.entitled_users}/${o.users} entitled (${tiers}) · ${seats}${sale} · ${o.connected_users} online · ${pushText(o)} · ` +
      (state.backup_in_sync ? '<span class="ok">backup in sync</span>' : '<span class="bad">backup behind</span>');
    const cloud = o.backup ? `<br>Cloud backup: <code>${esc(o.backup.last_object)}</code>, revision ${o.backup.last_revision ?? "none"} at ${when(o.backup.last_upload)}` +
      (o.backup.last_error ? ` <span class="bad">${esc(o.backup.last_error)}</span>` : "") : "";
    $("backup-info").innerHTML =
      `Server revision <b>${o.revision}</b>, local backup revision <b>${state.backup_revision ?? "none"}</b><br>Backup directory: <code>${esc(state.backup_dir)}</code>${cloud}`;
  } catch (error) {
    $("status").innerHTML = `<span class="bad">${esc(error.message)}</span>`;
  }
}

export function bind() {
  $("backup-now").onclick = () => run(() => api("POST", "/local/backup"), "Backed up");
}
