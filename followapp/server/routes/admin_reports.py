"""The admin's revenue report: money received per month, by kind and by tier
(followapp/reports.py); the console turns it into CSV."""

from fastapi import APIRouter, Depends, Query

from followapp import schemas
from followapp.reports import monthly_revenue


def router(ctx, auth):
    api = APIRouter(dependencies=[Depends(auth.admin)])

    @api.get("/admin/reports/revenue", response_model=schemas.RevenueReport)
    def revenue(months: int = Query(default=12, ge=1, le=60)):
        return monthly_revenue(ctx.store.list_payments(), ctx.today(), months)

    return api
