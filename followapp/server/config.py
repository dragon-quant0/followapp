"""Server settings, read from environment variables (never from the repo), and on a
server the secrets from systemd's credential (deploy/followapp.service)."""

import base64
import binascii
import os
from dataclasses import dataclass
from typing import Optional

from followapp.server.webpush import Vapid

# the credential with the secrets (LoadCredential=secrets:/etc/followapp.secrets): a file in
# a directory only this service can read, so the secrets are not in its environment, which
# its other processes and children could read
SECRETS_CREDENTIAL = "secrets"


def _flag(env, name, default):
    return env.get(name, "1" if default else "0") == "1"


def read_env_file(path):
    """NAME=value lines; blank lines and # comments skipped, no quoting."""
    values = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                name, value = line.split("=", 1)
                values[name.strip()] = value
    return values


def environment(env=None):
    """The environment with the secrets of systemd's credential over it, when there is one."""
    merged = dict(os.environ if env is None else env)
    directory = merged.get("CREDENTIALS_DIRECTORY")
    if directory:
        path = os.path.join(directory, SECRETS_CREDENTIAL)
        if os.path.isfile(path):
            merged.update(read_env_file(path))
    return merged


@dataclass(frozen=True)
class Settings:
    db_path: str = "followapp.db"
    # HMAC key for user tokens and verification codes; keep it when restoring
    # to a new server so issued tokens stay valid.
    secret: str = ""
    # encrypts the members' contact details in the database (followapp/server/fields.py);
    # 32 bytes in base64. Keep it with the secret: a restore needs the same one.
    data_key: str = ""
    admin_token: str = ""
    # the admin console on the server (/console/): one built-in account, one session at a
    # time; no password, no console
    console_user: str = "admin"
    console_password: str = ""
    console_idle_hours: int = 12
    # the members' address (the app, the API): what a reseller's guide names
    app_url: str = ""
    token_ttl_days: int = 30
    timezone: str = "Asia/Shanghai"
    snapshot_dir: Optional[str] = None
    # the snapshot on disk is written this long after a change, once for every change meanwhile
    # (0: at once, with the change)
    snapshot_delay_seconds: float = 2.0
    jpush_app_key: str = ""
    jpush_master_secret: str = ""
    jpush_apns_production: bool = False
    # Web Push for the web app: the VAPID key (EC P-256, DER in base64) and a contact
    # (mailto: or https:) the push services may reach the sender at
    vapid_key: str = ""
    vapid_subject: str = ""
    # how long JPush keeps a trade / exit notification for a phone that is off;
    # older ones are dropped and the app shows them from the server on open
    push_ttl_trade_seconds: int = 6 * 3600
    quotes_enabled: bool = True
    quote_ttl_seconds: float = 10.0
    login_max_failures: int = 5
    login_lock_minutes: int = 15
    # registration in the app: a trial of trial_days, then the trader (contact) sells a tier;
    # trial_approval: only after the admin approved the account's application
    registration: bool = True
    trial_approval: bool = True
    application_ip_daily_limit: int = 20
    trial_days: int = 30
    contact: str = ""
    # how often in 30 days a member's new phone takes the place of the old one by itself
    device_swaps_per_month: int = 3
    # test deployments: the codes for the reserved test domains (example.com) go to the log,
    # where the network test reads them; the others are sent
    log_codes: bool = False
    code_ttl_minutes: int = 10
    code_resend_seconds: int = 60
    code_daily_limit: int = 10
    # per address: colleagues in one office share one (registrations: only those that went through)
    code_ip_hourly_limit: int = 60
    register_ip_daily_limit: int = 100
    # codes sent a day, all accounts together (China time): what bots rotating numbers and
    # addresses can cost at most; the console's status line shows the day's count
    code_sms_daily_cap: int = 100
    code_email_daily_cap: int = 500
    # a CAM sub-user that may only send mail / SMS and write backups
    tencent_secret_id: str = ""
    tencent_secret_key: str = ""
    ses_region: str = "ap-hongkong"
    ses_from: str = ""
    ses_template_register: str = ""
    ses_template_reset: str = ""
    # empty: login codes use the registration template
    ses_template_login: str = ""
    sms_region: str = "ap-guangzhou"
    sms_app_id: str = ""
    sms_sign: str = ""
    sms_template_register: str = ""
    sms_template_reset: str = ""
    sms_template_login: str = ""
    # SMS through Aliyun 号码认证服务 (短信认证): a RAM sub-user that may only send,
    # one of Aliyun's own signatures and its templates 100001 (login / registration)
    # and 100003 (password reset)
    aliyun_access_key_id: str = ""
    aliyun_access_key_secret: str = ""
    aliyun_sms_sign: str = ""
    aliyun_sms_template_register: str = "100001"
    aliyun_sms_template_reset: str = "100003"
    aliyun_sms_template_login: str = "100001"
    # the environment (cloud.sh's CLOUD_ENV): its own backup object (backup.object_for)
    env: str = ""
    # encrypted snapshots in a private COS bucket (versioned; the server's key may only add)
    backup_bucket: str = ""
    backup_region: str = ""
    backup_key: str = ""
    backup_interval_seconds: int = 300

    def code_cap(self, channel):
        return self.code_sms_daily_cap if channel == "sms" else self.code_email_daily_cap

    @property
    def data_key_bytes(self):
        try:
            return base64.b64decode(self.data_key) if self.data_key else b""
        except (binascii.Error, ValueError):
            return b""

    @property
    def backup_key_bytes(self):
        return base64.b64decode(self.backup_key) if self.backup_key else b""

    @classmethod
    def from_env(cls, env=None):
        env = environment(env)
        return cls(
            db_path=env.get("FOLLOWAPP_DB", cls.db_path),
            secret=env.get("FOLLOWAPP_SECRET", ""),
            data_key=env.get("FOLLOWAPP_DATA_KEY", ""),
            admin_token=env.get("FOLLOWAPP_ADMIN_TOKEN", ""),
            console_user=env.get("FOLLOWAPP_CONSOLE_USER", cls.console_user),
            console_password=env.get("FOLLOWAPP_CONSOLE_PASSWORD", ""),
            app_url=env.get("FOLLOWAPP_APP_URL", "").rstrip("/"),
            console_idle_hours=int(env.get("FOLLOWAPP_CONSOLE_IDLE_HOURS", cls.console_idle_hours)),
            token_ttl_days=int(env.get("FOLLOWAPP_TOKEN_TTL_DAYS", cls.token_ttl_days)),
            timezone=env.get("FOLLOWAPP_TIMEZONE", cls.timezone),
            snapshot_dir=env.get("FOLLOWAPP_SNAPSHOT_DIR") or None,
            snapshot_delay_seconds=float(env.get("FOLLOWAPP_SNAPSHOT_DELAY_SECONDS", cls.snapshot_delay_seconds)),
            jpush_app_key=env.get("JPUSH_APP_KEY", ""),
            jpush_master_secret=env.get("JPUSH_MASTER_SECRET", ""),
            jpush_apns_production=_flag(env, "JPUSH_APNS_PRODUCTION", False),
            vapid_key=env.get("FOLLOWAPP_VAPID_KEY", ""),
            vapid_subject=env.get("FOLLOWAPP_VAPID_SUBJECT", ""),
            push_ttl_trade_seconds=int(env.get("FOLLOWAPP_PUSH_TTL_TRADE_SECONDS",
                                               cls.push_ttl_trade_seconds)),
            quotes_enabled=_flag(env, "FOLLOWAPP_QUOTES", True),
            quote_ttl_seconds=float(env.get("FOLLOWAPP_QUOTE_TTL_SECONDS", cls.quote_ttl_seconds)),
            registration=_flag(env, "FOLLOWAPP_REGISTRATION", True),
            trial_approval=_flag(env, "FOLLOWAPP_TRIAL_APPROVAL", True),
            application_ip_daily_limit=int(env.get("FOLLOWAPP_APPLICATION_IP_DAILY_LIMIT",
                                                   cls.application_ip_daily_limit)),
            trial_days=int(env.get("FOLLOWAPP_TRIAL_DAYS", cls.trial_days)),
            contact=env.get("FOLLOWAPP_CONTACT", ""),
            device_swaps_per_month=int(env.get("FOLLOWAPP_DEVICE_SWAPS", cls.device_swaps_per_month)),
            log_codes=_flag(env, "FOLLOWAPP_LOG_CODES", False),
            code_ttl_minutes=int(env.get("FOLLOWAPP_CODE_TTL_MINUTES", cls.code_ttl_minutes)),
            code_resend_seconds=int(env.get("FOLLOWAPP_CODE_RESEND_SECONDS",
                                            cls.code_resend_seconds)),
            code_daily_limit=int(env.get("FOLLOWAPP_CODE_DAILY_LIMIT", cls.code_daily_limit)),
            code_ip_hourly_limit=int(env.get("FOLLOWAPP_CODE_IP_HOURLY_LIMIT",
                                             cls.code_ip_hourly_limit)),
            register_ip_daily_limit=int(env.get("FOLLOWAPP_REGISTER_IP_DAILY_LIMIT",
                                                cls.register_ip_daily_limit)),
            code_sms_daily_cap=int(env.get("FOLLOWAPP_CODE_SMS_DAILY_CAP", cls.code_sms_daily_cap)),
            code_email_daily_cap=int(env.get("FOLLOWAPP_CODE_EMAIL_DAILY_CAP", cls.code_email_daily_cap)),
            tencent_secret_id=env.get("TENCENT_SECRET_ID", ""),
            tencent_secret_key=env.get("TENCENT_SECRET_KEY", ""),
            ses_region=env.get("FOLLOWAPP_SES_REGION", cls.ses_region),
            ses_from=env.get("FOLLOWAPP_SES_FROM", ""),
            ses_template_register=env.get("FOLLOWAPP_SES_TEMPLATE_REGISTER", ""),
            ses_template_reset=env.get("FOLLOWAPP_SES_TEMPLATE_RESET", ""),
            ses_template_login=env.get("FOLLOWAPP_SES_TEMPLATE_LOGIN", ""),
            sms_region=env.get("FOLLOWAPP_SMS_REGION", cls.sms_region),
            sms_app_id=env.get("FOLLOWAPP_SMS_APP_ID", ""),
            sms_sign=env.get("FOLLOWAPP_SMS_SIGN", ""),
            sms_template_register=env.get("FOLLOWAPP_SMS_TEMPLATE_REGISTER", ""),
            sms_template_reset=env.get("FOLLOWAPP_SMS_TEMPLATE_RESET", ""),
            sms_template_login=env.get("FOLLOWAPP_SMS_TEMPLATE_LOGIN", ""),
            aliyun_access_key_id=env.get("ALIYUN_ACCESS_KEY_ID", ""),
            aliyun_access_key_secret=env.get("ALIYUN_ACCESS_KEY_SECRET", ""),
            aliyun_sms_sign=env.get("FOLLOWAPP_ALIYUN_SMS_SIGN", ""),
            aliyun_sms_template_register=env.get("FOLLOWAPP_ALIYUN_SMS_TEMPLATE_REGISTER",
                                                 cls.aliyun_sms_template_register),
            aliyun_sms_template_reset=env.get("FOLLOWAPP_ALIYUN_SMS_TEMPLATE_RESET",
                                              cls.aliyun_sms_template_reset),
            aliyun_sms_template_login=env.get("FOLLOWAPP_ALIYUN_SMS_TEMPLATE_LOGIN",
                                              cls.aliyun_sms_template_login),
            env=env.get("FOLLOWAPP_ENV", ""),
            backup_bucket=env.get("FOLLOWAPP_BACKUP_BUCKET", ""),
            backup_region=env.get("FOLLOWAPP_BACKUP_REGION", ""),
            backup_key=env.get("FOLLOWAPP_BACKUP_KEY", ""),
            backup_interval_seconds=int(env.get("FOLLOWAPP_BACKUP_INTERVAL_SECONDS",
                                                cls.backup_interval_seconds)),
        )

    def validate(self):
        if len(self.secret) < 32:
            raise ValueError("FOLLOWAPP_SECRET must be at least 32 characters")
        if len(self.data_key_bytes) != 32:
            raise ValueError("FOLLOWAPP_DATA_KEY must be 32 bytes in base64: python3 -c "
                             "'import base64, os; print(base64.b64encode(os.urandom(32)).decode())'")
        if self.admin_token and len(self.admin_token) < 24:
            raise ValueError("FOLLOWAPP_ADMIN_TOKEN must be at least 24 characters")
        if self.console_password:
            if len(self.console_password) < 12:
                raise ValueError("FOLLOWAPP_CONSOLE_PASSWORD must be at least 12 characters")
            if not self.console_user:
                raise ValueError("FOLLOWAPP_CONSOLE_USER must not be empty")
            if not 1 <= self.console_idle_hours <= 168:
                raise ValueError("FOLLOWAPP_CONSOLE_IDLE_HOURS must be 1 to 168")
        if self.vapid_key:
            if not self.vapid_subject.startswith(("mailto:", "https://")):
                raise ValueError("FOLLOWAPP_VAPID_SUBJECT must be a mailto: or https: address")
            try:
                Vapid(self.vapid_key, self.vapid_subject)
            except (ValueError, TypeError, binascii.Error):
                raise ValueError("FOLLOWAPP_VAPID_KEY must be an EC P-256 private key, DER in base64: "
                                 "openssl ecparam -name prime256v1 -genkey -noout -outform DER | base64 -w0")
        if self.code_sms_daily_cap < 1 or self.code_email_daily_cap < 1:
            raise ValueError("FOLLOWAPP_CODE_SMS_DAILY_CAP and FOLLOWAPP_CODE_EMAIL_DAILY_CAP must be at least 1")
        if self.trial_days < 1:
            raise ValueError("FOLLOWAPP_TRIAL_DAYS must be at least 1")
        if not 0 <= self.device_swaps_per_month <= 30:
            raise ValueError("FOLLOWAPP_DEVICE_SWAPS must be 0 to 30")
        cloud = bool(self.tencent_secret_id and self.tencent_secret_key)
        if self.ses_from and not (cloud and self.ses_template_register.isdigit()
                                  and self.ses_template_reset.isdigit()):
            raise ValueError("FOLLOWAPP_SES_FROM needs TENCENT_SECRET_ID / TENCENT_SECRET_KEY and "
                             "the numeric template ids FOLLOWAPP_SES_TEMPLATE_REGISTER / _RESET")
        if self.sms_app_id and not (cloud and self.sms_sign and self.sms_template_register
                                    and self.sms_template_reset):
            raise ValueError("FOLLOWAPP_SMS_APP_ID needs TENCENT_SECRET_ID / TENCENT_SECRET_KEY, "
                             "FOLLOWAPP_SMS_SIGN and FOLLOWAPP_SMS_TEMPLATE_REGISTER / _RESET")
        if self.aliyun_sms_sign:
            if not (self.aliyun_access_key_id and self.aliyun_access_key_secret):
                raise ValueError("FOLLOWAPP_ALIYUN_SMS_SIGN needs ALIYUN_ACCESS_KEY_ID / "
                                 "ALIYUN_ACCESS_KEY_SECRET")
            if self.sms_app_id:
                raise ValueError("set FOLLOWAPP_SMS_APP_ID (Tencent) or FOLLOWAPP_ALIYUN_SMS_SIGN "
                                 "(Aliyun), not both")
        if self.backup_bucket:
            if not (cloud and self.backup_region):
                raise ValueError("FOLLOWAPP_BACKUP_BUCKET needs FOLLOWAPP_BACKUP_REGION and "
                                 "TENCENT_SECRET_ID / TENCENT_SECRET_KEY")
            try:
                key = self.backup_key_bytes
            except (binascii.Error, ValueError):
                key = b""
            if len(key) != 32:
                raise ValueError("FOLLOWAPP_BACKUP_KEY must be 32 bytes in base64")
