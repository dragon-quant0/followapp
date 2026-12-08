"""The revenue report: the payments the trader recorded, month by month (no I/O)."""

from collections import defaultdict

from followapp.statements import month_key, previous_month

PAID_KINDS = ("subscription", "lifetime", "renewal")


def monthly_revenue(payments, today, months=12):
    """The last months calendar months (this one first): money received, number of payments,
    members who paid for the first time, and the money by kind and by tier. Only payments
    with an amount count: trials and memberships the trader opened for nothing are none."""
    keys, day = [], today.replace(day=1)
    for _ in range(months):
        keys.append(month_key(day))
        day = previous_month(day)
    first_paid = {}
    paid = [p for p in payments if p["kind"] in PAID_KINDS and p["amount"] > 0]
    for payment in sorted(paid, key=lambda p: (p["paid_on"], p["id"])):
        first_paid.setdefault(payment["user_id"], payment["paid_on"][:7])
    rows = {key: {"month": key, "revenue": 0.0, "payments": 0, "new_members": 0,
                  "by_kind": defaultdict(float), "by_tier": defaultdict(float)} for key in keys}
    for payment in paid:
        row = rows.get(payment["paid_on"][:7])
        if row is None:
            continue
        row["revenue"] += payment["amount"]
        row["payments"] += 1
        row["by_kind"][payment["kind"]] += payment["amount"]
        row["by_tier"][payment.get("tier") or "?"] += payment["amount"]
    for month in first_paid.values():
        if month in rows:
            rows[month]["new_members"] += 1
    report = [dict(rows[key], by_kind=dict(rows[key]["by_kind"]), by_tier=dict(rows[key]["by_tier"]))
              for key in keys]
    return {"months": report, "total": sum(row["revenue"] for row in report)}
