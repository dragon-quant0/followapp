"""The admin's members: the overview, accounts with tier, expiry and device limit,
renewals, devices, payments and the audit trail."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from followapp import schemas
from followapp.memberships import (TIERS, TermError, initial_paid_until, payment_kind,
                                   renewed_paid_until)
from followapp.plans import purchasable
from followapp.server import security
from followapp.server.context import client_ip
from followapp.server.store import Conflict, NotFound


def router(ctx, auth):
    api = APIRouter(dependencies=[Depends(auth.admin)])
    store, settings = ctx.store, ctx.settings

    def require_partner(partner_id):
        if partner_id is not None and store.get_partner(partner_id) is None:
            raise HTTPException(422, "partner %s does not exist" % partner_id)

    @api.get("/admin/overview")
    def overview():
        users, provisional = store.list_users(), ctx.provisional()
        tiers = {tier: sum(1 for user in users if user["tier"] == tier) for tier in TIERS}
        return {"revision": store.revision(), "users": len(users),
                "entitled_users": sum(1 for user in users if ctx.is_entitled(user, provisional)),
                "tiers": tiers, "connected_users": len(ctx.hub.connected_users()),
                "latest_signal_id": store.latest_signal_id(), "push_enabled": ctx.push.enabled,
                "push": ctx.push.status(), "web_push_enabled": ctx.web_push.enabled,
                "seats": ctx.seats(),
                "plans_on_sale": sum(1 for plan in store.list_plans() if purchasable(plan)),
                "registration": {channel: settings.registration and channel in ctx.senders
                                 for channel in ("email", "sms")},
                "backup": ctx.backup.status() if ctx.backup is not None else None}

    @api.get("/admin/users", response_model=list[schemas.UserOut])
    def list_users():
        return [ctx.user_out(user) for user in store.list_users()]

    @api.post("/admin/users", response_model=schemas.UserMutation)
    def create_user(body: schemas.UserCreate, request: Request):
        require_partner(body.referred_by)
        plan = store.get_plan(body.tier)
        start = body.start_on or ctx.today()
        paid_until = initial_paid_until(body.tier, start, body.months or plan["months"],
                                        body.paid_until)
        months = (None if paid_until is None or body.paid_until is not None
                  else body.months or plan["months"])
        fields = {
            "phone": body.phone, "email": body.email, "name": body.name,
            "password_hash": security.hash_password(body.password), "tier": body.tier,
            "status": body.status, "paid_until": paid_until.isoformat() if paid_until else None,
            "address": body.address, "note": body.note, "referred_by": body.referred_by,
            "device_limit": plan["device_limit"] if body.device_limit is None else body.device_limit,
        }
        payment = {"kind": payment_kind(body.tier), "amount": body.amount, "months": months,
                   "paid_on": start.isoformat(), "note": "opened"}
        try:
            user, revision = store.create_user(fields, payment, client_ip(request))
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        ctx.save_snapshot()
        return schemas.UserMutation(revision=revision, user=ctx.user_out(user))

    @api.patch("/admin/users/{user_id}", response_model=schemas.UserMutation)
    def update_user(user_id: int, body: schemas.UserUpdate, request: Request):
        current = ctx.require_user(user_id)
        fields = body.model_dump(exclude_unset=True)
        if "password" in fields:
            fields["password_hash"] = security.hash_password(fields.pop("password"))
        if fields.get("referred_by") is not None:
            require_partner(fields["referred_by"])
        if not fields.get("phone", current["phone"]) and not fields.get("email", current["email"]):
            raise HTTPException(422, "a member needs a phone number or an email address")
        tier = fields.get("tier", current["tier"])
        if TIERS[tier].lifetime:
            fields["paid_until"] = None
        elif "paid_until" in fields and fields["paid_until"] is None:
            raise HTTPException(422, "%s members need a paid_until date" % tier)
        elif current["paid_until"] is None and "paid_until" not in fields:
            raise HTTPException(422, "leaving %s needs a paid_until date" % current["tier"])
        if ("tier" in fields and "device_limit" not in fields
                and TIERS[tier].reseller != TIERS[current["tier"]].reseller):
            fields["device_limit"] = store.get_plan(tier)["device_limit"]
        for key in ("paid_until", "onboarded_on"):
            if isinstance(fields.get(key), date):
                fields[key] = fields[key].isoformat()
        try:
            user, revision = store.update_user(user_id, fields, client_ip(request))
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        if "device_limit" in fields and store.trim_devices(user_id, user["device_limit"],
                                                           client_ip(request)):
            revision = store.revision()
        ctx.save_snapshot()
        return schemas.UserMutation(revision=revision, user=ctx.user_out(user))

    @api.post("/admin/users/{user_id}/renew", response_model=schemas.UserMutation)
    def renew(user_id: int, body: schemas.RenewRequest, request: Request):
        user = ctx.require_user(user_id)
        current = date.fromisoformat(user["paid_until"]) if user["paid_until"] else None
        try:
            paid_until = renewed_paid_until(user["tier"], current, ctx.today(), body.months)
        except TermError as exc:
            raise HTTPException(422, str(exc))
        payment = {"kind": "renewal", "amount": body.amount, "months": body.months,
                   "paid_on": (body.paid_on or ctx.today()).isoformat(), "note": body.note}
        user, revision = store.update_user(user_id, {"paid_until": paid_until.isoformat()},
                                           client_ip(request), payment=payment,
                                           action="user_renewed")
        ctx.save_snapshot()
        return schemas.UserMutation(revision=revision, user=ctx.user_out(user))

    @api.get("/admin/users/{user_id}/devices", response_model=list[schemas.DeviceOut])
    def user_devices(user_id: int):
        ctx.require_user(user_id)
        return [schemas.DeviceOut(**dict(row, push_registered=bool(row["registration_id"]
                                                                   or row["web_push"])))
                for row in store.devices(user_id)]

    @api.delete("/admin/users/{user_id}/devices", response_model=schemas.Mutation)
    def unbind_devices(user_id: int, request: Request, device_id: Optional[str] = None):
        ctx.require_user(user_id)
        try:
            revision = store.unbind_device(user_id, device_id, client_ip(request))
        except NotFound:
            raise HTTPException(404, "no such device")
        ctx.save_snapshot()
        return schemas.Mutation(revision=revision)

    @api.get("/admin/payments", response_model=list[schemas.PaymentOut])
    def payments(user_id: Optional[int] = None):
        return [schemas.PaymentOut(**row) for row in store.list_payments(user_id)]

    @api.get("/admin/audit", response_model=list[schemas.AuditOut])
    def audit(user_id: Optional[int] = None, limit: int = Query(default=200, ge=1, le=2000)):
        return [schemas.AuditOut(**row) for row in store.list_audit(user_id, limit)]

    return api
