"""Applications for the trial (FOLLOWAPP_TRIAL_APPROVAL): anyone applies with the phone number
or email they will register with; the admin approves or rejects in the console; an approved
account then registers with a code (routes/accounts.py require_approval)."""

from datetime import timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from followapp import schemas
from followapp.accounts import is_mainland_mobile
from followapp.bands import DEFAULT_BAND
from followapp.server.context import CHANNELS, client_ip
from followapp.server.store import Conflict, NotFound


def router(ctx, auth):
    api = APIRouter()
    store, settings = ctx.store, ctx.settings

    @api.post("/api/applications", response_model=schemas.ApplicationSent, status_code=202)
    def apply(body: schemas.ApplicationCreate, request: Request):
        """Sends nothing (no code before the admin approved): an application costs no SMS."""
        if not settings.registration:
            raise HTTPException(403, {"code": "registration_disabled"})
        kind, account = ctx.account_of(body.account)
        if CHANNELS[kind] not in ctx.senders:
            raise HTTPException(403, {"code": "channel_disabled", "channel": CHANNELS[kind]})
        if kind == "phone" and not is_mainland_mobile(account):
            raise HTTPException(422, {"code": "account_invalid", "message": "a mainland China mobile number"})
        if not ctx.within_limit(ctx.application_ips, client_ip(request), settings.application_ip_daily_limit,
                                86400):
            raise HTTPException(429, {"code": "too_many_applications"})
        if store.get_user_by_account(kind, account) is not None:
            raise HTTPException(409, {"code": "account_exists"})
        if store.blocked(kind, account):
            raise HTTPException(403, {"code": "blocked"})
        band = ctx.require_band(body.band, new_member=True)["key"]
        application = store.add_application(kind, account, body.name.strip(), body.note.strip(),
                                            client_ip(request), band)
        ctx.save_snapshot()
        return schemas.ApplicationSent(status=application["status"])

    @api.get("/admin/applications", response_model=list[schemas.ApplicationOut],
             dependencies=[Depends(auth.admin)])
    def applications(status: str = Query(default="", pattern="^(|pending|approved|rejected|registered)$"),
                     days: int = Query(default=0, ge=0, le=3650)):
        """days: those filed in the last days and every pending one (the console's default view);
        0: all of them."""
        since = (ctx.clock() - timedelta(days=days)).astimezone(timezone.utc).isoformat(timespec="seconds") if days else None
        return store.list_applications(status or None, limit=100000, since=since)

    @api.patch("/admin/applications/{application_id}", response_model=schemas.ApplicationOut)
    def decide(application_id: int, body: schemas.ApplicationDecision, request: Request,
               actor: str = Depends(auth.admin)):
        """Approved, the applicant takes a seat in the band it chose: the approval confirms it."""
        current = store.get_application(application_id)
        if current is None:
            raise HTTPException(404, "application not found")
        if body.status == "approved" and current["status"] != "approved":
            ctx.require_seat(ctx.require_band(current["band"] or DEFAULT_BAND)["key"])
        try:
            application = store.decide_application(application_id, body.status, actor, client_ip(request))
        except NotFound:
            raise HTTPException(404, "application not found")
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        ctx.save_snapshot()
        return application

    return api
