"""The admin's run-time settings (trial, payment instructions, contact, device
changes), the plans on sale, and the members' orders: confirming one extends
the membership and records the payment at the order's amount, the one the member
stated."""

from datetime import timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from followapp import schemas
from followapp.memberships import TIERS
from followapp.plans import SettingsError, check_settings, order_changes
from followapp.server.context import client_ip
from followapp.server.store import Conflict, NotFound


def router(ctx, auth):
    api = APIRouter(dependencies=[Depends(auth.admin)])
    store = ctx.store

    @api.get("/admin/settings", response_model=schemas.SettingsOut)
    def get_settings():
        return ctx.runtime()

    @api.patch("/admin/settings", response_model=schemas.SettingsOut)
    def put_settings(body: schemas.SettingsUpdate, request: Request):
        try:
            fields = check_settings(body.model_dump(exclude_unset=True))
        except SettingsError as exc:
            raise HTTPException(422, str(exc))
        store.put_settings(fields, client_ip(request))
        ctx.save_snapshot()
        return ctx.runtime()

    @api.get("/admin/plans", response_model=list[schemas.PlanOut])
    def plans():
        return store.list_plans()

    @api.patch("/admin/plans/{tier}", response_model=schemas.PlanOut)
    def update_plan(tier: str, body: schemas.PlanUpdate, request: Request):
        fields = body.model_dump(exclude_unset=True)
        if tier in TIERS and TIERS[tier].lifetime:
            fields.pop("months", None)
        try:
            plan, _ = store.update_plan(tier, fields, client_ip(request))
        except NotFound:
            raise HTTPException(404, "no such plan")
        ctx.save_snapshot()
        return plan

    @api.get("/admin/orders", response_model=list[schemas.OrderOut])
    def orders(status: Optional[schemas.OrderStatus] = None, user_id: Optional[int] = None,
               limit: int = Query(default=200, ge=1, le=100000), days: int = Query(default=0, ge=0, le=3650)):
        """days: those filed in the last days and every pending one (the console's default view)."""
        since = (ctx.clock() - timedelta(days=days)).astimezone(timezone.utc).isoformat(timespec="seconds") if days else None
        return store.list_orders(user_id=user_id, status=status, limit=limit, since=since)

    def pending(order_id):
        order = store.get_order(order_id)
        if order is None:
            raise HTTPException(404, "no such order")
        if order["status"] != "pending":
            raise HTTPException(409, "order %s is %s" % (order_id, order["status"]))
        return order

    @api.post("/admin/orders/{order_id}/confirm", response_model=schemas.OrderMutation)
    def confirm(order_id: int, body: schemas.OrderDecision, request: Request):
        """The money arrived: the member gets the plan as it was when ordered, and the
        payment is the order's amount."""
        order = pending(order_id)
        user = ctx.require_user(order["user_id"])
        ctx.require_seat(user["band"], user)
        plan = dict(store.get_plan(order["tier"]), months=order["months"], price=order["price"])
        fields, payment = order_changes(user, plan, ctx.today())
        payment["order_id"] = order_id
        payment["note"] = ("order %d %s" % (order_id, body.note)).strip()
        try:
            store.decide_order(order_id, "confirmed", body.note, ip=client_ip(request))
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        user, revision = store.update_user(user["id"], fields, client_ip(request),
                                           payment=payment, action="user_renewed")
        if "device_limit" in fields and store.trim_devices(user["id"], user["device_limit"],
                                                           client_ip(request)):
            revision = store.revision()
        ctx.save_snapshot()
        return schemas.OrderMutation(revision=revision, order=store.get_order(order_id))

    @api.post("/admin/orders/{order_id}/reject", response_model=schemas.OrderMutation)
    def reject(order_id: int, body: schemas.OrderDecision, request: Request):
        pending(order_id)
        try:
            order = store.decide_order(order_id, "rejected", body.note, ip=client_ip(request))
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        ctx.save_snapshot()
        return schemas.OrderMutation(revision=store.revision(), order=order)

    return api
