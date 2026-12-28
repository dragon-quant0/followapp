// Applications for the trial (the Users tab): approved, the applicant registers with a code
// in the app; nobody gets a code before (followapp/server/routes/applications.py).
import { admin } from "./api.js";
import * as bands from "./bands.js";
import { t } from "./i18n.js";
import { data, RECENT_DAYS, showAll, windows } from "./store.js";
import { ask, chips, confirmed, esc, firstPage, limited, run, toast, when } from "./ui.js";
import { bandRequests } from "./users.js";

const $ = id => document.getElementById(id);
const STATES = ["pending", "approved", "rejected", "registered", "all"];
let state = "pending";
// what waits for the admin on the tab (applications, members asking for another band) and
// was there when the tab was last open in this browser: no more in the badge
const SEEN = "followapp.console.users-seen";

// the toggle between the last RECENT_DAYS days (and every pending one) and all of them
export function windowButton(name) {
  return ` <button type="button" class="act" data-window="${name}">${windows[name] === 0
    ? t("only the last {days} days", { days: RECENT_DAYS }) : t("show all, also older")}</button>`;
}

function waiting() {
  return [...data.applications.filter(a => a.status === "pending").map(a => "a" + a.id), ...bandRequests()];
}

// the badge: what waits and was not there while the tab was open (opening it marks it seen)
export function badge() {
  const keys = waiting();
  if ($("users").classList.contains("active")) localStorage.setItem(SEEN, JSON.stringify(keys));
  const seen = new Set(JSON.parse(localStorage.getItem(SEEN) || "[]"));
  const unseen = keys.filter(key => !seen.has(key)).length;
  $("users-badge").innerHTML = unseen ? `<span class="badge">${unseen}</span>` : "";
}

export function render() {
  const rows = data.applications;
  badge();
  $("application-states").innerHTML = chips(STATES.map(s => [s, t(s === "all" ? "all" : "application " + s),
    s === "all" ? rows.length : rows.filter(a => a.status === s).length]), state) + windowButton("applications");
  const shown = state === "all" ? rows : rows.filter(a => a.status === state);
  $("application-rows").innerHTML = limited("applications", shown.map(a => `
    <tr class="${a.status === "pending" ? "" : "muted"}"><td class="date">${when(a.created_at)}</td><td>${esc(a.account)}</td>
      <td>${esc(a.name)}</td><td>${esc(bands.label(a.band))}</td><td>${esc(a.note)}</td><td>${esc(t("application " + a.status))}${a.decided_at ? "<br>" + when(a.decided_at) : ""}</td>
      <td class="actions-cell">${a.status === "pending" || a.status === "rejected" ? `<button class="act primary" data-approve="${a.id}">${t("approve")}</button>` : ""}${a.status === "pending" ? `<button class="act" data-decline="${a.id}">${t("reject")}</button>` : ""}${a.status === "registered" ? "" : `<button class="act danger" data-block-account="${esc(a.account)}">${t("blacklist")}</button>`}</td></tr>`), 7, t("no application"));
}

export function bind() {
  document.querySelector("header nav button[data-tab=users]").addEventListener("click", () => setTimeout(badge));
  $("application-states").addEventListener("click", event => {
    const value = event.target.closest("[data-chip]")?.dataset.chip;
    if (value) { state = value; firstPage("applications"); render(); }
    const name = event.target.dataset.window;
    if (name) showAll(name, windows[name] !== 0).catch(error => toast(error.message, true));
  });
  $("application-rows").addEventListener("click", async event => {
    const d = event.target.dataset;
    if (d.blockAccount) {
      const answer = await ask({ title: t("Put {account} on the blacklist?", { account: d.blockAccount }),
        text: t("Its application is rejected and it may not apply or register again."),
        fields: [{ name: "note", label: t("Reason (only you see it)") }], ok: t("blacklist"), danger: true });
      if (answer) run(() => admin("POST", "blocklist", { account: d.blockAccount, note: answer.note || "" }), t("On the blacklist"));
    } else if (d.approve) {
      // the applicant chose its band; approving confirms it (a wrong one: reject, it applies again)
      const a = data.applications.find(row => row.id === Number(d.approve));
      if (await confirmed(t("Approve application {id}?", { id: a.id }),
        t("{account}, capital band {band}. The applicant can then register for the trial. A wrong band: reject it, they apply again.",
          { account: a.account, band: bands.label(a.band) }), { ok: t("approve") })) {
        run(() => admin("PATCH", `applications/${a.id}`, { status: "approved" }), t("Application approved"));
      }
    } else if (d.decline) {
      if (await confirmed(t("Reject application {id}?", { id: d.decline }), "", { ok: t("reject"), danger: true })) {
        run(() => admin("PATCH", `applications/${d.decline}`, { status: "rejected" }), t("Application rejected"));
      }
    }
  });
}
