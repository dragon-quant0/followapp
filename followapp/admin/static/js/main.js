// Wiring only: the language, the tabs, sign-in on the server (hosted), and the
// redraw after every action and every 15 s for the header line.
import { hosted, onSignedOut } from "./api.js";
import { bindLanguage, translatePage } from "./i18n.js";
import * as keys from "./keys.js";
import * as login from "./login.js";
import * as orders from "./orders.js";
import * as partners from "./partners.js";
import * as plans from "./plans.js";
import * as reports from "./reports.js";
import * as signals from "./signals.js";
import * as status from "./status.js";
import * as strategies from "./strategies.js";
import { run, setRefresher } from "./ui.js";
import * as users from "./users.js";

// users before orders: the orders name their members from the users list; API keys only
// locally (the server takes them from the admin token, not the console's session)
const parts = [status, signals, strategies, users, partners, plans, orders, reports].concat(hosted ? [] : [keys]);

translatePage(document);
bindLanguage(document.getElementById("lang"));
document.querySelectorAll(hosted ? "[data-local]" : "[data-hosted]").forEach(el => (el.hidden = true));

document.querySelectorAll("header nav button").forEach(button => button.onclick = () => {
  document.querySelectorAll("header nav button, section").forEach(el => el.classList.remove("active"));
  button.classList.add("active"); document.getElementById(button.dataset.tab).classList.add("active");
});

setRefresher(async () => {
  // users first: they bring the tiers' labels the other tabs name tiers with
  await users.refresh();
  await Promise.all([status.refresh(), signals.refresh(), strategies.refresh(), partners.refresh(), plans.refresh()].concat(hosted ? [] : [keys.refresh()]));
  await Promise.all([orders.refresh(), reports.refresh()]);
});
parts.forEach(part => part.bind());

let ticking = false;
function startConsole() {
  run(async () => {});
  if (!ticking) {
    ticking = true;
    setInterval(() => { if (!document.body.classList.contains("signed-out")) status.refresh(); }, 15000);
  }
}

if (hosted) {
  login.bind();
  onSignedOut(login.showLogin);
  login.start(startConsole);
} else {
  startConsole();
}
