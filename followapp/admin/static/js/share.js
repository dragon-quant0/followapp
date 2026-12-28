// The revenue share, read only, for the people who share the revenue (share.html): the key of
// the link (#k=..., a fragment the browser never sends) reads the server's report.
import { t, translatePage } from "./i18n.js";
import { esc, historyHtml, months, reportHtml } from "./sharereport.js";

const $ = id => document.getElementById(id);
const key = new URLSearchParams(location.hash.slice(1)).get("k") || "";
let month = "";

async function show() {
  try {
    if (!key) throw new Error(t("This link has no key: ask for the link again."));
    const response = await fetch("/api/share/report" + (month ? `?month=${month}` : ""),
      { headers: { Authorization: `Bearer ${key}` }, cache: "no-store" });
    if (response.status === 401) throw new Error(t("This link no longer opens the report: ask for a new one."));
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const report = await response.json();
    month = report.month;
    $("share-month").innerHTML = months(report).map(m => `<option ${m === month ? "selected" : ""}>${m}</option>`).join("");
    $("share-report").innerHTML = reportHtml(report);
    $("share-history").innerHTML = historyHtml(report.splits);
    $("share-status").textContent = t("as of {time}", { time: new Date().toLocaleString() });
  } catch (error) {
    $("share-report").innerHTML = `<p class="bad">${esc(error.message)}</p>`;
  }
}

translatePage(document);
document.documentElement.classList.add("ready");
$("share-month").onchange = event => { month = event.target.value; show(); };
show();
