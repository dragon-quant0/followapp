"""Virtual monthly statements (交割单): what following every ticket would have
earned in one calendar month.

The virtual account holds each stock at the ticket's position_pct of the
account, trades at the ticket's price (price_ref) and values what it still
holds at the month's last close. Fees, slippage and idle cash are left out.
A stock contributes its weight times its price change, segment by segment
between its tickets; the month's return is the sum over the stocks.
"""

from datetime import date, datetime, time, timezone

from followapp.positions import TRADE_ACTIONS, replay


def month_key(month):
    return month.strftime("%Y-%m")


def parse_month(key):
    return datetime.strptime(key, "%Y-%m").date()


def next_month(month):
    return date(month.year + month.month // 12, month.month % 12 + 1, 1)


def previous_month(day):
    """The first day of the month before day's month."""
    return date(day.year - (day.month == 1), (day.month - 2) % 12 + 1, 1)


def month_bounds(month, tz):
    """[start, end) of the month in tz, as UTC datetimes."""
    start = datetime.combine(month, time(), tz).astimezone(timezone.utc)
    end = datetime.combine(next_month(month), time(), tz).astimezone(timezone.utc)
    return start, end


def _at(ticket):
    return datetime.fromisoformat(ticket["created_at"])


def _weight_after(ticket):
    return 0.0 if ticket["action"] == "clear" else float(ticket["position_pct"])


def build_statement(month, tickets, opening, closing, tz, generated_at, preview=False):
    """month: its first day. tickets: the trade signals of all time (retracted ones are
    left out here). opening: {code: {"price", "name"}}, the marks the previous month's
    statement closed with; a stock held without one starts from its average entry.
    closing: {code: price} for what is held at the end (the last close, or the live
    price for a preview)."""
    start, end = month_bounds(month, tz)
    trades = sorted((t for t in tickets if t["action"] in TRADE_ACTIONS and not t.get("retracted")),
                    key=lambda t: t["id"])
    before = [t for t in trades if _at(t) < start]
    within = [t for t in trades if start <= _at(t) < end]
    held_at_start = replay(before)
    held_at_end = replay(before + within)
    names = {t["code"]: t.get("name") or "" for t in trades}
    entries = {t["id"]: t for t in trades}

    contributions, stale = [], []
    for code in sorted(set(held_at_start) | {t["code"] for t in within}):
        weight = held_at_start[code].position_pct if code in held_at_start else 0.0
        price = None
        if code in held_at_start:
            price = (opening.get(code) or {}).get("price") or held_at_start[code].entry_price
        total = 0.0
        for ticket in (t for t in within if t["code"] == code):
            fill = float(ticket["price_ref"])
            if weight > 0 and price:
                total += weight * (fill / price - 1)
            weight, price = _weight_after(ticket), fill
        if weight > 0:
            close = closing.get(code)
            if close:
                total += weight * (close / price - 1)
            else:
                stale.append(code)
        contributions.append({"code": code, "name": names.get(code, ""),
                              "contribution_pct": round(total, 2)})

    closed = []
    for ticket in (t for t in within if t["action"] == "clear"):
        entry = entries.get(ticket.get("entry_signal_id"))
        closed.append({"code": ticket["code"], "name": names.get(ticket["code"], ""),
                       "opened_at": entry["created_at"] if entry else None,
                       "closed_at": ticket["created_at"], "entry_price": ticket.get("entry_price"),
                       "exit_price": ticket["price_ref"], "change_pct": ticket.get("change_pct"),
                       "held_days": ticket.get("held_days")})
    holdings, marks = [], {}
    for code, position in sorted(held_at_end.items()):
        close = closing.get(code)
        holdings.append({"code": code, "name": position.name or names.get(code, ""),
                         "position_pct": position.position_pct,
                         "entry_price": round(position.entry_price, 4), "close_price": close,
                         "change_pct": (round((close / position.entry_price - 1) * 100, 2)
                                        if close else None),
                         "opened_at": position.opened_at})
        last = [t for t in before + within if t["code"] == code][-1]
        marks[code] = {"price": close or float(last["price_ref"]), "name": names.get(code, "")}
    return {
        "month": month_key(month), "preview": preview,
        "generated_at": generated_at.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "return_pct": round(sum(c["contribution_pct"] for c in contributions), 2),
        "contributions": contributions,
        "fills": [{"id": t["id"], "time": t["created_at"], "code": t["code"],
                   "name": names.get(t["code"], ""), "action": t["action"],
                   "position_pct": _weight_after(t), "price": t["price_ref"]} for t in within],
        "closed": closed, "holdings": holdings, "marks": marks, "stale": stale,
    }
