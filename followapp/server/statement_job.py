"""Makes each month's virtual statement (followapp/statements.py) once the month
is over, and keeps the last KEEP_MONTHS.

The job runs right after midnight of the 1st (China time): until the next
session opens, a quote still shows the last close of the month that ended,
which is what open positions are valued at. A server that was down then
values them at the first price it gets afterwards."""

import asyncio
import logging
from datetime import datetime

from followapp.positions import replay
from followapp.statements import build_statement, month_bounds, month_key, previous_month

logger = logging.getLogger("followapp.statements")

KEEP_MONTHS = 12


class StatementJob:
    def __init__(self, store, market, tz, clock, interval_seconds=600):
        self.store, self.market, self.tz, self.clock = store, market, tz, clock
        self.interval = interval_seconds

    async def build(self, month, preview=False):
        """The statement of month (its first day) with the prices of now."""
        tickets = self.store.trade_signals()
        _, end = month_bounds(month, self.tz)
        held = replay([t for t in tickets if _before(t, end)])
        quotes = await self.market.quotes(sorted(held))
        previous = self.store.get_statement(month_key(previous_month(month)))
        return build_statement(month, tickets, previous["marks"] if previous else {},
                               {code: quote.price for code, quote in quotes.items()},
                               self.tz, self.clock(), preview=preview)

    async def current(self):
        """This month so far, at the live prices; not stored."""
        return await self.build(self.clock().astimezone(self.tz).date().replace(day=1),
                                preview=True)

    async def make(self, month):
        body = await self.build(month)
        self.store.put_statement(month_key(month), body, KEEP_MONTHS)
        logger.info("statement %s: %+.2f%%, %d fills, %d held", body["month"], body["return_pct"],
                    len(body["fills"]), len(body["holdings"]))
        return body

    async def run_once(self):
        """The statement of the month that just ended, if it is due and not made yet."""
        month = previous_month(self.clock().astimezone(self.tz).date())
        if self.store.get_statement(month_key(month)) is not None:
            return None
        _, end = month_bounds(month, self.tz)
        if not any(_before(t, end) for t in self.store.trade_signals()):
            return None
        return await self.make(month)

    async def loop(self):
        while True:
            try:
                await self.run_once()
            except Exception:
                logger.exception("statement job failed")
            await asyncio.sleep(self.interval)


def _before(ticket, moment):
    return datetime.fromisoformat(ticket["created_at"]) < moment
