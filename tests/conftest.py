import base64
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from followapp.server.api import create_app
from followapp.server.config import Settings
from followapp.server.market import MarketData
from followapp.server.push import JPushClient
from followapp.server.store import Store
from followapp.server.verify import SendError

SECRET = "s" * 40
DATA_KEY = bytes(range(32))
DATA_KEY_B64 = base64.b64encode(DATA_KEY).decode()
ADMIN_TOKEN = "a" * 32
# 2026-11-04 14:00 in Asia/Shanghai
START = datetime(2026, 11, 4, 6, 0, tzinfo=timezone.utc)


class FakeJPush:
    """Records the pushes JPushClient would send."""

    def __init__(self):
        self.requests = []

    def handler(self, request):
        self.requests.append(json.loads(request.content))
        return httpx.Response(200, json={"sendno": "0", "msg_id": "1"})

    def registration_ids(self):
        return [rid for request in self.requests for rid in request["audience"]["registration_id"]]


def quote_line(symbol, name, price, prev_close):
    fields = ["1", name, symbol[2:], str(price), str(prev_close), str(prev_close)]
    fields += ["0"] * 24
    fields += ["20261104140000", "%.3f" % (price - prev_close),
               "%.2f" % ((price / prev_close - 1) * 100), str(price), str(prev_close)]
    return 'v_%s="%s";\n' % (symbol, "~".join(fields))


class FakeTencent:
    """Answers like smartbox.gtimg.cn / qt.gtimg.cn for a few stocks."""

    def __init__(self):
        self.stocks = {
            "sh600519": ("贵州茅台", "gzmt", "GP-A", 1448.04, 1446.44),
            "sz300750": ("宁德时代", "ndsd", "GP-A", 250.10, 245.00),
            "sz159915": ("创业板ETF易方达", "cybetfyfd", "ETF", 2.552, 2.561),
            "bj920019": ("铜冠矿建", "tgkj", "GP-A", 14.2, 13.95),
        }
        self.requests = []
        self.down = False
        # symbol -> the daily bars' rows ([date, open, close, high, low, volume]) a test sets
        self.bars = {}

    async def __call__(self, url, params=None):
        self.requests.append((url, params))
        if self.down:
            raise httpx.ConnectError("offline")
        if "fqkline" in url:
            symbol = params["param"].split(",")[0]
            rows = self.bars.get(symbol, [["2026-11-%02d" % day, "100.0", "%.1f" % (100 + day), "%.1f" % (103 + day),
                                           "99.0", "1000"] for day in (2, 3, 4)])
            return json.dumps({"code": 0, "data": {symbol: {"qfqday": rows}}}).encode()
        if "smartbox" in url:
            query = params["q"]
            entries = ["%s~%s~%s~%s~%s" % (symbol[:2], symbol[2:],
                                           json.dumps(name).strip('"'), pinyin, kind)
                       for symbol, (name, pinyin, kind, _, _) in self.stocks.items()
                       if (query in pinyin or query in symbol) and not symbol.startswith("bj")]
            entries.append("sh~000001~%s~szzs~ZS" % json.dumps("上证指数").strip('"'))
            return ('v_hint="%s";' % "^".join(entries)).encode()
        symbols = url.split("=", 1)[1].split(",")
        text = "".join(quote_line(symbol, *self.stocks[symbol][:1], *self.stocks[symbol][3:])
                       for symbol in symbols if symbol in self.stocks)
        return text.encode("gbk")


class FakeSender:
    """Records the verification codes instead of mailing them."""

    def __init__(self, channel):
        self.channel = channel
        self.sent = []
        self.fail = False

    def send(self, address, code, purpose, minutes):
        if self.fail:
            raise SendError("mail server down")
        self.sent.append((address, code, purpose))

    def last_code(self, address=None):
        return [code for to, code, _ in self.sent if address in (None, to)][-1]


class Clock:
    def __init__(self, now=START):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


@pytest.fixture
def jpush():
    return FakeJPush()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def tencent():
    return FakeTencent()


@pytest.fixture
def mail():
    return FakeSender("email")


@pytest.fixture
def sms():
    return FakeSender("sms")


@pytest.fixture
def make_server(tmp_path, jpush, clock, tencent, mail, sms):
    def factory(name="server", senders=None, backup=None, **overrides):
        # a member's second phone is refused unless a test allows device changes
        overrides.setdefault("device_swaps_per_month", 0)
        # the code and registration tests register straight away; tests/test_applications.py
        # goes through the admin's approval, as a deployment does
        overrides.setdefault("trial_approval", False)
        # the snapshot on disk with the change, for the tests that read it
        overrides.setdefault("snapshot_delay_seconds", 0)
        settings = Settings(db_path=str(tmp_path / ("%s.db" % name)), secret=SECRET,
                            data_key=DATA_KEY_B64, admin_token=ADMIN_TOKEN,
                            snapshot_dir=str(tmp_path / name), **overrides)
        push = JPushClient("key", "master", http=httpx.Client(
            transport=httpx.MockTransport(jpush.handler)))
        app = create_app(settings, store=Store(settings.db_path, DATA_KEY), push=push, clock=clock,
                         market=MarketData(fetch=tencent),
                         senders={"email": mail, "sms": sms} if senders is None else senders,
                         backup=backup)
        return TestClient(app)
    return factory


@pytest.fixture
def server(make_server):
    return make_server()


@pytest.fixture
def admin_headers():
    return {"Authorization": "Bearer %s" % ADMIN_TOKEN}
