"""Stock search, real-time quotes and daily bars from Tencent's public web endpoints.

smartbox.gtimg.cn answers code / pinyin-initial / name queries (the same box
broker apps offer), qt.gtimg.cn returns real-time quotes and
web.ifzq.gtimg.cn daily bars (forward-adjusted, today's bar so far last).  Neither is an
official API: on any failure or format change the server answers "no quote"
and the admin types the price instead.  Quotes are cached for a few seconds so
any number of phones polling the server costs one upstream request per cache
period.
"""

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Optional

import httpx

from followapp.codes import CodeError, looks_like_code, normalize_code

logger = logging.getLogger("followapp.market")

SEARCH_URL = "https://smartbox.gtimg.cn/s3/"
QUOTE_URL = "https://qt.gtimg.cn/q="
BARS_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
BARS_TTL = 300.0
MAX_BARS = 250
MARKETS = {"sh": "XSHG", "sz": "XSHE", "bj": "BJ"}
PREFIXES = {exchange: market for market, exchange in MARKETS.items()}
# Exchange-traded kinds in smartbox answers; indexes (ZS) and OTC funds (jj) are skipped.
TRADABLE_KINDS = ("GP-A", "ETF", "LOF", "FJ", "KCB")
QUOTES_PER_REQUEST = 60
_QUOTE_LINE = re.compile(r'v_(\w+)="([^"]*)"')


@dataclass(frozen=True)
class Quote:
    code: str
    name: str
    price: float
    prev_close: float
    change_pct: float
    time: str


@dataclass(frozen=True)
class Bar:
    date: str
    open: float
    close: float
    high: float
    low: float
    volume: float


@dataclass(frozen=True)
class StockHit:
    code: str
    name: str
    pinyin: str
    kind: str


def tencent_symbol(code):
    digits, exchange = code.split(".")
    return PREFIXES[exchange] + digits


def _float(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


def parse_search(text):
    """v_hint="sh~600519~\\u8d35...~gzmt~GP-A^sz~...";  ->  [StockHit]"""
    body = text.split('"', 1)[1].rsplit('"', 1)[0] if text.count('"') >= 2 else ""
    hits = []
    for entry in body.split("^"):
        fields = entry.split("~")
        if len(fields) < 5 or fields[0] not in MARKETS:
            continue
        market, digits, name, pinyin, kind = fields[:5]
        if not kind.startswith(TRADABLE_KINDS):
            continue
        try:
            name = clean_name(json.loads('"%s"' % name))
            code = normalize_code(market + digits)
        except (ValueError, CodeError):
            continue
        hits.append(StockHit(code=code, name=name, pinyin=pinyin, kind=kind))
    return hits


# Tencent pads a short name with spaces between its characters (五 粮 液)
_PADDING = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])")


def clean_name(name):
    return _PADDING.sub("", name.strip())


def parse_quotes(text):
    """v_sh600519="1~贵州茅台~600519~1448.04~1446.44~...";  ->  {code: Quote}"""
    quotes = {}
    for symbol, body in _QUOTE_LINE.findall(text):
        fields = body.split("~")
        if len(fields) < 33 or symbol[:2] not in MARKETS:
            continue
        price, prev_close = _float(fields[3]), _float(fields[4])
        if price <= 0:
            continue
        stamp = fields[30]
        if len(stamp) == 14 and stamp.isdigit():
            stamp = "%s-%s-%s %s:%s:%s" % (stamp[:4], stamp[4:6], stamp[6:8], stamp[8:10],
                                           stamp[10:12], stamp[12:14])
        try:
            code = normalize_code(symbol)
        except CodeError:
            continue
        quotes[code] = Quote(code=code, name=clean_name(fields[1]), price=price, prev_close=prev_close,
                             change_pct=_float(fields[32]), time=stamp)
    return quotes


def parse_bars(text, symbol):
    """Tencent's rows are [date, open, close, high, low, volume]; stocks under qfqday,
    funds under day."""
    try:
        data = json.loads(text)["data"][symbol]
    except (ValueError, KeyError, TypeError):
        return []
    if not isinstance(data, dict):
        return []
    bars = []
    for row in data.get("qfqday") or data.get("day") or []:
        if len(row) < 6:
            continue
        values = [_float(field) for field in row[1:6]]
        if min(values[:4]) <= 0:
            continue
        bars.append(Bar(row[0], *values))
    return bars


async def http_fetch(url, params=None):
    async with httpx.AsyncClient(timeout=5, headers={"User-Agent": "Mozilla/5.0"}) as client:
        response = await client.get(url, params=params)
        response.raise_for_status()
        return response.content


class MarketData:
    def __init__(self, fetch=http_fetch, enabled=True, quote_ttl=10.0, search_ttl=3600.0,
                 clock=time.monotonic):
        self.enabled = enabled
        self._fetch = fetch
        self._quote_ttl = quote_ttl
        self._search_ttl = search_ttl
        self._clock = clock
        self._quotes = {}
        self._searches = {}
        self._bars = {}
        self._lock = asyncio.Lock()

    async def search(self, query, limit=10):
        query = (query or "").strip().lower()
        if not self.enabled or not query:
            return []
        cached = self._searches.get(query)
        if cached and cached[0] > self._clock():
            return cached[1][:limit]
        try:
            raw = await self._fetch(SEARCH_URL, {"q": query, "t": "all"})
            hits = parse_search(raw.decode("utf-8", errors="replace"))
        except Exception as exc:
            logger.warning("stock search %r failed: %s", query, exc)
            hits = []
        if not hits and looks_like_code(query):
            # smartbox does not index Beijing Stock Exchange codes; a quote names them.
            quote = await self.quote(normalize_code(query))
            if quote is not None:
                hits = [StockHit(code=quote.code, name=quote.name, pinyin="", kind="")]
        if not hits:
            return []
        self._searches[query] = (self._clock() + self._search_ttl, hits)
        return hits[:limit]

    async def quotes(self, codes):
        """{code: Quote} for the codes that have a quote; others are left out."""
        codes = list(dict.fromkeys(codes))
        if not self.enabled or not codes:
            return {}
        async with self._lock:
            now = self._clock()
            fresh = {code: entry[1] for code, entry in
                     ((code, self._quotes.get(code)) for code in codes)
                     if entry and entry[0] > now}
            missing = [code for code in codes if code not in fresh]
            for start in range(0, len(missing), QUOTES_PER_REQUEST):
                chunk = missing[start:start + QUOTES_PER_REQUEST]
                try:
                    url = QUOTE_URL + ",".join(tencent_symbol(code) for code in chunk)
                    raw = await self._fetch(url)
                    found = parse_quotes(raw.decode("gbk", errors="replace"))
                except Exception as exc:
                    logger.warning("quotes for %d codes failed: %s", len(chunk), exc)
                    continue
                expires = self._clock() + self._quote_ttl
                for code, quote in found.items():
                    self._quotes[code] = (expires, quote)
                    fresh[code] = quote
        return {code: fresh[code] for code in codes if code in fresh}

    async def quote(self, code) -> Optional[Quote]:
        return (await self.quotes([code])).get(code)

    async def daily_bars(self, code, count=120):
        """The last count daily bars of code, oldest first; [] when there are none."""
        if not self.enabled:
            return []
        count = max(1, min(int(count), MAX_BARS))
        cached = self._bars.get(code)
        if cached and cached[0] > self._clock():
            return cached[1][-count:]
        symbol = tencent_symbol(code)
        try:
            raw = await self._fetch(BARS_URL, {"param": "%s,day,,,%d,qfq" % (symbol, MAX_BARS)})
            bars = parse_bars(raw.decode("utf-8", errors="replace"), symbol)
        except Exception as exc:
            logger.warning("daily bars of %s failed: %s", code, exc)
            return []
        if bars:
            self._bars[code] = (self._clock() + BARS_TTL, bars)
        return bars[-count:]
