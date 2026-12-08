"""A-share trading days: the weekdays the Shanghai and Shenzhen exchanges open. No Saturday
or Sunday is one, a make-up workday (调休上班) neither.

HOLIDAYS are the exchanges' closures: 2026 from the SSE's notice (上证公告〔2025〕45号,
2025-12-22); 2027 from the State Council's holiday arrangement (国办发明电〔2026〕10号,
2026-11-05), the way the SSE's notices have followed it; check them against the SSE's own
2027 notice when it is out (late December 2026). A year not listed counts weekdays only."""

from datetime import date, timedelta

# the holidays, first and last day (weekends inside them were closed anyway)
HOLIDAYS = {
    2026: [("01-01", "01-03"), ("02-15", "02-23"), ("04-04", "04-06"), ("05-01", "05-05"),
           ("06-19", "06-21"), ("09-25", "09-27"), ("10-01", "10-07")],
    2027: [("01-01", "01-03"), ("02-05", "02-13"), ("04-03", "04-05"), ("05-01", "05-05"),
           ("06-09", "06-09"), ("09-15", "09-15"), ("10-01", "10-07")],
}


def _closed():
    days = set()
    for year, spans in HOLIDAYS.items():
        for first, last in spans:
            day, end = date.fromisoformat("%d-%s" % (year, first)), date.fromisoformat("%d-%s" % (year, last))
            while day <= end:
                days.add(day)
                day += timedelta(days=1)
    return frozenset(days)


CLOSED = _closed()


def is_trading_day(day):
    return day.weekday() < 5 and day not in CLOSED


def add_trading_days(day, count):
    """The count-th trading day after day (day itself not counted)."""
    for _ in range(max(count, 0)):
        day += timedelta(days=1)
        while not is_trading_day(day):
            day += timedelta(days=1)
    return day
