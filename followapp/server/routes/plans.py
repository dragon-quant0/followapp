"""A member buys or renews: the plans on sale with how to pay, the orders the member
files after paying, stating the amount paid (the admin confirms them in the console, at
that amount), and the member's own payments."""

from fastapi import APIRouter, Depends, HTTPException, Request

from followapp import schemas
from followapp.plans import purchasable
from followapp.server.context import client_ip
from followapp.server.store import Conflict, NotFound


def router(ctx, auth):
    api = APIRouter()
    store = ctx.store

    # a member whose membership has run out still sees the plans: auth.current_user,
    # not auth.entitled_user
    @api.get("/api/plans", response_model=schemas.PlanList)
    def plans(user=Depends(auth.current_user)):
        runtime, seats = ctx.runtime(), ctx.seats()
        offers = [schemas.PlanOffer(**plan, seats_left=seats[plan["tier"]]["left"],
                                    sold_out=ctx.sold_out(user, plan["tier"], seats))
                  for plan in store.list_plans() if purchasable(plan)]
        return schemas.PlanList(plans=offers, payment_note=runtime["payment_note"],
                                payment_qr=runtime["payment_qr"], contact=runtime["contact"],
                                sold_out=bool(offers) and all(offer.sold_out for offer in offers),
                                grace_hours=runtime["order_grace_hours"])

    @api.get("/api/orders", response_model=list[schemas.OrderOut])
    def orders(user=Depends(auth.current_user)):
        return store.list_orders(user_id=user["id"], limit=20)

    @api.get("/api/payments", response_model=list[schemas.MemberPayment])
    def payments(user=Depends(auth.current_user)):
        return [schemas.MemberPayment(**row) for row in reversed(store.list_payments(user["id"]))]

    @api.post("/api/orders", response_model=schemas.OrderOut)
    def create_order(body: schemas.OrderRequest, request: Request,
                     user=Depends(auth.current_user)):
        plan = store.get_plan(body.tier)
        if plan is None or not purchasable(plan):
            raise HTTPException(422, {"code": "not_for_sale"})
        if round(body.amount, 2) != round(plan["price"], 2):
            # the price changed since the app showed it: the member sees the new one first
            raise HTTPException(409, {"code": "price_changed", "price": plan["price"]})
        if ctx.sold_out(user, body.tier):
            raise HTTPException(409, {"code": "sold_out"})
        # a member whose membership ran out comes back into its band: a seat there needed
        ctx.require_seat(user["band"], user)
        try:
            order = store.create_order(user["id"], plan, body.note.strip(), client_ip(request))
        except Conflict:
            raise HTTPException(409, {"code": "pending_order"})
        ctx.save_snapshot()
        return order

    @api.delete("/api/orders/{order_id}", response_model=schemas.OrderOut)
    def cancel_order(order_id: int, request: Request, user=Depends(auth.current_user)):
        try:
            order = store.decide_order(order_id, "cancelled", ip=client_ip(request),
                                       user_id=user["id"])
        except NotFound:
            raise HTTPException(404, "no such order")
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        ctx.save_snapshot()
        return order

    return api
