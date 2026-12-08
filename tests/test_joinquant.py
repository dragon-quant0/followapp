"""clients/followapp_joinquant.py against the server, with a JoinQuant-like strategy."""

import importlib.util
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

    def hold(self, holdings, total=TOTAL):
        """holdings: {code: (value, price)}."""
        self.portfolio = SimpleNamespace(total_value=total, positions={
            code: SimpleNamespace(value=value, price=price) for code, (value, price) in holdings.items()})
        return self


def order(order_id, code, filled, status, is_buy=True):
    return SimpleNamespace(order_id=order_id, security=code, filled=filled, status=status, is_buy=is_buy)


def trade(order_id, code, amount, price, at):
    return SimpleNamespace(order_id=order_id, security=code, amount=amount, price=price, time=at)


def transport_to(server, fail=None):
    """The client's transport on the test app instead of urllib; fail: a list of errors to
    raise first, one per request."""
    def call(method, url, body, headers, timeout):
        if fail:
            raise fail.pop(0)
        response = server.request(method, url.replace("http://testserver", ""), json=body, headers=headers)
        return response.status_code, response.json()
    return call


@pytest.fixture
def key(server, admin_headers):
    return server.post("/admin/keys", headers=admin_headers, json={"name": "joinquant", "scope": "publish"}).json()["key"]


def publisher(server, key, logs, fail=None, runs=("sim_trade",)):
    return jq.FollowappPublisher("http://testserver", key, strategy="s3", runs=runs,
                                 transport=transport_to(server, fail), log=logs.append)


def tickets(server, admin_headers):
    rows = server.get("/admin/signals", headers=admin_headers).json()
    return [(s["action"], s["code"], s["position_pct"], s["price_ref"]) for s in sorted(rows, key=lambda s: s["id"])]


def test_one_ticket_per_stock_from_its_fills(server, admin_headers, key):
    logs = []
    client, strategy = publisher(server, key, logs), Strategy()
    orders, trades = {}, {}
    # 10:31 an order fills partly (JoinQuant's "filled"): no ticket while it is open
    orders["o1"] = order("o1", "600519.XSHG", 100, OrderStatus.filled)
    trades["t1"] = trade("o1", "600519.XSHG", 100, 1500.0, datetime(2026, 11, 4, 10, 31))
    strategy.at(4, 10, 31).hold({"600519.XSHG": (150_000, 1500.0)})
    assert client.tick(strategy, orders, trades) == []
    # 10:32 the rest fills ("held"): one ticket, the share after both, their average price
    orders["o1"] = order("o1", "600519.XSHG", 200, OrderStatus.held)
    trades["t2"] = trade("o1", "600519.XSHG", 100, 1502.0, datetime(2026, 11, 4, 10, 32))
    strategy.at(4, 10, 32).hold({"600519.XSHG": (300_000, 1502.0)})
    assert [(t["action"], t["position_pct"], t["price_ref"]) for t in client.tick(strategy, orders, trades)] == [
        ("follow", 30.0, 1501.0)]
    assert client.tick(strategy, orders, trades) == []
    # the JoinQuant order id is in the ticket's client_id: the statement traces back to it
    assert server.app.state.store.list_signals(0, 1)[0]["client_id"].startswith("jq-202611041032-600519.XSHG-follow-30-oo1")

    # an order rejected with nothing filled publishes nothing and says so
    orders["o2"] = order("o2", "300750.XSHE", 0, OrderStatus.rejected)
    assert client.tick(strategy, orders, trades) == []
    assert any("300750.XSHE order o2 rejected with nothing filled" in line for line in logs)

    # a slow order: what filled goes out after SPLIT_WAIT_MINUTES, the rest as an add
    orders["o3"] = order("o3", "300750.XSHE", 400, OrderStatus.filled)
    trades["t3"] = trade("o3", "300750.XSHE", 400, 250.0, datetime(2026, 11, 4, 13, 1))
    strategy.hold({"600519.XSHG": (300_000, 1502.0), "300750.XSHE": (100_000, 250.0)})
    assert client.tick(strategy.at(4, 13, 2), orders, trades) == []
    assert [(t["action"], t["position_pct"]) for t in client.tick(strategy.at(4, 13, 4), orders, trades)] == [
        ("follow", 10.0)]
    orders["o3"] = order("o3", "300750.XSHE", 800, OrderStatus.held)
    trades["t4"] = trade("o3", "300750.XSHE", 400, 252.0, datetime(2026, 11, 4, 13, 10))
    strategy.at(4, 13, 10).hold({"600519.XSHG": (300_000, 1502.0), "300750.XSHE": (200_000, 252.0)})
    assert [(t["action"], t["position_pct"], t["price_ref"]) for t in client.tick(strategy, orders, trades)] == [
        ("add", 20.0, 252.0)]

    # sold out: a clear at the sale's average price; a canceled order with a part filled counts
    orders["o4"] = order("o4", "600519.XSHG", 200, OrderStatus.canceled, is_buy=False)
    trades["t5"] = trade("o4", "600519.XSHG", 200, 1520.0, datetime(2026, 11, 4, 14, 0))
    strategy.at(4, 14, 0).hold({"600519.XSHG": (0, 1520.0), "300750.XSHE": (200_000, 252.0)})
    assert [(t["action"], t["price_ref"]) for t in client.tick(strategy, orders, trades)] == [("clear", 1520.0)]
    assert tickets(server, admin_headers) == [
        ("follow", "600519.XSHG", 30.0, 1501.0), ("follow", "300750.XSHE", 10.0, 250.0),
        ("add", "300750.XSHE", 20.0, 252.0), ("clear", "600519.XSHG", 0.0, 1520.0)]
    # the evening finds nothing missed, and a price move is no trade
    strategy.hold({"300750.XSHE": (230_000, 290.0)}, total=1_030_000)
    assert client.close(strategy.at(4, 15, 30), orders, trades) == []
    assert any("300750.XSHE  held 22.3%, members 20.0%, 2 fills today at 251.000" in line for line in logs)
    assert any("2026-11 so far: the strategy" in line and "the members' statement" in line for line in logs)


def test_failures_pauses_and_the_reconciliation(server, admin_headers, key):
    logs = []
    down = [OSError("connection refused")]
    client, strategy = publisher(server, key, logs, fail=down), Strategy()
    orders = {"o1": order("o1", "600519.XSHG", 100, OrderStatus.held)}
    trades = {"t1": trade("o1", "600519.XSHG", 100, 1500.0, datetime(2026, 11, 4, 10, 0))}
    strategy.at(4, 10, 0).hold({"600519.XSHG": (150_000, 1500.0)})
    # the server not reached: nothing raises into the strategy, the next tick sends it
    assert client.tick(strategy, orders, trades) == []
    assert any("tried again at the next tick" in line for line in logs)
    assert [t["action"] for t in client.tick(strategy.at(4, 10, 1), orders, trades)] == ["follow"]

    # paused in the console: refused, logged; resumed, the close publishes what changed
    listed = server.patch("/admin/strategies/s3", headers=admin_headers, json={"paused": True}).json()
    assert [(s["name"], s["paused"], s["tickets"]) for s in listed] == [("s3", True, 1)]
    orders["o2"] = order("o2", "600519.XSHG", 100, OrderStatus.held)
    trades["t2"] = trade("o2", "600519.XSHG", 100, 1510.0, datetime(2026, 11, 4, 11, 0))
    strategy.at(4, 11, 0).hold({"600519.XSHG": (300_000, 1510.0)})
    assert client.tick(strategy, orders, trades) == []
    assert any("paused in the admin console" in line for line in logs)
    server.patch("/admin/strategies/s3", headers=admin_headers, json={"paused": False})
    # the close also follows a holding no ticket carried and clears one no longer held
    server.post("/admin/signals", headers=admin_headers, json={
        "action": "follow", "code": "300750.XSHE", "position_pct": 10, "price_ref": 250})
    strategy.hold({"600519.XSHG": (320_000, 1600.0), "601318.XSHG": (50_000, 50.0)}, total=1_020_000)
    published = client.close(strategy.at(4, 15, 30), orders, trades)
    assert sorted((t["action"], t["code"], t["position_pct"]) for t in published) == [
        ("add", "600519.XSHG", 30.0), ("clear", "300750.XSHE", 0.0), ("follow", "601318.XSHG", 4.9)]
    # the next close: nothing left, though the price moved the share
    strategy.hold({"600519.XSHG": (350_000, 1750.0), "601318.XSHG": (50_000, 50.0)}, total=1_050_000)
    assert client.close(strategy.at(5, 15, 30), {}, {}) == []
    # a month's first close reports the last month (no statement made in this test)
    client.close(strategy.at(1, 15, 30, month=12), {}, {})
    assert any(line.startswith("followapp 2026-11: the strategy") and "no statement" in line for line in logs)


def test_only_the_run_types_listed_publish(server, admin_headers, key):
    logs = []

    def nowhere(method, url, body, headers, timeout):
        raise AssertionError("a run type not listed calls no server")

    orders = {"o1": order("o1", "600519.XSHG", 100, OrderStatus.held)}
    trades = {"t1": trade("o1", "600519.XSHG", 100, 1500.0, datetime(2026, 11, 4, 10, 0))}
    # none by default: a backtest logs what it would publish, once warned, and keeps its own book
    backtest = jq.FollowappPublisher("http://testserver", "fk_p_x", transport=nowhere, log=logs.append)
    strategy = Strategy(run="full_backtest").at(4, 10, 0).hold({"600519.XSHG": (200_000, 1500.0)})
    assert backtest.tick(strategy, orders, trades) == []
    assert backtest.close(strategy.at(4, 15, 30), orders, trades) == []
    assert sum("run type 'full_backtest' is not in runs=()" in line for line in logs) == 1
    assert any("(full_backtest, not published): follow 600519.XSHG 20.0%" in line for line in logs)
    assert any(line.startswith("followapp 2026-11 so far: the strategy +0.00%") for line in logs)
    # live trading only when listed; an unknown run type is named
    for run in ("sim_trade", "paper"):
        live_only = jq.FollowappPublisher("http://testserver", "fk_p_x", runs=("live_trade",), transport=nowhere,
                                          log=logs.append)
        assert live_only.tick(Strategy(run=run).hold({"600519.XSHG": (200_000, 1500.0)}), orders, trades) == []
    assert any("'sim_trade' is not in runs=('live_trade',): tickets are logged, not published" in line
               for line in logs)
    assert any("'paper' is not in runs=('live_trade',): tickets are logged, not published (an unknown run type)"
               in line for line in logs)
    assert tickets(server, admin_headers) == []


def test_watch_lists_tickets_and_errors(server, admin_headers, key):
    client = publisher(server, key, [])
    add_user(server, admin_headers)
    token = token_of(server)
    day = Strategy().at(4, 9, 30)
    watched = client.watch(day, ["600519.XSHG", ("300750.XSHE", "回踩前高")], days=3)
    assert [s["code"] for s in watched] == ["600519.XSHG", "300750.XSHE"]
    # the same list the same day is the same batch; the members see it once
    assert [s["id"] for s in client.watch(day, ["600519.XSHG", ("300750.XSHE", "回踩前高")], days=3)] == [
        s["id"] for s in watched]
    assert len(server.get("/api/watch", headers=bearer(token)).json()) == 2
    signal = client.follow(day, "600519.XSHG", 20)
    assert signal["price_ref"] == 1448.04 and signal["strategy"] == "s3"
    with pytest.raises(jq.FollowappError) as refused:
        client.follow(day, "000001.XSHE", 10)
    assert refused.value.status == 422
    bad = jq.FollowappPublisher("http://testserver", "fk_p_wrong", transport=transport_to(server))
    with pytest.raises(jq.FollowappError) as unauthorized:
        bad.positions()
    assert unauthorized.value.status == 401
    assert jq._status(SimpleNamespace(status="OrderStatus.held")) == "held"
