"""Verification codes for registration, login and password reset.

A code goes out by email (Tencent Cloud SES, with a template SES reviewed)
or by SMS: Aliyun 号码认证服务 (短信认证, open to an individual account: Aliyun's
own signature and templates) or Tencent Cloud SMS (needs an
enterprise-certified account and an approved signature and template).
LogSender writes the code to the server log instead. A test deployment
(FOLLOWAPP_LOG_CODES=1) logs the codes for the reserved test domains, which
the network test registers with, and sends the others (TestDeploymentSender).
"""

import hashlib
import hmac
import json
import logging

from followapp.server.aliyun import AliyunError
from followapp.server.tencentcloud import TencentError

logger = logging.getLogger("followapp.verify")

SES_VERSION = "2020-10-02"
SMS_VERSION = "2021-01-11"
DYPNS_HOST = "dypnsapi.aliyuncs.com"
DYPNS_VERSION = "2017-05-25"


class SendError(Exception):
    pass


def code_hash(secret, account, purpose, code):
    return hmac.new(secret.encode(), ("%s|%s|%s" % (purpose, account, code)).encode(),
                    hashlib.sha256).hexdigest()


class LogSender:
    def __init__(self, channel):
        self.channel = channel
        # the last code per (address, purpose), for the network test
        # (followapp/server/routes/admin_test.py)
        self.sent = {}

    def send(self, address, code, purpose, minutes):
        self.sent[(address, purpose)] = code
        logger.warning("verification code %s for %s (%s, %d minutes)", code, address, purpose,
                       minutes)


# reserved for examples and tests (RFC 2606): no mail can reach them
TEST_DOMAINS = ("example.com", "example.net", "example.org")


class TestDeploymentSender:
    """Codes for the reserved test domains to the log, where the network test reads them
    (followapp/server/routes/admin_test.py); every other address to the real sender, so
    real people can use a test server; everything to the log without one."""

    def __init__(self, channel, real=None):
        self.channel, self.real, self.log = channel, real, LogSender(channel)
        self.sent = self.log.sent

    def send(self, address, code, purpose, minutes):
        if self.real is None or address.rpartition("@")[2] in TEST_DOMAINS:
            return self.log.send(address, code, purpose, minutes)
        return self.real.send(address, code, purpose, minutes)


class SesSender:
    """SendEmail with a template whose variables are {{code}} and {{minutes}}."""
    channel = "email"

    def __init__(self, cloud, region, sender, templates, subjects):
        self.cloud, self.region, self.sender = cloud, region, sender
        self.templates, self.subjects = templates, subjects

    def send(self, address, code, purpose, minutes):
        params = {
            "FromEmailAddress": self.sender, "Destination": [address],
            "Subject": self.subjects[purpose],
            "Template": {"TemplateID": int(self.templates[purpose]),
                         "TemplateData": json.dumps({"code": code, "minutes": str(minutes)})},
            "TriggerType": 1,
        }
        try:
            self.cloud.call("ses", SES_VERSION, "SendEmail", params, self.region)
        except TencentError as exc:
            raise SendError(str(exc))


class SmsSender:
    """SendSms with a template whose parameters are {1} the code and {2} the minutes."""
    channel = "sms"

    def __init__(self, cloud, region, app_id, sign_name, templates):
        self.cloud, self.region, self.app_id = cloud, region, app_id
        self.sign_name, self.templates = sign_name, templates

    def send(self, address, code, purpose, minutes):
        params = {"PhoneNumberSet": ["+86" + address], "SmsSdkAppId": self.app_id,
                  "SignName": self.sign_name, "TemplateId": str(self.templates[purpose]),
                  "TemplateParamSet": [code, str(minutes)]}
        try:
            result = self.cloud.call("sms", SMS_VERSION, "SendSms", params, self.region)
        except TencentError as exc:
            raise SendError(str(exc))
        status = (result.get("SendStatusSet") or [{}])[0]
        if status.get("Code") != "Ok":
            raise SendError("%s: %s" % (status.get("Code"), status.get("Message")))


class AliyunSmsSender:
    """SendSmsVerifyCode with one of Aliyun's own templates (${code}, ${min}).

    The server passes its own code, so Aliyun's CheckSmsVerifyCode cannot check
    it: the server checks its codes itself, as for mail.
    """
    channel = "sms"

    def __init__(self, cloud, sign_name, templates):
        self.cloud, self.sign_name, self.templates = cloud, sign_name, templates

    def send(self, address, code, purpose, minutes):
        params = {"PhoneNumber": address, "SignName": self.sign_name,
                  "TemplateCode": str(self.templates[purpose]),
                  "TemplateParam": json.dumps({"code": code, "min": str(minutes)}),
                  "ValidTime": minutes * 60}
        try:
            result = self.cloud.call(DYPNS_HOST, DYPNS_VERSION, "SendSmsVerifyCode", params)
        except AliyunError as exc:
            raise SendError(str(exc))
        if result.get("Code") != "OK":
            raise SendError("%s: %s" % (result.get("Code"), result.get("Message")))
