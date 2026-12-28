"""A member's picks (自选): the watch items and trades the member actually
follows, each with the share of the account the member puts in, to compare
their return with all tickets. A simulation from the tickets' prices; no
broker account. Mirrored in mobile/src/core/constants.ts.

A pick is active while its watch item is in the pool or its trade is open;
a trade closed this month stays (its result counts this month); an expired
watch item, a retracted ticket or a trade closed before this month is gone.
"""

# the position a pick takes when the member leaves it empty, % of the account
DEFAULT_PICK_POSITION = 30.0
# active picks at one time
MAX_ACTIVE_PICKS = 4
# a watch item, or the follow ticket a trade starts with
PICKABLE = ("watch", "follow")

ACTIVE, KEPT, GONE = "active", "kept", "gone"


def pick_state(signal, closed_at, open_follow_ids, now_iso, month_start_iso):
    """ACTIVE, KEPT or GONE for the pick of `signal` (None: the ticket does not exist).
    closed_at: when the trade that `signal` opened was cleared, None while open or for
    a watch item. Times are ISO strings in UTC."""
    if signal is None or signal["retracted"] or signal["action"] not in PICKABLE:
        return GONE
    if signal["action"] == "watch":
        return ACTIVE if signal["expires_at"] and signal["expires_at"] > now_iso else GONE
    if signal["id"] in open_follow_ids:
        return ACTIVE
    return KEPT if closed_at and closed_at >= month_start_iso else GONE
