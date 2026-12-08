"""Publish follow-trade tickets from a JoinQuant (聚宽) strategy to the followapp server.

One file, the standard library only: paste it at the top of the strategy, or put it
in the research environment's root and `from followapp_joinquant import FollowappPublisher`.
The server and the key come from the owner (a publish key: it publishes tickets and
reads tickets and positions, nothing about members; docs/follow_app.md §10.12).

    from followapp_joinquant import FollowappPublisher

    def process_initialize(context):
        # names starting with __ are not pickled with g (the key and the connection stay out)
        g.__followapp = FollowappPublisher("https://app.dragon-quant0.site", "fk_p_...", strategy="s3")

    def trade(context):                      # handle_data, or a run_daily function
        ...                                  # the strategy's own orders, as before
        g.__followapp.after_order(context, order_target_value("600519.XSHG", 200000))
        g.__followapp.publish_trades(context, get_trades())    # or: every fill since the last call

    def after_trading_end(context):
        g.__followapp.sync(context)          # the day's reconciliation: whatever was missed

The members get a ticket the minute the strategy trades: JoinQuant has no callback for
a fill, so the strategy publishes right after its orders (after_order, publish_trades,
or target with the share it wants). These never raise: a failure is logged and the
evening's sync catches it up. Only paper trading (模拟交易, context.run_params.type ==
"sim_trade") publishes; a backtest logs what it would publish and calls no server.
Every ticket carries a client_id made of the minute, the stock, the action and the
strategy, so a retry publishes nothing twice; and every call compares with the
positions the members follow now, so calling again publishes nothing either.
"""

import hashlib
import json
import urllib.error
import urllib.request

# a change of a stock's share of the portfolio smaller than this (percentage points)
# is price drift, not a trade: sync publishes nothing for it
SYNC_TOLERANCE_PCT = 2.0
# a holding below this share of the portfolio counts as none
MIN_POSITION_PCT = 0.5
# a trade that moves a position by less than this (percentage points) is no ticket
MIN_CHANGE_PCT = 0.5
# the share published is rounded to this many decimals
POSITION_DECIMALS = 1
DEFAULT_WATCH_DAYS = 5
TIMEOUT_SECONDS = 10
# JoinQuant's run type that publishes; the backtests ("simple_backtest", "full_backtest") do not
LIVE_RUN_TYPE = "sim_trade"
CLIENT_ID_MAX = 64
# hex digits of the watch list's codes in its client_id
WATCH_DIGEST = 10


class FollowappError(Exception):
    def __init__(self, status, detail):
        super().__init__("followapp %s: %s" % (status, detail))
        self.status, self.detail = status, detail


def _urllib_transport(method, url, body, headers, timeout):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode() or "null")
    except urllib.error.HTTPError as error:
        text = error.read().decode()
        try:
            return error.code, json.loads(text)
        except ValueError:
            return error.code, {"detail": text[:200]}


class FollowappPublisher:
    def __init__(self, base_url, api_key, strategy="jq", transport=None, log=print, live=None):
        """transport(method, url, body, headers, timeout) -> (status, json): urllib by default.
        live: True / False to decide without a JoinQuant context (tests, scripts)."""
        self.base_url = base_url.rstrip("/")
        self.strategy = strategy
        self._headers = {"Authorization": "Bearer %s" % api_key, "Content-Type": "application/json"}
        self._transport = transport or _urllib_transport
        self._log = log
        self._live = live
        # what a backtest would have published: {code: %}, the server's positions in a backtest
        self._paper = {}
        # the fills publish_trades handled, of one day
        self._seen_trades, self._seen_day = set(), ""

    # ---- the API ----
    def _call(self, method, path, body=None):
        status, answer = self._transport(method, self.base_url + path, body, self._headers, TIMEOUT_SECONDS)
        if status >= 400:
            raise FollowappError(status, (answer or {}).get("detail") if isinstance(answer, dict) else answer)
        return answer

    def positions(self):
        """The positions the members follow now: {code: % of the account}."""
        return {row["code"]: row["position_pct"] for row in self._call("GET", "/admin/positions")}

    def _is_live(self, context):
        if self._live is not None:
            return self._live
        run = getattr(context, "run_params", None)
        return getattr(run, "type", "") == LIVE_RUN_TYPE

    def _followed(self, context):
        """The positions the members follow: the server's, or a backtest's own book."""
        return self.positions() if self._is_live(context) else dict(self._paper)

    def _client_id(self, stamp, code, action, extra=""):
        # the strategy last: a long name is what the length limit cuts
        return ("jq-%s-%s-%s%s-%s" % (stamp, code, action, extra, self.strategy))[:CLIENT_ID_MAX]

    @staticmethod
    def _stamp(context, layout="%Y%m%d%H%M"):
        moment = getattr(context, "current_dt", None)
        return moment.strftime(layout) if moment else ""

    def publish(self, context, action, code, position_pct, price=None, note=""):
        """One follow / add / reduce / clear ticket; price None: the server's live price."""
        body = {"action": action, "code": code, "position_pct": 0 if action == "clear" else position_pct,
                "note": note, "strategy": self.strategy,
                "client_id": self._client_id(self._stamp(context), code, action, "-%g" % position_pct)}
        if price:
            body["price_ref"] = round(float(price), 4)
        if not self._is_live(context):
            self._log("followapp (backtest, not published): %s %s %s%% @ %s" % (action, code, body["position_pct"], price))
            if action == "clear":
                self._paper.pop(code, None)
            else:
                self._paper[code] = position_pct
            return None
        signal = self._call("POST", "/admin/signals", body)["signal"]
        self._log("followapp: published %s %s %s%% @ %s (#%s)" % (action, code, signal["position_pct"],
                                                                 signal["price_ref"], signal["id"]))
        return signal

    def follow(self, context, code, position_pct, price=None, note=""):
        return self.publish(context, "follow", code, position_pct, price, note)

    def add(self, context, code, position_pct, price=None, note=""):
        return self.publish(context, "add", code, position_pct, price, note)

    def reduce(self, context, code, position_pct, price=None, note=""):
        return self.publish(context, "reduce", code, position_pct, price, note)

    def clear(self, context, code, price=None, note=""):
        return self.publish(context, "clear", code, 0, price, note)

    def watch(self, context, codes, days=DEFAULT_WATCH_DAYS, note=""):
        """A watch list: codes, or (code, note) pairs; they leave the pool after `days`."""
        items = [{"code": item[0], "note": item[1]} if isinstance(item, (tuple, list)) else {"code": item}
                 for item in codes]
        if not items:
            return []
        # the same list again the same day is the same batch; another list is another one
        digest = hashlib.sha1(",".join(sorted(item["code"] for item in items)).encode()).hexdigest()[:WATCH_DIGEST]
        body = {"items": items, "days": days, "note": note, "strategy": self.strategy,
                "client_id": self._client_id(self._stamp(context, "%Y%m%d"), "watch", digest)}
        if not self._is_live(context):
            self._log("followapp (backtest, not published): watch %s" % [item["code"] for item in items])
            return []
        return self._call("POST", "/admin/watch", body)["signals"]

    # ---- right after the strategy's orders ----
    @staticmethod
    def _action(followed, share):
        """The ticket that takes the members from `followed` (None: not held) to `share`."""
        if followed is None:
            return "follow" if share else None
        if not share:
            return "clear"
        if abs(share - followed) < MIN_CHANGE_PCT:
            return None
        return "add" if share > followed else "reduce"

    def target(self, context, code, position_pct, price=None, note=""):
        """The members should hold position_pct (% of the account) of code now: publishes
        follow, add, reduce or clear, or nothing when they already do. Call it right after
        the strategy's order. Never raises: a failure is logged, sync catches it up."""
        try:
            share = round(float(position_pct), POSITION_DECIMALS)
            share = share if share >= MIN_POSITION_PCT else 0.0
            action = self._action(self._followed(context).get(code), share)
            return self.publish(context, action, code, share, price, note) if action else None
        except (FollowappError, OSError, ValueError, KeyError, TypeError) as error:
            self._log("followapp: %s %s not published (%s); sync catches it up" % (code, position_pct, error))
            return None

    def after_order(self, context, order, note=""):
        """Wraps order / order_target / order_value / order_target_value: publishes the stock's
        share of the portfolio after the fill, at the fill's price. Returns the order, so
        `order = g.__followapp.after_order(context, order_target_value(...))` still works.
        An order not placed (None) or not filled yet (a limit order) publishes nothing:
        publish_trades or sync gets it when it fills."""
        if order is None or not getattr(order, "filled", 0):
            if order is not None:
                self._log("followapp: %s not filled yet, published when it is" % getattr(order, "security", "?"))
            return order
        code = order.security
        share, last = self.portfolio_shares(context).get(code, (0.0, 0.0))
        self.target(context, code, share, getattr(order, "price", 0) or last or None, note)
        return order

    def publish_trades(self, context, trades, note=""):
        """trades: JoinQuant's get_trades() ({id: trade} of the day). Publishes, for every stock
        with a fill since the last call, its share of the portfolio now at the last fill's
        price. Call it at the end of handle_data or of each run_daily function."""
        day = self._stamp(context, "%Y%m%d")
        if day != self._seen_day:
            self._seen_trades, self._seen_day = set(), day
        fills = {}
        for trade_id, trade in sorted(trades.items(), key=lambda item: str(getattr(item[1], "time", ""))):
            if trade_id not in self._seen_trades:
                self._seen_trades.add(trade_id)
                fills[trade.security] = getattr(trade, "price", 0)
        if not fills:
            return []
        held = self.portfolio_shares(context)
        tickets = []
        for code, price in sorted(fills.items()):
            share, last = held.get(code, (0.0, 0.0))
            tickets.append(self.target(context, code, share, price or last or None, note))
        return [ticket for ticket in tickets if ticket]

    # ---- from the portfolio ----
    @staticmethod
    def portfolio_shares(context):
        """{code: (% of the portfolio, price)} of the portfolio's positions; a position sold out
        (JoinQuant keeps it with nothing left) or below MIN_POSITION_PCT is 0 % with its price."""
        portfolio = context.portfolio
        total = float(portfolio.total_value) or 1.0
        shares = {}
        for code, position in portfolio.positions.items():
            value = float(getattr(position, "value", 0) or 0)
            pct = round(value / total * 100, POSITION_DECIMALS)
            shares[code] = (pct if pct >= MIN_POSITION_PCT else 0.0, float(getattr(position, "price", 0) or 0))
        return shares

    def sync(self, context, codes=None, prices=None):
        """Publishes what changed between the portfolio and the positions the members follow:
        follow for a new holding, add / reduce for a share that moved by SYNC_TOLERANCE_PCT or
        more, clear for one sold. The day's reconciliation after the real-time tickets (or the
        only publishing of a strategy that trades once a day). codes: only these stocks (None:
        all); prices: {code: fill price} (default: the position's last price). Returns the tickets."""
        published = self._followed(context)
        held = self.portfolio_shares(context)
        prices = prices or {}
        wanted = set(codes) if codes is not None else {code for code, (share, _) in held.items() if share} | set(published)
        tickets = []
        for code in sorted(wanted):
            now = published.get(code)
            share, last = held.get(code, (0.0, 0.0))
            price = prices.get(code) or last or None
            if now is None and share:
                tickets.append(self.follow(context, code, share, price))
            elif now is not None and not share:
                tickets.append(self.clear(context, code, price))
            elif now is not None and abs(share - now) >= SYNC_TOLERANCE_PCT:
                tickets.append((self.add if share > now else self.reduce)(context, code, share, price))
        return [ticket for ticket in tickets if ticket]
