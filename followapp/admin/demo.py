"""Demo data for trying the app and the console on a test server or a local one:
members of every tier with payments over the last months (the revenue report),
a partner, pending orders, and tickets on real stocks at their live prices.

Marked so a test server removes it (POST /admin/test/cleanup {"what": "demo"}):
members demo-<run>-<n>@example.org (a reserved domain, no mail reaches it),
tickets with a client_id demo-<run>-... Each member gets a random password that
is used once for its order and kept nowhere: the repository is public, and a
known password would let anyone read the tickets.
"""

import secrets
from datetime import date, timedelta

import httpx

from followapp.admin.client import AdminError
from followapp.bands import DEFAULT_BAND
from followapp.memberships import add_months

# real stocks: code, name, a price used only when the server has no quote
STOCKS = [("600519.XSHG", "贵州茅台", 1500.0), ("300750.XSHE", "宁德时代", 200.0),
          ("601318.XSHG", "中国平安", 50.0), ("000858.XSHE", "五粮液", 130.0),
          ("600036.XSHG", "招商银行", 40.0), ("002594.XSHE", "比亚迪", 300.0)]
WATCH_DAYS = 3
# the band of the demo tickets and members: the default band (followapp/bands.py)
DEMO_BAND = DEFAULT_BAND
# tier, price, months (None: lifetime), seats (0: no limit): only with plans=True
PLANS = [("mid", 199.0, 3, 0), ("high", 599.0, 12, 0), ("vip", 1999.0, 12, 20), ("vvip", 6999.0, None, 5)]
# tier and how many months ago each member joined; some renew a month later
MEMBERS = [("mid", 5), ("mid", 4), ("high", 4), ("high", 3), ("vip", 3), ("mid", 2), ("high", 2),
           ("vip", 1), ("vvip", 1), ("mid", 0), ("reseller", 0)]
RENEW_AFTER_MONTHS = 1
TRIALS_WITH_ORDERS = [("high", "付款人 张三 尾号 1234"), ("vip", "微信转账 李四")]


def _price(prices, code, fallback):
    return prices.get(code) or fallback


def seed(client, plans=False, today=None, run=None, member_api=None):
    """Adds the demo data through `client` (followapp.admin.client.AdminClient with the admin
    token); returns what was made. plans=True also sets the demo plans' prices and seats.
    member_api: the HTTP client for the members' orders (default: one to the same server)."""
    today = today or date.today()
    run = run or secrets.token_hex(3)
    made = {"run": run, "members": 0, "payments": 0, "orders": 0, "tickets": 0, "skipped": []}
    if plans:
        for tier, price, months, seats in PLANS:
            fields = {"enabled": True, "price": price, "capacity": seats}
            if months:
                fields["months"] = months
            client.call("PATCH", "/admin/plans/%s" % tier, json=fields)
    partner = client.create_partner("demo-%s 团队" % run, "team", commission_pct=10)
    for n, (tier, months_ago) in enumerate(MEMBERS, 1):
        start = add_months(today.replace(day=1), -months_ago) + timedelta(days=n)
        start = min(start, today)
        user = client.create_user("demo-%s-%d@example.org" % (run, n), secrets.token_urlsafe(12), tier,
                                  paid=True, start_on=start, name="演示会员%d" % n,
                                  referred_by=partner["id"] if n % 3 == 0 else None)
        made["members"] += 1
        made["payments"] += 1
        if tier in ("mid", "high") and add_months(start, RENEW_AFTER_MONTHS) <= today:
            client.renew(user["id"], periods=1)
            made["payments"] += 1
    made["orders"] = _orders(client, run, member_api or httpx.Client(base_url=client.base_url, timeout=20))
    made["tickets"] = _tickets(client, run, made["skipped"])
    return made


def _orders(client, run, member_api):
    """Trial members who paid and filed an order the trader has not confirmed yet."""
    plans = client.call("GET", "/admin/plans")
    on_sale = {plan["tier"] for plan in plans if plan["enabled"]}
    prices = {plan["tier"]: plan["price"] for plan in plans}
    filed = 0
    for n, (tier, note) in enumerate(TRIALS_WITH_ORDERS, 1):
        if tier not in on_sale:
            continue
        account, password = "demo-%s-order%d@example.org" % (run, n), secrets.token_urlsafe(12)
        client.create_user(account, password, "trial", name="演示试用%d" % n)
        login = member_api.post("/api/login", json={"account": account, "password": password,
                                                    "device_id": "demo-%s-device-%d" % (run, n),
                                                    "device_name": "demo", "platform": "other"})
        token = login.json().get("token") if login.status_code == 200 else None
        if token and member_api.post("/api/orders", headers={"Authorization": "Bearer %s" % token},
                                     json={"tier": tier, "amount": prices[tier], "note": note}).status_code == 200:
            filed += 1
    return filed


def _tickets(client, run, skipped):
    """A watch batch and follow / add / reduce / clear tickets on real stocks at the live prices;
    a stock already held on the server is left out."""
    quotes = client.quotes([code for code, _, _ in STOCKS])
    prices = {quote["code"]: quote["price"] for quote in quotes if quote.get("price")}
    held = {position["code"] for position in client.positions() if position["band"] == DEMO_BAND}
    client.publish_watch([{"code": code, "note": "演示：关注 %s" % name} for code, name, _ in STOCKS],
                         [DEMO_BAND], days=WATCH_DAYS, client_id="demo-%s-watch" % run)
    count = len(STOCKS)
    plan = [("300750.XSHE", [("follow", 30)]),
            ("601318.XSHG", [("follow", 20), ("add", 30)]),
            ("000858.XSHE", [("follow", 25), ("reduce", 10)]),
            ("600036.XSHG", [("follow", 20), ("clear", 0)])]
    fallback = {code: price for code, _, price in STOCKS}
    for code, steps in plan:
        if code in held:
            skipped.append(code)
            continue
        for step, (action, position) in enumerate(steps):
            try:
                client.publish_signal(action, code, position, [DEMO_BAND],
                                      price_ref=_price(prices, code, fallback[code]),
                                      client_id="demo-%s-%s-%d" % (run, code, step))
                count += 1
            except AdminError as exc:
                skipped.append("%s %s: %s" % (code, action, exc))
                break
    return count


def clear(client):
    """Removes every run's demo data (test servers only)."""
    return client.call("POST", "/admin/test/cleanup", json={"what": "demo"})
