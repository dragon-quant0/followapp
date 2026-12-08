"""Publish follow-trade tickets from a JoinQuant (聚宽) strategy to the followapp server.

One file, the standard library only: paste it at the top of the strategy, or put it
in the research environment's root and `from followapp_joinquant import FollowappPublisher`.
The server and the key come from the owner (a publish key: it publishes tickets and
reads tickets, positions and statements, nothing about members; docs/follow_app.md §10.12).

    from followapp_joinquant import FollowappPublisher

    def process_initialize(context):
        # names starting with __ are not pickled with g (the key and the connection stay out);
        # runs: the run types that publish, none by default (a backtest only logs)
        g.__followapp = FollowappPublisher("https://app.dragon-quant0.site", "fk_p_...",
                                           strategy="s3", runs=("sim_trade",))

    def initialize(context):
        ...                                  # the strategy's own setup and orders, unchanged
        run_daily(followapp_tick, time="every_bar")
        run_daily(followapp_close, time="after_close")

    def followapp_tick(context):             # also right after the strategy's orders, if it likes
        g.__followapp.tick(context, get_orders(), get_trades())

    def followapp_close(context):
        g.__followapp.close(context, get_orders(), get_trades())

Tickets follow the fills, never the orders: an order that fails (None, rejected, canceled
with nothing filled) publishes nothing, one that filled less publishes what filled. The
fills of a stock wait until its orders are done (JoinQuant's OrderStatus: held, canceled,
rejected; `filled` is a partial fill still open), at most SPLIT_WAIT_MINUTES, and make one
ticket: the stock's share of the portfolio after them, at their average price. close()
publishes what is left, reconciles with the positions the members follow, and logs the
day's comparison and the month's (the strategy's return against the members' statement).
Only the run types in `runs` publish ("simple_backtest", "full_backtest", "sim_trade",
"live_trade"); the others log what they would publish and call no server. Nothing here
raises into the strategy: a failure is logged, retried at the next tick or reconciled
after the close. A strategy paused in the admin console gets 423 and publishes nothing.
"""

import hashlib
import json
import urllib.error
import urllib.request

# the fills of a stock wait at most this long for its open orders; then what filled is published
SPLIT_WAIT_MINUTES = 3
# a change of a stock's share smaller than this (percentage points) is no ticket
MIN_CHANGE_PCT = 0.5
# a holding below this share of the portfolio counts as none
MIN_POSITION_PCT = 0.5
# the share published is rounded to this many decimals
POSITION_DECIMALS = 1
DEFAULT_WATCH_DAYS = 5
TIMEOUT_SECONDS = 10
# JoinQuant's run types (context.run_params.type)
RUN_TYPES = ("simple_backtest", "full_backtest", "sim_trade", "live_trade")
# JoinQuant's OrderStatus names of an order not done yet
OPEN_STATUSES = frozenset(["new", "open", "filled", "pending_cancel"])
CLIENT_ID_MAX = 64
# hex digits of the watch list's codes in its client_id
WATCH_DIGEST = 10
# the publisher's book on the context (JoinQuant keeps a context attribute across restarts):
# the share after each stock's last fills, a backtest's tickets, the months' portfolio values
BOOK = "followapp_book"
MONTHS_KEPT = 13
LOCKED = 423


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


def _status(order):
    """The OrderStatus's name ("held"), from the Enum, its str ("OrderStatus.held") or a str."""
    status = getattr(order, "status", "")
    return getattr(status, "name", None) or str(status).rsplit(".", 1)[-1]


def _average(fills):
    amount = sum(shares for shares, _ in fills)
    return sum(shares * price for shares, price in fills) / amount if amount else None


class FollowappPublisher:
    def __init__(self, base_url, api_key, strategy="jq", runs=(), transport=None, log=print):
        """runs: the run types that publish (RUN_TYPES); none by default.
        transport(method, url, body, headers, timeout) -> (status, json): urllib by default."""
        self.base_url = base_url.rstrip("/")
        self.strategy = strategy
        self.runs = frozenset(runs)
        self._headers = {"Authorization": "Bearer %s" % api_key, "Content-Type": "application/json"}
        self._transport = transport or _urllib_transport
        self._log = log
        self._warned = set()
        # the day's fills not published yet: {code: {"buy": [(shares, price)], "sell": [...],
        # "since": the first one's time, "order": the last order id}}; all of the day's fills
        self._pending, self._fills = {}, {}
        self._seen_trades, self._done_orders, self._day = set(), set(), ""

    # ---- the API ----
    def _call(self, method, path, body=None):
        status, answer = self._transport(method, self.base_url + path, body, self._headers, TIMEOUT_SECONDS)
        if status >= 400:
            raise FollowappError(status, (answer or {}).get("detail") if isinstance(answer, dict) else answer)
        return answer

    def positions(self):
        """The positions the members follow now: {code: % of the account}."""
        return {row["code"]: row["position_pct"] for row in self._call("GET", "/admin/positions")}

    def _run(self, context):
        return getattr(getattr(context, "run_params", None), "type", "")

    def _is_live(self, context):
        run = self._run(context)
        if run not in self.runs and run not in self._warned:
            self._warned.add(run)
            self._log("followapp: run type %r is not in runs=%s: tickets are logged, not published%s" % (
                run, tuple(sorted(self.runs)), "" if run in RUN_TYPES else " (an unknown run type)"))
        return run in self.runs

    @staticmethod
    def _book(context):
        book = getattr(context, BOOK, None)
        if not isinstance(book, dict):
            book = {}
            setattr(context, BOOK, book)
        for part in ("shares", "paper", "months"):
            book.setdefault(part, {})
        return book

    def _followed(self, context):
        """The positions the members follow: the server's, or a backtest's own book."""
        return self.positions() if self._is_live(context) else dict(self._book(context)["paper"])

    def _client_id(self, stamp, code, action, extra=""):
        # the strategy last: a long name is what the length limit cuts
        return ("jq-%s-%s-%s%s-%s" % (stamp, code, action, extra, self.strategy))[:CLIENT_ID_MAX]

    @staticmethod
    def _stamp(context, layout="%Y%m%d%H%M"):
        moment = getattr(context, "current_dt", None)
        return moment.strftime(layout) if moment else ""

    def publish(self, context, action, code, position_pct, price=None, note="", ref=""):
        """One follow / add / reduce / clear ticket; price None: the server's live price.
        ref: in the client_id, e.g. the JoinQuant order id the ticket comes from."""
        body = {"action": action, "code": code, "position_pct": 0 if action == "clear" else position_pct,
                "note": note, "strategy": self.strategy,
                "client_id": self._client_id(self._stamp(context), code, action,
                                             "-%g%s" % (position_pct, "-" + ref if ref else ""))}
        if price:
            body["price_ref"] = round(float(price), 4)
        if not self._is_live(context):
            self._log("followapp (%s, not published): %s %s %s%% @ %s" % (
                self._run(context) or "no run type", action, code, body["position_pct"], price))
            paper = self._book(context)["paper"]
            if action == "clear":
                paper.pop(code, None)
            else:
                paper[code] = position_pct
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
            self._log("followapp (%s, not published): watch %s" % (
                self._run(context) or "no run type", [item["code"] for item in items]))
            return []
        return self._call("POST", "/admin/watch", body)["signals"]

    # ---- from the fills ----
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

    def _collect(self, context, orders, trades):
        """The new fills into the pending ones; an order done with nothing filled is logged."""
        day = self._stamp(context, "%Y%m%d")
        if day != self._day:
            self._pending, self._fills, self._day = {}, {}, day
            self._seen_trades, self._done_orders = set(), set()
        for trade_id, trade in sorted(trades.items(), key=lambda item: str(getattr(item[1], "time", ""))):
            if trade_id in self._seen_trades:
                continue
            self._seen_trades.add(trade_id)
            order = orders.get(getattr(trade, "order_id", None))
            side = "buy" if getattr(order, "is_buy", True) else "sell"
            fill = (abs(float(trade.amount)), float(trade.price))
            self._fills.setdefault(trade.security, []).append(fill)
            entry = self._pending.setdefault(trade.security, {"buy": [], "sell": [], "since": None, "order": ""})
            entry[side].append(fill)
            moment = getattr(trade, "time", None) or getattr(context, "current_dt", None)
            if moment and (entry["since"] is None or moment < entry["since"]):
                entry["since"] = moment
            entry["order"] = str(getattr(trade, "order_id", "") or entry["order"])
        for order_id, order in orders.items():
            status = _status(order)
            if order_id in self._done_orders or status in OPEN_STATUSES:
                continue
            self._done_orders.add(order_id)
            if not getattr(order, "filled", 0):
                self._log("followapp: %s order %s %s with nothing filled: no ticket" % (
                    getattr(order, "security", "?"), order_id, status))

    def _try(self, code, publish):
        """(the ticket, whether to try again later): publish() never raises into the strategy."""
        try:
            return publish(), False
        except FollowappError as error:
            if error.status == LOCKED:
                self._log("followapp: strategy %s is paused in the admin console: %s not published; "
                          "the reconciliation after the close catches up once it is resumed" % (self.strategy, code))
                return None, False
            if error.status < 500:
                self._log("followapp: %s not published (%s); the reconciliation after the close catches up"
                          % (code, error))
                return None, False
            self._log("followapp: %s not published (%s)" % (code, error))
        except (OSError, ValueError, KeyError, TypeError) as error:
            self._log("followapp: %s not published (%s)" % (code, error))
        return None, True

    def _publish_fills(self, context, code, note=""):
        """One ticket for the pending fills of code; they stay pending when the server is not
        reached (the next tick tries again)."""
        entry = self._pending.pop(code)
        share, last = self.portfolio_shares(context).get(code, (0.0, 0.0))
        self._book(context)["shares"][code] = share

        def publish():
            action = self._action(self._followed(context).get(code), share)
            if action is None:
                return None
            fills = entry["buy"] if action in ("follow", "add") else entry["sell"]
            price = _average(fills) or _average(entry["buy"] + entry["sell"]) or last or None
            return self.publish(context, action, code, share, price, note, ref="o" + entry["order"])

        ticket, again = self._try(code, publish)
        if again:
            self._pending[code] = entry
            self._log("followapp: %s tried again at the next tick" % code)
        return ticket

    def tick(self, context, orders, trades, note=""):
        """orders, trades: JoinQuant's get_orders() and get_trades(). Every bar (run_daily(...,
        time="every_bar")), and right after the strategy's orders if it likes: a ticket for each
        stock whose new fills are complete (or have waited SPLIT_WAIT_MINUTES). Returns them."""
        self._collect(context, orders, trades)
        still_open = {getattr(order, "security", None) for order in orders.values()
                      if _status(order) in OPEN_STATUSES}
        now = getattr(context, "current_dt", None)
        tickets = []
        for code in sorted(self._pending):
            since = self._pending[code]["since"]
            waited = (now - since).total_seconds() / 60 if now and since else SPLIT_WAIT_MINUTES
            if code in still_open and waited < SPLIT_WAIT_MINUTES:
                continue
            tickets.append(self._publish_fills(context, code, note))
        return [ticket for ticket in tickets if ticket]

    # ---- after the close ----
    def close(self, context, orders, trades):
        """After the close (run_daily(..., time="after_close")): the fills left, then the
        reconciliation with the positions the members follow (a holding they lack, one they
        still hold, a share after the day's fills that no ticket carried), then the day's and
        the month's comparison in the log. Returns the tickets."""
        self._collect(context, orders, trades)
        for order in orders.values():
            if _status(order) in OPEN_STATUSES:
                self._log("followapp: %s order %s still %s after the close: what filled is published" % (
                    getattr(order, "security", "?"), getattr(order, "order_id", "?"), _status(order)))
        tickets = [self._publish_fills(context, code) for code in sorted(self._pending)]
        try:
            tickets += self._reconcile(context)
            self._report(context)
        except (FollowappError, OSError, ValueError, KeyError, TypeError) as error:
            self._log("followapp: reconciliation failed (%s); tried again after the next close" % error)
        return [ticket for ticket in tickets if ticket]

    def _reconcile(self, context):
        book = self._book(context)
        followed = self._followed(context)
        held = self.portfolio_shares(context)
        tickets = []
        for code in sorted(set(followed) | {code for code, (share, _) in held.items() if share}):
            share, last = held.get(code, (0.0, 0.0))
            if not share:
                wanted = 0.0
            elif code in book["shares"]:
                # the share right after its last fills, not today's: a price move is no trade
                wanted = book["shares"][code]
            elif code in followed:
                continue
            else:
                wanted = share
            action = self._action(followed.get(code), wanted)
            if action:
                self._log("followapp: reconciliation: %s %s %s%%" % (action, code, wanted))
                ticket, _ = self._try(code, lambda: self.publish(context, action, code, wanted, last or None,
                                                                 ref="close"))
                tickets.append(ticket)
        for code in [code for code in book["shares"] if code not in followed and not held.get(code, (0,))[0]]:
            del book["shares"][code]
        return tickets

    def _report(self, context):
        followed = self._followed(context)
        held = self.portfolio_shares(context)
        lines = []
        for code in sorted(set(followed) | {code for code, (share, _) in held.items() if share} | set(self._fills)):
            fills = self._fills.get(code, [])
            lines.append("  %s  held %s%%, members %s%%%s" % (
                code, held.get(code, (0.0,))[0], followed.get(code, 0),
                ", %d fills today at %.3f" % (len(fills), _average(fills)) if fills else ""))
        self._log("followapp %s: the strategy's shares and the members' positions\n%s" % (
            self._stamp(context, "%Y-%m-%d"), "\n".join(lines) or "  nothing held"))
        self._month(context)

    def _month(self, context):
        """The month's return so far, the strategy's (its portfolio value) against the members'
        statement (the server's, of all its tickets); on a month's first close also the last
        month's. The difference: fees, idle cash and shares rounded to POSITION_DECIMALS."""
        months = self._book(context)["months"]
        key = self._stamp(context, "%Y-%m")
        value = float(context.portfolio.total_value)
        if key not in months:
            previous = max(months) if months else None
            months[key] = {"start": months[previous]["end"] if previous else value, "end": value}
            if previous:
                self._compare(context, previous, months[previous], "/admin/statements/%s" % previous)
            for old in sorted(months)[:-MONTHS_KEPT]:
                del months[old]
        months[key]["end"] = value
        self._compare(context, key + " so far", months[key], "/admin/statements/current")

    def _compare(self, context, label, month, path):
        strategy = (month["end"] / month["start"] - 1) * 100 if month["start"] else 0.0
        if not self._is_live(context):
            self._log("followapp %s: the strategy %+.2f%%" % (label, strategy))
            return
        try:
            members = float(self._call("GET", path)["return_pct"])
        except FollowappError as error:
            self._log("followapp %s: the strategy %+.2f%%, no statement (%s)" % (label, strategy, error))
            return
        self._log("followapp %s: the strategy %+.2f%%, the members' statement %+.2f%%, difference %+.2f "
                  "points (fees, idle cash, rounding)" % (label, strategy, members, strategy - members))
