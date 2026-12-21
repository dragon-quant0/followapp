"""Account identifiers: a member signs in with a phone number or an email address."""

import re

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
PHONE_RE = re.compile(r"^\d{5,20}$")
MAINLAND_MOBILE_RE = re.compile(r"^1[3-9]\d{9}$")


class AccountError(ValueError):
    pass


def normalize_email(text):
    email = (text or "").strip().lower()
    if len(email) > 100 or not EMAIL_RE.match(email):
        raise AccountError("not an email address: %r" % text)
    return email


def normalize_phone(text):
    phone = re.sub(r"[\s-]", "", text or "")
    for prefix in ("+86", "0086"):
        if phone.startswith(prefix):
            phone = phone[len(prefix):]
    if not PHONE_RE.match(phone):
        raise AccountError("not a phone number: %r" % text)
    return phone


def parse_account(text):
    """("email", address) or ("phone", digits)."""
    if "@" in (text or ""):
        return "email", normalize_email(text)
    return "phone", normalize_phone(text)


def is_mainland_mobile(phone):
    return bool(MAINLAND_MOBILE_RE.match(phone))
