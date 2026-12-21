"""The tickets for entitled members, those of their capital band (a reseller's key: the
bands chosen for it, ctx.bands_of): the list, the watch pool, the trader's open positions,
receipts, the live WebSocket and the quotes of what they look at."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect

from followapp import schemas

# the app pings every 25 s; a socket silent this long is closed (the app reconnects)
SILENT_SECONDS = 90


def router(ctx, auth):
    api = APIRouter()
    store, hub = ctx.store, ctx.hub

    @api.get("/api/signals", response_model=list[schemas.SignalOut])
    def signals(since_id: int = Query(default=0, ge=0), limit: int = Query(default=100, ge=1, le=500),
                with_open: bool = False, user=Depends(auth.entitled_user)):
        """The newest tickets of the member's band; with_open also every ticket of the open
        positions and of the trades the member picked, however old (a trade held for months
        starts at its follow ticket in the app, not at its last add)."""
        bands = ctx.bands_of(user)
        rows = store.list_signals(since_id, limit, bands)
        if with_open and since_id == 0:
            picks = store.picks(user["id"])
            have = {row["id"] for row in rows}
            for band in bands:
                wanted = {ticket for position in ctx.positions(band).values() for ticket in position.signal_ids}
                trades = store.trade_signals(band)
                for pick in picks:
                    picked = next((t for t in trades if t["id"] == pick["signal_id"] and t["action"] == "follow"), None)
                    for ticket in (t for t in trades if picked and t["code"] == picked["code"] and t["id"] >= picked["id"]):
                        wanted.add(ticket["id"])
                        if ticket["action"] == "clear" and not ticket["retracted"]:
                            break
                rows += [ticket for ticket in trades if ticket["id"] in wanted - have]
                have |= wanted
        return [ctx.signal_out(signal) for signal in rows]

    @api.get("/api/watch", response_model=list[schemas.SignalOut])
    def watch(user=Depends(auth.entitled_user)):
        rows = [signal for band in ctx.bands_of(user) for signal in store.active_watch(ctx.now_iso(), band)]
        return [ctx.signal_out(signal) for signal in sorted(rows, key=lambda signal: -signal["id"])]

    @api.get("/api/positions", response_model=list[schemas.PositionOut])
    def positions(user=Depends(auth.entitled_user)):
        return [schemas.PositionOut(**vars(position)) for band in ctx.bands_of(user)
                for position in ctx.positions(band).values()]

    @api.post("/api/signals/{signal_id}/ack")
    def ack(signal_id: int, user=Depends(auth.entitled_user)):
        signal = store.get_signal(signal_id)
        if signal is None or signal["band"] not in ctx.bands_of(user):
            raise HTTPException(404, "signal not found")
        store.ack_signal(signal_id, user["id"])
        return {"ok": True}

    @api.get("/api/quotes", response_model=list[schemas.QuoteOut])
    async def quotes(user=Depends(auth.entitled_user)):
        """Quotes of the active watch pool, the open positions and the member's picks;
        nothing else."""
        picked = [store.get_signal(row["signal_id"]) for row in store.picks(user["id"])]
        codes = {signal["code"] for signal in picked if signal}
        for band in ctx.bands_of(user):
            codes |= {signal["code"] for signal in store.active_watch(ctx.now_iso(), band)} | set(ctx.positions(band))
        return [ctx.quote_out(quote) for quote in (await ctx.market.quotes(sorted(codes))).values()]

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
        key = device_id.startswith("key:")
        hub.connect(user["id"], websocket, None if key else device_id, ctx.bands_of(user) if key else None)
        try:
            await websocket.send_json({"type": "hello", "latest_id": store.latest_signal_id()})
            while True:
                try:
                    text = await asyncio.wait_for(websocket.receive_text(), SILENT_SECONDS)
                except asyncio.TimeoutError:
                    # the session is checked at each ping: a client that sends none would keep
                    # the tickets after its phone was replaced or its key revoked
                    await websocket.close(code=4408)
                    return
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
