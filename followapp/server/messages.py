"""Push notification text for subscribers.

The literals are Chinese on purpose: they are shown verbatim to the
Chinese-speaking customers on their phones.  Every text ends with the
publish time because a phone that was off may show it hours later.
"""

from datetime import datetime

ACTION_LABELS = {
    "watch": "监控",    # enters the watch pool
    "follow": "跟仓",   # open a position
    "add": "加仓",      # add to a position
    "reduce": "减仓",   # reduce a position
    "clear": "清仓",    # sell everything
}
TITLES = {
    "watch": "监控池更新",   # "watch pool update"
    "trade": "跟仓提醒",     # "follow-trade alert"
    "exit": "出仓提醒",      # "exit alert"
    "retract": "信号撤回",   # "signal retracted"
}


def _stock(signal):
    return ("%s %s" % (signal["name"], signal["code"])).strip()


def _stamp(signal, tz):
    moment = datetime.fromisoformat(signal["created_at"]).astimezone(tz)
    return "（%s 发布）" % moment.strftime("%m-%d %H:%M")  # "(published at ...)"


def watch_text(signals, days, tz):
    names = "、".join(signal["name"] or signal["code"] for signal in signals[:5])
    more = " 等" if len(signals) > 5 else ""
    # "<n> stocks enter the watch pool: ... valid for <d> days"
    return TITLES["watch"], "%d 只股票进入监控池：%s%s，有效期 %d 天%s" % (
        len(signals), names, more, days, _stamp(signals[0], tz))


def signal_text(signal, tz):
    title, body = _signal_body(signal)
    return title, body + _stamp(signal, tz)


def _signal_body(signal):
    label = ACTION_LABELS.get(signal["action"], signal["action"])
    if signal["action"] in ("reduce", "clear"):
        body = "【%s】%s 出仓价 %.2f" % (label, _stock(signal), signal["price_ref"])  # "exit price"
        if signal["action"] == "reduce":
            body += "，仓位降至 %g%%" % signal["position_pct"]  # "position lowered to"
        if signal.get("change_pct") is not None:
            # "vs entry price ..., held <n> days"
            body += "，较持仓均价 %.2f %+.2f%%，持有 %d 天" % (
                signal["entry_price"], signal["change_pct"], signal["held_days"])
        return TITLES["exit"], body
    body = "【%s】%s 目标仓位 %g%%" % (label, _stock(signal), signal["position_pct"])  # "target"
    if signal.get("price_ref"):
        body += "，参考价 %.2f" % signal["price_ref"]  # "reference price"
    return TITLES["trade"], body


def retract_text(signal, tz):
    label = ACTION_LABELS.get(signal["action"], signal["action"])
    body = "已撤回：【%s】%s" % (label, _stock(signal))  # "withdrawn:"
    if signal.get("retract_reason"):
        body += "（%s）" % signal["retract_reason"]
    return TITLES["retract"], body + _stamp(signal, tz)
