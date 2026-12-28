"""A member's picks: watch items and trades they chose to compare returns with,
each with its position (followapp/picks.py). A simulation the app computes
from the tickets; nothing here touches a broker account."""

from datetime import datetime, time, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from followapp import schemas
from followapp.picks import ACTIVE, DEFAULT_PICK_POSITION, GONE, MAX_ACTIVE_PICKS, pick_state


def router(ctx, auth):
    api = APIRouter()
    store = ctx.store

    def month_start_iso():
        today = ctx.today()
        start = datetime.combine(today.replace(day=1), time(), tzinfo=ctx.tz)
        return start.astimezone(timezone.utc).isoformat(timespec="seconds")

    def states(signal_ids, band):
        """{signal id: ACTIVE / KEPT / GONE} of these tickets as picks of a member in band (a
        ticket of another band is gone: the member moved)."""
        trades = store.trade_signals(band)
        open_follows = {position.signal_ids[0] for position in ctx.positions(band).values()}
        closed = {}
        for signal in trades:
            if signal["action"] == "clear" and not signal["retracted"] and signal["entry_signal_id"]:
                closed[signal["entry_signal_id"]] = signal["created_at"]
        now, month = ctx.now_iso(), month_start_iso()
        signals = {signal_id: store.get_signal(signal_id) for signal_id in signal_ids}
        return {signal_id: GONE if signal is None or signal["band"] != band
                else pick_state(signal, closed.get(signal_id), open_follows, now, month)
                for signal_id, signal in signals.items()}

    def current(user):
        """The member's picks without the gone ones (removed here), with their state."""
        user_id = user["id"]
        rows = store.picks(user_id)
        state = states([row["signal_id"] for row in rows], user["band"])
        gone = [signal_id for signal_id, value in state.items() if value == GONE]
        if gone and store.remove_picks(user_id, gone):
            ctx.save_snapshot()
        return [schemas.PickOut(**row, state=state[row["signal_id"]]) for row in rows
                if state[row["signal_id"]] != GONE]

    @api.get("/api/picks", response_model=list[schemas.PickOut])
    def picks(user=Depends(auth.entitled_user)):
        return current(user)

    @api.put("/api/picks/{signal_id}", response_model=schemas.PickOut)
    def add_pick(signal_id: int, body: Optional[schemas.PickRequest] = None,
                 user=Depends(auth.entitled_user)):
        position = body.position_pct if body and body.position_pct is not None else DEFAULT_PICK_POSITION
        if states([signal_id], user["band"])[signal_id] != ACTIVE:
            raise HTTPException(422, {"code": "not_pickable",
                                      "message": "pick a watch item in the pool or the follow ticket "
                                                 "of an open trade"})
        others = [pick for pick in current(user) if pick.signal_id != signal_id]
        if sum(1 for pick in others if pick.state == ACTIVE) >= MAX_ACTIVE_PICKS:
            raise HTTPException(409, {"code": "too_many_picks", "limit": MAX_ACTIVE_PICKS})
        store.put_pick(user["id"], signal_id, position)
        ctx.save_snapshot()
        return next(pick for pick in current(user) if pick.signal_id == signal_id)

    @api.delete("/api/picks/{signal_id}")
    def remove_pick(signal_id: int, user=Depends(auth.entitled_user)):
        if store.remove_picks(user["id"], [signal_id]):
            ctx.save_snapshot()
        return {"ok": True}

    return api
