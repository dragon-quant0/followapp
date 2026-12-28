"""clients/followapp_joinquant.py against the server, with a JoinQuant-like strategy: market
orders fill inside the order call, limit orders over the following minutes, a check runs
every minute bar and the close once a day."""

import calendar
import importlib.util
import re
from datetime import datetime
from enum import Enum
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_server import add_user, bearer, token_of

CLIENT = Path(__file__).resolve().parent.parent / "clients" / "followapp_joinquant.py"
spec = importlib.util.spec_from_file_location("followapp_joinquant", CLIENT)
jq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jq)

TOTAL = 1_000_000.0


class OrderStatus(Enum):
    """JoinQuant's: filled is a partial fill still open, held a complete one."""
    new = 8
    open = 0
    filled = 1
    canceled = 2
    rejected = 3
    held = 4


class Strategy:
    """A JoinQuant-like context; like JoinQuant's it keeps its attributes between the calls."""

    def __init__(self, run="sim_trade"):
        self.run_params = SimpleNamespace(type=run)
        self.current_dt = datetime(2026, 11, 4, 9, 30)
        self.hold({})

    def at(self, day, hour, minute, month=11):
        self.current_dt = datetime(2026, month, day, hour, minute)
        return self

    def hold(self, holdings, total=TOTAL, locked=0.0):
        """holdings: {code: (value, price)}; the rest of total is cash (locked: in open orders)."""
        invested = sum(value for value, _ in holdings.values())
        self.portfolio = SimpleNamespace(total_value=total, available_cash=total - invested - locked,
                                         locked_cash=locked, positions={
            code: SimpleNamespace(value=value, price=price) for code, (value, price) in holdings.items()})
        return self

    def now(self, lag=5.0):
        """The wall clock `lag` seconds after current_dt (China time)."""
        return calendar.timegm(self.current_dt.timetuple()) - 8 * 3600 + lag


class Clock:
    """time.monotonic for the publisher; a slow server moves it on."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def order(order_id, code, filled, price, status, is_buy=True):
    """price: the average of its fills, like JoinQuant's Order.price."""
    return SimpleNamespace(order_id=order_id, security=code, filled=filled, price=price, status=status,
                           is_buy=is_buy)


def transport_to(server, fail=None, clock=None, seconds=0.0, timeouts=None):
    """The client's transport on the test app instead of urllib; fail: a list of errors to
    raise first, one per request; each request takes `seconds` on clock; timeouts: the
    timeout each request was given."""
    def call(method, url, body, headers, timeout):
        if timeouts is not None:
            timeouts.append(timeout)
        if clock is not None:
            clock.now += seconds
        if fail:
            raise fail.pop(0)
        response = server.request(method, url.replace("http://testserver", ""), json=body, headers=headers)
        return response.status_code, response.json()
    return call


@pytest.fixture
def key(server, admin_headers):
    return server.post("/admin/keys", headers=admin_headers, json={"name": "joinquant", "scope": "publish"}).json()["key"]


def publisher(server, key, logs, strategy, orders, band="b1", runs=("sim_trade",), lag=5.0, **transport):
    clock = Clock()
    return jq.FollowappPublisher("http://testserver", key, strategy="s3", band=band, runs=runs, orders=lambda: orders,
                                 transport=transport_to(server, clock=clock, **transport), log=logs.append,
                                 clock=clock, wall=lambda: strategy.now(lag))


def tickets(server, admin_headers):
    rows = server.get("/admin/signals", headers=admin_headers).json()
    return [(s["action"], s["code"], s["position_pct"], s["price_ref"]) for s in sorted(rows, key=lambda s: s["id"])]


def work(logs):
    """(checks, looks at the orders) from the log after the close."""
    line = [line for line in logs if "checks," in line][-1]
    return tuple(int(n) for n in re.search(r"(\d+) checks, (\d+) looked", line).groups())


def test_one_ticket_per_stock_from_its_fills(server, admin_headers, key):
    logs, orders, strategy = [], {}, Strategy()
    client = publisher(server, key, logs, strategy, orders)
    # quiet minutes: a check compares the cash and returns
    for minute in range(31, 35):
        assert client.check(strategy.at(4, 9, minute)) == []
    # a market order fills inside the strategy's function: the check right after it, same minute
    orders["o1"] = order("o1", "600519.XSHG", 200, 1501.0, OrderStatus.held)
    strategy.at(4, 10, 0).hold({"600519.XSHG": (300_000, 1501.0)})
    assert [(t["action"], t["position_pct"], t["price_ref"], t["band"]) for t in client.check(strategy)] == [
        ("follow", 30.0, 1501.0, "b1")]
    assert client.check(strategy.at(4, 10, 1)) == []
    # the JoinQuant order id is in the ticket's client_id: the statement traces back to it
    assert server.app.state.store.list_signals(0, 1)[0]["client_id"].startswith("jq-202611041000-600519.XSHG-follow-30-oo1")

    # a limit order fills in parts over two minutes: one ticket once it is done, at its fills' average
    orders["o2"] = order("o2", "300750.XSHE", 400, 250.0, OrderStatus.filled)
    strategy.at(4, 10, 30).hold({"600519.XSHG": (300_000, 1501.0), "300750.XSHE": (100_000, 250.0)}, locked=100_000)
    assert client.check(strategy) == []
    orders["o2"] = order("o2", "300750.XSHE", 800, 251.0, OrderStatus.held)
    strategy.at(4, 10, 31).hold({"600519.XSHG": (300_000, 1501.0), "300750.XSHE": (200_000, 252.0)})
    assert [(t["action"], t["position_pct"], t["price_ref"]) for t in client.check(strategy)] == [
        ("follow", 20.0, 251.0)]

    # an order rejected with nothing filled publishes nothing and says so, once
    orders["o3"] = order("o3", "000001.XSHE", 0, 0.0, OrderStatus.rejected)
    client.check(strategy.at(4, 10, 40))
    client.check(strategy.at(4, 10, 46))
    assert sum("000001.XSHE order o3 rejected with nothing filled" in line for line in logs) == 1

    # a slow order: what filled goes out after SPLIT_WAIT_MINUTES, the rest later as an add
    orders["o4"] = order("o4", "601318.XSHG", 1000, 50.0, OrderStatus.filled)
    strategy.at(4, 13, 1).hold({"600519.XSHG": (300_000, 1501.0), "300750.XSHE": (200_000, 252.0),
                                "601318.XSHG": (50_000, 50.0)}, locked=50_000)
    assert client.check(strategy) == []
    assert client.check(strategy.at(4, 13, 3)) == []
    assert [(t["action"], t["position_pct"]) for t in client.check(strategy.at(4, 13, 4))] == [("follow", 5.0)]
    orders["o4"] = order("o4", "601318.XSHG", 2000, 51.0, OrderStatus.held)
    strategy.at(4, 13, 10).hold({"600519.XSHG": (300_000, 1501.0), "300750.XSHE": (200_000, 252.0),
                                 "601318.XSHG": (104_000, 52.0)})
    assert [(t["action"], t["position_pct"], t["price_ref"]) for t in client.check(strategy)] == [("add", 10.4, 52.0)]

    # sold out: a clear at the sale's average price; a canceled order with a part filled counts
    orders["o5"] = order("o5", "600519.XSHG", 200, 1520.0, OrderStatus.canceled, is_buy=False)
    strategy.at(4, 14, 0).hold({"600519.XSHG": (0, 1520.0), "300750.XSHE": (200_000, 252.0),
                                "601318.XSHG": (104_000, 52.0)})
    assert [(t["action"], t["price_ref"]) for t in client.check(strategy)] == [("clear", 1520.0)]
    assert [ticket[:2] for ticket in tickets(server, admin_headers)] == [
        ("follow", "600519.XSHG"), ("follow", "300750.XSHE"), ("follow", "601318.XSHG"), ("add", "601318.XSHG"),
        ("clear", "600519.XSHG")]
    # the evening finds nothing missed, a price move is no trade; the log tells the day's work
    strategy.hold({"300750.XSHE": (230_000, 290.0), "601318.XSHG": (104_000, 52.0)}, total=1_030_000)
    assert client.close(strategy.at(4, 15, 30)) == []
    assert any("300750.XSHE  held 22.3%, members 20.0%, 800 shares filled today at 251.000" in line for line in logs)
    assert any("2026-11 so far: the strategy" in line and "the members' statement" in line for line in logs)
    # three quiet minutes and the minute after the first ticket did not look at the orders
    # (11 of the 15 checks did, and the close)
    assert work(logs) == (15, 12)


def test_a_slow_or_unreachable_server_costs_a_check_its_budget_at_most(server, admin_headers, key):
    logs, timeouts, orders, strategy = [], [], {}, Strategy()
    # each request takes 1.5 s: the positions and one ticket fit the check's 3 s, the next waits
    client = publisher(server, key, logs, strategy, orders, seconds=1.5, timeouts=timeouts)
    orders["o1"] = order("o1", "600519.XSHG", 100, 1500.0, OrderStatus.held)
    orders["o2"] = order("o2", "300750.XSHE", 400, 250.0, OrderStatus.held)
    strategy.at(4, 10, 0).hold({"600519.XSHG": (150_000, 1500.0), "300750.XSHE": (100_000, 250.0)})
    assert [t["code"] for t in client.check(strategy)] == ["300750.XSHE"]
    assert timeouts == [jq.REQUEST_SECONDS, 1.5]
    assert any("600519.XSHG not published" in line and "tried again at a later check" in line for line in logs)
    # the server failed: the next try waits a minute, then the ticket goes
    assert client.check(strategy.at(4, 10, 0)) == [] and len(timeouts) == 2
    assert [t["code"] for t in client.check(strategy.at(4, 10, 1))] == ["600519.XSHG"]
    # the server not reached: no other request in that check, nothing raises into the strategy
    down, late = publisher(server, key, logs, strategy, {}, fail=[OSError("connection refused")], timeouts=timeouts), {}
    down._orders = lambda: late
    late["o3"] = order("o3", "000001.XSHE", 1000, 10.0, OrderStatus.held)
    strategy.at(4, 11, 0).hold({"000001.XSHE": (10_000, 10.0)})
    before = len(timeouts)
    assert down.check(strategy) == [] and len(timeouts) == before + 1
    assert any("positions not read" in line and "000001.XSHE" in line for line in logs)
    assert [t["code"] for t in down.check(strategy.at(4, 11, 1))] == ["000001.XSHE"]


def test_a_delayed_run_publishes_nothing(server, admin_headers, key):
    logs, orders, strategy = [], {}, Strategy()

    def nowhere(method, url, body, headers, timeout):
        raise AssertionError("a run behind the clock calls no server")

    # a free slot runs the day in the night after it: eight hours behind
    late = jq.FollowappPublisher("http://testserver", key, strategy="s3", band="b1", runs=("sim_trade",),
                                 orders=lambda: orders, transport=nowhere, log=logs.append,
                                 wall=lambda: strategy.now(8 * 3600))
    orders["o1"] = order("o1", "600519.XSHG", 200, 1500.0, OrderStatus.held)
    strategy.at(4, 10, 0).hold({"600519.XSHG": (300_000, 1500.0)})
    assert late.check(strategy) == []
    assert late.close(strategy.at(4, 15, 30)) == []
    assert sum("runs 480 minutes behind the clock" in line for line in logs) == 1
    assert tickets(server, admin_headers) == []


def test_pauses_bands_and_the_reconciliation(server, admin_headers, key):
    logs, orders, strategy = [], {}, Strategy()
    client = publisher(server, key, logs, strategy, orders)
    orders["o1"] = order("o1", "600519.XSHG", 100, 1500.0, OrderStatus.held)
    strategy.at(4, 10, 0).hold({"600519.XSHG": (150_000, 1500.0)})
    assert [t["action"] for t in client.check(strategy)] == ["follow"]

    # paused in the console: refused, logged; resumed, the close publishes what changed
    listed = server.patch("/admin/strategies/s3", headers=admin_headers, json={"paused": True}).json()
    assert [(s["name"], s["paused"], s["tickets"], s["band"]) for s in listed] == [("s3", True, 1, "b1")]
    orders["o2"] = order("o2", "600519.XSHG", 100, 1510.0, OrderStatus.held)
    strategy.at(4, 11, 0).hold({"600519.XSHG": (300_000, 1510.0)})
    assert client.check(strategy) == []
    assert any("paused in the admin console" in line for line in logs)
    server.patch("/admin/strategies/s3", headers=admin_headers, json={"paused": False})
    # the close also follows a holding no ticket carried; a ticket the trader published by
    # hand is not the strategy's to clear
    server.post("/admin/signals", headers=admin_headers, json={
        "action": "follow", "code": "300750.XSHE", "position_pct": 10, "price_ref": 250, "bands": ["b1"]})
    strategy.hold({"600519.XSHG": (320_000, 1600.0), "601318.XSHG": (50_000, 50.0)}, total=1_020_000)
    published = client.close(strategy.at(4, 15, 30))
    assert sorted((t["action"], t["code"], t["position_pct"]) for t in published) == [
        ("add", "600519.XSHG", 30.0), ("follow", "601318.XSHG", 4.9)]
    # the next close: nothing left, though the price moved the share
    orders.clear()
    strategy.hold({"600519.XSHG": (350_000, 1750.0), "601318.XSHG": (50_000, 50.0)}, total=1_050_000)
    assert client.close(strategy.at(5, 15, 30)) == []
    # sold without a fill seen (the strategy restarted): its own position is cleared, the
    # trader's stays
    strategy.hold({"601318.XSHG": (50_000, 50.0)}, total=1_050_000)
    assert [(t["action"], t["code"]) for t in client.close(strategy.at(6, 15, 30))] == [("clear", "600519.XSHG")]
    assert client.positions() == {"300750.XSHE": 10.0, "601318.XSHG": 4.9}
    assert client.positions(own=True) == {"601318.XSHG": 4.9}
    # the same strategy set to another band while it holds in its own: refused
    moved = publisher(server, key, logs, strategy, orders, band="b2")
    assert moved.follow(strategy, "000001.XSHE", 10, 10.0) is None
    assert "followapp 409" in logs[-1] and "601318.XSHG" in logs[-1]
    # a month's first close reports the last month (no statement made in this test)
    client.close(strategy.at(1, 15, 30, month=12))
    assert any(line.startswith("followapp 2026-11: the strategy") and "no statement" in line for line in logs)


def test_a_stock_the_trader_holds_in_the_band_is_not_the_strategy_s(server, admin_headers, key):
    logs, orders, strategy = [], {}, Strategy()
    client = publisher(server, key, logs, strategy, orders)
    server.post("/admin/signals", headers=admin_headers, json={
        "action": "follow", "code": "300750.XSHE", "position_pct": 20, "price_ref": 250, "bands": ["b1"]})
    orders["o1"] = order("o1", "300750.XSHE", 300, 250.0, OrderStatus.held)
    strategy.at(4, 10, 0).hold({"300750.XSHE": (75_000, 250.0)})
    assert client.check(strategy) == []
    assert any("held in the band, not by strategy s3" in line for line in logs)
    # the server refuses it too: a strategy moves only what it opened
    refused = server.post("/admin/signals", headers=bearer(key), json={
        "action": "reduce", "code": "300750.XSHE", "position_pct": 8, "price_ref": 250, "bands": ["b1"],
        "strategy": "s3"})
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "not_its_position"
    assert client.positions() == {"300750.XSHE": 20.0}


def test_only_the_run_types_listed_publish(server, admin_headers, key):
    logs, strategy = [], Strategy(run="full_backtest")

    def nowhere(method, url, body, headers, timeout):
        raise AssertionError("a run type not listed calls no server")

    orders = {"o1": order("o1", "600519.XSHG", 100, 1500.0, OrderStatus.held)}
    # none by default: a backtest logs what it would publish, once warned, and keeps its own book
    backtest = jq.FollowappPublisher("http://testserver", "fk_p_x", strategy="s3", band="b1", orders=lambda: orders,
                                     transport=nowhere, log=logs.append)
    strategy.at(4, 10, 0).hold({"600519.XSHG": (200_000, 1500.0)})
    assert backtest.check(strategy) == []
    assert backtest.close(strategy.at(4, 15, 30)) == []
    assert sum("run type 'full_backtest' is not in runs=()" in line for line in logs) == 1
    assert any("(full_backtest, not published): follow 600519.XSHG 20.0%" in line for line in logs)
    assert any(line.startswith("followapp 2026-11 so far: the strategy +0.00%") for line in logs)
    # simulated trading only when listed; an unknown run type is named
    for run in ("sim_trade", "paper"):
        other = jq.FollowappPublisher("http://testserver", "fk_p_x", strategy="s3", band="b1", runs=("full_backtest",),
                                      orders=lambda: orders, transport=nowhere, log=logs.append)
        assert other.check(Strategy(run=run).hold({"600519.XSHG": (200_000, 1500.0)})) == []
    assert any("'sim_trade' is not in runs=('full_backtest',): tickets are logged, not published" in line
               for line in logs)
    assert any("'paper' is not in runs=('full_backtest',): tickets are logged, not published (an unknown run type)"
               in line for line in logs)
    assert tickets(server, admin_headers) == []
    # a strategy names its band
    with pytest.raises(ValueError):
        jq.FollowappPublisher("http://testserver", "fk_p_x", strategy="s3", band="")


def test_watch_lists_tickets_and_errors(server, admin_headers, key):
    strategy, logs = Strategy().at(4, 9, 30), []
    client = publisher(server, key, logs, strategy, {})
    add_user(server, admin_headers)
    token = token_of(server)
    watched = client.watch(strategy, ["600519.XSHG", ("300750.XSHE", "回踩前高")], days=3)
    assert [(s["code"], s["band"]) for s in watched] == [("600519.XSHG", "b1"), ("300750.XSHE", "b1")]
    # the same list the same day is the same batch; the members see it once
    assert [s["id"] for s in client.watch(strategy, ["600519.XSHG", ("300750.XSHE", "回踩前高")], days=3)] == [
        s["id"] for s in watched]
    assert len(server.get("/api/watch", headers=bearer(token)).json()) == 2
    signal = client.follow(strategy, "600519.XSHG", 20)
    assert signal["price_ref"] == 1448.04 and signal["strategy"] == "s3"
    # refused: logged, nothing raised into the strategy
    assert client.follow(strategy, "000001.XSHE", 10) is None
    assert "follow 000001.XSHE not published (followapp 422" in logs[-1]
    bad = jq.FollowappPublisher("http://testserver", "fk_p_wrong", strategy="s3", band="b1",
                                transport=transport_to(server))
    with pytest.raises(jq.FollowappError) as unauthorized:
        bad.positions()
    assert unauthorized.value.status == 401
    assert jq._status(SimpleNamespace(status="OrderStatus.held")) == "held"
