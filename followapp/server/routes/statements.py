"""The virtual monthly statements, one per capital band: the stored months of the
member's band, this month so far at live prices, and the admin's remake of a finished
month. The quant system and the console read a band's (?band=; the default band without)."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from followapp.bands import DEFAULT_BAND

from followapp import schemas
from followapp.statements import month_key


def parse_month_or_422(key):
    try:
        return datetime.strptime(key, "%Y-%m").date()
    except ValueError:
        raise HTTPException(422, "month is YYYY-MM")


def router(ctx, auth):
    api = APIRouter()
    store, job = ctx.store, ctx.statements

    def summary(body):
        return schemas.StatementSummary(month=body["month"], return_pct=body["return_pct"],
                                        generated_at=body["generated_at"],
                                        fills=len(body["fills"]), closed=len(body["closed"]),
                                        holdings=len(body["holdings"]), stale=len(body.get("stale") or []))

    def own_band(user, band):
        """?band= one of the session's bands (a reseller's key reads several); none: its first."""
        bands = ctx.bands_of(user)
        if band and band not in bands:
            raise HTTPException(404, "not a band of yours: %s" % band)
        return band or bands[0]

    @api.get("/api/statements", response_model=list[schemas.StatementSummary])
    def statements(band: str = "", user=Depends(auth.entitled_user)):
        return [summary(body) for body in store.list_statements(own_band(user, band))]

    @api.get("/api/statements/current", response_model=schemas.Statement)
    async def current(band: str = "", user=Depends(auth.entitled_user)):
        return await job.current(own_band(user, band))

    def stored(month, band):
        body = store.get_statement(month_key(parse_month_or_422(month)), band)
        if body is None:
            raise HTTPException(404, "no statement for %s" % month)
        return body

    @api.get("/api/statements/{month}", response_model=schemas.Statement)
    def statement(month: str, band: str = "", user=Depends(auth.entitled_user)):
        return stored(month, own_band(user, band))

    def band_of(band):
        return ctx.require_band(band)["key"] if band else DEFAULT_BAND

    # the publish key reads them too: the quant system compares its month with the members'
    @api.get("/admin/statements", response_model=list[schemas.StatementSummary],
             dependencies=[Depends(auth.publisher)])
    def admin_statements(band: str = ""):
        return [summary(body) for body in store.list_statements(band_of(band))]

    @api.get("/admin/statements/current", response_model=schemas.Statement,
             dependencies=[Depends(auth.publisher)])
    async def admin_current(band: str = ""):
        return await job.current(band_of(band))

    @api.get("/admin/statements/{month}", response_model=schemas.Statement,
             dependencies=[Depends(auth.publisher)])
    def admin_statement(month: str, band: str = ""):
        return stored(month, band_of(band))

    @api.post("/admin/statements/{month}", response_model=schemas.Statement,
              dependencies=[Depends(auth.admin)])
    async def remake(month: str, band: str = ""):
        """Makes a band's finished month again (the default band's without ?band=), at the
        prices of now: right after the month ends they are its last closes, later they are not."""
        first = parse_month_or_422(month)
        if month_key(first) >= month_key(ctx.today()):
            raise HTTPException(422, "%s is not over yet" % month)
        body = await job.make(first, band_of(band))
        ctx.save_snapshot()
        return body

    return api
