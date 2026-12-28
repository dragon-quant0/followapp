"""Publishing tickets (the admin console and the quant system's publish key): stock
lookup and quotes, watch batches, trade tickets checked against the position,
retractions, receipts. A ticket belongs to a capital band (followapp/bands.py): the
console sends it to the bands it picks, a ticket each; a strategy's go to its band."""

import asyncio
import uuid
from collections import defaultdict
from contextlib import AsyncExitStack
from datetime import datetime, time as dtime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request

from followapp import schemas
from followapp.codes import CodeError, normalize_code
from followapp.positions import TRADE_ACTIONS, PositionError, check_new_signal, replay
from followapp.server import messages
from followapp.server.context import client_ip
from followapp.server.store import NotFound
from followapp.trading_days import add_trading_days

MAX_QUOTE_CODES = 100
WATCH_PUSH_TTL_CAP = 86400


def router(ctx, auth):
    api = APIRouter()
    store, market, settings, tz = ctx.store, ctx.market, ctx.settings, ctx.tz

    # the tickets of one stock in one band one after another: each is checked against the
    # position the one before left (the console and the quant system may publish in the same
    # moment, and the quote is awaited in between)
    code_locks = defaultdict(asyncio.Lock)
    # a watch list sent twice at once (a retry) is published once
    watch_lock = asyncio.Lock()

    def refuse_paused(strategy):
        # a ticket already published (its client_id again) still answers, above
        if strategy and strategy in ctx.paused_strategies():
            raise HTTPException(423, {"code": "strategy_paused", "strategy": strategy})

    def bands_of(body):
        """The bands a ticket goes to. A strategy names its one band, and moves to another only
        once it holds nothing in the band it publishes to (its positions stay with the members
        of the band they were opened in, and nobody would clear them)."""
        bands = list(dict.fromkeys(body.bands))
        for band in bands:
            ctx.require_band(band)
        if body.strategy:
            if len(bands) != 1:
                raise HTTPException(422, "a strategy publishes to one band")
            elsewhere = {band: [code for code, position in ctx.positions(band).items()
                                if position.strategy == body.strategy]
                         for band in store.signal_bands() if band != bands[0]}
            held = {band: codes for band, codes in elsewhere.items() if codes}
            if held:
                band, codes = sorted(held.items())[0]
                raise HTTPException(409, {"code": "strategy_holds", "strategy": body.strategy, "band": band,
                                          "codes": codes, "message": "%s still holds %s in %s: clear them there first"
                                          % (body.strategy, ", ".join(codes), ctx.band_label(band))})
        return bands

    def client_id_for(client_id, band, bands):
        return client_id if client_id is None or len(bands) == 1 else "%s:%s" % (client_id, band)

    async def locked(stack, code, bands):
        for band in sorted(bands):
            await stack.enter_async_context(code_locks[(band, code)])

    def band_query(band):
        """?band=, checked; none: None (every band)."""
        if band:
            ctx.require_band(band)
        return band or None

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
    def admin_signals(limit: int = Query(default=200, ge=1, le=1000), band: str = ""):
        return [ctx.signal_out(signal) for signal in store.list_signals(0, limit, band_query(band))]

    @api.get("/admin/positions", response_model=list[schemas.PositionOut],
             dependencies=[Depends(auth.publisher)])
    def admin_positions(band: str = ""):
        """A band's open positions (?band=); without: every band's, each with its band."""
        wanted = band_query(band)
        bands = [wanted] if wanted else store.signal_bands()
        return [schemas.PositionOut(**vars(position)) for key in bands for position in ctx.positions(key).values()]

    @api.post("/admin/signals", response_model=schemas.SignalMutation)
    async def publish(body: schemas.SignalCreate, background: BackgroundTasks, request: Request,
                      actor: str = Depends(auth.publisher)):
        bands = bands_of(body)
        async with AsyncExitStack() as stack:
            await locked(stack, body.code, bands)
            existing = store.find_signal_by_client_id(client_id_for(body.client_id, bands[0], bands))
            if existing is not None:
                return schemas.SignalMutation(revision=store.revision(), signal=ctx.signal_out(existing),
                                              signals=[ctx.signal_out(existing)], created=False)
            refuse_paused(body.strategy)
            histories = {band: store.signals_for_code(body.code, band) for band in bands}
            row = body.model_dump(exclude={"bands"})
            if row["price_ref"] is None or not row["name"]:
                quote = await market.quote(body.code)
                if row["price_ref"] is None:
                    if quote is None:
                        raise HTTPException(422, "no real-time quote for %s: enter the price"
                                            % body.code)
                    row["price_ref"] = quote.price
                if not row["name"]:
                    held = next((replay(history)[body.code] for history in histories.values()
                                 if body.code in replay(history)), None)
                    row["name"] = held.name if held and held.name else (quote.name if quote else "")
            now = ctx.clock()
            created_at = now.astimezone(timezone.utc).isoformat(timespec="seconds")
            rows = []
            for band in bands:
                if body.action in ("follow", "add"):
                    others = sum(position.position_pct for code, position in ctx.positions(band).items()
                                 if code != body.code)
                    if others + body.position_pct > 100:
                        raise HTTPException(409, {"code": "over_100", "message": "%s holds %g%% in other stocks: "
                                                  "%g%% more is more than the whole account" % (
                                                      ctx.band_label(band), others, body.position_pct)})
                held = replay(histories[band]).get(body.code)
                # a strategy moves and clears only what it opened (not the trader's, not another's)
                if body.strategy and held is not None and held.strategy != body.strategy:
                    raise HTTPException(409, {"code": "not_its_position", "message": "%s in %s was opened by %s, not %s"
                                              % (body.code, ctx.band_label(band), held.strategy or "the trader",
                                                 body.strategy)})
                try:
                    exit_fields = check_new_signal(histories[band], row, now, ctx.day_of)
                except PositionError as exc:
                    raise HTTPException(409, "%s: %s" % (ctx.band_label(band), exc) if len(bands) > 1 else str(exc))
                rows.append(dict(row, **exit_fields, band=band, created_at=created_at,
                                 client_id=client_id_for(body.client_id, band, bands)))
            signals, revision = store.add_signals(rows, client_ip(request), now_iso=created_at,
                                                  convert_watch=True, actor=actor)
            ctx.save_snapshot()
        outs = [ctx.signal_out(signal) for signal in signals]
        for signal, out in zip(signals, outs):
            title, text = messages.signal_text(signal, tz)
            await ctx.announce({"type": "signal", "signal": out.model_dump(mode="json")}, background,
                               title, text, signal["id"],
                               "exit" if body.action in ("reduce", "clear") else "trade",
                               settings.push_ttl_trade_seconds, signal["band"])
        return schemas.SignalMutation(revision=revision, signal=outs[0], signals=outs)

    @api.post("/admin/watch", response_model=schemas.SignalsMutation)
    async def publish_watch(body: schemas.WatchCreate, background: BackgroundTasks,
                            request: Request, actor: str = Depends(auth.publisher)):
        bands = bands_of(body)
        first_id = client_id_for(body.client_id, bands[0], bands)
        async with watch_lock:
            existing = store.find_signal_by_client_id("%s:0" % first_id if first_id else None)
            if existing is not None:
                batch = [signal for signal in store.list_signals(0, 1000)
                         if signal["batch_id"] == existing["batch_id"]]
                return schemas.SignalsMutation(revision=store.revision(), created=False,
                                               signals=[ctx.signal_out(s) for s in sorted(
                                                   batch, key=lambda s: s["id"])])
            refuse_paused(body.strategy)
            signals, revision, expires = await new_watch(body, bands, request, actor)
        outs = [ctx.signal_out(signal) for signal in signals]
        until_expiry = (expires - ctx.clock()).total_seconds()
        for band in bands:
            mine = [(signal, out) for signal, out in zip(signals, outs) if signal["band"] == band]
            title, text = messages.watch_text([signal for signal, _ in mine], body.days, tz)
            await ctx.announce({"type": "signals", "signals": [out.model_dump(mode="json") for _, out in mine]},
                               background, title, text, mine[0][0]["id"], "watch",
                               min(until_expiry, WATCH_PUSH_TTL_CAP), band)
        return schemas.SignalsMutation(revision=revision, signals=outs)

    async def new_watch(body, bands, request, actor):
        # days are trading days: a list published on Friday for one day lasts Monday's session
        expires = datetime.combine(add_trading_days(ctx.today(), body.days), dtime(15, 0), tz)
        quotes = await market.quotes([item.code for item in body.items
                                      if item.price_ref is None or not item.name])
        created_at = ctx.now_iso()
        batches = {band: uuid.uuid4().hex[:12] for band in bands}
        rows = [{"action": "watch", "code": item.code,
                 "name": item.name or (quotes[item.code].name if item.code in quotes else ""),
                 "created_at": created_at, "position_pct": 0.0,
                 "price_ref": item.price_ref or (quotes[item.code].price
                                                 if item.code in quotes else None),
                 "note": item.note or body.note, "strategy": body.strategy,
                 "client_id": "%s:%d" % (client_id_for(body.client_id, band, bands), i) if body.client_id else None,
                 "expires_at": expires.astimezone(timezone.utc).isoformat(timespec="seconds"),
                 "batch_id": batches[band], "band": band}
                for band in bands for i, item in enumerate(body.items)]
        signals, revision = store.add_signals(rows, client_ip(request), now_iso=created_at,
                                              actor=actor)
        ctx.save_snapshot()
        return signals, revision, expires

    @api.post("/admin/signals/{signal_id}/retract", response_model=schemas.SignalMutation)
    async def retract(signal_id: int, body: schemas.RetractRequest, background: BackgroundTasks,
                      request: Request, actor: str = Depends(auth.publisher)):
        target = store.get_signal(signal_id)
        if target is None:
            raise HTTPException(404, "signal not found")
        async with code_locks[(target["band"], target["code"])]:
            target = store.get_signal(signal_id)
            if target["retracted"]:
                raise HTTPException(409, {"code": "already_retracted", "message": "ticket %d is retracted already" % signal_id})
            if actor.startswith("key:") and not target["strategy"]:
                raise HTTPException(403, "a publish key retracts only a strategy's tickets")
            # the latest of the stock's chain only: retracting one before would void those after it
            later = [signal["id"] for signal in store.signals_for_code(target["code"], target["band"])
                     if signal["id"] > signal_id and signal["action"] in TRADE_ACTIONS and not signal["retracted"]]
            if target["action"] in TRADE_ACTIONS and later:
                raise HTTPException(409, {"code": "later_tickets", "later": later,
                                          "message": "ticket %d has later tickets of %s (%s): retract the latest first"
                                          % (signal_id, target["code"], ", ".join(map(str, later)))})
            try:
                signal, revision = store.retract_signal(signal_id, body.reason, client_ip(request),
                                                        actor=actor)
            except NotFound:
                raise HTTPException(404, "signal not found")
            ctx.save_snapshot()
        out = ctx.signal_out(signal)
        title, text = messages.retract_text(signal, tz)
        await ctx.announce({"type": "retract", "signal": out.model_dump(mode="json")}, background,
                           title, text, signal["id"], "retract", settings.push_ttl_trade_seconds,
                           signal["band"])
        return schemas.SignalMutation(revision=revision, signal=out, created=False)

    @api.get("/admin/signals/{signal_id}/acks", response_model=schemas.AckStats,
             dependencies=[Depends(auth.publisher)])
    def acks(signal_id: int):
        signal = store.get_signal(signal_id)
        if signal is None:
            raise HTTPException(404, "signal not found")
        acked = store.acked_users(signal_id)
        return schemas.AckStats(signal_id=signal_id, entitled_users=len(ctx.entitled_user_ids(signal["band"])),
                                acked_users=len(acked), acked=acked)

    return api
