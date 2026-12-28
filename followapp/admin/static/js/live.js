// Keeps the console's data in step with the server. Hosted: the server's stream of its data
// revision (/admin/events, server-sent events read with fetch so that they carry the
// console's header), opened again after a break; local: the revision asked every few
// seconds (the local proxy holds no stream). A revision other than the loaded one loads the
// data again (js/store.js).
import { admin, hosted } from "./api.js";
import * as store from "./store.js";

const POLL_MS = 3000;
const RETRY_MS = [1000, 2000, 5000, 10000, 30000];
let started = false;

function seen(revision) {
  if (revision !== store.loaded) store.load().catch(() => {});
}

async function stream() {
  const response = await fetch("/admin/events", { headers: { "X-Followapp-Console": "1" }, credentials: "same-origin" });
  if (response.status === 401) {
    // signed out: the request through api.js shows the sign-in screen (login.js)
    await admin("GET", "revision").catch(() => {});
    return false;
  }
  if (!response.ok || !response.body) throw new Error("events " + response.status);
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return true;
    buffer += decoder.decode(value, { stream: true });
    for (let end = buffer.indexOf("\n\n"); end >= 0; end = buffer.indexOf("\n\n")) {
      const line = buffer.slice(0, end).split("\n").find(text => text.startsWith("data: "));
      buffer = buffer.slice(end + 2);
      if (line) seen(JSON.parse(line.slice(6)).revision);
    }
  }
}

async function follow() {
  for (let failures = 0; started;) {
    try {
      if (!(await stream())) { started = false; return; }
      failures = 0;
    } catch {
      failures += 1;
    }
    await new Promise(resolve => setTimeout(resolve, RETRY_MS[Math.min(failures, RETRY_MS.length - 1)]));
  }
}

// once per sign-in (login.js calls start again after the next one)
export function start() {
  if (started) return;
  started = true;
  if (hosted) {
    follow();
  } else {
    setInterval(() => admin("GET", "revision").then(r => seen(r.revision)).catch(() => {}), POLL_MS);
  }
}
