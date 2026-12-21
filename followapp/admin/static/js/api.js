// The console's only way to the server. Local (followapp-admin web): this
// process's /local/* endpoints (followapp/admin/web.py) with the per-start UI
// token from the page. Hosted (/console/ on the server): the server's /admin/*
// with the session cookie and the header that marks the console's own requests
// (followapp/server/auth.py).
const meta = name => document.querySelector(`meta[name="${name}"]`).content;
export const hosted = meta("console") === "hosted";
const UI_TOKEN = meta("ui-token");
const SIGNED_OUT = new Set(["console_signed_out", "console_replaced", "console_expired"]);
let signedOut = () => {};

export class ApiError extends Error {
  constructor(status, detail) {
    // the server's words when it gives them ({code, message}), else what it sent
    super(typeof detail === "string" ? detail : detail && typeof detail.message === "string" ? detail.message
      : JSON.stringify(detail ?? status));
    this.status = status;
    this.detail = detail;
    this.code = detail && typeof detail === "object" ? detail.code : undefined;
    this.signedOut = hosted && status === 401 && SIGNED_OUT.has(this.code);
  }
}

// handler(error) once the server says the console's session is gone
export function onSignedOut(handler) { signedOut = handler; }

export async function api(method, path, body) {
  const headers = { "Content-Type": "application/json" };
  if (hosted) headers["X-Followapp-Console"] = "1"; else headers["X-UI-Token"] = UI_TOKEN;
  const response = await fetch(path, {
    method, headers, credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new ApiError(response.status, data.detail ?? data);
    if (error.signedOut) signedOut(error);
    throw error;
  }
  return data;
}

export const admin = (method, path, body) => api(method, (hosted ? "/admin/" : "/local/admin/") + path, body);
