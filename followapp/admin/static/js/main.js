// Wiring only: the language, the tabs (the open one kept in the address: a reload stays on
// it), cards that fold, sign-in on the server (hosted), and the drawing of every tab from
// the console's data (js/store.js), which follows the server's changes as they happen
// (js/live.js); the header line's live numbers (online, push) are asked every 15 s.
import { hosted, onSignedOut } from "./api.js";
import { bindLanguage, setTierLabels, t, translatePage } from "./i18n.js";
import * as live from "./live.js";
import * as store from "./store.js";
import * as applications from "./applications.js";
import * as bands from "./bands.js";
import * as keys from "./keys.js";
import * as login from "./login.js";
import * as orders from "./orders.js";
import * as partners from "./partners.js";
import * as plans from "./plans.js";
import * as reports from "./reports.js";
import * as shares from "./shares.js";
import * as signals from "./signals.js";
import * as status from "./status.js";
import * as strategies from "./strategies.js";
import { toast } from "./ui.js";
import * as users from "./users.js";

// users before applications (the badge counts members asking for another band) and orders
// (named by their members); API keys only locally (the server takes them from the admin
// token, not the console's session)
const parts = [bands, status, signals, strategies, users, applications, partners, plans, orders, reports, shares].concat(hosted ? [] : [keys]);

const STATUS_MS = 15000;
const FOLDED = "followapp.console.folded";

translatePage(document);
bindLanguage(document.getElementById("lang"));
document.querySelectorAll(hosted ? "[data-local]" : "[data-hosted]").forEach(el => (el.hidden = true));

function openTab(name) {
  const button = document.querySelector(`header nav button[data-tab="${name}"]`);
  if (!button || button.hidden) return;
  document.querySelectorAll("header nav button, section").forEach(el => el.classList.remove("active"));
  button.classList.add("active"); document.getElementById(name).classList.add("active");
  history.replaceState(null, "", "#" + name);
}
document.querySelectorAll("header nav button").forEach(button => button.onclick = () => openTab(button.dataset.tab));
openTab(location.hash.slice(1));

// a card's explanation (its paragraphs of hints that do not change) behind an "i" at its title:
// shown while the pointer is on it or it has the focus, a tap keeps it open on a touch screen.
// The text sits next to the title, not in it, so the title stays just its name.
document.querySelectorAll("main .card").forEach((card, n) => {
  const title = card.querySelector(":scope > h3");
  const texts = [...card.querySelectorAll(":scope > p.hint:not([id]), :scope > p.muted:not([id])")];
  if (!title || !texts.length) return;
  const tip = document.createElement("div");
  tip.className = "tip"; tip.id = "tip-" + n; tip.setAttribute("role", "tooltip");
  texts.forEach(text => tip.appendChild(text));
  title.after(tip);
  const info = document.createElement("span");
  info.className = "info"; info.tabIndex = 0; info.textContent = "i";
  info.setAttribute("role", "button"); info.setAttribute("aria-label", t("Explanation"));
  info.setAttribute("aria-describedby", tip.id);
  title.appendChild(info);
  info.addEventListener("click", event => { event.stopPropagation(); tip.classList.toggle("open"); });
});
document.addEventListener("click", () => document.querySelectorAll(".card > .tip.open").forEach(tip => tip.classList.remove("open")));

// a card folds to its title by a click on it (not a short one always wanted, .nofold: the
// capital band on Signals, About); this browser remembers which are folded
const folded = new Set(JSON.parse(localStorage.getItem(FOLDED) || "[]"));
document.querySelectorAll("main section").forEach(section => {
  section.querySelectorAll(".card").forEach((card, i) => {
    const title = card.querySelector(":scope > h3"), key = section.id + "-" + i;
    if (!title || card.classList.contains("nofold")) return;
    title.classList.add("fold");
    card.classList.toggle("folded", folded.has(key));
    title.onclick = () => {
      if (card.classList.toggle("folded")) folded.add(key); else folded.delete(key);
      localStorage.setItem(FOLDED, JSON.stringify([...folded]));
    };
  });
});
// on the server, nothing of the console until the session is known (a tab named in the address
// would show, empty, before the sign-in screen)
if (hosted) document.body.classList.add("checking");
document.documentElement.classList.add("ready");

// every tab from the data; one that fails to draw does not stop the others
store.setViews(() => {
  setTierLabels(store.data.plans);
  for (const part of parts) {
    try { part.render(); } catch (error) { console.error(error); }
  }
});
parts.forEach(part => part.bind());

let ticking = false;
function startConsole() {
  store.load(true).catch(error => { status.unreached(error); if (!error.signedOut) toast(error.message, true); });
  live.start();
  if (!ticking) {
    ticking = true;
    const signedIn = () => !document.body.classList.contains("signed-out") && !document.hidden;
    setInterval(() => { if (signedIn() && store.data.state) store.reload("state").catch(status.unreached); }, STATUS_MS);
  }
}

if (hosted) {
  login.bind();
  onSignedOut(login.showLogin);
  login.start(startConsole);
} else {
  startConsole();
}
