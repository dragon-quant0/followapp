"""Partners (old customers, teams, platforms) and their commission report."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request

from followapp import schemas
from followapp.server.context import client_ip
from followapp.server.store import NotFound


def router(ctx, auth):
    api = APIRouter(dependencies=[Depends(auth.admin)])
    store = ctx.store

    @api.get("/admin/partners", response_model=list[schemas.PartnerOut])
    def partners():
        return [schemas.PartnerOut(**row) for row in store.list_partners()]

    @api.post("/admin/partners", response_model=schemas.PartnerMutation)
    def create_partner(body: schemas.PartnerCreate, request: Request):
        if body.kind == "customer":
            if body.user_id is None:
                raise HTTPException(422, "a customer partner must be an existing user")
            ctx.require_user(body.user_id)
        partner, revision = store.create_partner(body.model_dump(), client_ip(request))
        ctx.save_snapshot()
        return schemas.PartnerMutation(revision=revision, partner=partner)

    @api.patch("/admin/partners/{partner_id}", response_model=schemas.PartnerMutation)
    def update_partner(partner_id: int, body: schemas.PartnerUpdate, request: Request):
        try:
            partner, revision = store.update_partner(partner_id, body.model_dump(exclude_unset=True),
                                                     client_ip(request))
        except NotFound:
            raise HTTPException(404, "partner not found")
        ctx.save_snapshot()
        return schemas.PartnerMutation(revision=revision, partner=partner)

    @api.get("/admin/partners/{partner_id}/report", response_model=schemas.PartnerReport)
    def partner_report(partner_id: int, start: Optional[date] = None, end: Optional[date] = None):
        partner = store.get_partner(partner_id)
        if partner is None:
            raise HTTPException(404, "partner not found")
        users = [user for user in store.list_users() if user["referred_by"] == partner_id]
        ids = {user["id"] for user in users}
        paid = [row for row in store.list_payments() if row["user_id"] in ids
                and (start is None or row["paid_on"] >= start.isoformat())
                and (end is None or row["paid_on"] <= end.isoformat())]
        revenue = round(sum(row["amount"] for row in paid), 2)
        return schemas.PartnerReport(
            partner=partner, users=[ctx.user_out(user) for user in users],
            payments=[schemas.PaymentOut(**row) for row in paid], revenue=revenue,
            commission=round(revenue * partner["commission_pct"] / 100, 2))

    return api
