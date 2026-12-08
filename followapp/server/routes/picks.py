"""A member's picks: watch items and trades they chose to compare returns with.
A simulation the app computes from the tickets; nothing here touches a broker
account."""

from fastapi import APIRouter, Depends, HTTPException

from followapp import schemas

MAX_PICKS = 200
# a watch item, or the follow ticket a trade starts with
PICKABLE = ("watch", "follow")


def router(ctx, auth):
    api = APIRouter()
    store = ctx.store

    @api.get("/api/picks", response_model=list[schemas.PickOut])
    def picks(user=Depends(auth.entitled_user)):
        return [schemas.PickOut(**row) for row in store.picks(user["id"])]

    @api.put("/api/picks/{signal_id}", response_model=schemas.PickOut)
    def add_pick(signal_id: int, user=Depends(auth.entitled_user)):
        signal = store.get_signal(signal_id)
        if signal is None or signal["retracted"] or signal["action"] not in PICKABLE:
            raise HTTPException(422, {"code": "not_pickable",
                                      "message": "pick a watch item or the follow ticket of a trade"})
        if not store.add_pick(user["id"], signal_id, MAX_PICKS):
            raise HTTPException(409, {"code": "too_many_picks", "limit": MAX_PICKS})
        ctx.save_snapshot()
        row = next(row for row in store.picks(user["id"]) if row["signal_id"] == signal_id)
        return schemas.PickOut(**row)

    @api.delete("/api/picks/{signal_id}")
    def remove_pick(signal_id: int, user=Depends(auth.entitled_user)):
        store.remove_pick(user["id"], signal_id)
        ctx.save_snapshot()
        return {"ok": True}

    return api
