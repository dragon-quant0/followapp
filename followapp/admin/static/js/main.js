// Wiring only: the tabs, and the redraw after every action and every 15 s for
// the header line.
import * as keys from "./keys.js";
import * as orders from "./orders.js";
import * as partners from "./partners.js";
import * as plans from "./plans.js";
import * as reports from "./reports.js";
import * as signals from "./signals.js";
import * as status from "./status.js";
import { run, setRefresher } from "./ui.js";
import * as users from "./users.js";

// users before orders: the orders name their members from the users list
const parts = [status, signals, users, partners, plans, orders, reports, keys];

document.querySelectorAll("header nav button").forEach(button => button.onclick = () => {
  document.querySelectorAll("header nav button, section").forEach(el => el.classList.remove("active"));
  button.classList.add("active"); document.getElementById(button.dataset.tab).classList.add("active");
});

setRefresher(async () => {
  await Promise.all([status.refresh(), signals.refresh(), users.refresh(), partners.refresh(), plans.refresh(), keys.refresh()]);
  await Promise.all([orders.refresh(), reports.refresh()]);
});
parts.forEach(part => part.bind());
run(async () => {});
setInterval(status.refresh, 15000);
