"""The revenue share (收益分成): who shares the revenue and by how much, from which month on
(each change a new split, the earlier ones kept), the running costs recovered before it is
shared (from this month on; a finished month keeps its figures), and a month's report
(followapp/shares.py), in the console and on the read-only page of the people who share it
(/console/share, an API key of scope share in its address)."""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from followapp import schemas
from followapp.server.context import client_ip
from followapp.server.fields import mask
from followapp.server.routes.admin_keys import key_out, make_key
from followapp.server.store import Conflict, NotFound
from followapp.shares import SplitError, check_holders, recovered, recovery, share_report
from followapp.statements import month_key, next_month, parse_month, previous_month

MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"
# the months of a report's summary
SUMMARY_MONTHS = 12


def router(ctx, auth):
    api = APIRouter()
    store = ctx.store

    def utc(day):
        """The start of day where the trader is, in UTC as the audit trail writes it."""
        return (datetime(day.year, day.month, day.day, tzinfo=ctx.tz).astimezone(timezone.utc)
                .isoformat(timespec="seconds"))

    def report(month):
        today = ctx.today()
        month = month or month_key(today)
        first = parse_month(month)
        months, day = [], today.replace(day=1)
        for _ in range(SUMMARY_MONTHS):
            months.append(month_key(day))
            day = previous_month(day)
        # a member as the report names it: its number and its account, masked
        members = {user["id"]: "#%d %s" % (user["id"], mask("phone", user["phone"]) if user["phone"]
                                           else mask("email", user["email"]))
                   for user in store.list_users()}
        start, end = utc(first), utc(next_month(first))
        return dict(share_report(store.list_payments(), store.list_splits(), month, months, members,
                                 {partner["id"]: partner["name"] for partner in store.list_partners()},
                                 store.audit_between(start, end, ("user_updated",)),
                                 store.audit_between(start, end, ("plan_changed",)), store.list_costs()),
                    tiers={plan["tier"]: plan["label"] for plan in store.list_plans()})

    def costs():
        this = month_key(ctx.today())
        return recovered(store.list_costs(), recovery(store.list_payments(), store.list_costs(), this))

    def require_cost(cost_id):
        cost = next((cost for cost in store.list_costs() if cost["id"] == cost_id), None)
        if cost is None:
            raise HTTPException(404, "no such cost")
        return cost

    def viewers():
        return [key_out(key) for key in store.list_api_keys() if key["scope"] == "share"]

    @api.get("/admin/shares", response_model=schemas.ShareSetup, dependencies=[Depends(auth.admin)])
    def setup():
        return schemas.ShareSetup(splits=store.list_splits(), viewers=viewers(), costs=costs())

    @api.post("/admin/shares/costs", response_model=schemas.Mutation)
    def add_cost(body: schemas.CostIn, request: Request, actor: str = Depends(auth.admin)):
        """From this month on: the months before keep their figures."""
        _, revision = store.add_cost(dict(body.model_dump(), name=body.name.strip(), since=month_key(ctx.today())),
                                     client_ip(request), actor)
        ctx.save_snapshot()
        return schemas.Mutation(revision=revision)

    @api.post("/admin/shares/costs/{cost_id}/end", response_model=schemas.Mutation)
    def end_cost(cost_id: int, request: Request, actor: str = Depends(auth.admin)):
        """A monthly cost: this month is its last."""
        cost = require_cost(cost_id)
        if cost["kind"] != "monthly" or cost["until"]:
            raise HTTPException(409, {"code": "cost_not_running", "message": "only a running monthly cost ends"})
        revision = store.end_cost(cost_id, month_key(ctx.today()), client_ip(request), actor)
        ctx.save_snapshot()
        return schemas.Mutation(revision=revision)

    @api.delete("/admin/shares/costs/{cost_id}", response_model=schemas.Mutation)
    def delete_cost(cost_id: int, request: Request, actor: str = Depends(auth.admin)):
        """Only one of this month: one in a finished month stays (a monthly one ends instead)."""
        if require_cost(cost_id)["since"] < month_key(ctx.today()):
            raise HTTPException(409, {"code": "cost_in_past_months", "message": "it counts in finished months"})
        revision = store.delete_cost(cost_id, client_ip(request), actor)
        ctx.save_snapshot()
        return schemas.Mutation(revision=revision)

    @api.post("/admin/shares", response_model=schemas.Mutation, dependencies=[Depends(auth.admin)])
    def save_split(body: schemas.SplitIn, request: Request):
        """A new split from this month on; the months before keep theirs."""
        try:
            holders = check_holders([holder.model_dump() for holder in body.holders])
        except SplitError as exc:
            raise HTTPException(422, str(exc))
        _, revision = store.add_split(month_key(ctx.today()), holders, body.note.strip(),
                                      client_ip(request))
        ctx.save_snapshot()
        return schemas.Mutation(revision=revision)

    @api.get("/admin/shares/report", response_model=schemas.ShareReport, dependencies=[Depends(auth.admin)])
    def admin_report(month: Optional[str] = Query(default=None, pattern=MONTH)):
        return report(month)

    @api.post("/admin/shares/viewers", response_model=schemas.ApiKeyCreated,
              dependencies=[Depends(auth.admin)])
    def add_viewer(body: schemas.NamedKeyCreate, request: Request, actor: str = Depends(auth.admin)):
        """A read-only link to the report for one of the people who share the revenue: the key
        is shown once."""
        raw, key, revision = make_key(store, "share", body.name.strip(), client_ip(request), actor)
        ctx.save_snapshot()
        return schemas.ApiKeyCreated(revision=revision, key=raw, api_key=key_out(key))

    @api.delete("/admin/shares/viewers/{key_id}", response_model=schemas.ApiKeyMutation,
                dependencies=[Depends(auth.admin)])
    def revoke_viewer(key_id: int, request: Request, actor: str = Depends(auth.admin)):
        if key_id not in {viewer.id for viewer in viewers()}:
            raise HTTPException(404, "no such link")
        try:
            key, revision = store.revoke_api_key(key_id, client_ip(request), actor)
        except NotFound:
            raise HTTPException(404, "no such link")
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        ctx.save_snapshot()
        return schemas.ApiKeyMutation(revision=revision, api_key=key_out(key))

    @api.get("/api/share/report", response_model=schemas.ShareReport, dependencies=[Depends(auth.viewer)])
    def viewer_report(month: Optional[str] = Query(default=None, pattern=MONTH)):
        return report(month)

    return api
