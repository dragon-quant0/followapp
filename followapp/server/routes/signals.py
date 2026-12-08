"""The tickets for entitled members: the list, the watch pool, the trader's open
positions, receipts, the live WebSocket and the quotes of what they look at."""

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect

from followapp import schemas


def router(ctx, auth):
    api = APIRouter()
    store, hub = ctx.store, ctx.hub

    @api.get("/api/signals", response_model=list[schemas.SignalOut])
    def signals(since_id: int = Query(default=0, ge=0),
                limit: int = Query(default=100, ge=1, le=500), user=Depends(auth.entitled_user)):
        return [ctx.signal_out(signal) for signal in store.list_signals(since_id, limit)]

    @api.get("/api/watch", response_model=list[schemas.SignalOut])
    def watch(user=Depends(auth.entitled_user)):
        return [ctx.signal_out(signal) for signal in store.active_watch(ctx.now_iso())]

    @api.get("/api/positions", response_model=list[schemas.PositionOut])
    def positions(user=Depends(auth.entitled_user)):
        return [schemas.PositionOut(**vars(position)) for position in ctx.positions().values()]

    @api.post("/api/signals/{signal_id}/ack")
    def ack(signal_id: int, user=Depends(auth.entitled_user)):
        if store.get_signal(signal_id) is None:
            raise HTTPException(404, "signal not found")
        store.ack_signal(signal_id, user["id"])
        return {"ok": True}

    @api.get("/api/quotes", response_model=list[schemas.QuoteOut])
    async def quotes(user=Depends(auth.entitled_user)):
        """Quotes of the active watch pool, the open positions and the member's picks;
        nothing else."""
        picked = [store.get_signal(row["signal_id"]) for row in store.picks(user["id"])]
        codes = sorted({signal["code"] for signal in store.active_watch(ctx.now_iso())}
                       | set(ctx.positions()) | {signal["code"] for signal in picked if signal})
        return [ctx.quote_out(quote) for quote in (await ctx.market.quotes(codes)).values()]

    @api.websocket("/ws")
    async def live(websocket: WebSocket, token: str = ""):
        session = auth.session_from_token(token)
        if session is None:
            await websocket.close(code=4401)
            return
        user, device_id = session
        await websocket.accept()
        if not ctx.is_entitled(user):
            await websocket.send_json({"type": "denied", "status": user["status"],
                                       "paid_until": user["paid_until"]})
            await websocket.close(code=4403)
            return
        hub.connect(user["id"], websocket, None if device_id.startswith("key:") else device_id)
        try:
            await websocket.send_json({"type": "hello", "latest_id": store.latest_signal_id()})
            while True:
                text = await websocket.receive_text()
                hub.seen(user["id"], websocket)
                # checked again on every ping (each 25 s): a phone another one replaced, a
                # password reset, a disabled or expired member loses the live tickets
                current = auth.session_from_token(token)
                if current is None or not ctx.is_entitled(current[0]):
                    await websocket.send_json({"type": "denied", "status": user["status"],
                                               "paid_until": user["paid_until"]})
                    await websocket.close(code=4401 if current is None else 4403)
                    return
                if text == "ping":
                    await websocket.send_json({"type": "pong"})
        except WebSocketDisconnect:
            pass
        finally:
            hub.disconnect(user["id"], websocket)

    return api
