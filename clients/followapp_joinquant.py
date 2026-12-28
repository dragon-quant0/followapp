"""Publish follow-trade tickets from a JoinQuant (聚宽) strategy to the followapp server.

One file, the standard library only: paste it at the top of the strategy, or put it
in the research environment's root and `from followapp_joinquant import FollowappPublisher`.
The server and the key come from the owner (a publish key: it publishes tickets and
reads tickets, positions and statements, nothing about members; docs/02_follow_app.md §10.12).

    from followapp_joinquant import FollowappPublisher

    def process_initialize(context):
        # names starting with __ are not pickled with g (the key and the connection stay out).
        # band: the capital band the strategy's tickets go to, the size of the account it runs
        # with (the console's Plans & payment › Capital bands lists the keys: b1 50万以下, ...);
        # runs: the run types that publish, none by default (a backtest logs); orders:
        # JoinQuant's get_orders, called only when something may have filled
        g.__followapp = FollowappPublisher("https://app.dragon-quant0.site", "fk_p_...",
                                           strategy="s3", band="b2", runs=("sim_trade",),
                                           orders=get_orders)

    def initialize(context):
        ...                                            # the strategy's own run_daily first
        run_daily(followapp_check, time="every_bar")   # after them: at the minute of their orders
        run_daily(followapp_close, time="after_close")

    def followapp_check(context):
        g.__followapp.check(context)

    def followapp_close(context):
        g.__followapp.close(context)

A strategy that trades in handle_data calls g.__followapp.check(context) at its end instead
of the every_bar line. Run the strategy at minute frequency: at day frequency every_bar is
once a day.

How JoinQuant works, and so this client (docs/02_follow_app.md §10.12 has the sources). There
is no callback when an order fills (on_event only tells dividends and forced liquidation):
fills are found by looking. A market order fills inside the order function, so the check
that runs right after the strategy's own function at that minute (run_daily calls them in
the order they were registered) publishes it the same minute; a limit order still open is
matched at each minute bar's end and found by the next minute's check. A check costs next
to nothing while nothing happens: it looks at the orders only when the account's cash moved
(an order filled or froze cash), while an order it saw is still open, while a ticket is
waiting, or every FULL_CHECK_MINUTES; otherwise it compares two numbers and returns. The
fills of a stock make one ticket (the stock's share of the portfolio after them, at their
average price) once its orders are done, or after SPLIT_WAIT_MINUTES with what filled. The
log after each close says how many checks there were and what they cost.

The server is reached only from check() and close(), each with a time budget
(CHECK_BUDGET_SECONDS, CLOSE_BUDGET_SECONDS, a request at most REQUEST_SECONDS; DNS is not
bounded by Python's timeouts): a slow or unreachable server costs the callback at most that,
no further request follows in it, and the next tries wait 1, 2, 4 ... up to
MAX_BACKOFF_MINUTES. What was not sent stays in the book on the context (it survives
JoinQuant's restarts, at noon and every evening) and goes with a later check. No thread:
older JoinQuant documentation forbids them, and the process ends at noon and after the close.

A ticket is published only while the strategy runs in real time: a free simulated-trading
slot runs delayed (in the night after the session) and a resumed simulation replays missed
days; their tickets would reach the members hours late, so beyond MAX_LAG_SECONDS behind the
clock nothing is sent and the next close in real time brings the members' positions in line.
Only the run types in `runs` publish ("simple_backtest", "full_backtest", "sim_trade"; there
is no live trading on JoinQuant): the others log what they would publish and call no server.
Nothing here raises into the strategy: a ticket or watch list the strategy publishes itself
(follow, add, reduce, clear, watch) returns None when it was not published, the reason in the
log. The server refuses a paused strategy's tickets (423), those for another band while the
strategy still holds positions in its band (409), and a move of a position it did not open
(409).
"""

import calendar
import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request

# a change of a stock's share smaller than this (percentage points) is no ticket
MIN_CHANGE_PCT = 0.5
# a holding below this share of the portfolio counts as none
MIN_POSITION_PCT = 0.5
# the share published is rounded to this many decimals
POSITION_DECIMALS = 1
DEFAULT_WATCH_DAYS = 5
# a stock's fills wait this long for its orders still open, then what filled is published
SPLIT_WAIT_MINUTES = 3
# the orders are looked at this often even when nothing seems to have moved
FULL_CHECK_MINUTES = 5
# what one check() and one close() may spend on the server, one request at most, and the
# least time left a request is started with
CHECK_BUDGET_SECONDS = 3.0
CLOSE_BUDGET_SECONDS = 20.0
REQUEST_SECONDS = 2.0
MIN_REQUEST_SECONDS = 0.5
MAX_BACKOFF_MINUTES = 5
# behind the wall clock by more than this, the run is not in real time: nothing is sent
MAX_LAG_SECONDS = 300
# context.current_dt is China time (UTC+8, no daylight saving)
CHINA_OFFSET_SECONDS = 8 * 3600
# JoinQuant's run types (context.run_params.type)
RUN_TYPES = ("simple_backtest", "full_backtest", "sim_trade")
# JoinQuant's OrderStatus names of an order not done yet ("filled": a part filled, open)
OPEN_STATUSES = frozenset(["new", "open", "filled", "pending_cancel"])
CLIENT_ID_MAX = 64
# hex digits of the watch list's codes in its client_id
WATCH_DIGEST = 10
# the publisher's book on the context (JoinQuant pickles it across restarts)
BOOK = "followapp_book"
MONTHS_KEPT = 13
LOCKED = 423


class FollowappError(Exception):
    def __init__(self, status, detail):
        super().__init__("followapp %s: %s" % (status, detail))
        self.status, self.detail = status, detail


class Unreached(OSError):
    """The server was not reached, or the callback's time budget is spent."""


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


def _minute(context):
    """context.current_dt as whole minutes, to count minutes between two calls."""
    moment = getattr(context, "current_dt", None)
    return calendar.timegm(moment.timetuple()) // 60 if moment else 0


class _Budget:
    """The time a callback may still spend on the server; none once a request failed to reach it."""

    def __init__(self, seconds, clock):
        self._clock, self._deadline, self.down = clock, clock() + seconds, False

    def timeout(self):
        left = 0.0 if self.down else self._deadline - self._clock()
        if left < MIN_REQUEST_SECONDS:
            raise Unreached("no time left in this callback for the server")
        return min(REQUEST_SECONDS, left)


class FollowappPublisher:
    def __init__(self, base_url, api_key, strategy, band, runs=(), orders=None, transport=None, log=print,
                 clock=time.monotonic, wall=time.time):
        """strategy: the label of its tickets; band: the capital band they go to (b1, b2, ...);
        runs: the run types that publish (RUN_TYPES), none by default; orders: JoinQuant's
        get_orders. transport(method, url, body, headers, timeout) -> (status, json): urllib by
        default; clock: for the time budget; wall: the time now in seconds since 1970."""
        if not strategy or not str(band).startswith("b"):
            raise ValueError("a strategy name and its capital band (b1, b2, ...) are needed")
        self.base_url = base_url.rstrip("/")
        self.strategy, self.band = strategy, band
        self.runs = frozenset(runs)
        self._orders = orders or dict
        self._headers = {"Authorization": "Bearer %s" % api_key, "Content-Type": "application/json"}
        self._transport = transport or _urllib_transport
        self._log, self._clock, self._wall = log, clock, wall
        self._warned, self._budget = set(), None
        # the server's failures in a row, and the minute it is tried again
        self._failures, self._retry_at = 0, None
        # the day's work, for the log after the close
        self._stats = {"checks": 0, "looked": 0, "seconds": 0.0, "tickets": 0}

    # ---- the API ----
    def _call(self, method, path, body=None):
        timeout = self._budget.timeout() if self._budget else REQUEST_SECONDS
        try:
            status, answer = self._transport(method, self.base_url + path, body, self._headers, timeout)
        except OSError as error:
            if self._budget:
                self._budget.down = True
            raise Unreached(str(error))
        if status >= 400:
            raise FollowappError(status, (answer or {}).get("detail") if isinstance(answer, dict) else answer)
        return answer

    def _query(self):
        return "?band=" + urllib.parse.quote(self.band, safe="")

    def positions(self, own=False):
        """The positions the members of the band follow now: {code: % of the account}; own: only
        those this strategy opened (not the trader's tickets by hand, not another strategy's)."""
        return {row["code"]: row["position_pct"] for row in self._call("GET", "/admin/positions" + self._query())
                if not own or row.get("strategy", "") == self.strategy}

    def _run(self, context):
        return getattr(getattr(context, "run_params", None), "type", "")

    def _is_live(self, context):
        run = self._run(context)
        if run not in self.runs and run not in self._warned:
            self._warned.add(run)
            self._log("followapp: run type %r is not in runs=%s: tickets are logged, not published%s" % (
                run, tuple(sorted(self.runs)), "" if run in RUN_TYPES else " (an unknown run type)"))
        return run in self.runs

    def _behind(self, context):
        """Whether a run that publishes is too far behind the clock to (a delayed slot, a replay);
        once a day the log says so."""
        moment = getattr(context, "current_dt", None)
        lag = self._wall() - (calendar.timegm(moment.timetuple()) - CHINA_OFFSET_SECONDS) if moment else 0.0
        if lag <= MAX_LAG_SECONDS:
            return False
        day = self._stamp(context, "%Y-%m-%d")
        if ("lag", day) not in self._warned:
            self._warned.add(("lag", day))
            self._log("followapp: %s runs %.0f minutes behind the clock (a delayed slot, a replay): nothing is "
                      "published; the next close in real time brings the members in line" % (day, lag / 60))
        return True

    @staticmethod
    def _book(context):
        book = getattr(context, BOOK, None)
        if not isinstance(book, dict):
            book = {}
            setattr(context, BOOK, book)
        for part in ("shares", "paper", "months", "seen", "fills", "unsent"):
            book.setdefault(part, {})
        book.setdefault("day", "")
        book.setdefault("open", [])
        return book

    def _followed(self, context):
        """(every position the band's members follow, this strategy's own): the server's, or a
        backtest's own book (all of it the strategy's)."""
        if not self._is_live(context):
            paper = dict(self._book(context)["paper"])
            return paper, dict(paper)
        rows = self._call("GET", "/admin/positions" + self._query())
        return ({row["code"]: row["position_pct"] for row in rows},
                {row["code"]: row["position_pct"] for row in rows if row.get("strategy", "") == self.strategy})

    def _client_id(self, stamp, code, action, extra=""):
        # the strategy last: a long name is what the length limit cuts
        return ("jq-%s-%s-%s%s-%s" % (stamp, code, action, extra, self.strategy))[:CLIENT_ID_MAX]

    @staticmethod
    def _stamp(context, layout="%Y%m%d%H%M"):
        moment = getattr(context, "current_dt", None)
        return moment.strftime(layout) if moment else ""

    def publish(self, context, action, code, position_pct, price=None, note="", ref=""):
        """One follow / add / reduce / clear ticket to the band; price None: the server's live
        price. ref: in the client_id, e.g. the JoinQuant order id the ticket comes from."""
        body = {"action": action, "code": code, "position_pct": 0 if action == "clear" else position_pct,
                "note": note, "strategy": self.strategy, "bands": [self.band],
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
        self._stats["tickets"] += 1
        self._log("followapp: published %s %s %s%% @ %s (#%s, band %s)" % (
            action, code, signal["position_pct"], signal["price_ref"], signal["id"], self.band))
        return signal

    def _by_hand(self, what, call):
        """A call the strategy makes itself: what it returns, or None with the reason logged."""
        try:
            return call()
        except (FollowappError, OSError, ValueError, KeyError, TypeError) as error:
            self._log("followapp: %s not published (%s)" % (what, error))
            return None

    def follow(self, context, code, position_pct, price=None, note=""):
        return self._by_hand("follow " + code, lambda: self.publish(context, "follow", code, position_pct, price, note))

    def add(self, context, code, position_pct, price=None, note=""):
        return self._by_hand("add " + code, lambda: self.publish(context, "add", code, position_pct, price, note))

    def reduce(self, context, code, position_pct, price=None, note=""):
        return self._by_hand("reduce " + code, lambda: self.publish(context, "reduce", code, position_pct, price, note))

    def clear(self, context, code, price=None, note=""):
        return self._by_hand("clear " + code, lambda: self.publish(context, "clear", code, 0, price, note))

    def watch(self, context, codes, days=DEFAULT_WATCH_DAYS, note=""):
        """A watch list for the band: codes, or (code, note) pairs; they leave the pool after `days`
        trading days.
        None when it was not published (the reason in the log)."""
        return self._by_hand("watch list", lambda: self._watch(context, codes, days, note))

    def _watch(self, context, codes, days, note):
        items = [{"code": item[0], "note": item[1]} if isinstance(item, (tuple, list)) else {"code": item}
                 for item in codes]
        if not items:
            return []
        # the same list again the same day is the same batch; another list is another one
        digest = hashlib.sha1(",".join(sorted(item["code"] for item in items)).encode()).hexdigest()[:WATCH_DIGEST]
        body = {"items": items, "days": days, "note": note, "strategy": self.strategy, "bands": [self.band],
                "client_id": self._client_id(self._stamp(context, "%Y%m%d"), "watch", digest)}
        if not self._is_live(context):
            self._log("followapp (%s, not published): watch %s" % (
                self._run(context) or "no run type", [item["code"] for item in items]))
            return []
        return self._call("POST", "/admin/watch", body)["signals"]

    # ---- the fills ----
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
    def _cash(context):
        """What moves when an order fills or freezes cash, and not with prices."""
        portfolio = context.portfolio
        return [round(float(getattr(portfolio, "available_cash", 0) or 0), 2),
                round(float(getattr(portfolio, "locked_cash", 0) or 0), 2)]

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

    def _new_day(self, context, book):
        day = self._stamp(context, "%Y%m%d")
        if book["day"] != day:
            # what was not sent yesterday is not sent today: the close reconciled what it could
            book.update(day=day, seen={}, fills={}, unsent={}, open=[])
            book.pop("cash", None)
            book.pop("looked_at", None)
            self._stats = {"checks": 0, "looked": 0, "seconds": 0.0, "tickets": 0}

    def _due(self, context, book):
        """Whether to look at the orders: the cash moved, an order is open, a ticket waits, or
        FULL_CHECK_MINUTES passed since the last look."""
        return (book.get("cash") != self._cash(context) or book["open"] or book["unsent"]
                or _minute(context) - book.get("looked_at", 0) >= FULL_CHECK_MINUTES)

    def _look(self, context, book):
        """The fills since the last look, from the orders, into the stocks waiting for a ticket;
        an order done with nothing filled is logged once."""
        self._stats["looked"] += 1
        now, still_open = _minute(context), set()
        for order_id, order in self._orders().items():
            key, code, status = str(order_id), getattr(order, "security", ""), _status(order)
            filled, price = float(getattr(order, "filled", 0) or 0), float(getattr(order, "price", 0) or 0)
            before, value_before, told = book["seen"].get(key, (0.0, 0.0, False))
            if filled > before:
                # Order.price is the average of all its fills: the new ones' price from the change
                shares, value = filled - before, filled * price - value_before
                entry = book["unsent"].setdefault(code, {"buy": [], "sell": [], "since": now, "order": ""})
                entry["buy" if getattr(order, "is_buy", True) else "sell"].append((shares, value / shares))
                entry["order"] = key
                day = book["fills"].setdefault(code, [0.0, 0.0])
                day[0], day[1] = day[0] + shares, day[1] + value
            if status in OPEN_STATUSES:
                still_open.add(code)
            elif not filled and not told:
                self._log("followapp: %s order %s %s with nothing filled: no ticket" % (code, key, status))
                told = True
            book["seen"][key] = (filled, filled * price, told)
        book["open"] = sorted(still_open)
        book["cash"], book["looked_at"] = self._cash(context), now

    def _within(self, seconds, work):
        self._budget = _Budget(seconds, self._clock)
        try:
            return work()
        finally:
            self._budget = None

    def _try(self, code, publish, later):
        """(the ticket, whether to try again later): publish() never raises into the strategy."""
        try:
            ticket = publish()
            self._failures, self._retry_at = 0, None
            return ticket, False
        except FollowappError as error:
            if error.status == LOCKED:
                self._log("followapp: strategy %s is paused in the admin console: %s not published; "
                          "the reconciliation after the close catches up once it is resumed" % (self.strategy, code))
                return None, False
            if error.status < 500:
                self._log("followapp: %s not published (%s); the reconciliation after the close catches up"
                          % (code, error))
                return None, False
            self._log("followapp: %s not published (%s); %s" % (code, error, later))
        except (OSError, ValueError, KeyError, TypeError) as error:
            self._log("followapp: %s not published (%s); %s" % (code, error, later))
        return None, True

    def _backoff(self, context):
        """The server failed: the next tries wait 1, 2, 4 ... MAX_BACKOFF_MINUTES."""
        self._failures += 1
        self._retry_at = _minute(context) + min(2 ** (self._failures - 1), MAX_BACKOFF_MINUTES)

    def _publish_waiting(self, context, book, codes, later):
        """A ticket for the waiting fills of each of codes, against the positions the members
        follow (asked once); what is not published keeps waiting."""
        if not codes:
            return []
        if self._is_live(context) and self._retry_at is not None and _minute(context) < self._retry_at:
            return []
        try:
            everyone, followed = self._followed(context)
        except (FollowappError, OSError, ValueError, KeyError, TypeError) as error:
            self._log("followapp: positions not read (%s): %s %s" % (error, ", ".join(codes), later))
            self._backoff(context)
            return []
        shares, tickets = self.portfolio_shares(context), []
        for code in codes:
            entry = book["unsent"].pop(code)
            share, last = shares.get(code, (0.0, 0.0))
            book["shares"][code] = share
            if code in everyone and code not in followed:
                # the trader's position in the band, or another strategy's: not this one's to move
                self._log("followapp: %s is held in the band, not by strategy %s: not published" % (code, self.strategy))
                continue
            action = self._action(followed.get(code), share)
            if action is None:
                continue
            fills = entry["buy"] if action in ("follow", "add") else entry["sell"]
            price = _average(fills) or _average(entry["buy"] + entry["sell"]) or last or None
            ticket, again = self._try(code, lambda: self.publish(context, action, code, share, price,
                                                                 ref="o" + entry["order"]), later)
            if again:
                book["unsent"][code] = entry
                self._backoff(context)
                continue
            if ticket or not self._is_live(context):
                for positions in (everyone, followed):
                    if action == "clear":
                        positions.pop(code, None)
                    else:
                        positions[code] = share
                tickets.append(ticket)
        return [ticket for ticket in tickets if ticket]

    def check(self, context):
        """Every minute bar (run_daily(..., time="every_bar"), registered after the strategy's own;
        or at the end of its handle_data): a ticket for each stock whose fills are complete,
        within CHECK_BUDGET_SECONDS; next to nothing while nothing happens. Returns the tickets."""
        started = self._clock()
        book = self._book(context)
        self._new_day(context, book)
        self._stats["checks"] += 1
        try:
            if not self._due(context, book):
                return []
            self._look(context, book)
            if self._is_live(context) and self._behind(context):
                book["unsent"].clear()
                return []
            now = _minute(context)
            ready = [code for code, entry in sorted(book["unsent"].items())
                     if code not in book["open"] or now - entry["since"] >= SPLIT_WAIT_MINUTES]
            return self._within(CHECK_BUDGET_SECONDS, lambda: self._publish_waiting(
                context, book, ready, "tried again at a later check"))
        finally:
            self._stats["seconds"] += self._clock() - started

    # ---- after the close ----
    def close(self, context):
        """After the close (run_daily(..., time="after_close")), within CLOSE_BUDGET_SECONDS: the
        fills left, then the reconciliation with the positions the band's members follow (a
        holding they lack, one they still hold, a share after the day's fills that no ticket
        carried), then the day's and the month's comparison and the day's checks in the log.
        Returns the tickets."""
        book = self._book(context)
        self._new_day(context, book)
        self._look(context, book)
        for code in book["open"]:
            self._log("followapp: %s has an order still open after the close: what filled is published" % code)
        book["open"] = []
        tickets = []
        if self._is_live(context) and self._behind(context):
            book["unsent"].clear()
        else:
            self._retry_at = None
            tickets = self._within(CLOSE_BUDGET_SECONDS, lambda: self._close(context, book))
        stats = self._stats
        self._log("followapp %s: %d checks, %d looked at the orders, %.2f ms a check on average, %d tickets" % (
            self._stamp(context, "%Y-%m-%d"), stats["checks"], stats["looked"],
            stats["seconds"] / max(stats["checks"], 1) * 1000, stats["tickets"]))
        return tickets

    def _close(self, context, book):
        later = "the reconciliation after the next close catches up"
        tickets = self._publish_waiting(context, book, sorted(book["unsent"]), later)
        try:
            everyone, followed = self._followed(context)
            tickets += self._reconcile(context, book, everyone, followed)
            self._report(context, book, everyone)
        except (FollowappError, OSError, ValueError, KeyError, TypeError) as error:
            self._log("followapp: reconciliation failed (%s); tried again after the next close" % error)
        return [ticket for ticket in tickets if ticket]

    def _reconcile(self, context, book, everyone, followed):
        """everyone: the band's positions; followed: this strategy's own (only those it may move
        or clear: a ticket the trader published by hand, or another strategy's, is not its)."""
        held = self.portfolio_shares(context)
        tickets = []
        for code in sorted(set(followed) | {code for code, (share, _) in held.items()
                                            if share and code not in everyone}):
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
                                                                 ref="close"),
                                      "the reconciliation after the next close catches up")
                if ticket or not self._is_live(context):
                    for positions in (everyone, followed):
                        if action == "clear":
                            positions.pop(code, None)
                        else:
                            positions[code] = wanted
                tickets.append(ticket)
        for code in [code for code in book["shares"] if code not in everyone and not held.get(code, (0,))[0]]:
            del book["shares"][code]
        return tickets

    def _report(self, context, book, everyone):
        held = self.portfolio_shares(context)
        lines = []
        for code in sorted(set(everyone) | {code for code, (share, _) in held.items() if share} | set(book["fills"])):
            shares, value = book["fills"].get(code, (0.0, 0.0))
            lines.append("  %s  held %s%%, members %s%%%s" % (
                code, held.get(code, (0.0,))[0], everyone.get(code, 0),
                ", %g shares filled today at %.3f" % (shares, value / shares) if shares else ""))
        self._log("followapp %s: the strategy's shares and the members' positions (band %s)\n%s" % (
            self._stamp(context, "%Y-%m-%d"), self.band, "\n".join(lines) or "  nothing held"))
        self._month(context)

    def _month(self, context):
        """The month's return so far, the strategy's (its portfolio value) against the members'
        statement (the server's, of the band's tickets); on a month's first close also the last
        month's. The difference: fees, idle cash and shares rounded to POSITION_DECIMALS."""
        months = self._book(context)["months"]
        key = self._stamp(context, "%Y-%m")
        value = float(context.portfolio.total_value)
        if key not in months:
            previous = max(months) if months else None
            months[key] = {"start": months[previous]["end"] if previous else value, "end": value}
            if previous:
                self._compare(context, previous, months[previous], "/admin/statements/%s%s" % (previous, self._query()))
            for old in sorted(months)[:-MONTHS_KEPT]:
                del months[old]
        months[key]["end"] = value
        self._compare(context, key + " so far", months[key], "/admin/statements/current" + self._query())

    def _compare(self, context, label, month, path):
        strategy = (month["end"] / month["start"] - 1) * 100 if month["start"] else 0.0
        if not self._is_live(context):
            self._log("followapp %s: the strategy %+.2f%%" % (label, strategy))
            return
        try:
            members = float(self._call("GET", path)["return_pct"])
        except (FollowappError, OSError) as error:
            self._log("followapp %s: the strategy %+.2f%%, no statement (%s)" % (label, strategy, error))
            return
        self._log("followapp %s: the strategy %+.2f%%, the members' statement %+.2f%%, difference %+.2f "
                  "points (fees, idle cash, rounding)" % (label, strategy, members, strategy - members))
