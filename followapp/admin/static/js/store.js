// The console's data: every resource the tabs show, loaded from the server together (one
// round of requests in parallel) when the server's data changes (js/live.js) and after each
// action; the tabs draw from it alone, so a band, a filter or a tab switched asks the server
// nothing. A change from elsewhere waits to be drawn while the admin types or chooses
// something on the page; an action's own result is drawn at once.
import { admin, api, hosted } from "./api.js";

export const data = {};
// the revision the data was loaded at
export let loaded = null;
let views = () => {}, running = null, again = false, waiting = false, months = 12, shareMonthKey = "";
let statementBandKey = "";
// the days of applications and orders loaded (every pending one besides); 0: all of them
export const RECENT_DAYS = 61;
export const windows = { applications: RECENT_DAYS, orders: RECENT_DAYS };

const RESOURCES = {
  bands: () => admin("GET", "bands"),
  users: () => admin("GET", "users"),
  partners: () => admin("GET", "partners"),
  plans: () => admin("GET", "plans"),
  settings: () => admin("GET", "settings"),
  orders: () => admin("GET", `orders?limit=100000&days=${windows.orders}`),
  blocklist: () => admin("GET", "blocklist"),
  applications: () => admin("GET", `applications?days=${windows.applications}`),
  strategies: () => admin("GET", "strategies"),
  positions: () => admin("GET", "positions"),
  signals: () => admin("GET", "signals?limit=1000"),
  report: () => admin("GET", `reports/revenue?months=${months}`),
  shares: () => admin("GET", "shares"),
  statements: () => admin("GET", `statements${statementBandKey ? `?band=${statementBandKey}` : ""}`),
  sharereport: () => admin("GET", `shares/report${shareMonthKey ? `?month=${shareMonthKey}` : ""}`),
  state: () => state(),
};
if (!hosted) RESOURCES.keys = () => admin("GET", "keys");

// the header line's source: the server's overview (hosted) or this process's view of it and
// of the backup mirror (local)
async function state() {
  if (!hosted) return api("GET", "/local/state");
  const overview = await admin("GET", "overview");
  const cloud = overview.backup;
  return { server_url: location.host, overview, backup_revision: cloud ? cloud.last_revision : null,
           backup_in_sync: cloud ? cloud.last_revision === overview.revision : null };
}

// draw: the function that draws every tab from `data`
export function setViews(draw) { views = draw; }

// the admin is typing or choosing on the page: a redraw now would take it away
function busy() {
  const active = document.activeElement;
  return Boolean(active && active.closest("main") && /^(INPUT|SELECT|TEXTAREA)$/.test(active.tagName));
}

export function draw(force = false) {
  if (!force && busy()) { waiting = true; return; }
  waiting = false;
  views();
}
document.addEventListener("focusout", () => setTimeout(() => { if (waiting && !busy()) draw(); }, 0));

// every resource again; a load asked for while one runs follows it. force: draw at once
export async function load(force = false) {
  if (running) { again = true; return running; }
  running = (async () => {
    try {
      const names = Object.keys(RESOURCES);
      const values = await Promise.all(names.map(name => RESOURCES[name]()));
      names.forEach((name, i) => (data[name] = values[i]));
      loaded = data.state.overview.revision;
    } finally {
      running = null;
    }
    draw(force);
  })();
  await running;
  if (again) { again = false; await load(force); }
}

// one resource again (the header line every few seconds, the report for other months)
export async function reload(name) {
  data[name] = await RESOURCES[name]();
  draw();
}

export function reportMonths(value) { months = value; return reload("report"); }

export function shareMonth(value) { shareMonthKey = value; return reload("sharereport"); }

export function statementBand(value) { statementBandKey = value; return reload("statements"); }

// applications or orders: the recent ones (all = false) or all of them
export function showAll(name, all) { windows[name] = all ? 0 : RECENT_DAYS; return reload(name); }
