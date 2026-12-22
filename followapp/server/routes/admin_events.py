"""The console's live view of the data: a stream of the data revision (server-sent events),
sent the moment it changes (a visitor applied, a member filed an order, a ticket went out),
so the console loads the data again only then; GET /admin/revision for a console that holds
no stream (followapp-admin web asks it every few seconds through its proxy)."""

import asyncio
import json

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from followapp.server.console import COOKIE

# how often the stream looks at the revision (a read of one row); a comment line this often
# keeps proxies from closing a quiet stream, and checks that the console is still signed in
CHECK_SECONDS = 0.5
KEEPALIVE_SECONDS = 15


def router(ctx, auth):
    api = APIRouter()
    store = ctx.store

    @api.get("/admin/revision")
    def revision(actor: str = Depends(auth.admin)):
        return {"revision": store.revision()}

    @api.get("/admin/events")
    async def events(request: Request, actor: str = Depends(auth.admin),
                     seconds: int = Query(default=600, ge=1, le=3600)):
        """The revision now, then each new one; it ends after `seconds` (the console opens the
        next) or when the console's session ends (signed in elsewhere, idle too long)."""
        cookie = request.cookies.get(COOKIE)

        async def stream():
            last, quiet, left = None, 0.0, float(seconds)
            while left > 0 and not await request.is_disconnected():
                current = store.revision()
                if current != last:
                    last, quiet = current, 0.0
                    yield "data: %s\n\n" % json.dumps({"revision": current})
                elif quiet >= KEEPALIVE_SECONDS:
                    if actor == "console" and ctx.console.check(cookie)[0] is None:
                        return
                    quiet = 0.0
                    yield ": keep-alive\n\n"
                await asyncio.sleep(CHECK_SECONDS)
                quiet += CHECK_SECONDS
                left -= CHECK_SECONDS

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return api
