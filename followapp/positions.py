"""Follow-trade positions rebuilt from the signal history.

Replaying the non-retracted follow / add / reduce / clear signals of a stock
gives the subscribers' current position (target share of the account and
average entry price).  An exit signal is checked against that position and
carries its result: entry price, change and holding days.
"""

from dataclasses import dataclass, field
from datetime import datetime

TRADE_ACTIONS = ("follow", "add", "reduce", "clear")


class PositionError(ValueError):
    pass


@dataclass
class Position:
    code: str
    name: str
    position_pct: float
    entry_price: float
    opened_at: str
    signal_ids: list = field(default_factory=list)


def _apply(position, signal):
    action = signal["action"]
    code = signal["code"]
    pct = float(signal["position_pct"])
    price = signal.get("price_ref")
    if action == "follow":
        if position is not None:
            raise PositionError("%s is already held at %g%%; use add" % (code, position.position_pct))
        return Position(code=code, name=signal.get("name") or "", position_pct=pct,
                        entry_price=float(price), opened_at=signal["created_at"],
                        signal_ids=[signal["id"]])
    if position is None:
        raise PositionError("%s is not held; publish a follow signal first" % code)
    if action == "add":
        if pct <= position.position_pct:
            raise PositionError("add must raise the position above %g%%" % position.position_pct)
        increment = pct - position.position_pct
        position.entry_price = (position.entry_price * position.position_pct
                                + float(price) * increment) / pct
        position.position_pct = pct
    elif action == "reduce":
        if not 0 < pct < position.position_pct:
            raise PositionError("reduce must lower the position below %g%% (use clear for 0)"
                                % position.position_pct)
        position.position_pct = pct
    elif action == "clear":
        position.position_pct = 0.0
    position.signal_ids.append(signal["id"])
    return position if position.position_pct > 0 else None


def replay(signals):
    """Open positions by code from signals in id order (retracted ones ignored)."""
    positions = {}
    for signal in sorted(signals, key=lambda s: s["id"]):
        if signal["action"] not in TRADE_ACTIONS or signal.get("retracted"):
            continue
        try:
            positions[signal["code"]] = _apply(positions.get(signal["code"]), signal)
        except PositionError:
            continue
        if positions[signal["code"]] is None:
            del positions[signal["code"]]
    return positions


def exit_result(position, price, now, day_of):
    """Entry price, change % and holding days of an exit at `price`."""
    return {
        "entry_price": round(position.entry_price, 4),
        "change_pct": round((price / position.entry_price - 1) * 100, 2),
        "held_days": (day_of(now) - day_of(datetime.fromisoformat(position.opened_at))).days,
        "entry_signal_id": position.signal_ids[0],
    }


def check_new_signal(history, signal, now, day_of):
    """Validate a trade signal against the replayed position; returns the exit fields."""
    position = replay(history).get(signal["code"])
    probe = Position(**vars(position)) if position else None
    if probe is not None:
        probe.signal_ids = list(position.signal_ids)
    _apply(probe, dict(signal, id=0, created_at=now.isoformat()))
    if signal["action"] in ("reduce", "clear"):
        return exit_result(position, float(signal["price_ref"]), now, day_of)
    return {}
