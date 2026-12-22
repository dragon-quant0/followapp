"""Accounts in the app: registration and the verification codes, the logins
(password, code, the device's login key), password reset, the member's own
record, a request to move to another capital band, and the device's push
registration."""

import hashlib
import hmac
import math
import secrets
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request

from followapp import schemas
from followapp.accounts import is_mainland_mobile
from followapp.bands import DEFAULT_BAND
from followapp.server import security
from followapp.server.context import APPROVAL_DAYS, CHANNELS, TRIM_KEYS, client_ip, logger, trim
from followapp.server.fields import mask
from followapp.server.push import alias_for
from followapp.server.store import Conflict
from followapp.server.verify import SendError, code_hash

MAX_CODE_ATTEMPTS = 5
# failed password logins from one address within FOLLOWAPP_LOGIN_LOCK_MINUTES, any accounts
LOGIN_IP_FAILURES = 30


def router(ctx, auth):
    api = APIRouter()
    store, settings, senders = ctx.store, ctx.settings, ctx.senders

    @api.get("/api/config", response_model=schemas.AppConfig)
    def app_config():
        runtime = ctx.runtime()
        return schemas.AppConfig(register_email=settings.registration and "email" in senders,
                                 register_sms=settings.registration and "sms" in senders,
                                 login_email="email" in senders, login_sms="sms" in senders,
                                 trial_days=runtime["trial_days"], contact=runtime["contact"],
                                 trial_approval=settings.trial_approval,
                                 vapid_public_key=ctx.web_push.vapid.public_key
                                 if ctx.web_push.enabled else "",
                                 bands=[schemas.BandOption(key=band["key"], label=band["label"])
                                        for band in store.list_bands() if band["enabled"]])

    def login_attempts(account):
        """The recent failed logins of account; 429 once there are too many."""
        now = time.time()
        if len(ctx.login_failures) > TRIM_KEYS:
            trim(ctx.login_failures, now - settings.login_lock_minutes * 60)
        failures = ctx.login_failures[account]
        while failures and now - failures[0] > settings.login_lock_minutes * 60:
            failures.popleft()
        if len(failures) >= settings.login_max_failures:
            raise HTTPException(429, "too many failed logins, try again later")
        return failures

    def check_password(account, password, device_id, request):
        kind, account = ctx.account_of(account)
        failures = login_attempts(account)
        ip = client_ip(request)
        # many accounts tried from one address: a guess at the common passwords
        if not ctx.within_limit(ctx.login_ips, ip, LOGIN_IP_FAILURES, settings.login_lock_minutes * 60, count=False):
            raise HTTPException(429, "too many failed logins, try again later")
        user = store.get_user_by_account(kind, account)
        # an unknown account takes as long as a known one: the time tells nothing
        stored = user["password_hash"] if user is not None and user["password_hash"] else security.UNKNOWN_HASH
        if not security.verify_password(password, stored) or user is None or user["status"] == "disabled":
            failures.append(time.time())
            ctx.within_limit(ctx.login_ips, ip, LOGIN_IP_FAILURES, settings.login_lock_minutes * 60)
            if user is not None:
                store.audit("user", user["id"], "login_failed", {"device_id": device_id},
                            client_ip(request))
            raise HTTPException(401, "wrong account or password")
        failures.clear()
        return user

    def bind_and_issue(user, device_id, device_name, platform, request, detail=None):
        session = store.bind_device(user["id"], device_id, device_name, platform,
                                    user["device_limit"], client_ip(request),
                                    ctx.runtime()["device_swaps_per_month"])
        if session is None:
            raise HTTPException(409, {"code": "device_limit",
                                      "message": "no device change left this month"})
        store.audit("user", user["id"], "login", dict(detail or {}, device_id=device_id),
                    client_ip(request))
        token = security.issue_token(settings.secret, user["id"], user["token_version"],
                                     device_id, session)
        return schemas.LoginResponse(token=token, user=ctx.member_out(user, device_id))

    @api.post("/api/login", response_model=schemas.LoginResponse)
    def login(body: schemas.LoginRequest, request: Request):
        user = check_password(body.account, body.password, body.device_id, request)
        return bind_and_issue(user, body.device_id, body.device_name, body.platform, request)

    @api.post("/api/codes", response_model=schemas.CodeSent, status_code=202)
    def send_code(body: schemas.CodeRequest, request: Request):
        """A verification code for registration, a password reset or a login. A reset
        for an unknown account answers the same but sends nothing; a login code needs an
        account (registration tells whether one exists anyway)."""
        kind, account = ctx.account_of(body.account)
        channel = CHANNELS[kind]
        sender = senders.get(channel)
        if sender is None:
            raise HTTPException(403, {"code": "channel_disabled", "channel": channel})
        # counted before an answer tells whether the account exists
        if not ctx.within_limit(ctx.code_ips, client_ip(request), settings.code_ip_hourly_limit,
                                3600):
            raise HTTPException(429, {"code": "too_many_codes"})
        user = store.get_user_by_account(kind, account)
        deliver = True
        if body.purpose == "register":
            if not settings.registration:
                raise HTTPException(403, {"code": "registration_disabled"})
            if kind == "phone" and not is_mainland_mobile(account):
                raise HTTPException(422, {"code": "account_invalid",
                                          "message": "a mainland China mobile number"})
            if store.blocked(kind, account):
                raise HTTPException(403, {"code": "blocked"})
            if user is not None and not claimable(user):
                raise HTTPException(409, {"code": "account_exists"})
            if user is None:
                require_approval(kind, account)
        elif body.purpose == "login":
            if user is None or user["status"] == "disabled":
                raise HTTPException(404, {"code": "account_not_found"})
        else:
            deliver = user is not None and user["status"] != "disabled"
        now = ctx.clock()
        row = store.get_code(account, body.purpose)
        if row is not None:
            waited = (now - datetime.fromisoformat(row["sent_at"])).total_seconds()
            if waited < settings.code_resend_seconds:
                raise HTTPException(429, {"code": "too_soon", "retry_after":
                                          math.ceil(settings.code_resend_seconds - waited)})
        day = ctx.today().isoformat()
        sent_today = row["sent_today"] + 1 if row is not None and row["day"] == day else 1
        if sent_today > settings.code_daily_limit:
            raise HTTPException(429, {"code": "daily_limit"})
        if deliver and not store.count_code(day, channel, settings.code_cap(channel)):
            logger.warning("%s codes: the day's cap of %d is reached", channel, settings.code_cap(channel))
            raise HTTPException(429, {"code": "codes_exhausted"})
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
                logger.warning("%s code for %s not sent: %s", channel, mask(kind, account), exc)
                raise HTTPException(502, {"code": "send_failed"})
            if user is not None:
                store.audit("user", user["id"], "code_sent",
                            {"purpose": body.purpose, "channel": channel}, client_ip(request))
        return schemas.CodeSent(channel=channel, expires_in=settings.code_ttl_minutes * 60,
                                resend_after=settings.code_resend_seconds)

    def claimable(user):
        """An account the admin opened without a password: its member registers to set one."""
        return not user["password_hash"] and user["status"] != "disabled"

    def require_approval(kind, account):
        """With trial_approval, a registration (and its code: no SMS goes to an account nobody
        approved) needs the account's approved application (routes/applications.py)."""
        if not settings.trial_approval:
            return
        application = store.application_for(kind, account)
        status = application["status"] if application else "none"
        if status != "approved":
            raise HTTPException(403, {"code": {"none": "application_needed", "pending": "application_pending",
                                               "rejected": "application_rejected"}.get(status, "application_needed")})

    def take_code(account, purpose, code):
        result = store.take_code(account, purpose, code_hash(settings.secret, account, purpose,
                                                             code), ctx.now_iso(), MAX_CODE_ATTEMPTS)
        if result != "ok":
            raise HTTPException(400, {"code": "code_%s" % result})

    @api.post("/api/register", response_model=schemas.LoginResponse)
    def register(body: schemas.RegisterRequest, request: Request):
        """A new account in the app: a trial of trial_days, bound to this device; each
        device gets one trial. An account the admin opened without a password gets the
        password instead (its membership as the admin set it, no trial)."""
        if not settings.registration:
            raise HTTPException(403, {"code": "registration_disabled"})
        kind, account = ctx.account_of(body.account)
        if CHANNELS[kind] not in senders:
            raise HTTPException(403, {"code": "channel_disabled", "channel": CHANNELS[kind]})
        # only registrations that went through count: people behind one office address
        # register one after another and mistype codes
        if not ctx.within_limit(ctx.register_ips, client_ip(request),
                                settings.register_ip_daily_limit, 86400, count=False):
            raise HTTPException(429, {"code": "too_many_registrations"})
        user = store.get_user_by_account(kind, account)
        if (user is None or not claimable(user)) and store.trial_used(body.device_id):
            raise HTTPException(409, {"code": "trial_used"})
        # without the approval a new member chooses its band here: checked before the code is spent
        band = None
        if user is None and not settings.trial_approval:
            if not body.band:
                raise HTTPException(422, {"code": "band_invalid", "band": ""})
            band = ctx.require_band(body.band, new_member=True)["key"]
            ctx.require_seat(band)
        # an approval holds its seat APPROVAL_DAYS; later the band needs one free again
        application = store.application_for(kind, account) if user is None and settings.trial_approval else None
        if application and application["status"] == "approved" and (application["decided_at"] or "") < (
                ctx.clock() - timedelta(days=APPROVAL_DAYS)).astimezone(timezone.utc).isoformat(timespec="seconds"):
            ctx.require_seat(application["band"] or DEFAULT_BAND)
        # the code before account_exists: an account that is not claimable never gets a
        # registration code
        take_code(account, "register", body.code)
        if store.blocked(kind, account):
            raise HTTPException(403, {"code": "blocked"})
        if user is not None:
            if not claimable(user):
                raise HTTPException(409, {"code": "account_exists"})
            fields = {"password_hash": security.hash_password(body.password)}
            if body.name and not user["name"]:
                fields["name"] = body.name
            user, _ = store.update_user(user["id"], fields, client_ip(request),
                                        action="password_set", actor="user")
            ctx.login_failures.pop(account, None)
            ctx.within_limit(ctx.register_ips, client_ip(request), settings.register_ip_daily_limit, 86400)
            ctx.save_snapshot()
            return bind_and_issue(user, body.device_id, body.device_name, body.platform, request,
                                  {"via": "register"})
        require_approval(kind, account)
        # the band the applicant chose and the admin confirmed (its seat taken then)
        if settings.trial_approval:
            band = store.application_for(kind, account)["band"] or DEFAULT_BAND
        fields = {kind: account, "name": body.name,
                  "password_hash": security.hash_password(body.password), "tier": "trial",
                  "status": "active",
                  "paid_until": (ctx.today() + timedelta(days=ctx.runtime()["trial_days"])).isoformat(),
                  "device_limit": store.get_plan("trial")["device_limit"], "registered_via": "app",
                  "band": band}
        try:
            user, _ = store.create_user(fields, ip=client_ip(request), actor="user",
                                        trial_device=body.device_id)
        except Conflict as exc:
            code = "trial_used" if str(exc) == "trial_used" else "account_exists"
            raise HTTPException(409, {"code": code})
        ctx.within_limit(ctx.register_ips, client_ip(request), settings.register_ip_daily_limit, 86400)
        if settings.trial_approval:
            store.application_registered(kind, account)
        ctx.save_snapshot()
        return bind_and_issue(user, body.device_id, body.device_name, body.platform, request,
                              {"via": "register"})

    @api.post("/api/login/code", response_model=schemas.LoginResponse)
    def login_with_code(body: schemas.CodeLogin, request: Request):
        """Login with a code sent to the account's phone or email instead of the password;
        the device is bound like a password login."""
        kind, account = ctx.account_of(body.account)
        take_code(account, "login", body.code)
        user = store.get_user_by_account(kind, account)
        if user is None or user["status"] == "disabled":
            raise HTTPException(400, {"code": "code_invalid"})
        ctx.login_failures.pop(account, None)
        return bind_and_issue(user, body.device_id, body.device_name, body.platform, request,
                              {"via": "code"})

    def login_key_hash(user, device_id, key):
        # token_version is in it: a password reset ends every login key
        message = "login-key|%d|%s|%d|%s" % (user["id"], device_id, user["token_version"], key)
        return hmac.new(settings.secret.encode(), message.encode(), hashlib.sha256).hexdigest()

    @api.put("/api/login-key", response_model=schemas.LoginKey)
    def create_login_key(request: Request, session=Depends(auth.current_session)):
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

    @api.delete("/api/login-key")
    def delete_login_key(request: Request, session=Depends(auth.current_session)):
        user, device_id = session
        if not device_id.startswith("key:") and store.set_login_key(user["id"], device_id, ""):
            store.audit("user", user["id"], "login_key_removed", {"device_id": device_id},
                        client_ip(request))
        return {"ok": True}

    @api.post("/api/login/key", response_model=schemas.LoginResponse)
    def login_with_key(body: schemas.KeyLogin, request: Request):
        """Login with this device's login key instead of the password; only on the device
        it was made on, while that device is bound."""
        kind, account = ctx.account_of(body.account)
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

    @api.post("/api/password/reset")
    def reset_password(body: schemas.PasswordReset, request: Request):
        """A new password after a code; logs the account out everywhere."""
        kind, account = ctx.account_of(body.account)
        take_code(account, "reset", body.code)
        user = store.get_user_by_account(kind, account)
        if user is None or user["status"] == "disabled":
            raise HTTPException(400, {"code": "code_invalid"})
        store.update_user(user["id"], {"password_hash": security.hash_password(body.password)},
                          client_ip(request), action="password_reset", actor="user")
        ctx.login_failures.pop(account, None)
        ctx.save_snapshot()
        return {"ok": True}

    @api.get("/api/me", response_model=schemas.MemberOut)
    def me(session=Depends(auth.current_session)):
        user, device_id = session
        return ctx.member_out(user, device_id)

    @api.put("/api/band-request", response_model=schemas.MemberOut)
    def request_band(body: schemas.BandRequest, request: Request, session=Depends(auth.current_session)):
        user, device_id = session
        """The member asks to move to another capital band; the admin decides (its own band
        again: the request is withdrawn)."""
        wanted = "" if body.band == user["band"] else ctx.require_band(body.band, new_member=True)["key"]
        if wanted != user["band_request"]:
            user, _ = store.update_user(user["id"], {"band_request": wanted}, client_ip(request),
                                        action="band_requested", actor="user")
            ctx.save_snapshot()
        return ctx.member_out(user, device_id)

    @api.post("/api/devices", response_model=schemas.DeviceRegistered)
    def register_push(body: schemas.DeviceRegistration, session=Depends(auth.current_session)):
        user, device_id = session
        # one phone's registration id is one binding's: a phone that switched accounts without
        # logging out gets the new account's pushes only
        store.set_push_registration(user["id"], device_id, body.registration_id)
        return schemas.DeviceRegistered(push_alias=alias_for(user["id"]))

    @api.post("/api/logout")
    def logout(session=Depends(auth.current_session)):
        """The member logged out on this device: no more pushes to it (JPush, Web Push). The
        binding stays, so logging in on it again changes no device."""
        user, device_id = session
        if not device_id.startswith("key:"):
            store.set_push_registration(user["id"], device_id, "")
            store.set_web_push(user["id"], device_id, None)
        return {"ok": True}

    return api
