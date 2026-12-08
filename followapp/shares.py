"""How the revenue is shared (收益分成): a month's payments, less the referring partners'
commissions, split by the shares of the split that holds for the month (no I/O).

A split holds from its month on, until a later one: a month keeps the split it had, so
its figures stay what they were. A payment's amount and commission are those recorded
when it was paid (the member's order, or the plan's price)."""

import math

from followapp.reports import PAID_KINDS

MAX_HOLDERS = 20
# what a month's report shows of a plan change
PLAN_FIELDS = ("label", "price", "months", "enabled", "device_limit", "capacity")


class SplitError(ValueError):
    pass


def check_holders(holders):
    """[{name, pct}] with the names given and distinct, each share above 0 with at most two
    decimals, adding up to 100; raises SplitError."""
    if not 1 <= len(holders) <= MAX_HOLDERS:
        raise SplitError("1 to %d people share the revenue" % MAX_HOLDERS)
    out, names = [], set()
    for holder in holders:
        name, pct = str(holder["name"]).strip(), float(holder["pct"])
        if not name:
            raise SplitError("each share needs a name")
        if name in names:
            raise SplitError("%s is named twice" % name)
        if pct <= 0 or round(pct, 2) != pct:
            raise SplitError("%s: a share above 0 with at most two decimals" % name)
        names.add(name)
        out.append({"name": name, "pct": pct})
    total = round(sum(holder["pct"] for holder in out), 2)
    if total != 100:
        raise SplitError("the shares add up to %s%%, not 100%%" % total)
    return out


def split_for(splits, month):
    """The split that holds for month (YYYY-MM): the latest of that month or before; None."""
    held = [split for split in splits if split["since"] <= month]
    return max(held, key=lambda split: (split["since"], split["id"])) if held else None


def divide(cents, holders):
    """cents split by the holders' shares to the cent, adding up to cents exactly: the cents
    left over go to the largest remainders."""
    exact = [cents * holder["pct"] / 100 for holder in holders]
    parts = [math.floor(value) for value in exact]
    by_remainder = sorted(range(len(holders)), key=lambda i: exact[i] - parts[i], reverse=True)
    for i in by_remainder[:cents - sum(parts)]:
        parts[i] += 1
    return parts


def paid(payment):
    return payment["kind"] in PAID_KINDS and payment["amount"] > 0


def month_figures(payments, splits, month):
    """The month's money: received, the partners' commissions, what is shared, and each
    holder's part (none without a split)."""
    received = [payment for payment in payments if payment["paid_on"][:7] == month and paid(payment)]
    gross = round(sum(payment["amount"] for payment in received), 2)
    commission = round(sum(payment["commission"] or 0 for payment in received), 2)
    net = round(gross - commission, 2)
    split = split_for(splits, month)
    holders = []
    if split:
        parts = divide(round(net * 100), split["holders"])
        holders = [{"name": holder["name"], "pct": holder["pct"], "amount": part / 100}
                   for holder, part in zip(split["holders"], parts)]
    return {"month": month, "gross": gross, "commission": commission, "net": net,
            "payments": len(received), "split_id": split["id"] if split else None, "holders": holders}


def share_report(payments, splits, month, months, members, partners, edits, plan_changes):
    """The month's figures with what makes them up, and a summary of months (newest first).
    members: {user id: label}; partners: {partner id: name}; edits and plan_changes: the
    month's audit entries of members' terms changed directly and of plans changed."""
    def member(user_id):
        return members.get(user_id, "#%d" % user_id)

    in_month = [payment for payment in payments if payment["paid_on"][:7] == month]
    return {
        "month": month,
        "figures": month_figures(payments, splits, month),
        "summary": [month_figures(payments, splits, key) for key in months],
        "payments": [{"id": p["id"], "paid_on": p["paid_on"], "created_at": p["created_at"],
                      "member": member(p["user_id"]), "tier": p["tier"], "kind": p["kind"],
                      "months": p["months"], "amount": p["amount"], "commission": p["commission"] or 0,
                      "partner": partners.get(p["partner_id"], "") if p["partner_id"] else "",
                      "order_id": p["order_id"]}
                     for p in in_month if paid(p)],
        # memberships opened or extended without a payment (the trial aside)
        "unpaid": [{"id": p["id"], "paid_on": p["paid_on"], "created_at": p["created_at"],
                    "member": member(p["user_id"]), "tier": p["tier"], "kind": p["kind"],
                    "months": p["months"]}
                   for p in in_month if not paid(p) and p["kind"] != "trial"],
        "edits": [{"at": row["at"], "member": member(row["user_id"]),
                   "changes": {key: row["detail"][key] for key in ("tier", "paid_until") if key in row["detail"]}}
                  for row in edits if row["user_id"] is not None
                  and any(key in row["detail"] for key in ("tier", "paid_until"))],
        "plan_changes": [{"at": row["at"], "tier": row["detail"].get("tier", ""),
                          "changes": {key: row["detail"][key] for key in PLAN_FIELDS if key in row["detail"]}}
                         for row in plan_changes
                         if any(key in row["detail"] for key in PLAN_FIELDS)],
        "splits": splits,
    }
