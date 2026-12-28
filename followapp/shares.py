"""How the revenue is shared (收益分成): a month's payments, less the referring partners'
commissions and the running costs recovered that month, split by the shares of the split
that holds for the month (no I/O).

A split holds from its month on, until a later one: a month keeps the split it had, so
its figures stay what they were. A payment's amount and commission are those recorded
when it was paid (the member's order, or the plan's price).

The running costs (the server, the storage bucket) come out of the revenue before it is
shared: a monthly cost is due every month from its month (until it ends), a prepaid one (a
year of the server) once, in its month. Each month's revenue pays what is due, the oldest
first; what it cannot pay waits for the next months, so a prepaid year is recovered over
as many months as it takes and then no longer deducted."""

import math

from followapp.reports import PAID_KINDS
from followapp.statements import month_key, next_month, parse_month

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


def revenue(payments, month):
    """The month's payments received, what they came to and the partners' commissions."""
    received = [payment for payment in payments if payment["paid_on"][:7] == month and paid(payment)]
    gross = round(sum(payment["amount"] for payment in received), 2)
    commission = round(sum(payment["commission"] or 0 for payment in received), 2)
    return received, gross, commission


def due_in(cost, month):
    if cost["kind"] == "prepaid":
        return cost["since"] == month
    return cost["since"] <= month and (not cost["until"] or month <= cost["until"])


def recovery(payments, costs, last):
    """{month: {deducted, outstanding, lines}} from the first cost's month to last (YYYY-MM):
    what the month's revenue paid of the costs, what still waits, and a line for each cost
    due or waiting then ({id, name, kind, due (its month), amount, deducted, left})."""
    if not costs:
        return {}
    out, waiting = {}, []
    day = parse_month(min(cost["since"] for cost in costs))
    while month_key(day) <= last:
        month = month_key(day)
        waiting += [{"id": cost["id"], "name": cost["name"], "kind": cost["kind"], "due": month,
                     "amount": round(cost["amount"] * 100), "left": round(cost["amount"] * 100)}
                    for cost in sorted(costs, key=lambda cost: cost["id"]) if due_in(cost, month)]
        _, gross, commission = revenue(payments, month)
        budget, lines = max(0, round((gross - commission) * 100)), []
        for item in waiting:
            take = min(budget, item["left"])
            budget -= take
            item["left"] -= take
            lines.append({**item, "deducted": take})
        out[month] = {"deducted": sum(line["deducted"] for line in lines) / 100,
                      "outstanding": sum(line["left"] for line in lines) / 100,
                      "lines": [{**line, "amount": line["amount"] / 100, "deducted": line["deducted"] / 100,
                                 "left": line["left"] / 100} for line in lines]}
        waiting = [item for item in waiting if item["left"] > 0]
        day = next_month(day)
    return out


def recovered(costs, recovered_by_month):
    """Each cost with what the revenue has paid of it so far and what is left (the last month
    of recovered_by_month)."""
    paid_so_far = {}
    for month in sorted(recovered_by_month):
        for line in recovered_by_month[month]["lines"]:
            paid_so_far[line["id"]] = round(paid_so_far.get(line["id"], 0) + line["deducted"], 2)
    left = {}
    if recovered_by_month:
        for line in recovered_by_month[max(recovered_by_month)]["lines"]:
            left[line["id"]] = round(left.get(line["id"], 0) + line["left"], 2)
    return [dict(cost, recovered=paid_so_far.get(cost["id"], 0), left=left.get(cost["id"], 0)) for cost in costs]


def month_figures(payments, splits, month, costs_of_month=None):
    """The month's money: received, the partners' commissions, the costs recovered and still
    waiting, what is shared, and each holder's part (none without a split). costs_of_month:
    the month's entry of recovery()."""
    received, gross, commission = revenue(payments, month)
    net = round(gross - commission, 2)
    deducted = costs_of_month["deducted"] if costs_of_month else 0
    shared = round(net - deducted, 2)
    split = split_for(splits, month)
    holders = []
    if split:
        parts = divide(max(0, round(shared * 100)), split["holders"])
        holders = [{"name": holder["name"], "pct": holder["pct"], "amount": part / 100}
                   for holder, part in zip(split["holders"], parts)]
    return {"month": month, "gross": gross, "commission": commission, "net": net,
            "costs": deducted, "outstanding": costs_of_month["outstanding"] if costs_of_month else 0,
            "shared": shared, "payments": len(received), "split_id": split["id"] if split else None,
            "holders": holders}


def share_report(payments, splits, month, months, members, partners, edits, plan_changes, costs=()):
    """The month's figures with what makes them up, and a summary of months (newest first,
    this month the first). members: {user id: label}; partners: {partner id: name}; edits and
    plan_changes: the month's audit entries of members' terms changed directly and of plans
    changed; costs: the running costs."""
    def member(user_id):
        return members.get(user_id, "#%d" % user_id)

    by_month = recovery(payments, costs, max([month, *months]))
    in_month = [payment for payment in payments if payment["paid_on"][:7] == month]
    return {
        "month": month,
        "figures": month_figures(payments, splits, month, by_month.get(month)),
        "summary": [month_figures(payments, splits, key, by_month.get(key)) for key in months],
        "cost_lines": by_month[month]["lines"] if month in by_month else [],
        "costs": recovered(list(costs), {key: value for key, value in by_month.items()
                                         if key <= (months[0] if months else month)}),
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
