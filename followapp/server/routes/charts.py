"""A stock's daily bars with the days of its tickets, for the app's chart. Only for the
stocks the tickets name: the server is no free market data source for anything else."""

from dataclasses import asdict
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query

from followapp import schemas
from followapp.codes import CodeError, normalize_code


def router(ctx, auth):
    api = APIRouter()

    @api.get("/api/kline", response_model=schemas.Chart)
    async def kline(code: str, days: int = Query(default=120, ge=20, le=250),
                    user=Depends(auth.entitled_user)):
        try:
            code = normalize_code(code)
        except CodeError:
            raise HTTPException(422, {"code": "code_invalid"})
        signals = sorted((s for band in ctx.bands_of(user) for s in ctx.store.signals_for_code(code, band)
                          if not s["retracted"]), key=lambda s: s["id"])
        if not signals:
            raise HTTPException(404, {"code": "not_a_ticket_stock"})
        bars = await ctx.market.daily_bars(code, days)
        marks = [{"date": ctx.day_of(datetime.fromisoformat(s["created_at"])), "action": s["action"],
                  "price": s["price_ref"], "signal_id": s["id"]} for s in signals]
        name = next((s["name"] for s in reversed(signals) if s["name"]), "")
        return {"code": code, "name": name, "bars": [asdict(bar) for bar in bars], "marks": marks}

    return api
