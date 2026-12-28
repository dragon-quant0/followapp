"""The admin's members: the overview, accounts with tier, expiry and device limit,
renewals, devices, payments, the audit trail, the capital band (and the member's requests
to move), a reseller's API keys and deleting a member."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

import followapp
from followapp import schemas
from followapp.admin import console_build
from followapp.memberships import (TIERS, TermError, initial_paid_until, payment_kind,
                                   renewed_paid_until)
from followapp.plans import purchasable
from followapp.server import security
from followapp.server.context import client_ip
from followapp.server.routes.admin_keys import key_out, reseller_key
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
        return {"version": followapp.__version__, "revision": store.revision(), "dataset": store.dataset(),
                "users": len(users),
                "app_url": settings.app_url, "console_build": console_build(),
                "entitled_users": sum(1 for user in users if ctx.is_entitled(user, provisional)),
                "tiers": tiers, "connected_users": len(ctx.hub.connected_users()),
                "latest_signal_id": store.latest_signal_id(), "push_enabled": ctx.push.enabled,
                "push": ctx.push.status(), "web_push_enabled": ctx.web_push.enabled,
                "seats": ctx.seats(),
                "plans_on_sale": sum(1 for plan in store.list_plans() if purchasable(plan)),
                "registration": {channel: settings.registration and channel in ctx.senders
                                 for channel in ("email", "sms")},
                "codes": {channel: {"sent": counts.get(channel, 0), "cap": settings.code_cap(channel)}
                          for counts in [store.code_counts(ctx.today().isoformat())]
                          for channel in ("sms", "email")},
                "backup": ctx.backup.status() if ctx.backup is not None else None}

    @api.get("/admin/users", response_model=list[schemas.UserOut])
    def list_users():
        blocked, provisional = store.blocked_user_ids(), ctx.provisional()
        labels = {band["key"]: band["label"] for band in store.list_bands()}
        return [ctx.user_out(user, blocked, provisional, labels) for user in store.list_users()]

    def own_password(actor, password):
        """The member sets its password in the app; the admin token (the CLI) may set one, the
        console's session not (a stolen session must not take over members)."""
        if password is not None and actor == "console":
            raise HTTPException(403, "the member sets the password in the app")

    def seat_back(user, fields):
        """A member back in its band (active and paid up again): a seat there needed."""
        after = dict(user, **{key: value.isoformat() if isinstance(value, date) else value
                              for key, value in fields.items() if key in ("status", "paid_until")})
        if ctx.is_paid(after) and not ctx.is_paid(user):
            ctx.require_seat(user["band"])

    @api.post("/admin/users", response_model=schemas.UserMutation)
    def create_user(body: schemas.UserCreate, request: Request, actor: str = Depends(auth.admin)):
        own_password(actor, body.password)
        require_partner(body.referred_by)
        accounts = [(kind, value) for kind, value in (("phone", body.phone), ("email", body.email)) if value]
        if any(store.blocked(kind, value) for kind, value in accounts):
            raise HTTPException(409, "on the blacklist: take it off the blacklist first")
        ctx.require_band(body.band)
        ctx.require_seat(body.band)
        plan = store.get_plan(body.tier)
        if body.paid and (body.months is not None or body.paid_until is not None):
            raise HTTPException(422, "a paid plan has the plan's term: no months or paid_until")
        start = body.start_on or ctx.today()
        paid_until = initial_paid_until(body.tier, start, body.months or plan["months"],
                                        body.paid_until)
        months = (None if paid_until is None or body.paid_until is not None
                  else body.months or plan["months"])
        fields = {
            "phone": body.phone, "email": body.email, "name": body.name,
            # no password: the member sets one by registering with a code (routes/accounts.py)
            "password_hash": security.hash_password(body.password) if body.password else "",
            "tier": body.tier,
            "status": body.status, "paid_until": paid_until.isoformat() if paid_until else None,
            "address": body.address, "note": body.note, "referred_by": body.referred_by,
            "device_limit": plan["device_limit"] if body.device_limit is None else body.device_limit,
            "band": body.band,
            # who opened it, for the review of a leaked console's doings (the local console)
            "registered_via": "console" if actor == "console" else "admin",
        }
        payment = {"kind": payment_kind(body.tier), "amount": plan["price"] if body.paid else 0,
                   "months": months, "paid_on": ctx.today().isoformat(), "note": "opened"}
        try:
            user, _ = store.create_user(fields, payment, client_ip(request), actor=actor)
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        # the admin opened it: an application of its phone or email is done with
        for kind, value in accounts:
            if store.application_for(kind, value):
                store.application_registered(kind, value)
        ctx.save_snapshot()
        return schemas.UserMutation(revision=store.revision(), user=ctx.user_out(user))

    @api.patch("/admin/users/{user_id}", response_model=schemas.UserMutation)
    def update_user(user_id: int, body: schemas.UserUpdate, request: Request, actor: str = Depends(auth.admin)):
        current = ctx.require_user(user_id)
        fields = body.model_dump(exclude_unset=True)
        own_password(actor, fields.get("password"))
        if "password" in fields:
            fields["password_hash"] = security.hash_password(fields.pop("password"))
        if fields.get("status", "disabled") != "disabled" and user_id in store.blocked_user_ids():
            raise HTTPException(409, "on the blacklist: take the member off the blacklist first")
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
        seat_back(current, fields)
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
        """Paid terms of the member's plan, each at its price, or months with no money."""
        user = ctx.require_user(user_id)
        plan = store.get_plan(user["tier"])
        months, amount = body.months, 0
        if body.periods:
            if not plan["months"]:
                raise HTTPException(422, "the %s plan has no term to renew" % user["tier"])
            months, amount = body.periods * plan["months"], round(body.periods * plan["price"], 2)
        current = date.fromisoformat(user["paid_until"]) if user["paid_until"] else None
        try:
            paid_until = renewed_paid_until(user["tier"], current, ctx.today(), months)
        except TermError as exc:
            raise HTTPException(422, str(exc))
        seat_back(user, {"paid_until": paid_until.isoformat()})
        payment = {"kind": "renewal", "amount": amount, "months": months,
                   "paid_on": ctx.today().isoformat(), "note": body.note}
        user, revision = store.update_user(user_id, {"paid_until": paid_until.isoformat()},
                                           client_ip(request), payment=payment,
                                           action="user_renewed")
        ctx.save_snapshot()
        return schemas.UserMutation(revision=revision, user=ctx.user_out(user))

    @api.post("/admin/users/{user_id}/band-request", response_model=schemas.UserMutation)
    def decide_band(user_id: int, body: schemas.BandDecision, request: Request):
        """The member's request to move to another band (members choose their band, the admin
        confirms it): approved, it moves (a seat there needed); rejected, it stays."""
        user = ctx.require_user(user_id)
        if not user["band_request"]:
            raise HTTPException(409, "member %d asked for no other band" % user_id)
        fields = {"band_request": ""}
        if body.approve:
            ctx.require_band(user["band_request"])
            ctx.require_seat(user["band_request"], user)
            fields["band"] = user["band_request"]
        user, revision = store.update_user(user_id, fields, client_ip(request),
                                           action="band_approved" if body.approve else "band_rejected")
        ctx.save_snapshot()
        return schemas.UserMutation(revision=revision, user=ctx.user_out(user))

    @api.delete("/admin/users/{user_id}", response_model=schemas.Mutation)
    def delete_user(user_id: int, request: Request):
        """store.delete_user: payments and decided orders stay for the books."""
        ctx.require_user(user_id)
        revision = store.delete_user(user_id, client_ip(request))
        ctx.save_snapshot()
        return schemas.Mutation(revision=revision)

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

    def reseller_keys(user_id):
        return [key for key in store.list_api_keys() if key["scope"] == "member" and key["user_id"] == user_id]

    @api.get("/admin/users/{user_id}/keys", response_model=list[schemas.ApiKeyOut])
    def user_keys(user_id: int):
        """A reseller's keys for its own systems (docs/zh/07_reseller-api.md), the revoked too."""
        ctx.require_user(user_id)
        return [key_out(key) for key in reseller_keys(user_id)]

    @api.post("/admin/users/{user_id}/keys", response_model=schemas.ApiKeyCreated)
    def add_user_key(user_id: int, body: schemas.ResellerKeyCreate, request: Request,
                     actor: str = Depends(auth.admin)):
        """The key for the bands chosen, shown once; a reseller's only, and its key before
        stops. It stops working too while the member is not entitled or no longer a reseller."""
        raw, key, revision = reseller_key(ctx, user_id, body.bands, client_ip(request), actor)
        ctx.save_snapshot()
        return schemas.ApiKeyCreated(revision=revision, key=raw, api_key=key_out(key))

    @api.delete("/admin/users/{user_id}/keys/{key_id}", response_model=schemas.ApiKeyMutation)
    def revoke_user_key(user_id: int, key_id: int, request: Request, actor: str = Depends(auth.admin)):
        if key_id not in {key["id"] for key in reseller_keys(user_id)}:
            raise HTTPException(404, "no such key")
        try:
            key, revision = store.revoke_api_key(key_id, client_ip(request), actor)
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        ctx.save_snapshot()
        return schemas.ApiKeyMutation(revision=revision, api_key=key_out(key))

    @api.get("/admin/payments", response_model=list[schemas.PaymentOut])
    def payments(user_id: Optional[int] = None):
        return [schemas.PaymentOut(**row) for row in store.list_payments(user_id)]

    @api.get("/admin/audit", response_model=list[schemas.AuditOut])
    def audit(user_id: Optional[int] = None, limit: int = Query(default=200, ge=1, le=2000)):
        return [schemas.AuditOut(**row) for row in store.list_audit(user_id, limit)]

    return api
