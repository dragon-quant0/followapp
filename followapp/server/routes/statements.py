"""The virtual monthly statements: the stored months for members, this month so
far at live prices, and the admin's remake of a finished month."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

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
                                        holdings=len(body["holdings"]))

    @api.get("/api/statements", response_model=list[schemas.StatementSummary])
    def statements(user=Depends(auth.entitled_user)):
        return [summary(body) for body in store.list_statements()]

    @api.get("/api/statements/current", response_model=schemas.Statement)
    async def current(user=Depends(auth.entitled_user)):
        return await job.current()

    def stored(month):
        body = store.get_statement(month_key(parse_month_or_422(month)))
        if body is None:
            raise HTTPException(404, "no statement for %s" % month)
        return body

    @api.get("/api/statements/{month}", response_model=schemas.Statement)
    def statement(month: str, user=Depends(auth.entitled_user)):
        return stored(month)

    # the publish key reads them too: the quant system compares its month with the members'
    @api.get("/admin/statements", response_model=list[schemas.StatementSummary],
             dependencies=[Depends(auth.publisher)])
    def admin_statements():
        return [summary(body) for body in store.list_statements()]

    @api.get("/admin/statements/current", response_model=schemas.Statement,
             dependencies=[Depends(auth.publisher)])
    async def admin_current():
        return await job.current()

    @api.get("/admin/statements/{month}", response_model=schemas.Statement,
             dependencies=[Depends(auth.publisher)])
    def admin_statement(month: str):
        return stored(month)

    @api.post("/admin/statements/{month}", response_model=schemas.Statement,
              dependencies=[Depends(auth.admin)])
    async def remake(month: str):
        """Makes a finished month's statement again, at the prices of now: right after the
        month ends they are its last closes, later they are not."""
        first = parse_month_or_422(month)
        if month_key(first) >= month_key(ctx.today()):
            raise HTTPException(422, "%s is not over yet" % month)
        body = await job.make(first)
        ctx.save_snapshot()
        return body

    return api
