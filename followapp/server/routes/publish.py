"""Publishing tickets (the admin console and the quant system's publish key): stock
lookup and quotes, watch batches, trade tickets checked against the position,
retractions, receipts."""

import uuid
from datetime import datetime, time as dtime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request

from followapp import schemas
from followapp.codes import CodeError, normalize_code
from followapp.positions import PositionError, check_new_signal, replay
from followapp.server import messages
from followapp.server.context import client_ip
from followapp.server.store import NotFound

MAX_QUOTE_CODES = 100
WATCH_PUSH_TTL_CAP = 86400


def router(ctx, auth):
    api = APIRouter()
    store, market, settings, tz = ctx.store, ctx.market, ctx.settings, ctx.tz

    def refuse_paused(strategy):
        # a ticket already published (its client_id again) still answers, above
        if strategy and strategy in ctx.paused_strategies():
            raise HTTPException(423, {"code": "strategy_paused", "strategy": strategy})

    @api.get("/admin/stocks", response_model=list[schemas.StockOut],
             dependencies=[Depends(auth.publisher)])
    async def search_stocks(q: str = Query(min_length=1, max_length=20),
                            limit: int = Query(default=10, ge=1, le=30)):
        hits = await market.search(q, limit)
        quotes = await market.quotes([hit.code for hit in hits])
        return [schemas.StockOut(code=hit.code, name=hit.name, pinyin=hit.pinyin, kind=hit.kind,
                                 price=quotes[hit.code].price if hit.code in quotes else None,
                                 change_pct=(quotes[hit.code].change_pct
                                             if hit.code in quotes else None))
                for hit in hits]

    @api.get("/admin/quotes", response_model=list[schemas.QuoteOut],
             dependencies=[Depends(auth.publisher)])
    async def admin_quotes(codes: str = Query(min_length=1, max_length=2000)):
        try:
            wanted = [normalize_code(code) for code in codes.split(",") if code.strip()]
        except CodeError as exc:
            raise HTTPException(422, str(exc))
        if len(wanted) > MAX_QUOTE_CODES:
            raise HTTPException(422, "at most %d codes per request" % MAX_QUOTE_CODES)
        return [ctx.quote_out(quote) for quote in (await market.quotes(wanted)).values()]

    @api.get("/admin/signals", response_model=list[schemas.SignalOut],
             dependencies=[Depends(auth.publisher)])
    def admin_signals(limit: int = Query(default=200, ge=1, le=1000)):
        return [ctx.signal_out(signal) for signal in store.list_signals(0, limit)]

    @api.get("/admin/positions", response_model=list[schemas.PositionOut],
             dependencies=[Depends(auth.publisher)])
    def admin_positions():
        return [schemas.PositionOut(**vars(position)) for position in ctx.positions().values()]

    @api.post("/admin/signals", response_model=schemas.SignalMutation)
    async def publish(body: schemas.SignalCreate, background: BackgroundTasks, request: Request,
                      actor: str = Depends(auth.publisher)):
        existing = store.find_signal_by_client_id(body.client_id)
        if existing is not None:
            return schemas.SignalMutation(revision=store.revision(),
                                          signal=ctx.signal_out(existing), created=False)
        refuse_paused(body.strategy)
        row = body.model_dump()
        history = store.signals_for_code(body.code)
        if row["price_ref"] is None or not row["name"]:
            quote = await market.quote(body.code)
            if row["price_ref"] is None:
                if quote is None:
                    raise HTTPException(422, "no real-time quote for %s: enter the price"
                                        % body.code)
                row["price_ref"] = quote.price
            if not row["name"]:
                held = replay(history).get(body.code)
                row["name"] = held.name if held and held.name else (quote.name if quote else "")
        now = ctx.clock()
        try:
            row.update(check_new_signal(history, row, now, ctx.day_of))
        except PositionError as exc:
            raise HTTPException(409, str(exc))
        row["created_at"] = now.astimezone(timezone.utc).isoformat(timespec="seconds")
        (signal,), revision = store.add_signals(
            [row], client_ip(request), now_iso=row["created_at"],
            convert_watch_code=body.code if body.action in ("follow", "add") else None,
            actor=actor)
        ctx.save_snapshot()
        out = ctx.signal_out(signal)
        title, text = messages.signal_text(signal, tz)
        await ctx.announce({"type": "signal", "signal": out.model_dump(mode="json")}, background,
                           title, text, signal["id"],
                           "exit" if body.action in ("reduce", "clear") else "trade",
                           settings.push_ttl_trade_seconds)
        return schemas.SignalMutation(revision=revision, signal=out)

    @api.post("/admin/watch", response_model=schemas.SignalsMutation)
    async def publish_watch(body: schemas.WatchCreate, background: BackgroundTasks,
                            request: Request, actor: str = Depends(auth.publisher)):
        first_id = "%s:0" % body.client_id if body.client_id else None
        existing = store.find_signal_by_client_id(first_id)
        if existing is not None:
            batch = [signal for signal in store.list_signals(0, 1000)
                     if signal["batch_id"] == existing["batch_id"]]
            return schemas.SignalsMutation(revision=store.revision(), created=False,
                                           signals=[ctx.signal_out(s) for s in sorted(
                                               batch, key=lambda s: s["id"])])
        refuse_paused(body.strategy)
        expires = datetime.combine(ctx.today() + timedelta(days=body.days), dtime(15, 0), tz)
        batch_id = uuid.uuid4().hex[:12]
        quotes = await market.quotes([item.code for item in body.items
                                      if item.price_ref is None or not item.name])
        created_at = ctx.now_iso()
        rows = [{"action": "watch", "code": item.code,
                 "name": item.name or (quotes[item.code].name if item.code in quotes else ""),
                 "created_at": created_at, "position_pct": 0.0,
                 "price_ref": item.price_ref or (quotes[item.code].price
                                                 if item.code in quotes else None),
                 "note": item.note or body.note, "strategy": body.strategy,
                 "client_id": "%s:%d" % (body.client_id, i) if body.client_id else None,
                 "expires_at": expires.astimezone(timezone.utc).isoformat(timespec="seconds"),
                 "batch_id": batch_id}
                for i, item in enumerate(body.items)]
        signals, revision = store.add_signals(rows, client_ip(request), now_iso=created_at,
                                              actor=actor)
        ctx.save_snapshot()
        outs = [ctx.signal_out(signal) for signal in signals]
        title, text = messages.watch_text(signals, body.days, tz)
        until_expiry = (expires - ctx.clock()).total_seconds()
        await ctx.announce({"type": "signals", "signals": [o.model_dump(mode="json") for o in outs]},
                           background, title, text, signals[0]["id"], "watch",
                           min(until_expiry, WATCH_PUSH_TTL_CAP))
        return schemas.SignalsMutation(revision=revision, signals=outs)

    @api.post("/admin/signals/{signal_id}/retract", response_model=schemas.SignalMutation)
    async def retract(signal_id: int, body: schemas.RetractRequest, background: BackgroundTasks,
                      request: Request, actor: str = Depends(auth.publisher)):
        try:
            signal, revision = store.retract_signal(signal_id, body.reason, client_ip(request),
                                                    actor=actor)
        except NotFound:
            raise HTTPException(404, "signal not found")
        ctx.save_snapshot()
        out = ctx.signal_out(signal)
        title, text = messages.retract_text(signal, tz)
        await ctx.announce({"type": "retract", "signal": out.model_dump(mode="json")}, background,
                           title, text, signal["id"], "retract", settings.push_ttl_trade_seconds)
        return schemas.SignalMutation(revision=revision, signal=out, created=False)

    @api.get("/admin/signals/{signal_id}/acks", response_model=schemas.AckStats,
             dependencies=[Depends(auth.publisher)])
    def acks(signal_id: int):
        if store.get_signal(signal_id) is None:
            raise HTTPException(404, "signal not found")
        acked = store.acked_users(signal_id)
        return schemas.AckStats(signal_id=signal_id, entitled_users=len(ctx.entitled_user_ids()),
                                acked_users=len(acked), acked=acked)

    return api
