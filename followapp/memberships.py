"""Membership tiers.

trial     尝鲜用户  what an account registered in the app starts with
mid       中端用户
high      高端用户
vip       尊享用户
vvip      至尊用户  never expires
reseller  中间商    resells the signals, so any number of devices

The admin (the trader) sets each member's tier, expiry (paid_until) and
device limit; the tier only gives the defaults. Every tier but vvip
expires; every tier but reseller binds one device (device_limit 0: no
limit).

Labels are Chinese because the admin and the customers read them as is.
"""

import calendar
from dataclasses import dataclass
from datetime import date
from typing import Optional

UNLIMITED_DEVICES = 0
MAX_DEVICE_LIMIT = 20


@dataclass(frozen=True)
class TierRule:
    label: str
    default_months: Optional[int]
    lifetime: bool = False
    device_limit: int = 1
    reseller: bool = False


TIERS = {
    "trial": TierRule(label="尝鲜用户", default_months=1),
    "mid": TierRule(label="中端用户", default_months=3),
    "high": TierRule(label="高端用户", default_months=12),
    "vip": TierRule(label="尊享用户", default_months=12),
    "vvip": TierRule(label="至尊用户", default_months=None, lifetime=True),
    "reseller": TierRule(label="中间商", default_months=12, device_limit=UNLIMITED_DEVICES,
                         reseller=True),
}


class TermError(ValueError):
    pass


def add_months(day, months):
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def initial_paid_until(tier, start, months=None, paid_until=None):
    """Expiry of a new membership; None means it never expires."""
    rule = TIERS[tier]
    if rule.lifetime:
        return None
    if paid_until is not None:
        return paid_until
    return add_months(start, months or rule.default_months)


def renewed_paid_until(tier, paid_until, today, months):
    """Extend from the later of today and the current expiry."""
    if TIERS[tier].lifetime:
        raise TermError("%s never expires and needs no renewal" % tier)
    start = max(paid_until, today) if paid_until else today
    return add_months(start, months)


def payment_kind(tier):
    if TIERS[tier].lifetime:
        return "lifetime"
    return "trial" if tier == "trial" else "subscription"
