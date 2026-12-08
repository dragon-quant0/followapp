from datetime import date, datetime, timezone

import pytest

from followapp.accounts import AccountError, is_mainland_mobile, parse_account
from followapp.memberships import TermError, add_months, initial_paid_until, renewed_paid_until
from followapp.positions import PositionError, check_new_signal, replay


def test_add_months_clamps_to_month_end():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 11, 4), 3) == date(2027, 2, 4)
    assert add_months(date(2026, 11, 4), 12) == date(2027, 11, 4)


def test_tier_terms():
    start = date(2026, 11, 4)
    assert initial_paid_until("trial", start) == date(2026, 12, 4)
    assert initial_paid_until("mid", start) == date(2027, 2, 4)
    assert initial_paid_until("high", start) == date(2027, 11, 4)
    assert initial_paid_until("mid", start, 2) == date(2027, 1, 4)
    assert initial_paid_until("reseller", start, paid_until=date(2027, 1, 1)) == date(2027, 1, 1)
    assert initial_paid_until("vvip", start, 12) is None
    assert renewed_paid_until("mid", date(2026, 12, 1), start, 3) == date(2027, 3, 1)
    assert renewed_paid_until("vip", date(2026, 1, 1), start, 12) == date(2027, 11, 4)
    with pytest.raises(TermError):
        renewed_paid_until("vvip", None, start, 12)


@pytest.mark.parametrize("text, parsed", [
    ("13800000001", ("phone", "13800000001")),
    ("+86 138 0000 0001", ("phone", "13800000001")),
    ("0086-13800000001", ("phone", "13800000001")),
    (" Wang@Example.COM ", ("email", "wang@example.com")),
])
def test_accounts_are_normalized(text, parsed):
    assert parse_account(text) == parsed


@pytest.mark.parametrize("text", ["abc", "1380", "wang@", "@example.com", "a b@example.com",
                                  "wang@localhost"])
def test_bad_accounts_are_refused(text):
    with pytest.raises(AccountError):
        parse_account(text)


def test_mainland_mobile_numbers():
    assert is_mainland_mobile("13800000001") and not is_mainland_mobile("12800000001")
    assert not is_mainland_mobile("85291234567")


def signal(id_, action, pct, price, retracted=False, code="600519.XSHG",
           created_at="2026-11-01T06:00:00+00:00"):
    return {"id": id_, "action": action, "code": code, "name": "maotai", "position_pct": pct,
            "price_ref": price, "retracted": retracted, "created_at": created_at}


def day_of(moment):
    return moment.date()


NOW = datetime(2026, 11, 13, 6, 0, tzinfo=timezone.utc)


def test_replay_averages_adds_and_closes_on_clear():
    history = [signal(1, "follow", 10, 100.0), signal(2, "add", 20, 120.0)]
    position = replay(history)["600519.XSHG"]
    assert position.position_pct == 20 and position.entry_price == pytest.approx(110.0)
    history.append(signal(3, "reduce", 5, 130.0))
    assert replay(history)["600519.XSHG"].position_pct == 5
    history.append(signal(4, "clear", 0, 90.0))
    assert replay(history) == {}


def test_retracted_signals_do_not_count():
    history = [signal(1, "follow", 10, 100.0), signal(2, "add", 20, 200.0, retracted=True)]
    position = replay(history)["600519.XSHG"]
    assert position.position_pct == 10 and position.entry_price == 100.0


def test_exit_result_and_invalid_transitions():
    history = [signal(1, "follow", 10, 100.0), signal(2, "add", 20, 120.0)]
    result = check_new_signal(history, signal(0, "clear", 0, 121.0), NOW, day_of)
    assert result == {"entry_price": 110.0, "change_pct": 10.0, "held_days": 12,
                      "entry_signal_id": 1}
    assert check_new_signal(history, signal(0, "add", 30, 125.0), NOW, day_of) == {}
    assert replay(history)["600519.XSHG"].position_pct == 20
    with pytest.raises(PositionError):
        check_new_signal(history, signal(0, "follow", 10, 100.0), NOW, day_of)
    with pytest.raises(PositionError):
        check_new_signal(history, signal(0, "add", 15, 100.0), NOW, day_of)
    with pytest.raises(PositionError):
        check_new_signal(history, signal(0, "reduce", 25, 100.0), NOW, day_of)
    with pytest.raises(PositionError):
        check_new_signal([], signal(0, "clear", 0, 100.0), NOW, day_of)


def test_tencents_padded_short_names_are_joined():
    from followapp.server.market import clean_name, parse_quotes
    assert clean_name("五 粮 液") == "五粮液"
    assert clean_name(" *ST 中天 ") == "*ST 中天"
    line = 'v_sz000858="51~五 粮 液~000858~130.00~129.00~' + "~".join(["0"] * 25) + '~20261211150000~1.00~0.78~130.00~129.00";'
    assert parse_quotes(line)["000858.XSHE"].name == "五粮液"
