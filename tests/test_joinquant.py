"""clients/followapp_joinquant.py against the server, with a JoinQuant-like context."""

import importlib.util
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_server import add_user, bearer, token_of

CLIENT = Path(__file__).resolve().parent.parent / "clients" / "followapp_joinquant.py"
spec = importlib.util.spec_from_file_location("followapp_joinquant", CLIENT)
jq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jq)

TOTAL = 1_000_000.0


def transport_to(server):
    """The client's transport on the test app instead of urllib."""
    def call(method, url, body, headers, timeout):
        response = server.request(method, url.replace("http://testserver", ""), json=body, headers=headers)
        return response.status_code, response.json()
    return call


def context(day, holdings, run="sim_trade", at=(14, 50)):
    """holdings: {code: (value, price)} in a portfolio of TOTAL; at: (hour, minute)."""
    positions = {code: SimpleNamespace(value=value, price=price, total_amount=value / price)
                 for code, (value, price) in holdings.items()}
    return SimpleNamespace(current_dt=datetime(2026, 11, day, *at), run_params=SimpleNamespace(type=run),
                           portfolio=SimpleNamespace(total_value=TOTAL, positions=positions))


def fill(code, shares, price):
    """What JoinQuant's order functions return once the order filled (filled: 0 while open)."""
    return SimpleNamespace(security=code, filled=shares, price=price, amount=shares)


@pytest.fixture
def publisher(server, admin_headers):
    key = server.post("/admin/keys", headers=admin_headers, json={"name": "joinquant", "scope": "publish"}).json()["key"]
    logs = []
    return jq.FollowappPublisher("http://testserver", key, strategy="s3", transport=transport_to(server),
                                 log=logs.append), logs


def test_sync_turns_the_portfolio_into_tickets(server, admin_headers, publisher):
    client, _ = publisher
    # day 1: two stocks bought
    first = client.sync(context(4, {"600519.XSHG": (300_000, 1500.0), "300750.XSHE": (200_000, 250.0)}))
    assert sorted((t["action"], t["code"], t["position_pct"], t["price_ref"]) for t in first) == [
        ("follow", "300750.XSHE", 20.0, 250.0), ("follow", "600519.XSHG", 30.0, 1500.0)]
    assert client.positions() == {"600519.XSHG": 30.0, "300750.XSHE": 20.0}
    # the same day again: nothing twice
    assert client.sync(context(4, {"600519.XSHG": (300_000, 1500.0), "300750.XSHE": (200_000, 250.0)})) == []
    assert len(server.get("/admin/signals", headers=admin_headers).json()) == 2
    # day 2: one raised, one sold, one new, and price drift under the tolerance is no trade
    second = client.sync(context(5, {"600519.XSHG": (310_000, 1550.0), "300750.XSHE": (0, 250.0),
                                     "601318.XSHG": (100_000, 50.0)}))
    assert sorted((t["action"], t["code"]) for t in second) == [("clear", "300750.XSHE"), ("follow", "601318.XSHG")]
    third = client.sync(context(6, {"600519.XSHG": (500_000, 1600.0), "601318.XSHG": (50_000, 50.0)}))
    assert sorted((t["action"], t["code"], t["position_pct"]) for t in third) == [
        ("add", "600519.XSHG", 50.0), ("reduce", "601318.XSHG", 5.0)]
    clear = next(s for s in server.get("/admin/signals", headers=admin_headers).json() if s["action"] == "clear")
    assert (clear["entry_price"], clear["change_pct"]) == (250.0, 0.0)


def test_only_the_stocks_traded_and_only_paper_trading(server, admin_headers, publisher):
    client, logs = publisher
    holdings = {"600519.XSHG": (300_000, 1500.0), "300750.XSHE": (200_000, 250.0)}
    assert client.sync(context(4, holdings), codes={"600519.XSHG"})[0]["code"] == "600519.XSHG"
    assert client.positions() == {"600519.XSHG": 30.0}
    # a backtest logs what it would publish and publishes nothing
    assert client.sync(context(5, holdings, run="full_backtest")) == []
    assert any("backtest" in line and "300750.XSHE" in line for line in logs)
    assert client.positions() == {"600519.XSHG": 30.0}


def test_tickets_the_minute_the_strategy_trades(server, admin_headers, publisher):
    client, logs = publisher

    def signals():
        return server.get("/admin/signals", headers=admin_headers).json()

    # 10:31: the strategy buys; the ticket goes out right after the order, at the fill's price
    bought = context(4, {"600519.XSHG": (300_000, 1501.0)}, at=(10, 31))
    order = fill("600519.XSHG", 200, 1500.0)
    assert client.after_order(bought, order) is order
    assert [(s["action"], s["code"], s["position_pct"], s["price_ref"]) for s in signals()] == [
        ("follow", "600519.XSHG", 30.0, 1500.0)]
    # called again, or an order not filled yet / not placed: nothing more
    client.after_order(bought, order)
    client.after_order(bought, fill("300750.XSHE", 0, 0))
    assert client.after_order(bought, None) is None
    assert len(signals()) == 1 and any("not filled yet" in line for line in logs)
    # a target the members already follow (within MIN_CHANGE_PCT) is no ticket; 0 clears
    assert client.target(bought, "600519.XSHG", 30.2) is None
    assert client.target(bought, "600519.XSHG", 0, price=1510.0)["action"] == "clear"
    # bought again the same day at another minute: a new ticket, not the morning's client_id
    assert client.target(context(4, {}, at=(14, 0)), "600519.XSHG", 30)["action"] == "follow"
    assert [s["action"] for s in signals()] == ["follow", "clear", "follow"]

    # every fill since the last call, from get_trades()
    trades = {11: SimpleNamespace(security="300750.XSHE", price=250.0, time=datetime(2026, 11, 4, 14, 1))}
    later = context(4, {"600519.XSHG": (300_000, 1500.0), "300750.XSHE": (200_000, 251.0)}, at=(14, 2))
    assert [(t["action"], t["position_pct"], t["price_ref"]) for t in client.publish_trades(later, trades)] == [
        ("follow", 20.0, 250.0)]
    assert client.publish_trades(later, trades) == []
    trades[12] = SimpleNamespace(security="300750.XSHE", price=260.0, time=datetime(2026, 11, 4, 14, 30))
    sold = context(4, {"600519.XSHG": (300_000, 1500.0), "300750.XSHE": (0, 260.0)}, at=(14, 30))
    assert [(t["action"], t["price_ref"]) for t in client.publish_trades(sold, trades)] == [("clear", 260.0)]
    # the evening's reconciliation finds nothing missed
    assert client.sync(context(4, {"600519.XSHG": (300_000, 1500.0)}, at=(15, 30))) == []


def test_real_time_never_breaks_the_strategy_and_backtests_stay_offline():
    logs = []

    def down(method, url, body, headers, timeout):
        raise OSError("connection refused")

    live = jq.FollowappPublisher("http://testserver", "fk_p_x", transport=down, log=logs.append)
    assert live.target(context(4, {}), "600519.XSHG", 20) is None
    assert any("not published" in line and "sync catches it up" in line for line in logs)

    def nowhere(method, url, body, headers, timeout):
        raise AssertionError("a backtest calls no server")

    backtest = jq.FollowappPublisher("http://testserver", "fk_p_x", transport=nowhere, log=logs.append)
    day = context(4, {"600519.XSHG": (200_000, 1500.0)}, run="full_backtest", at=(10, 0))
    logs.clear()
    backtest.after_order(day, fill("600519.XSHG", 100, 1500.0))
    assert backtest.target(day, "600519.XSHG", 20.1) is None
    assert backtest.sync(day) == []
    assert len(logs) == 1 and "backtest" in logs[0] and "follow 600519.XSHG 20.0" in logs[0]
    backtest.target(day, "600519.XSHG", 0)
    assert "clear" in logs[-1] and backtest.sync(context(5, {}, run="full_backtest")) == []


def test_watch_lists_tickets_and_errors(server, admin_headers, publisher):
    client, _ = publisher
    add_user(server, admin_headers)
    token = token_of(server)
    day = context(4, {})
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
