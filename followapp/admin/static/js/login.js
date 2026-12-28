// Hosted only: the built-in account's sign-in screen, sign-out, and what the
// screen says when the server ended the session (followapp/server/routes/console.py).
import { api } from "./api.js";
import { t } from "./i18n.js";
import { toast, when } from "./ui.js";

const $ = id => document.getElementById(id);
let onSignedIn = () => {};

function reasonText(error) {
  if (!error) return "";
  if (error.code === "console_replaced") {
    const since = error.detail && error.detail.since;
    return since ? t("Signed out: the console was signed in somewhere else at {time}.", { time: when(since) })
      : t("Signed out: the console was signed in somewhere else.");
  }
  if (error.code === "console_expired") return t("Signed out after a long time without use. Please sign in again.");
  return "";
}

export function showLogin(error) {
  const already = document.body.classList.contains("signed-out");
  document.body.classList.add("signed-out");
  $("login-screen").hidden = false;
  const text = reasonText(error);
  if (text || !already) $("login-message").textContent = text;
  if (!already) {
    $("login-form").elements.namedItem("password").value = "";
    $("login-form").elements.namedItem("user").focus();
  }
}

function showConsole() {
  document.body.classList.remove("signed-out");
  $("login-screen").hidden = true;
  onSignedIn();
}

// start(): the console right away when this browser's session is still on, else the sign-in screen
export async function start(signedIn) {
  onSignedIn = signedIn;
  try {
    await api("GET", "/admin/console/session");
    showConsole();
  } catch (error) {
    if (!error.signedOut) { showLogin(); $("login-message").textContent = error.message; }
  } finally {
    document.body.classList.remove("checking");
  }
}

export function bind() {
  $("login-form").onsubmit = async event => {
    event.preventDefault();
    const fields = event.target.elements;
    const body = { user: fields.namedItem("user").value.trim(), password: fields.namedItem("password").value };
    try {
      const session = await api("POST", "/admin/console/login", body);
      fields.namedItem("password").value = "";
      showConsole();
      if (session.ended) {
        toast(t("The session before (from {ip}, last used {time}) was signed out.", { ip: session.ended.ip, time: when(session.ended.last_seen) }));
      }
    } catch (error) {
      $("login-message").textContent = error.code === "console_login_failed" ? t("Wrong user or password.")
        : error.code === "console_locked" ? t("Too many failed attempts. Try again in {minutes} minutes.", { minutes: Math.ceil(error.detail.retry_after / 60) })
        : error.message;
    }
  };
  $("logout").onclick = async () => {
    await api("POST", "/admin/console/logout").catch(() => undefined);
    showLogin();
  };
}
