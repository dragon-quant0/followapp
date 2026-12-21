"""Local web UI for the admin console (bind to 127.0.0.1 only).

The browser never sees the admin token: it talks to this process, which
calls the server through AdminClient.  Every request must carry the
per-start UI token embedded in the page and a localhost Host header, so
other web pages cannot drive the console (CSRF / DNS rebinding).
Snapshot and restore are deliberately not reachable from the browser.

static/: index.html is the markup (the UI token goes into it), admin.css the
look, js/ the behaviour, one module per tab. The server serves the same page
at /console/ for an admin without a terminal (followapp/server/routes/console.py).
"""

import os
import secrets

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse

from followapp.admin import CONSOLE_CSP, STATIC_DIR
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from followapp.admin.client import AdminError, OtherDatabase, StaleServer

ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
PROXIED = {"overview", "users", "payments", "audit", "partners", "signals", "watch", "positions",
           "stocks", "quotes", "keys", "settings", "plans", "orders", "reports",
           "strategies", "applications", "blocklist", "bands", "revision", "shares", "statements"}
# the server's other /admin/ routes: backups and tests (a terminal's), the hosted console's
# sign-in and event stream (this process polls the revision instead)
NOT_PROXIED = {"snapshot", "restore", "backup", "test", "console", "events"}


def create_admin_ui(client, ui_token=None):
    ui_token = ui_token or secrets.token_urlsafe(24)
    app = FastAPI(title="followapp admin", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ui_token = ui_token

    def check_host(request):
        host = (request.headers.get("host") or "").split(":")[0]
        if host not in ALLOWED_HOSTS:
            raise HTTPException(403, "admin UI only answers on localhost")

    def guard(request: Request, x_ui_token: str = Header(default="")):
        check_host(request)
        if not secrets.compare_digest(x_ui_token, ui_token):
            raise HTTPException(403, "missing UI token")

    def call(function, *args, **kwargs):
        try:
            return function(*args, **kwargs)
        except StaleServer as exc:
            raise HTTPException(409, str(exc))
        except AdminError as exc:
            raise HTTPException(502, str(exc))

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        check_host(request)
        with open(os.path.join(STATIC_DIR, "index.html"), encoding="utf-8") as handle:
            # no build: this process serves its own files, whatever version the server runs
            page = (handle.read().replace("__UI_TOKEN__", ui_token).replace("__CONSOLE__", "local")
                    .replace("__BUILD__", ""))
        # the same policy as the server's console: data the console's account typed (a
        # plan's label) runs no script here, where the admin token's API keys are a call away
        return HTMLResponse(page, headers={"Content-Security-Policy": CONSOLE_CSP})

    @app.get("/local/state", dependencies=[Depends(guard)])
    def state():
        overview = call(client.overview)
        local = client.mirror.latest_revision() if client.mirror else None
        matches = client.backup_matches(overview)
        return {"server_url": client.base_url, "overview": overview, "backup_revision": local,
                "backup_dir": client.mirror.directory if client.mirror else None,
                "backup_in_sync": matches is not False and local == overview["revision"],
                # False: the backup is of another database (the server reset or new)
                "backup_matches": matches,
                "backup_set_aside": client.mirror.set_aside() if client.mirror else None,
                "mirror_problem": client.mirror_problem}

    @app.post("/local/backup", dependencies=[Depends(guard)])
    async def backup(request: Request):
        """{"adopt": true}: also when the server holds another database (the backup moves
        aside); without, 409 other_database with both sides' revision and members."""
        raw = await request.body()
        adopt = bool(raw and (await request.json()).get("adopt"))
        try:
            revision = await run_in_threadpool(client.backup, adopt)
        except OtherDatabase as exc:
            raise HTTPException(409, {"code": "other_database", "message": str(exc),
                                      "server": exc.server, "backup": exc.backup})
        except StaleServer as exc:
            raise HTTPException(409, {"code": "stale_server", "message": str(exc)})
        except AdminError as exc:
            raise HTTPException(502, str(exc))
        client.mirror_problem = ""
        return {"revision": revision}

    @app.api_route("/local/admin/{path:path}", methods=["GET", "POST", "PATCH", "DELETE"],
                   dependencies=[Depends(guard)])
    async def proxy(path: str, request: Request):
        if path.split("/")[0] not in PROXIED or ".." in path or "//" in path:
            raise HTTPException(404, "not available from the browser")
        body = None
        if request.method in ("POST", "PATCH"):
            raw = await request.body()
            body = await request.json() if raw else {}
        params = dict(request.query_params) or None
        return await run_in_threadpool(call, client.call, request.method, "/admin/" + path,
                                       json=body, params=params)

    # the files hold no secret: the UI token is only in the page "/" serves
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
