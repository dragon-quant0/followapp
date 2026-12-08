"""HTTP + WebSocket API.

/api/*   used by the mobile app (user token, bound to the member's devices) and
         by resellers' own systems with a member API key
/ws      live signal stream for both (token or member key as ?token=)
/admin/* used by the admin console (admin token) and by the quant system
         (publish API key: tickets only); every write returns the new data
         revision so the console can mirror a snapshot

Prices and names left out of a published signal are filled from the
real-time quote; /api/quotes only quotes what is in the watch pool or held.
"""

import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import tempfile
import time
import uuid
from collections import defaultdict, deque
from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import (BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Request,
                     WebSocket, WebSocketDisconnect)

from followapp import schemas
from followapp.accounts import AccountError, is_mainland_mobile, parse_account
from followapp.codes import CodeError, normalize_code
from followapp.memberships import (TIERS, TermError, initial_paid_until, payment_kind,
                                   renewed_paid_until)
from followapp.positions import PositionError, check_new_signal, replay
from followapp.server import messages, security
from followapp.server.aliyun import Aliyun
from followapp.server.hub import SignalHub
from followapp.server.market import MarketData
from followapp.server.push import JPushClient, alias_for
from followapp.server.store import Conflict, NotFound, Store
from followapp.server.tencentcloud import TencentCloud
from followapp.server.verify import (AliyunSmsSender, LogSender, SendError, SesSender, SmsSender,
                                     code_hash)

logger = logging.getLogger("followapp.server")

MAX_QUOTE_CODES = 100
WATCH_PUSH_TTL_CAP = 86400
API_KEY_PREFIX = "fk_"
KEY_LETTERS = {"admin": "a", "publish": "p", "member": "m"}
MAX_CODE_ATTEMPTS = 5
CHANNELS = {"phone": "sms", "email": "email"}
# Subjects of the verification mails: Chinese, the customers read them.
MAIL_SUBJECTS = {"register": "跟仓助手注册验证码", "reset": "跟仓助手重置密码验证码",
                 "login": "跟仓助手登录验证码"}


def hash_key(key):
    return hashlib.sha256(key.encode()).hexdigest()


def build_senders(settings, cloud):
    """Channel -> sender for the verification codes; FOLLOWAPP_LOG_CODES (test deployments)
    logs them on both channels even when mail or SMS is configured."""
    if settings.log_codes:
        return {"email": LogSender("email"), "sms": LogSender("sms")}
    senders = {}
    if settings.ses_from:
        senders["email"] = SesSender(cloud, settings.ses_region, settings.ses_from,
                                     {"register": settings.ses_template_register,
                                      "reset": settings.ses_template_reset,
                                      "login": settings.ses_template_login
                                      or settings.ses_template_register}, MAIL_SUBJECTS)
    if settings.aliyun_sms_sign:
        senders["sms"] = AliyunSmsSender(
            Aliyun(settings.aliyun_access_key_id, settings.aliyun_access_key_secret),
            settings.aliyun_sms_sign, {"register": settings.aliyun_sms_template_register,
                                       "reset": settings.aliyun_sms_template_reset,
                                       "login": settings.aliyun_sms_template_login})
    elif settings.sms_app_id:
        senders["sms"] = SmsSender(cloud, settings.sms_region, settings.sms_app_id,
                                   settings.sms_sign, {"register": settings.sms_template_register,
                                                       "reset": settings.sms_template_reset,
                                                       "login": settings.sms_template_login
                                                       or settings.sms_template_register})
    return senders


def create_app(settings, store=None, push=None, clock=None, market=None, cloud=None,
               backup=None, senders=None):
    settings.validate()
    store = store or Store(settings.db_path)
    push = push or JPushClient(settings.jpush_app_key, settings.jpush_master_secret,
                               settings.jpush_apns_production)
    market = market or MarketData(enabled=settings.quotes_enabled,
                                  quote_ttl=settings.quote_ttl_seconds)
    cloud = cloud or TencentCloud(settings.tencent_secret_id, settings.tencent_secret_key)
    senders = build_senders(settings, cloud) if senders is None else senders
    hub = SignalHub()
    tz = ZoneInfo(settings.timezone)
    clock = clock or (lambda: datetime.now(timezone.utc))
    ttl_seconds = settings.token_ttl_days * 86400
    login_failures = defaultdict(deque)
    code_ips = defaultdict(deque)
    register_ips = defaultdict(deque)

    app = FastAPI(title="followapp", version="0.3.0")
    app.state.store = store
    app.state.hub = hub

    def today():
        return clock().astimezone(tz).date()

    def day_of(moment):
        return moment.astimezone(tz).date()

    def now_iso():
        return clock().astimezone(timezone.utc).isoformat(timespec="seconds")

    def client_ip(request):
        return request.client.host if request.client else ""

    def within_limit(buckets, key, limit, window_seconds):
        """Counts one event for key; False when it is over limit in the window."""
        events, now = buckets[key], clock().timestamp()
        while events and now - events[0] > window_seconds:
            events.popleft()
        if len(events) >= limit:
            return False
        events.append(now)
        return True

    # ---- conversions ----
    def is_entitled(user):
        if user["status"] != "active":
            return False
        return user["paid_until"] is None or date.fromisoformat(user["paid_until"]) >= today()

    def member_fields(user):
        return dict(id=user["id"], phone=user["phone"], email=user["email"], name=user["name"],
                    tier=user["tier"], tier_label=TIERS[user["tier"]].label,
                    status=user["status"], paid_until=user["paid_until"],
                    lifetime=user["paid_until"] is None, entitled=is_entitled(user),
                    device_limit=user["device_limit"], created_at=user["created_at"],
                    updated_at=user["updated_at"])

    def member_out(user):
        return schemas.MemberOut(**member_fields(user))

    def user_out(user):
        return schemas.UserOut(**member_fields(user), reseller=TIERS[user["tier"]].reseller,
                               address=user["address"], note=user["note"],
                               referred_by=user["referred_by"], onboarded_on=user["onboarded_on"],
                               registered_via=user["registered_via"])

    def key_out(key):
        return schemas.ApiKeyOut(**{field: key[field] for field in schemas.ApiKeyOut.model_fields})

    def signal_out(signal):
        return schemas.SignalOut(**dict(signal, retracted=bool(signal["retracted"])))

    def audit_out(row):
        return schemas.AuditOut(**row)

    def quote_out(quote):
        return schemas.QuoteOut(code=quote.code, name=quote.name, price=quote.price,
                                prev_close=quote.prev_close, change_pct=quote.change_pct,
                                time=quote.time)

    def entitled_user_ids():
        return [user["id"] for user in store.list_users() if is_entitled(user)]

    def save_snapshot():
        if backup is not None:
            backup.notify()
        if not settings.snapshot_dir:
            return
        os.makedirs(settings.snapshot_dir, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=settings.snapshot_dir, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(store.export_snapshot(), handle, ensure_ascii=False)
        os.replace(tmp, os.path.join(settings.snapshot_dir, "latest.json"))

    def account_of(text):
        try:
            return parse_account(text)
        except AccountError as exc:
            raise HTTPException(422, {"code": "account_invalid", "message": str(exc)})

    # ---- auth ----
    def bearer(authorization):
        if not authorization or not authorization.startswith("Bearer "):
            return None
        return authorization[len("Bearer "):].strip()

    def live_key(token, scopes):
        key = store.api_key_by_hash(hash_key(token))
        if key is None or key["revoked_at"] or key["scope"] not in scopes:
            return None
        last = key["last_used_at"]
        if not last or (clock() - datetime.fromisoformat(last)).total_seconds() > 60:
            store.touch_api_key(key["id"], now_iso())
        return key

    def session_from_token(token):
        """(user, device id); a reseller's member key is a session without a device."""
        if not token:
            return None
        if token.startswith(API_KEY_PREFIX):
            key = live_key(token, {"member"})
            user = store.get_user(key["user_id"]) if key else None
            if (user is None or user["status"] == "disabled"
                    or not TIERS[user["tier"]].reseller):
                return None
            return user, "key:%d" % key["id"]
        data = security.read_token(settings.secret, token, ttl_seconds)
        if data is None:
            return None
        user_id, version, device_id = data
        user = store.get_user(user_id)
        if user is None or user["token_version"] != version or user["status"] == "disabled":
            return None
        if not device_id or not store.device_bound(user_id, device_id):
            return None
        return user, device_id

    def current_session(authorization: str = Header(default="")):
        session = session_from_token(bearer(authorization))
        if session is None:
            raise HTTPException(401, "invalid or expired token")
        return session

    def current_user(session=Depends(current_session)):
        return session[0]

    def entitled_user(user=Depends(current_user)):
        if not is_entitled(user):
            raise HTTPException(403, {"code": "not_entitled", "status": user["status"],
                                      "paid_until": user["paid_until"]})
        return user

    def operator(scopes):
        """The admin token, or a live API key of one of scopes; returns the actor for the
        audit trail."""
        def check(authorization: str = Header(default="")):
            if not settings.admin_token:
                raise HTTPException(503, "admin API disabled: FOLLOWAPP_ADMIN_TOKEN is not set")
            token = bearer(authorization) or ""
            if hmac.compare_digest(token.encode(), settings.admin_token.encode()):
                return "admin"
            key = live_key(token, scopes) if token.startswith(API_KEY_PREFIX) else None
            if key is None:
                raise HTTPException(401, "invalid admin token")
            return "key:%d %s" % (key["id"], key["name"])
        return check

    admin = operator({"admin"})
    publisher = operator({"admin", "publish"})

    def require_user(user_id):
        user = store.get_user(user_id)
        if user is None:
            raise HTTPException(404, "user not found")
        return user

    def require_partner(partner_id):
        if partner_id is not None and store.get_partner(partner_id) is None:
            raise HTTPException(422, "partner %s does not exist" % partner_id)

    # ---- health ----
    @app.get("/health")
    def health():
        return {"status": "ok", "revision": store.revision(),
                "latest_signal_id": store.latest_signal_id()}

    # ---- mobile app: accounts ----
    @app.get("/api/config", response_model=schemas.AppConfig)
    def app_config():
        return schemas.AppConfig(register_email=settings.registration and "email" in senders,
                                 register_sms=settings.registration and "sms" in senders,
                                 login_email="email" in senders, login_sms="sms" in senders,
                                 trial_days=settings.trial_days, contact=settings.contact)

    def login_attempts(account):
        """The recent failed logins of account; 429 once there are too many."""
        failures = login_failures[account]
        now = time.time()
        while failures and now - failures[0] > settings.login_lock_minutes * 60:
            failures.popleft()
        if len(failures) >= settings.login_max_failures:
            raise HTTPException(429, "too many failed logins, try again later")
        return failures

    def check_password(account, password, device_id, request):
        kind, account = account_of(account)
        failures = login_attempts(account)
        user = store.get_user_by_account(kind, account)
        if (user is None or user["status"] == "disabled"
                or not security.verify_password(password, user["password_hash"])):
            failures.append(time.time())
            if user is not None:
                store.audit("user", user["id"], "login_failed", {"device_id": device_id},
                            client_ip(request))
            raise HTTPException(401, "wrong account or password")
        failures.clear()
        return user

    def bind_and_issue(user, device_id, device_name, platform, request, detail=None):
        if not store.bind_device(user["id"], device_id, device_name, platform,
                                 user["device_limit"], client_ip(request)):
            raise HTTPException(409, {"code": "device_limit",
                                      "message": "account already bound to another device"})
        store.audit("user", user["id"], "login", dict(detail or {}, device_id=device_id),
                    client_ip(request))
        token = security.issue_token(settings.secret, user["id"], user["token_version"],
                                     device_id)
        return schemas.LoginResponse(token=token, user=member_out(user))

    @app.post("/api/login", response_model=schemas.LoginResponse)
    def login(body: schemas.LoginRequest, request: Request):
        user = check_password(body.account, body.password, body.device_id, request)
        return bind_and_issue(user, body.device_id, body.device_name, body.platform, request)

    @app.post("/api/codes", response_model=schemas.CodeSent, status_code=202)
    def send_code(body: schemas.CodeRequest, request: Request):
        """A verification code for registration, a password reset or a login. A reset
        for an unknown account answers the same but sends nothing; a login code needs an
        account (registration tells whether one exists anyway)."""
        kind, account = account_of(body.account)
        channel = CHANNELS[kind]
        sender = senders.get(channel)
        if sender is None:
            raise HTTPException(403, {"code": "channel_disabled", "channel": channel})
        user = store.get_user_by_account(kind, account)
        deliver = True
        if body.purpose == "register":
            if not settings.registration:
                raise HTTPException(403, {"code": "registration_disabled"})
            if kind == "phone" and not is_mainland_mobile(account):
                raise HTTPException(422, {"code": "account_invalid",
                                          "message": "a mainland China mobile number"})
            if user is not None:
                raise HTTPException(409, {"code": "account_exists"})
        elif body.purpose == "login":
            if user is None or user["status"] == "disabled":
                raise HTTPException(404, {"code": "account_not_found"})
        else:
            deliver = user is not None and user["status"] != "disabled"
        if not within_limit(code_ips, client_ip(request), settings.code_ip_hourly_limit, 3600):
            raise HTTPException(429, {"code": "too_many_codes"})
        now = clock()
        row = store.get_code(account, body.purpose)
        if row is not None:
            waited = (now - datetime.fromisoformat(row["sent_at"])).total_seconds()
            if waited < settings.code_resend_seconds:
                raise HTTPException(429, {"code": "too_soon", "retry_after":
                                          math.ceil(settings.code_resend_seconds - waited)})
        day = today().isoformat()
        sent_today = row["sent_today"] + 1 if row is not None and row["day"] == day else 1
        if sent_today > settings.code_daily_limit:
            raise HTTPException(429, {"code": "daily_limit"})
        code = "%06d" % secrets.randbelow(10 ** 6)
        expires = now + timedelta(minutes=settings.code_ttl_minutes)
        utc = timezone.utc
        store.put_code(account, body.purpose,
                       code_hash(settings.secret, account, body.purpose, code) if deliver else "",
                       expires.astimezone(utc).isoformat(timespec="seconds"),
                       now.astimezone(utc).isoformat(timespec="seconds"), day, sent_today)
        if deliver:
            try:
                sender.send(account, code, body.purpose, settings.code_ttl_minutes)
            except SendError as exc:
                store.spend_code(account, body.purpose)
                logger.warning("%s code for %s not sent: %s", channel, account, exc)
                raise HTTPException(502, {"code": "send_failed"})
            if user is not None:
                store.audit("user", user["id"], "code_sent",
                            {"purpose": body.purpose, "channel": channel}, client_ip(request))
        return schemas.CodeSent(channel=channel, expires_in=settings.code_ttl_minutes * 60,
                                resend_after=settings.code_resend_seconds)

    def take_code(account, purpose, code):
        result = store.take_code(account, purpose, code_hash(settings.secret, account, purpose,
                                                             code), now_iso(), MAX_CODE_ATTEMPTS)
        if result != "ok":
            raise HTTPException(400, {"code": "code_%s" % result})

    @app.post("/api/register", response_model=schemas.LoginResponse)
    def register(body: schemas.RegisterRequest, request: Request):
        """A new account in the app: a trial of trial_days, bound to this device; each
        device gets one trial."""
        if not settings.registration:
            raise HTTPException(403, {"code": "registration_disabled"})
        kind, account = account_of(body.account)
        if CHANNELS[kind] not in senders:
            raise HTTPException(403, {"code": "channel_disabled", "channel": CHANNELS[kind]})
        if store.trial_used(body.device_id):
            raise HTTPException(409, {"code": "trial_used"})
        if store.get_user_by_account(kind, account) is not None:
            raise HTTPException(409, {"code": "account_exists"})
        if not within_limit(register_ips, client_ip(request), settings.register_ip_daily_limit,
                            86400):
            raise HTTPException(429, {"code": "too_many_registrations"})
        take_code(account, "register", body.code)
        fields = {kind: account, "name": body.name,
                  "password_hash": security.hash_password(body.password), "tier": "trial",
                  "status": "active",
                  "paid_until": (today() + timedelta(days=settings.trial_days)).isoformat(),
                  "device_limit": TIERS["trial"].device_limit, "registered_via": "app"}
        try:
            user, _ = store.create_user(fields, ip=client_ip(request), actor="user",
                                        trial_device=body.device_id)
        except Conflict as exc:
            code = "trial_used" if str(exc) == "trial_used" else "account_exists"
            raise HTTPException(409, {"code": code})
        save_snapshot()
        return bind_and_issue(user, body.device_id, body.device_name, body.platform, request,
                              {"via": "register"})

    @app.post("/api/login/code", response_model=schemas.LoginResponse)
    def login_with_code(body: schemas.CodeLogin, request: Request):
        """Login with a code sent to the account's phone or email instead of the password;
        the device is bound like a password login."""
        kind, account = account_of(body.account)
        take_code(account, "login", body.code)
        user = store.get_user_by_account(kind, account)
        if user is None or user["status"] == "disabled":
            raise HTTPException(400, {"code": "code_invalid"})
        login_failures.pop(account, None)
        return bind_and_issue(user, body.device_id, body.device_name, body.platform, request,
                              {"via": "code"})

    def login_key_hash(user, device_id, key):
        # token_version is in it: a password reset ends every login key
        message = "login-key|%d|%s|%d|%s" % (user["id"], device_id, user["token_version"], key)
        return hmac.new(settings.secret.encode(), message.encode(), hashlib.sha256).hexdigest()

    @app.put("/api/login-key", response_model=schemas.LoginKey)
    def create_login_key(request: Request, session=Depends(current_session)):
        """A new login key for this device (fingerprint login in the app); it replaces the
        previous one. A password reset, unbinding the device or DELETE ends it."""
        user, device_id = session
        if device_id.startswith("key:"):
            raise HTTPException(403, "an API key has no device")
        key = secrets.token_urlsafe(32)
        store.set_login_key(user["id"], device_id, login_key_hash(user, device_id, key))
        store.audit("user", user["id"], "login_key_set", {"device_id": device_id},
                    client_ip(request))
        return schemas.LoginKey(login_key=key)

    @app.delete("/api/login-key")
    def delete_login_key(request: Request, session=Depends(current_session)):
        user, device_id = session
        if not device_id.startswith("key:") and store.set_login_key(user["id"], device_id, ""):
            store.audit("user", user["id"], "login_key_removed", {"device_id": device_id},
                        client_ip(request))
        return {"ok": True}

    @app.post("/api/login/key", response_model=schemas.LoginResponse)
    def login_with_key(body: schemas.KeyLogin, request: Request):
        """Login with this device's login key instead of the password; only on the device
        it was made on, while that device is bound."""
        kind, account = account_of(body.account)
        failures = login_attempts(account)
        user = store.get_user_by_account(kind, account)
        device = store.get_device(user["id"], body.device_id) if user is not None else None
        if (user is None or user["status"] == "disabled" or device is None
                or not device["login_key_hash"]
                or not hmac.compare_digest(device["login_key_hash"],
                                           login_key_hash(user, body.device_id, body.login_key))):
            failures.append(time.time())
            if user is not None:
                store.audit("user", user["id"], "login_failed",
                            {"device_id": body.device_id, "via": "key"}, client_ip(request))
            raise HTTPException(401, {"code": "login_key_invalid"})
        failures.clear()
        return bind_and_issue(user, body.device_id, body.device_name, body.platform, request,
                              {"via": "key"})

    @app.post("/api/password/reset")
    def reset_password(body: schemas.PasswordReset, request: Request):
        """A new password after a code; logs the account out everywhere."""
        kind, account = account_of(body.account)
        take_code(account, "reset", body.code)
        user = store.get_user_by_account(kind, account)
        if user is None or user["status"] == "disabled":
            raise HTTPException(400, {"code": "code_invalid"})
        store.update_user(user["id"], {"password_hash": security.hash_password(body.password)},
                          client_ip(request), action="password_reset", actor="user")
        login_failures.pop(account, None)
        save_snapshot()
        return {"ok": True}

    # ---- mobile app: signals ----
    @app.get("/api/me", response_model=schemas.MemberOut)
    def me(user=Depends(current_user)):
        return member_out(user)

    @app.get("/api/signals", response_model=list[schemas.SignalOut])
    def signals(since_id: int = Query(default=0, ge=0),
                limit: int = Query(default=100, ge=1, le=500), user=Depends(entitled_user)):
        return [signal_out(signal) for signal in store.list_signals(since_id, limit)]

    @app.get("/api/watch", response_model=list[schemas.SignalOut])
    def watch(user=Depends(entitled_user)):
        return [signal_out(signal) for signal in store.active_watch(now_iso())]

    @app.get("/api/positions", response_model=list[schemas.PositionOut])
    def positions(user=Depends(entitled_user)):
        return [schemas.PositionOut(**vars(position))
                for position in replay(store.trade_signals()).values()]

    @app.post("/api/signals/{signal_id}/ack")
    def ack(signal_id: int, user=Depends(entitled_user)):
        if store.get_signal(signal_id) is None:
            raise HTTPException(404, "signal not found")
        store.ack_signal(signal_id, user["id"])
        return {"ok": True}

    @app.post("/api/devices", response_model=schemas.DeviceRegistered)
    def register_push(body: schemas.DeviceRegistration, session=Depends(current_session)):
        user, device_id = session
        store.set_push_registration(user["id"], device_id, body.registration_id)
        return schemas.DeviceRegistered(push_alias=alias_for(user["id"]))

    @app.websocket("/ws")
    async def live(websocket: WebSocket, token: str = ""):
        session = session_from_token(token)
        if session is None:
            await websocket.close(code=4401)
            return
        user = session[0]
        await websocket.accept()
        if not is_entitled(user):
            await websocket.send_json({"type": "denied", "status": user["status"],
                                       "paid_until": user["paid_until"]})
            await websocket.close(code=4403)
            return
        hub.connect(user["id"], websocket)
        try:
            await websocket.send_json({"type": "hello", "latest_id": store.latest_signal_id()})
            while True:
                if await websocket.receive_text() == "ping":
                    await websocket.send_json({"type": "pong"})
        except WebSocketDisconnect:
            pass
        finally:
            hub.disconnect(user["id"], websocket)

    @app.get("/api/quotes", response_model=list[schemas.QuoteOut])
    async def user_quotes(user=Depends(entitled_user)):
        codes = sorted({signal["code"] for signal in store.active_watch(now_iso())}
                       | set(replay(store.trade_signals())))
        return [quote_out(quote) for quote in (await market.quotes(codes)).values()]

    async def announce(message, background, title, body, signal_id, kind, ttl_seconds):
        user_ids = entitled_user_ids()
        delivered = await hub.broadcast(user_ids, message)
        background.add_task(push.notify, user_ids, title, body,
                            {"signal_id": signal_id, "type": kind}, ttl_seconds)
        logger.info("%s %s delivered live to %d of %d entitled users", kind, signal_id,
                    delivered, len(user_ids))

    # ---- admin: users, payments, devices ----
    @app.get("/admin/overview", dependencies=[Depends(admin)])
    def overview():
        users = store.list_users()
        tiers = {tier: sum(1 for user in users if user["tier"] == tier) for tier in TIERS}
        return {"revision": store.revision(), "users": len(users),
                "entitled_users": sum(1 for user in users if is_entitled(user)),
                "tiers": tiers, "connected_users": len(hub.connected_users()),
                "latest_signal_id": store.latest_signal_id(), "push_enabled": push.enabled,
                "registration": {channel: settings.registration and channel in senders
                                 for channel in ("email", "sms")},
                "backup": backup.status() if backup is not None else None}

    @app.get("/admin/users", response_model=list[schemas.UserOut], dependencies=[Depends(admin)])
    def list_users():
        return [user_out(user) for user in store.list_users()]

    @app.post("/admin/users", response_model=schemas.UserMutation, dependencies=[Depends(admin)])
    def create_user(body: schemas.UserCreate, request: Request):
        require_partner(body.referred_by)
        rule = TIERS[body.tier]
        start = body.start_on or today()
        paid_until = initial_paid_until(body.tier, start, body.months, body.paid_until)
        months = (None if paid_until is None or body.paid_until is not None
                  else body.months or rule.default_months)
        fields = {
            "phone": body.phone, "email": body.email, "name": body.name,
            "password_hash": security.hash_password(body.password), "tier": body.tier,
            "status": body.status, "paid_until": paid_until.isoformat() if paid_until else None,
            "address": body.address, "note": body.note, "referred_by": body.referred_by,
            "device_limit": rule.device_limit if body.device_limit is None else body.device_limit,
        }
        payment = {"kind": payment_kind(body.tier), "amount": body.amount, "months": months,
                   "paid_on": start.isoformat(), "note": "opened"}
        try:
            user, revision = store.create_user(fields, payment, client_ip(request))
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        save_snapshot()
        return schemas.UserMutation(revision=revision, user=user_out(user))

    @app.patch("/admin/users/{user_id}", response_model=schemas.UserMutation,
               dependencies=[Depends(admin)])
    def update_user(user_id: int, body: schemas.UserUpdate, request: Request):
        current = require_user(user_id)
        fields = body.model_dump(exclude_unset=True)
        if "password" in fields:
            fields["password_hash"] = security.hash_password(fields.pop("password"))
        if fields.get("referred_by") is not None:
            require_partner(fields["referred_by"])
        if not fields.get("phone", current["phone"]) and not fields.get("email", current["email"]):
            raise HTTPException(422, "a member needs a phone number or an email address")
        tier = fields.get("tier", current["tier"])
        if TIERS[tier].lifetime:
            fields["paid_until"] = None
        elif "paid_until" in fields and fields["paid_until"] is None:
            raise HTTPException(422, "%s members need a paid_until date" % tier)
        elif current["paid_until"] is None and "paid_until" not in fields:
            raise HTTPException(422, "leaving %s needs a paid_until date" % current["tier"])
        if ("tier" in fields and "device_limit" not in fields
                and TIERS[tier].reseller != TIERS[current["tier"]].reseller):
            fields["device_limit"] = TIERS[tier].device_limit
        for key in ("paid_until", "onboarded_on"):
            if isinstance(fields.get(key), date):
                fields[key] = fields[key].isoformat()
        try:
            user, revision = store.update_user(user_id, fields, client_ip(request))
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        if "device_limit" in fields and store.trim_devices(user_id, user["device_limit"],
                                                           client_ip(request)):
            revision = store.revision()
        save_snapshot()
        return schemas.UserMutation(revision=revision, user=user_out(user))

    @app.post("/admin/users/{user_id}/renew", response_model=schemas.UserMutation,
              dependencies=[Depends(admin)])
    def renew(user_id: int, body: schemas.RenewRequest, request: Request):
        user = require_user(user_id)
        current = date.fromisoformat(user["paid_until"]) if user["paid_until"] else None
        try:
            paid_until = renewed_paid_until(user["tier"], current, today(), body.months)
        except TermError as exc:
            raise HTTPException(422, str(exc))
        payment = {"kind": "renewal", "amount": body.amount, "months": body.months,
                   "paid_on": (body.paid_on or today()).isoformat(), "note": body.note}
        user, revision = store.update_user(user_id, {"paid_until": paid_until.isoformat()},
                                           client_ip(request), payment=payment,
                                           action="user_renewed")
        save_snapshot()
        return schemas.UserMutation(revision=revision, user=user_out(user))

    @app.get("/admin/users/{user_id}/devices", response_model=list[schemas.DeviceOut],
             dependencies=[Depends(admin)])
    def user_devices(user_id: int):
        require_user(user_id)
        return [schemas.DeviceOut(**dict(row, push_registered=bool(row["registration_id"])))
                for row in store.devices(user_id)]

    @app.delete("/admin/users/{user_id}/devices", response_model=schemas.Mutation,
                dependencies=[Depends(admin)])
    def unbind_devices(user_id: int, request: Request, device_id: Optional[str] = None):
        require_user(user_id)
        try:
            revision = store.unbind_device(user_id, device_id, client_ip(request))
        except NotFound:
            raise HTTPException(404, "no such device")
        save_snapshot()
        return schemas.Mutation(revision=revision)

    @app.get("/admin/payments", response_model=list[schemas.PaymentOut],
             dependencies=[Depends(admin)])
    def payments(user_id: Optional[int] = None):
        return [schemas.PaymentOut(**row) for row in store.list_payments(user_id)]

    @app.get("/admin/audit", response_model=list[schemas.AuditOut], dependencies=[Depends(admin)])
    def audit(user_id: Optional[int] = None, limit: int = Query(default=200, ge=1, le=2000)):
        return [audit_out(row) for row in store.list_audit(user_id, limit)]

    # ---- admin: API keys ----
    @app.get("/admin/keys", response_model=list[schemas.ApiKeyOut], dependencies=[Depends(admin)])
    def api_keys():
        return [key_out(key) for key in store.list_api_keys()]

    @app.post("/admin/keys", response_model=schemas.ApiKeyCreated, dependencies=[Depends(admin)])
    def create_api_key(body: schemas.ApiKeyCreate, request: Request):
        if body.scope == "member" and not TIERS[require_user(body.user_id)["tier"]].reseller:
            raise HTTPException(422, "member keys are for resellers")
        raw = "%s%s_%s" % (API_KEY_PREFIX, KEY_LETTERS[body.scope], secrets.token_urlsafe(32))
        key, revision = store.create_api_key({"name": body.name, "scope": body.scope,
                                              "user_id": body.user_id, "key_hash": hash_key(raw),
                                              "prefix": raw[:10]}, client_ip(request))
        save_snapshot()
        return schemas.ApiKeyCreated(revision=revision, key=raw, api_key=key_out(key))

    @app.delete("/admin/keys/{key_id}", response_model=schemas.ApiKeyMutation,
                dependencies=[Depends(admin)])
    def revoke_api_key(key_id: int, request: Request):
        try:
            key, revision = store.revoke_api_key(key_id, client_ip(request))
        except NotFound:
            raise HTTPException(404, "api key not found")
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        save_snapshot()
        return schemas.ApiKeyMutation(revision=revision, api_key=key_out(key))

    # ---- admin: partners ----
    @app.get("/admin/partners", response_model=list[schemas.PartnerOut],
             dependencies=[Depends(admin)])
    def partners():
        return [schemas.PartnerOut(**row) for row in store.list_partners()]

    @app.post("/admin/partners", response_model=schemas.PartnerMutation,
              dependencies=[Depends(admin)])
    def create_partner(body: schemas.PartnerCreate, request: Request):
        if body.kind == "customer":
            if body.user_id is None:
                raise HTTPException(422, "a customer partner must be an existing user")
            require_user(body.user_id)
        partner, revision = store.create_partner(body.model_dump(), client_ip(request))
        save_snapshot()
        return schemas.PartnerMutation(revision=revision, partner=partner)

    @app.patch("/admin/partners/{partner_id}", response_model=schemas.PartnerMutation,
               dependencies=[Depends(admin)])
    def update_partner(partner_id: int, body: schemas.PartnerUpdate, request: Request):
        try:
            partner, revision = store.update_partner(partner_id, body.model_dump(exclude_unset=True),
                                                     client_ip(request))
        except NotFound:
            raise HTTPException(404, "partner not found")
        save_snapshot()
        return schemas.PartnerMutation(revision=revision, partner=partner)

    @app.get("/admin/partners/{partner_id}/report", response_model=schemas.PartnerReport,
             dependencies=[Depends(admin)])
    def partner_report(partner_id: int, start: Optional[date] = None, end: Optional[date] = None):
        partner = store.get_partner(partner_id)
        if partner is None:
            raise HTTPException(404, "partner not found")
        users = [user for user in store.list_users() if user["referred_by"] == partner_id]
        ids = {user["id"] for user in users}
        paid = [row for row in store.list_payments() if row["user_id"] in ids
                and (start is None or row["paid_on"] >= start.isoformat())
                and (end is None or row["paid_on"] <= end.isoformat())]
        revenue = round(sum(row["amount"] for row in paid), 2)
        return schemas.PartnerReport(
            partner=partner, users=[user_out(user) for user in users],
            payments=[schemas.PaymentOut(**row) for row in paid], revenue=revenue,
            commission=round(revenue * partner["commission_pct"] / 100, 2))

    # ---- admin and publishers: market data ----
    @app.get("/admin/stocks", response_model=list[schemas.StockOut],
             dependencies=[Depends(publisher)])
    async def search_stocks(q: str = Query(min_length=1, max_length=20),
                            limit: int = Query(default=10, ge=1, le=30)):
        hits = await market.search(q, limit)
        quotes = await market.quotes([hit.code for hit in hits])
        return [schemas.StockOut(code=hit.code, name=hit.name, pinyin=hit.pinyin, kind=hit.kind,
                                 price=quotes[hit.code].price if hit.code in quotes else None,
                                 change_pct=(quotes[hit.code].change_pct
                                             if hit.code in quotes else None))
                for hit in hits]

    @app.get("/admin/quotes", response_model=list[schemas.QuoteOut],
             dependencies=[Depends(publisher)])
    async def admin_quotes(codes: str = Query(min_length=1, max_length=2000)):
        try:
            wanted = [normalize_code(code) for code in codes.split(",") if code.strip()]
        except CodeError as exc:
            raise HTTPException(422, str(exc))
        if len(wanted) > MAX_QUOTE_CODES:
            raise HTTPException(422, "at most %d codes per request" % MAX_QUOTE_CODES)
        return [quote_out(quote) for quote in (await market.quotes(wanted)).values()]

    # ---- admin and publishers: signals ----
    @app.get("/admin/signals", response_model=list[schemas.SignalOut],
             dependencies=[Depends(publisher)])
    def admin_signals(limit: int = Query(default=200, ge=1, le=1000)):
        return [signal_out(signal) for signal in store.list_signals(0, limit)]

    @app.get("/admin/positions", response_model=list[schemas.PositionOut],
             dependencies=[Depends(publisher)])
    def admin_positions():
        return [schemas.PositionOut(**vars(position))
                for position in replay(store.trade_signals()).values()]

    @app.post("/admin/signals", response_model=schemas.SignalMutation)
    async def publish(body: schemas.SignalCreate, background: BackgroundTasks, request: Request,
                      actor: str = Depends(publisher)):
        existing = store.find_signal_by_client_id(body.client_id)
        if existing is not None:
            return schemas.SignalMutation(revision=store.revision(), signal=signal_out(existing),
                                          created=False)
        row = body.model_dump()
        history = store.signals_for_code(body.code)
        if row["price_ref"] is None or not row["name"]:
            quote = await market.quote(body.code)
            if row["price_ref"] is None:
                if quote is None:
                    raise HTTPException(422, "no real-time quote for %s: enter the price"
                                        % body.code)
                row["price_ref"] = quote.price
            if not row["name"]:
                held = replay(history).get(body.code)
                row["name"] = held.name if held and held.name else (quote.name if quote else "")
        now = clock()
        try:
            row.update(check_new_signal(history, row, now, day_of))
        except PositionError as exc:
            raise HTTPException(409, str(exc))
        row["created_at"] = now.astimezone(timezone.utc).isoformat(timespec="seconds")
        (signal,), revision = store.add_signals(
            [row], client_ip(request), now_iso=row["created_at"],
            convert_watch_code=body.code if body.action in ("follow", "add") else None,
            actor=actor)
        save_snapshot()
        out = signal_out(signal)
        title, text = messages.signal_text(signal, tz)
        await announce({"type": "signal", "signal": out.model_dump(mode="json")}, background,
                       title, text, signal["id"],
                       "exit" if body.action in ("reduce", "clear") else "trade",
                       settings.push_ttl_trade_seconds)
        return schemas.SignalMutation(revision=revision, signal=out)

    @app.post("/admin/watch", response_model=schemas.SignalsMutation)
    async def publish_watch(body: schemas.WatchCreate, background: BackgroundTasks,
                            request: Request, actor: str = Depends(publisher)):
        first_id = "%s:0" % body.client_id if body.client_id else None
        existing = store.find_signal_by_client_id(first_id)
        if existing is not None:
            batch = [signal for signal in store.list_signals(0, 1000)
                     if signal["batch_id"] == existing["batch_id"]]
            return schemas.SignalsMutation(revision=store.revision(), created=False,
                                           signals=[signal_out(s) for s in sorted(
                                               batch, key=lambda s: s["id"])])
        expires = datetime.combine(today() + timedelta(days=body.days), dtime(15, 0), tz)
        batch_id = uuid.uuid4().hex[:12]
        quotes = await market.quotes([item.code for item in body.items
                                      if item.price_ref is None or not item.name])
        created_at = now_iso()
        rows = [{"action": "watch", "code": item.code,
                 "name": item.name or (quotes[item.code].name if item.code in quotes else ""),
                 "created_at": created_at, "position_pct": 0.0,
                 "price_ref": item.price_ref or (quotes[item.code].price
                                                 if item.code in quotes else None),
                 "note": item.note or body.note, "strategy": body.strategy,
                 "client_id": "%s:%d" % (body.client_id, i) if body.client_id else None,
                 "expires_at": expires.astimezone(timezone.utc).isoformat(timespec="seconds"),
                 "batch_id": batch_id}
                for i, item in enumerate(body.items)]
        signals, revision = store.add_signals(rows, client_ip(request), now_iso=created_at,
                                              actor=actor)
        save_snapshot()
        outs = [signal_out(signal) for signal in signals]
        title, text = messages.watch_text(signals, body.days, tz)
        until_expiry = (expires - clock()).total_seconds()
        await announce({"type": "signals", "signals": [o.model_dump(mode="json") for o in outs]},
                       background, title, text, signals[0]["id"], "watch",
                       min(until_expiry, WATCH_PUSH_TTL_CAP))
        return schemas.SignalsMutation(revision=revision, signals=outs)

    @app.post("/admin/signals/{signal_id}/retract", response_model=schemas.SignalMutation)
    async def retract(signal_id: int, body: schemas.RetractRequest, background: BackgroundTasks,
                      request: Request, actor: str = Depends(publisher)):
        try:
            signal, revision = store.retract_signal(signal_id, body.reason, client_ip(request),
                                                    actor=actor)
        except NotFound:
            raise HTTPException(404, "signal not found")
        save_snapshot()
        out = signal_out(signal)
        title, text = messages.retract_text(signal, tz)
        await announce({"type": "retract", "signal": out.model_dump(mode="json")}, background,
                       title, text, signal["id"], "retract", settings.push_ttl_trade_seconds)
        return schemas.SignalMutation(revision=revision, signal=out, created=False)

    @app.get("/admin/signals/{signal_id}/acks", response_model=schemas.AckStats,
             dependencies=[Depends(publisher)])
    def acks(signal_id: int):
        if store.get_signal(signal_id) is None:
            raise HTTPException(404, "signal not found")
        acked = store.acked_users(signal_id)
        return schemas.AckStats(signal_id=signal_id, entitled_users=len(entitled_user_ids()),
                                acked_users=len(acked), acked=acked)

    # ---- admin: backup ----
    @app.get("/admin/snapshot", response_model=schemas.Snapshot, dependencies=[Depends(admin)])
    def snapshot():
        return store.export_snapshot()

    @app.post("/admin/restore", response_model=schemas.Mutation, dependencies=[Depends(admin)])
    def restore(body: schemas.RestoreRequest, request: Request):
        try:
            revision = store.import_snapshot(body.snapshot.model_dump(mode="json"),
                                             force=body.force, ip=client_ip(request))
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        save_snapshot()
        logger.warning("restored snapshot revision %s (%d users, %d signals)", revision,
                       len(body.snapshot.users), len(body.snapshot.signals))
        return schemas.Mutation(revision=revision)

    return app
