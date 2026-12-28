// The header line (only what needs a look) and the About tab: the server's version, its
// members, codes, push and backup. Local: also the server it uses and this PC's backup mirror.
import { api, hosted } from "./api.js";
import { t, tierName } from "./i18n.js";
import { data } from "./store.js";
import * as store from "./store.js";
import { confirmed, esc, run, toast, when } from "./ui.js";

const $ = id => document.getElementById(id);
// the day's codes show red from this share of their cap
const CODES_WARN = 0.8;
// the console's files this page was served with (the server's console only)
const BUILD = document.querySelector("meta[name=build]")?.content || "";

function pushText(o) {
  const push = o.push || { enabled: o.push_enabled };
  if (!push.enabled) return t("push off");
  const limit = push.rate_limit ? t(", {left}/{limit} left this minute", { left: push.rate_limit.remaining, limit: push.rate_limit.limit }) : "";
  if (pushFailing(push)) {
    return `<span class="bad" title="${esc(push.last_error.message)}">${t("push error {code} at {time}", { code: esc(push.last_error.code ?? push.last_error.status ?? ""), time: when(push.last_error.at) })}</span>${limit}`;
  }
  return (push.last_ok ? t("push on (last {time})", { time: when(push.last_ok) }) : t("push on")) + limit;
}

function pushFailing(push) {
  return Boolean(push.enabled && push.last_error && (!push.last_ok || push.last_error.at > push.last_ok));
}

// the day's verification codes against their caps (bots sending to many numbers use them up)
function codeParts(codes) {
  return Object.entries(codes || {}).map(([channel, c]) => {
    const text = t(channel === "sms" ? "SMS {sent}/{cap}" : "email {sent}/{cap}", { sent: c.sent, cap: c.cap });
    return { text, warn: c.sent >= c.cap * CODES_WARN };
  });
}

function backupText(o, inSync) {
  const b = o.backup;
  if (!b) return `<span class="bad">${t("no cloud backup")}</span>`;
  if (b.last_error) return `<span class="bad">${esc(b.last_error)}</span>`;
  const last = b.last_upload ? t("last at {time}, revision {revision}", { time: when(b.last_upload), revision: b.last_revision ?? t("none") }) : t("not yet");
  return `${t("automatic, encrypted, to the storage bucket")}; ${last}${inSync === false ? ` · ${t("the latest change goes up within minutes")}` : ""}`;
}

function fact(label, value) { return `<div><span>${esc(t(label))}</span>${value}</div>`; }

export function render() {
  const s = data.state;
  const o = s.overview;
  const tiers = Object.entries(o.tiers).filter(([, count]) => count).map(([tier, count]) => `${esc(tierName(tier))} ${count}`).join(" / ");
  const seatList = Object.entries(o.seats);
  const full = seatList.filter(([, seat]) => seat.capacity).map(([tier, seat]) =>
    t("{tier} {left} of {capacity} seats left", { tier: esc(tierName(tier)), left: seat.left, capacity: seat.capacity }));
  const codes = codeParts(o.codes);
  const push = o.push || { enabled: o.push_enabled };
  // the header: what needs a look, nothing else (the local console: the server it uses first)
  const warnings = [
    o.plans_on_sale === 0 ? t("no plan on sale") : "",
    ...codes.filter(c => c.warn).map(c => t("codes today") + " " + c.text),
    pushFailing(push) ? t("push failing") : "",
    !o.backup ? t("no cloud backup") : o.backup.last_error ? t("cloud backup failing") : "",
    !hosted && s.backup_matches === false ? t("local backup of another database") : "",
  ].filter(Boolean).map(w => `<span class="bad">${esc(w)}</span>`);
  // the server was deployed since this page loaded: its tabs are the old ones
  if (hosted && BUILD && o.console_build && o.console_build !== BUILD) {
    warnings.unshift(`<a href="" class="bad" data-reload>${esc(t("The console was updated: reload the page"))}</a>`);
  }
  $("status").innerHTML = [hosted ? "" : esc(s.server_url), ...warnings].filter(Boolean).join(" · ");
  $("status").title = $("status").textContent;
  $("about-facts").innerHTML = [
    fact("Version", esc(o.version || "")),
    fact("Server", esc(hosted ? location.host : s.server_url)),
    fact("Members with access", `${t("{entitled} of {users}", { entitled: o.entitled_users, users: o.users })}${tiers ? ` (${tiers})` : ""}`),
    fact("Paying members", [t("{paying} paying", { paying: seatList.reduce((sum, [, seat]) => sum + seat.paying, 0) }), ...full].join(", ")),
    fact("Plans on sale", o.plans_on_sale === 0 ? `<span class="bad">${t("none on sale")}</span>` : String(o.plans_on_sale)),
    fact("Codes today", codes.map(c => c.warn ? `<span class="bad">${c.text}</span>` : c.text).join(" · ") || t("none")),
    fact("Online now", String(o.connected_users)),
    fact("Push", pushText(o)),
    fact("Cloud backup", backupText(o, s.backup_in_sync)),
    fact("Data revision", t("{revision} (each saved change adds one; the app and the console refresh by it)", { revision: o.revision })),
  ].join("");
  if (!hosted) {
    const other = s.backup_matches === false;
    $("backup-info").innerHTML = (other ? `<span class="bad">${esc(t("The server holds another database than this backup (it was reset, or it is a new server). Back up now asks what to do."))}</span><br>` : "") +
      t("local backup revision {revision}", { revision: `<b>${s.backup_revision ?? t("none")}</b>` }) +
      "<br>" + t("Backup directory: {dir}", { dir: `<code>${esc(s.backup_dir)}</code>` }) +
      (s.backup_set_aside ? "<br>" + t("The backup of the database before: {dir} (revision {revision}, {users} members)",
        { dir: `<code>${esc(s.backup_set_aside.directory)}</code>`, revision: s.backup_set_aside.revision, users: s.backup_set_aside.users }) : "") +
      (s.mirror_problem && !other ? `<br><span class="bad">${esc(s.mirror_problem)}</span>` : "");
  }
}

// the server not reached (the header line says so until the next load works)
export function unreached(error) {
  if (!error.signedOut) $("status").innerHTML = `<span class="bad">${esc(error.message)}</span>`;
}

export function bind() {
  $("backup-now").onclick = () => run(async () => {
    try {
      await api("POST", "/local/backup");
    } catch (error) {
      if (error.code !== "other_database") throw error;
      const { server, backup } = error.detail;
      if (!await confirmed(t("The server holds another database"),
        t("On the server: revision {sr}, {su} members. In this backup: revision {br}, {bu} members.\nReset on purpose: back up the server's database; this backup moves into previous/ and stays.\nNot on purpose (the server lost its data): do not back up; put this backup back from the command line with followapp-admin restore.",
          { sr: server.revision, su: server.users, br: backup.revision, bu: backup.users }),
        { ok: t("Back up the server's database") })) return;
      await api("POST", "/local/backup", { adopt: true });
    }
    await store.reload("state");
    toast(t("Backed up"));
  });
  $("status").addEventListener("click", event => {
    if (event.target.closest("[data-reload]")) { event.preventDefault(); location.reload(); }
  });
}
