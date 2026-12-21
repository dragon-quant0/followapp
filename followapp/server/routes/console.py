"""The admin console on the server, for an admin without a terminal: the page of
followapp-admin web (followapp/admin/static/) at /console/, and its built-in
account (followapp/server/console.py): login, logout, who is signed in.

The session is an HttpOnly cookie sent only to /admin; the page's requests carry
the X-Followapp-Console header (auth.py). Snapshot and restore stay with the
admin token."""

import os

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

import followapp
from followapp import schemas
from followapp.admin import CONSOLE_CSP, console_build
from followapp.server.console import COOKIE, ConsoleLocked
from followapp.server.context import client_ip

STATIC_DIR = os.path.realpath(os.path.join(os.path.dirname(followapp.__file__), "admin", "static"))
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}
HEADERS = {"Content-Security-Policy": CONSOLE_CSP, "Cache-Control": "no-cache"}


def router(ctx, auth):
    api = APIRouter()
    sessions, settings = ctx.console, ctx.settings

    def require_enabled():
        if not sessions.enabled:
            raise HTTPException(404, "no console on this server: FOLLOWAPP_CONSOLE_PASSWORD is not set")

    @api.get("/console", include_in_schema=False)
    def console_root():
        require_enabled()
        return RedirectResponse("/console/")

    @api.get("/console/", include_in_schema=False)
    def page():
        require_enabled()
        with open(os.path.join(STATIC_DIR, "index.html"), encoding="utf-8") as handle:
            html = (handle.read().replace("__UI_TOKEN__", "").replace("__CONSOLE__", "hosted")
                    .replace("__BUILD__", console_build()))
        return HTMLResponse(html, headers=HEADERS)

    @api.get("/console/share", include_in_schema=False)
    def share_page():
        """The revenue share, read only, for the people who share it: the key is in the
        address's fragment (#k=...), which the browser does not send."""
        require_enabled()
        with open(os.path.join(STATIC_DIR, "share.html"), encoding="utf-8") as handle:
            return HTMLResponse(handle.read(), headers=HEADERS)

    @api.get("/console/static/{path:path}", include_in_schema=False)
    def asset(path: str):
        require_enabled()
        full = os.path.realpath(os.path.join(STATIC_DIR, path))
        media_type = TYPES.get(os.path.splitext(full)[1])
        if media_type is None or not full.startswith(STATIC_DIR + os.sep) or not os.path.isfile(full):
            raise HTTPException(404, "not found")
        return FileResponse(full, media_type=media_type, headers=HEADERS)

    @api.post("/admin/console/login", response_model=schemas.ConsoleSignedIn)
    def login(body: schemas.ConsoleLogin, request: Request, response: Response):
        require_enabled()
        ip = client_ip(request)
        try:
            token, ended = sessions.login(body.user, body.password, ip,
                                          request.headers.get("user-agent", ""))
        except ConsoleLocked as exc:
            raise HTTPException(429, {"code": "console_locked", "retry_after": exc.retry_after})
        if token is None:
            raise HTTPException(401, {"code": "console_login_failed"})
        # the browser keeps the cookie across restarts; the server ends the session when idle
        response.set_cookie(COOKIE, token, max_age=7 * 86400, path="/admin", httponly=True,
                            samesite="strict", secure=request.url.scheme == "https")
        current = sessions.current()
        return schemas.ConsoleSignedIn(user=settings.console_user, since=current["since"],
                                       ip=current["ip"], ended=ended)

    @api.post("/admin/console/logout")
    def logout(request: Request, response: Response, x_followapp_console: str = Header(default="")):
        require_enabled()
        if not x_followapp_console:
            raise HTTPException(401, {"code": "console_signed_out"})
        sessions.logout(request.cookies.get(COOKIE), client_ip(request))
        response.delete_cookie(COOKIE, path="/admin", httponly=True, samesite="strict",
                               secure=request.url.scheme == "https")
        return {"ok": True}

    @api.get("/admin/console/session", response_model=schemas.ConsoleSession)
    def session(current=Depends(auth.console)):
        return schemas.ConsoleSession(user=settings.console_user, since=current["since"],
                                      ip=current["ip"])

    return api
