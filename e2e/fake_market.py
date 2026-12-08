"""Market data for the end-to-end tests: Tencent's answers (smartbox, qt, fqkline) for
a few real stocks at fixed prices, so a test knows what the console and the app show."""

import json
from datetime import date, timedelta

# symbol: name, pinyin initials, price, previous close
STOCKS = {
    "sh600519": ("贵州茅台", "gzmt", 1500.00, 1490.00),
    "sz300750": ("宁德时代", "ndsd", 200.00, 198.00),
    "sh601318": ("中国平安", "zgpa", 50.00, 50.50),
    "sz000858": ("五粮液", "wly", 130.00, 129.00),
    "sh600036": ("招商银行", "zsyh", 40.00, 39.60),
    "sz002594": ("比亚迪", "byd", 300.00, 303.00),
}
# trading days of daily bars a chart gets (the server keeps the last 120)
BARS = 150


def quote_line(symbol, name, price, prev_close):
    fields = ["1", name, symbol[2:], str(price), str(prev_close), str(prev_close)] + ["0"] * 24
    fields += ["20261104140000", "%.3f" % (price - prev_close),
               "%.2f" % ((price / prev_close - 1) * 100), str(price), str(prev_close)]
    return 'v_%s="%s";\n' % (symbol, "~".join(fields))


def bars(price, today):
    """BARS weekdays up to today, a gentle wave around the price."""
    rows, day, n = [], today, 0
    while len(rows) < BARS:
        if day.weekday() < 5:
            mid = price * (1 + 0.08 * ((n % 20) - 10) / 10)
            rows.append([day.isoformat(), "%.2f" % (mid * 0.99), "%.2f" % mid, "%.2f" % (mid * 1.02),
                         "%.2f" % (mid * 0.97), "100000"])
            n += 1
        day -= timedelta(days=1)
    return list(reversed(rows))


class FakeTencent:
    async def __call__(self, url, params=None):
        if "fqkline" in url:
            symbol = params["param"].split(",")[0]
            stock = STOCKS.get(symbol)
            rows = bars(stock[2], date.today()) if stock else []
            return json.dumps({"code": 0, "data": {symbol: {"qfqday": rows}}}).encode()
        if "smartbox" in url:
            query = params["q"].lower()
            entries = ["%s~%s~%s~%s~GP-A" % (symbol[:2], symbol[2:], json.dumps(name).strip('"'), pinyin)
                       for symbol, (name, pinyin, _, _) in STOCKS.items()
                       if query in pinyin or query in symbol or query in name]
            return ('v_hint="%s";' % "^".join(entries)).encode()
        symbols = url.split("=", 1)[1].split(",")
        return "".join(quote_line(symbol, STOCKS[symbol][0], *STOCKS[symbol][2:])
                       for symbol in symbols if symbol in STOCKS).encode("gbk")
