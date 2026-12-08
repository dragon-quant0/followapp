// The console's only way to the server: this process's /local/* endpoints
// (followapp/admin/web.py), with the per-start UI token from the page.
const UI_TOKEN = document.querySelector('meta[name="ui-token"]').content;

export async function api(method, path, body) {
  const response = await fetch(path, {
    method, headers: { "Content-Type": "application/json", "X-UI-Token": UI_TOKEN },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail || data));
  return data;
}

export const admin = (method, path, body) => api(method, "/local/admin/" + path, body);
