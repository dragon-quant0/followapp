"""HTTP + WebSocket API: the composition root. Each feature has its own route
module in followapp/server/routes/; they share the Context (settings, store,
services, conversions) and the Auth dependencies, nothing else.

/api/*   used by the mobile app (user token, bound to the member's devices) and
         by resellers' own systems with a member API key
/ws      live signal stream for both (token or member key as ?token=)
/admin/* used by the admin console (admin token, or the session of the console
         the server itself serves at /console/) and by the quant system
         (publish API key: tickets only); every write returns the new data
         revision so the console can mirror a snapshot

Prices and names left out of a published signal are filled from the
real-time quote; /api/quotes only quotes what is in the watch pool, held or
picked by the member.
"""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI

import followapp
from followapp.server.aliyun import Aliyun
from followapp.server.auth import build_auth
from followapp.server.console import ConsoleSessions
from followapp.server.context import Context
from followapp.server.hub import SignalHub
from followapp.server.market import MarketData
from followapp.server.push import JPushClient
from followapp.server.routes import (accounts, admin_backup, admin_bands, admin_billing,
                                     admin_blocklist, admin_events, admin_keys, admin_partners, admin_reports,
                                     admin_test, admin_users, applications, charts, console,
                                     picks, plans, publish, shares, signals, statements,
                                     strategies, web_push)
from followapp.server.statement_job import StatementJob
from followapp.server.store import Store
from followapp.server.tencentcloud import TencentCloud
from followapp.server.verify import AliyunSmsSender, SesSender, SmsSender, TestDeploymentSender
from followapp.server.webpush import Vapid, WebPushClient

# Subjects of the verification mails: Chinese, the customers read them.
MAIL_SUBJECTS = {"register": "跟仓助手注册验证码", "reset": "跟仓助手重置密码验证码",
                 "login": "跟仓助手登录验证码"}
ROUTES = (accounts, applications, signals, charts, picks, statements, web_push, plans, admin_users,
          admin_blocklist, admin_bands, admin_billing, admin_events, admin_reports, admin_keys, admin_partners, publish, strategies,
          admin_backup, shares, console)


def build_senders(settings, cloud):
    """Channel -> sender for the verification codes; FOLLOWAPP_LOG_CODES (test deployments)
    logs the codes for the reserved test domains and sends the others."""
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
    if settings.log_codes:
        return {channel: TestDeploymentSender(channel, senders.get(channel)) for channel in ("email", "sms")}
    return senders


def create_app(settings, store=None, push=None, clock=None, market=None, cloud=None,
               backup=None, senders=None, web_push=None):
    settings.validate()
    store = store or Store(settings.db_path, settings.data_key_bytes)
    push = push or JPushClient(settings.jpush_app_key, settings.jpush_master_secret,
                               settings.jpush_apns_production)
    market = market or MarketData(enabled=settings.quotes_enabled,
                                  quote_ttl=settings.quote_ttl_seconds)
    cloud = cloud or TencentCloud(settings.tencent_secret_id, settings.tencent_secret_key)
    senders = build_senders(settings, cloud) if senders is None else senders
    clock = clock or (lambda: datetime.now(timezone.utc))
    web_push = web_push or WebPushClient(Vapid(settings.vapid_key, settings.vapid_subject)
                                         if settings.vapid_key else None)
    ctx = Context(settings, store, push, market, senders, SignalHub(), clock, backup, None, web_push)
    ctx.statements = StatementJob(store, market, ctx.tz, clock)
    ctx.console = ConsoleSessions(ctx)
    auth = build_auth(ctx)
    if getattr(store, "migrated", False):
        # the snapshot on disk (and the next backup) in the migrated form
        ctx.save_snapshot()

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(ctx.statements.loop())
        try:
            yield
        finally:
            task.cancel()

    app = FastAPI(title="followapp", version=followapp.__version__, lifespan=lifespan)
    app.state.store = store
    app.state.hub = ctx.hub
    app.state.ctx = ctx
    for module in ROUTES + ((admin_test,) if settings.log_codes else ()):
        app.include_router(module.router(ctx, auth))

    @app.get("/health")
    def health():
        return {"status": "ok", "revision": store.revision(),
                "latest_signal_id": store.latest_signal_id()}

    return app
