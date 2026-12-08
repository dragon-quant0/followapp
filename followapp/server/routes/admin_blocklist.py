"""The admin's blacklist: phone numbers and emails that may not apply for the trial, get a
registration code or register; a member put on it is disabled (store.block)."""

from fastapi import APIRouter, Depends, HTTPException, Request

from followapp import schemas
from followapp.server.context import client_ip
from followapp.server.store import NotFound


def router(ctx, auth):
    api = APIRouter(dependencies=[Depends(auth.admin)])
    store = ctx.store

    @api.get("/admin/blocklist", response_model=list[schemas.BlockOut])
    def blocklist():
        return store.list_blocklist()

    @api.post("/admin/blocklist", response_model=schemas.BlockMutation)
    def block(body: schemas.BlockRequest, request: Request):
        if body.user_id is not None:
            user = ctx.require_user(body.user_id)
            kind = "phone" if user["phone"] else "email"
            account = user[kind]
        else:
            kind, account = ctx.account_of(body.account)
        user_id, revision = store.block(kind, account, body.note.strip(), ip=client_ip(request))
        ctx.save_snapshot()
        return schemas.BlockMutation(revision=revision, user_id=user_id)

    @api.delete("/admin/blocklist/{entry_id}", response_model=schemas.Mutation)
    def unblock(entry_id: int, request: Request):
        entry = next((row for row in store.list_blocklist() if row["id"] == entry_id), None)
        member = store.get_user(entry["user_id"]) if entry and entry["user_id"] else None
        # active again, a paid-up member takes its band's seat back
        if member is not None and member["status"] == "disabled" and ctx.is_paid(dict(member, status="active")):
            ctx.require_seat(member["band"])
        try:
            revision = store.unblock(entry_id, ip=client_ip(request))
        except NotFound:
            raise HTTPException(404, "no such blacklist entry")
        ctx.save_snapshot()
        return schemas.Mutation(revision=revision)

    return api
