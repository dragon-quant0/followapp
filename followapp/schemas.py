"""Wire format shared by the server and the admin client.

The mobile app mirrors the user-facing shapes in mobile/src/core/types.ts;
keep them in sync when a field changes.
"""

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from followapp.accounts import AccountError, normalize_email, normalize_phone
from followapp.codes import CodeError, normalize_code
from followapp.memberships import MAX_DEVICE_LIMIT

UserStatus = Literal["active", "paused", "disabled"]
Tier = Literal["trial", "mid", "high", "vip", "vvip", "reseller"]
PartnerKind = Literal["customer", "team", "platform"]
Platform = Literal["android", "ios", "harmony", "web", "other"]
# admin: everything an admin token can do; publish: tickets and the reads a
# publisher needs (the quant system); member: a reseller's own access to
# the signals, without a device.
ApiKeyScope = Literal["admin", "publish", "member"]
CodePurpose = Literal["register", "reset", "login"]

# watch: enters the watch pool until expires_at; follow: open a position at
# position_pct of the account; add / reduce: move an open position to
# position_pct; clear: sell everything.  follow / add are "follow tickets",
# reduce / clear are "exit tickets" and carry the change since entry.
SignalAction = Literal["watch", "follow", "add", "reduce", "clear"]
# a ticket's strategy label: the quant system's strategy, which the admin can pause
STRATEGY_MAX = 50
TradeAction = Literal["follow", "add", "reduce", "clear"]


# ---- users and membership ----
def _optional_phone(value):
    if value is None:
        return None
    try:
        return normalize_phone(value)
    except AccountError as exc:
        raise ValueError(str(exc))


def _optional_email(value):
    if value is None:
        return None
    try:
        return normalize_email(value)
    except AccountError as exc:
        raise ValueError(str(exc))


class UserCreate(BaseModel):
    """phone and / or email; months or paid_until set the expiry (tier default
    otherwise); device_limit defaults to the tier's (0: no limit)."""
    phone: Optional[str] = Field(default=None, max_length=20)
    email: Optional[str] = Field(default=None, max_length=100)
    name: str = Field(default="", max_length=50)
    password: str = Field(min_length=6, max_length=128)
    tier: Tier
    months: Optional[int] = Field(default=None, ge=1, le=120)
    paid_until: Optional[date] = None
    start_on: Optional[date] = None
    amount: float = Field(default=0, ge=0)
    status: UserStatus = "active"
    address: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=500)
    referred_by: Optional[int] = None
    device_limit: Optional[int] = Field(default=None, ge=0, le=MAX_DEVICE_LIMIT)

    _phone = field_validator("phone")(_optional_phone)
    _email = field_validator("email")(_optional_email)

    @model_validator(mode="after")
    def _check(self):
        if not self.phone and not self.email:
            raise ValueError("a member needs a phone number or an email address")
        return self


class UserUpdate(BaseModel):
    """Only the fields sent are changed (send null to clear phone / email /
    referred_by / onboarded_on)."""
    phone: Optional[str] = Field(default=None, max_length=20)
    email: Optional[str] = Field(default=None, max_length=100)
    name: Optional[str] = Field(default=None, max_length=50)
    password: Optional[str] = Field(default=None, min_length=6, max_length=128)
    status: Optional[UserStatus] = None
    tier: Optional[Tier] = None
    paid_until: Optional[date] = None
    address: Optional[str] = Field(default=None, max_length=200)
    note: Optional[str] = Field(default=None, max_length=500)
    referred_by: Optional[int] = None
    device_limit: Optional[int] = Field(default=None, ge=0, le=MAX_DEVICE_LIMIT)
    onboarded_on: Optional[date] = None

    _phone = field_validator("phone")(_optional_phone)
    _email = field_validator("email")(_optional_email)


class RenewRequest(BaseModel):
    months: int = Field(ge=1, le=120)
    amount: float = Field(default=0, ge=0)
    paid_on: Optional[date] = None
    note: str = Field(default="", max_length=200)


class MemberOut(BaseModel):
    """What a member sees of their own account."""
    id: int
    phone: Optional[str]
    email: Optional[str]
    name: str
    tier: Tier
    tier_label: str
    status: UserStatus
    paid_until: Optional[date]
    lifetime: bool
    entitled: bool
    # the tickets on a pending order until then (the trader has not confirmed it yet)
    provisional_until: Optional[datetime] = None
    device_limit: int
    created_at: datetime
    updated_at: datetime


class UserOut(MemberOut):
    """What the admin sees."""
    reseller: bool
    address: str
    note: str
    referred_by: Optional[int]
    onboarded_on: Optional[date]
    registered_via: str


class PaymentOut(BaseModel):
    id: int
    user_id: int
    kind: str
    amount: float
    months: Optional[int]
    paid_on: date
    note: str
    created_at: datetime
    tier: str = ""


class DeviceOut(BaseModel):
    device_id: str
    device_name: str
    platform: str
    bound_at: datetime
    last_seen: datetime
    push_registered: bool


class PartnerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    kind: PartnerKind
    user_id: Optional[int] = None
    commission_pct: float = Field(default=0, ge=0, le=100)
    contact: str = Field(default="", max_length=100)
    note: str = Field(default="", max_length=500)


class PartnerUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=50)
    commission_pct: Optional[float] = Field(default=None, ge=0, le=100)
    contact: Optional[str] = Field(default=None, max_length=100)
    note: Optional[str] = Field(default=None, max_length=500)


class PartnerOut(BaseModel):
    id: int
    name: str
    kind: PartnerKind
    user_id: Optional[int]
    commission_pct: float
    contact: str
    note: str
    created_at: datetime


class PartnerReport(BaseModel):
    partner: PartnerOut
    users: list[UserOut]
    payments: list[PaymentOut]
    revenue: float
    commission: float


class AuditOut(BaseModel):
    id: int
    at: datetime
    actor: str
    user_id: Optional[int]
    action: str
    detail: dict
    ip: str


# ---- signals ----
def _code(value):
    try:
        return normalize_code(value)
    except CodeError as exc:
        raise ValueError(str(exc))


class SignalCreate(BaseModel):
    """price_ref / name left out are filled from the real-time quote."""
    action: TradeAction
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(default="", max_length=50)
    position_pct: float = Field(ge=0, le=100)
    price_ref: Optional[float] = Field(default=None, gt=0)
    note: str = Field(default="", max_length=500)
    strategy: str = Field(default="", max_length=STRATEGY_MAX)
    client_id: Optional[str] = Field(default=None, max_length=64)

    _normalize_code = field_validator("code")(_code)

    @model_validator(mode="after")
    def _check(self):
        if self.action == "clear" and self.position_pct != 0:
            raise ValueError("a clear signal must have position_pct 0")
        if self.action in ("follow", "add") and self.position_pct <= 0:
            raise ValueError("%s needs a positive position_pct" % self.action)
        if self.action == "reduce" and self.position_pct <= 0:
            raise ValueError("reduce to 0 is a clear signal")
        return self


class WatchItem(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(default="", max_length=50)
    note: str = Field(default="", max_length=200)
    price_ref: Optional[float] = Field(default=None, gt=0)

    _normalize_code = field_validator("code")(_code)


class WatchCreate(BaseModel):
    items: list[WatchItem] = Field(min_length=1, max_length=50)
    days: int = Field(default=5, ge=1, le=60)
    strategy: str = Field(default="", max_length=STRATEGY_MAX)
    note: str = Field(default="", max_length=500)
    client_id: Optional[str] = Field(default=None, max_length=64)


class SignalOut(BaseModel):
    id: int
    created_at: datetime
    action: SignalAction
    code: str
    name: str
    position_pct: float
    price_ref: Optional[float]
    note: str
    strategy: str
    retracted: bool
    retract_reason: str
    expires_at: Optional[datetime]
    batch_id: Optional[str]
    converted_signal_id: Optional[int]
    entry_price: Optional[float]
    change_pct: Optional[float]
    held_days: Optional[int]
    entry_signal_id: Optional[int]


class PositionOut(BaseModel):
    code: str
    name: str
    position_pct: float
    entry_price: float
    opened_at: datetime
    signal_ids: list[int]


class RetractRequest(BaseModel):
    reason: str = Field(default="", max_length=200)


# ---- market data ----
class QuoteOut(BaseModel):
    code: str
    name: str
    price: float
    prev_close: float
    change_pct: float
    time: str


class StockOut(BaseModel):
    code: str
    name: str
    pinyin: str
    kind: str
    price: Optional[float] = None
    change_pct: Optional[float] = None


# ---- app ----
class DeviceFields(BaseModel):
    device_id: str = Field(min_length=8, max_length=64)
    device_name: str = Field(default="", max_length=100)
    platform: Platform = "other"


class LoginRequest(DeviceFields):
    account: str = Field(min_length=3, max_length=100, description="phone number or email")
    password: str = Field(max_length=128)


class LoginResponse(BaseModel):
    token: str
    user: MemberOut


class AppConfig(BaseModel):
    """What the app shows before login: which registration and code-login
    channels work, the trial length and whom to contact to buy a membership."""
    register_email: bool
    register_sms: bool
    login_email: bool
    login_sms: bool
    trial_days: int
    contact: str
    # the web app's notifications (Web Push); "" when the server has no VAPID key
    vapid_public_key: str = ""


class CodeRequest(BaseModel):
    account: str = Field(min_length=3, max_length=100)
    purpose: CodePurpose


class CodeSent(BaseModel):
    channel: Literal["email", "sms"]
    expires_in: int
    resend_after: int


class RegisterRequest(DeviceFields):
    account: str = Field(min_length=3, max_length=100)
    code: str = Field(pattern=r"^\d{6}$")
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(default="", max_length=50)


class CodeLogin(DeviceFields):
    account: str = Field(min_length=3, max_length=100)
    code: str = Field(pattern=r"^\d{6}$")


class PickOut(BaseModel):
    signal_id: int
    created_at: datetime
    # % of the account the member puts in (followapp/picks.py)
    position_pct: float
    # active: the watch item is in the pool / the trade is open (counts towards the limit);
    # kept: a trade closed this month
    state: Literal["active", "kept"]


class PickRequest(BaseModel):
    # empty: followapp/picks.py DEFAULT_PICK_POSITION
    position_pct: Optional[float] = Field(default=None, gt=0, le=100)


class StatementFill(BaseModel):
    id: int
    time: datetime
    code: str
    name: str
    action: SignalAction
    position_pct: float
    price: Optional[float]


class StatementClosed(BaseModel):
    code: str
    name: str
    opened_at: Optional[datetime]
    closed_at: datetime
    entry_price: Optional[float]
    exit_price: Optional[float]
    change_pct: Optional[float]
    held_days: Optional[int]


class StatementHolding(BaseModel):
    code: str
    name: str
    position_pct: float
    entry_price: float
    close_price: Optional[float]
    change_pct: Optional[float]
    opened_at: datetime


class StatementContribution(BaseModel):
    code: str
    name: str
    contribution_pct: float


class Statement(BaseModel):
    """What following every ticket at its position and price would have earned in the
    month (followapp/statements.py); preview: this month so far at live prices."""
    month: str
    preview: bool
    generated_at: datetime
    return_pct: float
    contributions: list[StatementContribution]
    fills: list[StatementFill]
    closed: list[StatementClosed]
    holdings: list[StatementHolding]
    stale: list[str]


class StatementSummary(BaseModel):
    month: str
    return_pct: float
    generated_at: datetime
    fills: int
    closed: int
    holdings: int


class WebPushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=10, max_length=100)


class WebPushSubscription(BaseModel):
    """What the browser's PushManager gives the web app, and the page's origin."""
    endpoint: str = Field(max_length=1000)
    keys: WebPushKeys
    origin: str = Field(pattern=r"^https://[A-Za-z0-9.-]+(:\d+)?$")


class LoginKey(BaseModel):
    """Logs this device in without the password; the app keeps it behind the phone's
    fingerprint or face check. Shown once."""
    login_key: str


class KeyLogin(DeviceFields):
    account: str = Field(min_length=3, max_length=100)
    login_key: str = Field(min_length=20, max_length=100)


class ConsoleLogin(BaseModel):
    """The admin console's built-in account on the server (followapp/server/console.py)."""
    user: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class ConsoleSession(BaseModel):
    user: str
    since: datetime
    ip: str


class ConsoleSignedIn(ConsoleSession):
    # the session this login ended (since, last_seen, ip), or None
    ended: Optional[dict] = None


class PasswordReset(BaseModel):
    account: str = Field(min_length=3, max_length=100)
    code: str = Field(pattern=r"^\d{6}$")
    password: str = Field(min_length=6, max_length=128)


class DeviceRegistration(BaseModel):
    registration_id: str = Field(min_length=1, max_length=128)


class DeviceRegistered(BaseModel):
    push_alias: str


class AckStats(BaseModel):
    signal_id: int
    entitled_users: int
    acked_users: int
    acked: list[int]


# ---- API keys ----
class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    scope: ApiKeyScope
    user_id: Optional[int] = None

    @model_validator(mode="after")
    def _check(self):
        if (self.scope == "member") != (self.user_id is not None):
            raise ValueError("a member key needs the reseller's user_id; other keys have none")
        return self


class ApiKeyOut(BaseModel):
    id: int
    name: str
    scope: ApiKeyScope
    user_id: Optional[int]
    prefix: str
    created_at: datetime
    last_used_at: Optional[datetime]
    revoked_at: Optional[datetime]


# ---- admin writes and backup ----
class ChartBar(BaseModel):
    date: date
    open: float
    close: float
    high: float
    low: float
    volume: float


class ChartMark(BaseModel):
    """A ticket on the chart: the day it was published (China time)."""
    date: date
    action: SignalAction
    price: Optional[float]
    signal_id: int


class Chart(BaseModel):
    code: str
    name: str
    bars: list[ChartBar]
    marks: list[ChartMark]


class RevenueMonth(BaseModel):
    month: str
    revenue: float
    payments: int
    new_members: int
    by_kind: dict[str, float]
    by_tier: dict[str, float]


class RevenueReport(BaseModel):
    months: list[RevenueMonth]
    total: float


class StrategyOut(BaseModel):
    """A strategy label of the quant system's tickets; paused: its tickets are refused."""
    name: str
    paused: bool
    tickets: int
    last_at: Optional[datetime]


class StrategyUpdate(BaseModel):
    paused: bool


class SettingsOut(BaseModel):
    trial_days: int
    contact: str
    payment_note: str
    payment_qr: str
    device_swaps_per_month: int
    order_grace_hours: int


class SettingsUpdate(BaseModel):
    trial_days: Optional[int] = None
    contact: Optional[str] = None
    payment_note: Optional[str] = None
    payment_qr: Optional[str] = None
    device_swaps_per_month: Optional[int] = None
    order_grace_hours: Optional[int] = None


class PlanOut(BaseModel):
    tier: Tier
    label: str
    price: float
    # None: never expires
    months: Optional[int]
    device_limit: int
    enabled: bool
    note: str
    sort: int
    # paying members of the tier at most; 0: no limit
    capacity: int = 0


class PlanUpdate(BaseModel):
    label: Optional[str] = Field(default=None, min_length=1, max_length=40)
    price: Optional[float] = Field(default=None, ge=0, le=1_000_000)
    months: Optional[int] = Field(default=None, ge=1, le=120)
    device_limit: Optional[int] = Field(default=None, ge=0, le=MAX_DEVICE_LIMIT)
    enabled: Optional[bool] = None
    note: Optional[str] = Field(default=None, max_length=500)
    sort: Optional[int] = Field(default=None, ge=0, le=100)
    capacity: Optional[int] = Field(default=None, ge=0, le=100_000)


class PlanOffer(PlanOut):
    # seats left in the tier for a new buyer; None: no limit
    seats_left: Optional[int] = None
    # the tier is full and this member does not pay for it already (its members always renew)
    sold_out: bool = False


class PlanList(BaseModel):
    """What the app shows a member who wants to buy or renew."""
    plans: list[PlanOffer]
    payment_note: str
    payment_qr: str
    contact: str
    # apps before v0.3.0-test.8 read these: no seat count here any more (per plan instead);
    # sold out when every plan is
    seats_left: Optional[int] = None
    sold_out: bool = False
    # the trader confirms an order within this many hours; the member has the tickets meanwhile
    grace_hours: int = 0


OrderStatus = Literal["pending", "confirmed", "rejected", "cancelled"]


class OrderRequest(BaseModel):
    tier: Tier
    # e.g. the payer's name or the last digits of the payment, for the admin to match
    note: str = Field(default="", max_length=200)


class OrderOut(BaseModel):
    id: int
    user_id: int
    tier: Tier
    label: str
    months: Optional[int]
    price: float
    status: OrderStatus
    member_note: str
    admin_note: str
    created_at: str
    decided_at: Optional[str]


class OrderDecision(BaseModel):
    note: str = Field(default="", max_length=200)
    # what was actually received when it differs from the plan's price
    amount: Optional[float] = Field(default=None, ge=0)


class OrderMutation(BaseModel):
    revision: int
    order: OrderOut


class Mutation(BaseModel):
    """Every admin write returns the new data revision."""
    revision: int


class UserMutation(Mutation):
    user: UserOut


class SignalMutation(Mutation):
    signal: SignalOut
    created: bool = True


class SignalsMutation(Mutation):
    signals: list[SignalOut]
    created: bool = True


class PartnerMutation(Mutation):
    partner: PartnerOut


class ApiKeyCreated(Mutation):
    """The key is shown once; the server keeps only its hash."""
    key: str
    api_key: ApiKeyOut


class ApiKeyMutation(Mutation):
    api_key: ApiKeyOut


class Snapshot(BaseModel):
    """Everything needed to rebuild a server: users, devices, payments, partners,
    signals, API keys (hashes), the devices that had a trial, the audit trail, the
    members' picks, the monthly statements, and the plans, orders and run-time settings."""
    format: int = 9
    revision: int
    exported_at: datetime
    users: list[dict]
    devices: list[dict] = []
    payments: list[dict] = []
    partners: list[dict] = []
    signals: list[dict]
    api_keys: list[dict] = []
    trial_devices: list[dict] = []
    audit: list[dict] = []
    picks: list[dict] = []
    statements: list[dict] = []
    settings: list[dict] = []
    plans: list[dict] = []
    orders: list[dict] = []


class TestCleanup(BaseModel):
    # network: what deploy/cloud/cloud_test.py made; demo: followapp/admin/demo.py's data;
    # e2e: the end-to-end tests' own (e2e/conftest.py)
    what: Literal["network", "demo", "e2e"]
    # tickets the tests published through the console, which sets no client_id
    signal_ids: list[int] = Field(default=[], max_length=1000)


class RestoreRequest(BaseModel):
    snapshot: Snapshot
    force: bool = False
