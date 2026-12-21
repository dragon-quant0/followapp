"""Who is calling: a member's device token, a scoped API key, the admin token,
or the admin console's session on the server (followapp/server/console.py).

The functions here are FastAPI dependencies; the route modules take them
from an Auth built once per app."""

import hmac
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from fastapi import Depends, Header, HTTPException, Request

from followapp.memberships import TIERS
from followapp.server import security
from followapp.server.console import COOKIE
from followapp.server.context import hash_key

API_KEY_PREFIX = "fk_"


def key_bands(key):
    """A reseller's key: the capital bands it reads ([]: the reseller's own, a key from before)."""
    return [band for band in (key["bands"] or "").split(",") if band]


def bearer(authorization):
    if not authorization or not authorization.startswith("Bearer "):
        return None
    return authorization[len("Bearer "):].strip()


@dataclass
class Auth:
    session_from_token: Callable
    current_session: Callable
    current_user: Callable
    entitled_user: Callable
    console: Callable
    admin: Callable
    publisher: Callable
    # the admin token or an admin key, not the console: snapshot and restore
    root: Callable
    # the revenue share's read-only page: a share key (or the admin token)
    viewer: Callable


def build_auth(ctx):
    store, settings = ctx.store, ctx.settings

    def live_key(token, scopes):
        key = store.api_key_by_hash(hash_key(token))
        if key is None or key["revoked_at"] or key["scope"] not in scopes:
            return None
        last = key["last_used_at"]
        if not last or (ctx.clock() - datetime.fromisoformat(last)).total_seconds() > 60:
            store.touch_api_key(key["id"], ctx.now_iso())
        return key

    def session_from_token(token):
        """(user, device id); a reseller's member key is a session without a device, its
        user carrying the key's bands (ctx.bands_of)."""
        if not token:
            return None
        if token.startswith(API_KEY_PREFIX):
            key = live_key(token, {"member"})
            user = store.get_user(key["user_id"]) if key else None
            if (user is None or user["status"] == "disabled"
                    or not TIERS[user["tier"]].reseller):
                return None
            return dict(user, key_bands=key_bands(key)), "key:%d" % key["id"]
        data = security.read_token(settings.secret, token, ctx.ttl_seconds)
        if data is None:
            return None
        user_id, version, device_id, session = data
        user = store.get_user(user_id)
        if user is None or user["token_version"] != version or user["status"] == "disabled":
            return None
        # bound, and this login is the binding's current one (a later login on the same
        # device id, also from a browser that copied it, ends this token)
        current = store.device_session(user_id, device_id) if device_id else None
        if current is None or not session or not hmac.compare_digest(current.encode(), session.encode()):
            return None
        store.seen_device(user_id, device_id, datetime.now(timezone.utc))
        return user, device_id

    def current_session(authorization: str = Header(default="")):
        session = session_from_token(bearer(authorization))
        if session is None:
            raise HTTPException(401, "invalid or expired token")
        return session

    def current_user(session=Depends(current_session)):
        return session[0]

    def entitled_user(user=Depends(current_user)):
        if not ctx.is_entitled(user):
            raise HTTPException(403, {"code": "not_entitled", "status": user["status"],
                                      "paid_until": user["paid_until"]})
        return user

    def console(request: Request, x_followapp_console: str = Header(default="")):
        """The console's session from its cookie, on a request from the console's page:
        another site's page cannot send the header (no CORS) nor the cookie (SameSite)."""
        if not ctx.console.enabled or not x_followapp_console:
            raise HTTPException(401, {"code": "console_signed_out"})
        session, why = ctx.console.check(request.cookies.get(COOKIE))
        if session is None:
            current = ctx.console.current() if why == "replaced" else None
            raise HTTPException(401, {"code": "console_" + why,
                                      "since": current["since"] if current else None})
        return session

    def operator(scopes, with_console=True):
        """The admin token, a live API key of one of scopes, or (with_console) the console's
        session; returns the actor for the audit trail."""
        def check(request: Request, authorization: str = Header(default=""),
                  x_followapp_console: str = Header(default="")):
            if with_console and x_followapp_console and not bearer(authorization):
                console(request, x_followapp_console)
                return "console"
            if not settings.admin_token:
                raise HTTPException(503, "admin API disabled: FOLLOWAPP_ADMIN_TOKEN is not set")
            token = bearer(authorization) or ""
            if hmac.compare_digest(token.encode(), settings.admin_token.encode()):
                return "admin"
            key = live_key(token, scopes) if token.startswith(API_KEY_PREFIX) else None
            if key is None:
                raise HTTPException(401, "invalid admin token")
            return "key:%d %s" % (key["id"], key["name"])
        return check

    return Auth(session_from_token=session_from_token, current_session=current_session,
                current_user=current_user, entitled_user=entitled_user, console=console,
                admin=operator({"admin"}), publisher=operator({"admin", "publish"}),
                root=operator({"admin"}, with_console=False),
                viewer=operator({"admin", "share"}, with_console=False))
