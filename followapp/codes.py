"""A-share security codes in the JoinQuant form used everywhere in the app
(600519.XSHG, 000001.XSHE, 920019.BJ)."""

import re

EXCHANGES = {"XSHG", "XSHE", "BJ"}
_SUFFIX = {"XSHG": "XSHG", "SH": "XSHG", "SS": "XSHG", "XSHE": "XSHE", "SZ": "XSHE", "BJ": "BJ"}
_PATTERN = re.compile(r"(SH|SZ|BJ)?(\d{6})(?:\.(XSHG|XSHE|SH|SS|SZ|BJ))?")


class CodeError(ValueError):
    pass


def guess_exchange(digits):
    """Exchange of a bare six-digit code; 000xxx is read as a Shenzhen stock, not an index."""
    if digits.startswith(("920", "4", "8")):
        return "BJ"
    if digits.startswith(("6", "5", "9", "11")):
        return "XSHG"
    return "XSHE"


def normalize_code(text):
    """'600519', 'sh600519', '600519.SH' or '600519.XSHG' -> '600519.XSHG'."""
    match = _PATTERN.fullmatch((text or "").strip().upper())
    if not match:
        raise CodeError("not an A-share code: %r" % text)
    prefix, digits, suffix = match.groups()
    exchange = _SUFFIX.get(suffix or prefix or "") or guess_exchange(digits)
    return "%s.%s" % (digits, exchange)


def looks_like_code(text):
    return bool(_PATTERN.fullmatch((text or "").strip().upper()))
