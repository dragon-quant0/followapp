"""Capital bands: the size of the account a member follows with, declared when applying
(or registering) and changed only with the admin's approval.

Each band is a portfolio of its own: a ticket belongs to one band, and the positions,
the watch pool and the statements are those of its tickets. A position is a share of
the account, so a member gets one band's tickets only: two portfolios together could
hold more than the whole account. The admin publishes to the bands a ticket suits (a
small company's shares not to the large accounts, whose orders would move the price);
a quant strategy publishes to the one band it is assigned. A band can take a number of
members at most, which keeps the money following a ticket in bounds.
"""

# the band of what came before bands (members, tickets, statements), of a strategy not
# assigned one and of an app that sends none: the smallest accounts, where a ticket
# moves the least money
DEFAULT_BAND = "b1"

DEFAULT_BANDS = (
    {"key": "b1", "label": "50万以下", "sort": 1},
    {"key": "b2", "label": "50–200万", "sort": 2},
    {"key": "b3", "label": "200–500万", "sort": 3},
    {"key": "b4", "label": "500万以上", "sort": 4},
)

KEY_PATTERN = r"^b[0-9]{1,3}$"


def band_seats(capacity, taken):
    """capacity 0: no limit (left None)."""
    return {"capacity": capacity, "taken": taken, "left": max(capacity - taken, 0) if capacity else None}
