// The header line (server, members, push, backup) and the Backup tab. Local:
// the server and this PC's backup mirror; hosted: the server's own cloud backup.
import { admin, api, hosted } from "./api.js";
import { t, tierName } from "./i18n.js";
import { esc, run, when } from "./ui.js";

const $ = id => document.getElementById(id);

function pushText(o) {
  const push = o.push || { enabled: o.push_enabled };
  if (!push.enabled) return t("push off");
  const limit = push.rate_limit ? t(", {left}/{limit} left this minute", { left: push.rate_limit.remaining, limit: push.rate_limit.limit }) : "";
  if (push.last_error && (!push.last_ok || push.last_error.at > push.last_ok)) {
    return `<span class="bad" title="${esc(push.last_error.message)}">${t("push error {code} at {time}", { code: esc(push.last_error.code ?? push.last_error.status ?? ""), time: when(push.last_error.at) })}</span>${limit}`;
  }
  return (push.last_ok ? t("push on (last {time})", { time: when(push.last_ok) }) : t("push on")) + limit;
}

async function state() {
  if (!hosted) return api("GET", "/local/state");
  const overview = await admin("GET", "overview");
  const cloud = overview.backup;
  return { server_url: location.host, overview, backup_revision: cloud ? cloud.last_revision : null,
           backup_in_sync: cloud ? cloud.last_revision === overview.revision : null };
}

function backupText(inSync) {
  if (inSync === null) return `<span class="bad">${t("no cloud backup")}</span>`;
  return inSync ? `<span class="ok">${t("backup in sync")}</span>` : `<span class="bad">${t("backup behind")}</span>`;
}

export async function refresh() {
  try {
    const s = await state();
    const o = s.overview;
    const tiers = Object.entries(o.tiers).filter(([, count]) => count).map(([tier, count]) => `${tierName(tier)} ${count}`).join(" / ");
    const seatList = Object.entries(o.seats);
    const full = seatList.filter(([, s]) => s.capacity).map(([tier, s]) =>
      t("{tier} {left} of {capacity} seats left", { tier: tierName(tier), left: s.left, capacity: s.capacity }));
    const seats = [t("{paying} paying", { paying: seatList.reduce((sum, [, s]) => sum + s.paying, 0) }), ...full].join(", ");
    const sale = o.plans_on_sale === 0 ? ` · <span class="bad">${t("no plan on sale")}</span>` : "";
    const backup = backupText(s.backup_in_sync);
    $("status").innerHTML =
      `${esc(s.server_url)} · ${t("rev")} ${o.revision} · ${t("{entitled}/{users} entitled", { entitled: o.entitled_users, users: o.users })} (${tiers}) · ${seats}${sale} · ` +
      `${t("{online} online", { online: o.connected_users })} · ${pushText(o)} · ${backup}`;
    const cloud = o.backup ? "<br>" + t("Cloud backup: {object}, revision {revision} at {time}", {
      object: `<code>${esc(o.backup.last_object)}</code>`, revision: o.backup.last_revision ?? t("none"), time: when(o.backup.last_upload) }) +
      (o.backup.last_error ? ` <span class="bad">${esc(o.backup.last_error)}</span>` : "") : "";
    $("backup-info").innerHTML = t("Server revision {revision}", { revision: `<b>${o.revision}</b>` }) +
      (hosted ? "" : ", " + t("local backup revision {revision}", { revision: `<b>${s.backup_revision ?? t("none")}</b>` }) +
        "<br>" + t("Backup directory: {dir}", { dir: `<code>${esc(s.backup_dir)}</code>` })) + cloud;
  } catch (error) {
    if (!error.signedOut) $("status").innerHTML = `<span class="bad">${esc(error.message)}</span>`;
  }
}

export function bind() {
  $("backup-now").onclick = () => run(() => api("POST", "/local/backup"), t("Backed up"));
}
