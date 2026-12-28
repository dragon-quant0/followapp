"""Makes each month's virtual statement (followapp/statements.py) of every capital band
with tickets once the month is over, and keeps the last KEEP_MONTHS of each.

Open positions are valued at the close of the month's last trading day, from the daily
bars (a remake later gets the same, but for a dividend since: the bars are adjusted for it);
a stock without bars at its live quote, the month's last close only until the next session.
A statement that still values a holding at its ticket price (`stale`: no bars, no quote) is
made again at each run for RETRY_DAYS. The same loop trims the audit trail's routine entries
once a day (store.trim_audit)."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from followapp.positions import replay
from followapp.statements import build_statement, month_bounds, month_key, previous_month

logger = logging.getLogger("followapp.statements")

KEEP_MONTHS = 12
# a month's statement with a holding left at its ticket price is made again this long
RETRY_DAYS = 7
# routine entries of the audit trail (logins, codes, devices) are kept this long
AUDIT_ROUTINE_DAYS = 180
# the daily bars asked for a month-end close (more than the trading days of a month)
CLOSE_BARS = 40


class StatementJob:
    def __init__(self, store, market, tz, clock, interval_seconds=600):
        self.store, self.market, self.tz, self.clock = store, market, tz, clock
        self.interval = interval_seconds
        self.tidied = None

    async def closes(self, codes, last_day):
        """{code: its close on last_day or the trading day before} from the daily bars; the live
        quote for a code without bars."""
        out = {}
        for code in codes:
            bars = [bar for bar in await self.market.daily_bars(code, CLOSE_BARS) if bar.date <= last_day.isoformat()]
            if bars:
                out[code] = bars[-1].close
        missing = [code for code in codes if code not in out]
        if missing:
            out.update({code: quote.price for code, quote in (await self.market.quotes(missing)).items()})
        return out

    async def build(self, month, band, preview=False):
        """A band's statement of month (its first day): a finished month at its last closes,
        this month (preview) at the live prices."""
        tickets = self.store.trade_signals(band)
        _, end = month_bounds(month, self.tz)
        held = sorted(replay([t for t in tickets if _before(t, end)]))
        if preview:
            prices = {code: quote.price for code, quote in (await self.market.quotes(held)).items()}
        else:
            prices = await self.closes(held, (end.astimezone(self.tz) - timedelta(days=1)).date())
        previous = self.store.get_statement(month_key(previous_month(month)), band)
        return build_statement(month, tickets, previous["marks"] if previous else {}, prices,
                               self.tz, self.clock(), preview=preview)

    async def current(self, band):
        """This month so far, at the live prices; not stored."""
        return await self.build(self.clock().astimezone(self.tz).date().replace(day=1), band,
                                preview=True)

    async def make(self, month, band):
        body = await self.build(month, band)
        self.store.put_statement(month_key(month), body, KEEP_MONTHS, band)
        logger.info("statement %s of band %s: %+.2f%%, %d fills, %d held", body["month"], band,
                    body["return_pct"], len(body["fills"]), len(body["holdings"]))
        return body

    async def run_once(self):
        """The statements of the month that just ended, of the bands it is due for and not made
        yet; the ones made."""
        month = previous_month(self.clock().astimezone(self.tz).date())
        _, end = month_bounds(month, self.tz)
        made = []
        for band in self.store.signal_bands():
            stored = self.store.get_statement(month_key(month), band)
            if stored is not None:
                if stored.get("stale") and self.clock() - end < timedelta(days=RETRY_DAYS):
                    body = await self.make(month, band)
                    made.append(body)
                    if body["stale"]:
                        logger.warning("statement %s of band %s: no close for %s yet, tried again later",
                                       body["month"], band, ", ".join(body["stale"]))
                continue
            if any(_before(t, end) for t in self.store.trade_signals(band)):
                made.append(await self.make(month, band))
        return made

    def tidy(self):
        """Once a day: the audit trail's routine entries older than AUDIT_ROUTINE_DAYS go."""
        today = self.clock().astimezone(self.tz).date()
        if self.tidied == today:
            return 0
        self.tidied = today
        before = (self.clock() - timedelta(days=AUDIT_ROUTINE_DAYS)).astimezone(timezone.utc)
        removed = self.store.trim_audit(before.isoformat(timespec="seconds"))
        if removed:
            logger.info("audit trail: %d routine entries older than %d days removed", removed, AUDIT_ROUTINE_DAYS)
        return removed

    async def loop(self):
        while True:
            try:
                await self.run_once()
                self.tidy()
            except Exception:
                logger.exception("statement job failed")
            await asyncio.sleep(self.interval)


def _before(ticket, moment):
    return datetime.fromisoformat(ticket["created_at"]) < moment
