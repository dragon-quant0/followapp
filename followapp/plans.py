"""What the trader sells and how a paid order changes a membership.

The tiers' rules stay in memberships.py (which tier never expires, which has
no device limit); the trader sets the rest at run time in the admin console:
each tier's price, term and device limit and whether members can buy it, the
trial's length, the payment instructions and QR code the app shows, the
contact, and how often a member may move to a new phone on their own. None of
it is built into the app. Each plan's capacity caps the paying members of its
tier (the market takes only so much following money; 0: no limit): new buyers
of a full tier are refused, its members still renew.
"""

from datetime import date

from followapp.memberships import TIERS, add_months, payment_kind

DEFAULT_SETTINGS = {
    "trial_days": 30,
    "contact": "",
    # how to pay, shown in the app next to the plans
    "payment_note": "",
    # a payment QR code (WeChat / Alipay 收款码), a data: URL of a PNG or JPEG
    "payment_qr": "",
    # automatic moves to a new phone per 30 days; 0: only the admin unbinds
    "device_swaps_per_month": 3,
    # how long the trader may take to confirm an order; the member has the tickets meanwhile.
    # 0: only once confirmed
    "order_grace_hours": 24,
    # the app's 开通 / 续费 (plans, prices, how to pay) on every device; off: only on the devices
    # listed (their device ids), the others never show it
    "plans_in_app": False,
    "plans_devices": [],
}
MAX_PLANS_DEVICES = 200
MAX_QR_BYTES = 400_000


class SettingsError(ValueError):
    pass


def default_plans():
    return [{"tier": tier, "label": rule.label, "price": 0.0,
             "months": None if rule.lifetime else rule.default_months,
             "device_limit": rule.device_limit, "enabled": False, "note": "", "sort": index}
            for index, (tier, rule) in enumerate(TIERS.items())]


def check_settings(fields):
    """The fields, checked; raises SettingsError."""
    out = {}
    for key, value in fields.items():
        if key not in DEFAULT_SETTINGS:
            raise SettingsError("unknown setting %s" % key)
        if key == "trial_days" and not (isinstance(value, int) and 1 <= value <= 365):
            raise SettingsError("trial_days is 1 to 365")
        if key == "device_swaps_per_month" and not (isinstance(value, int) and 0 <= value <= 30):
            raise SettingsError("device_swaps_per_month is 0 to 30")
        if key == "order_grace_hours" and not (isinstance(value, int) and 0 <= value <= 72):
            raise SettingsError("order_grace_hours is 0 to 72")
        if key in ("contact", "payment_note") and (not isinstance(value, str) or len(value) > 1000):
            raise SettingsError("%s is text of at most 1000 characters" % key)
        if key == "plans_in_app" and not isinstance(value, bool):
            raise SettingsError("plans_in_app is true or false")
        if key == "plans_devices" and not (
                isinstance(value, list) and len(value) <= MAX_PLANS_DEVICES
                and all(isinstance(device, str) and 0 < len(device) <= 64 for device in value)):
            raise SettingsError("plans_devices is a list of at most %d device ids" % MAX_PLANS_DEVICES)
        if key == "payment_qr" and value and (
                not isinstance(value, str) or len(value) > MAX_QR_BYTES
                or not value.startswith(("data:image/png;base64,", "data:image/jpeg;base64,"))):
            raise SettingsError("payment_qr is a PNG or JPEG data: URL under %d bytes" % MAX_QR_BYTES)
        out[key] = value
    return out


def purchasable(plan):
    return plan["enabled"] and plan["tier"] != "trial"


def tier_seats(capacity, paying, waiting):
    """A tier's seats: its capacity (0: no limit), the paying members, the new buyers'
    pending orders, and the seats left (None without a limit)."""
    left = max(0, capacity - paying - waiting) if capacity else None
    return {"capacity": capacity, "paying": paying, "pending": waiting, "left": left}


def order_changes(user, plan, today):
    """The member's new tier, expiry (None: lifetime) and, when the tier changes, its
    device limit; and the payment to record."""
    tier = plan["tier"]
    rule = TIERS[tier]
    fields = {"tier": tier}
    if rule.lifetime:
        fields["paid_until"] = None
    else:
        current = date.fromisoformat(user["paid_until"]) if user["paid_until"] else None
        start = max(current, today) if current and user["tier"] == tier else today
        fields["paid_until"] = add_months(start, plan["months"] or rule.default_months).isoformat()
    if tier != user["tier"]:
        fields["device_limit"] = plan["device_limit"]
    kind = "renewal" if tier == user["tier"] and not rule.lifetime else payment_kind(tier)
    payment = {"kind": kind, "amount": plan["price"], "months": None if rule.lifetime else plan["months"],
               "paid_on": today.isoformat()}
    return fields, payment
