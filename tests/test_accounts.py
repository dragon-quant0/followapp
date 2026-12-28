import json

import httpx
import pytest

from conftest import DATA_KEY_B64, SECRET
from followapp.server.aliyun import Aliyun
from followapp.server.aliyun import sign as aliyun_sign
from followapp.server.api import build_senders
from followapp.server.config import Settings
from followapp.server.tencentcloud import TencentCloud, sign
from followapp.server.verify import AliyunSmsSender, SendError, SesSender, SmsSender
from test_server import DEVICE, add_user, bearer, login, token_of, trade

PASSWORD = "secret123"
# the capital bands a new server offers (followapp/bands.py)
BANDS = [{"key": "b1", "label": "50万以下"}, {"key": "b2", "label": "50–200万"},
         {"key": "b3", "label": "200–500万"}, {"key": "b4", "label": "500万以上"}]


def request_code(server, account, purpose="register"):
    return server.post("/api/codes", json={"account": account, "purpose": purpose})


def register(server, account, code, device_id=DEVICE, password=PASSWORD):
    return server.post("/api/register", json={
        "account": account, "code": code, "password": password, "name": "new", "band": "b1",
        "device_id": device_id, "device_name": "new phone", "platform": "harmony"})


def registered(server, sender, account, device_id=DEVICE):
    assert request_code(server, account).status_code == 202
    response = register(server, account, sender.last_code(), device_id)
    assert response.status_code == 200, response.text
    return response.json()


# ---- registration: one month of trial, bound to the phone ----
def test_config_says_which_channels_register(server, make_server):
    assert server.get("/api/config").json() == {
        "register_email": True, "register_sms": True, "login_email": True, "login_sms": True,
        "trial_days": 30, "contact": "", "vapid_public_key": "", "trial_approval": False,
        "bands": BANDS}
    closed = make_server("closed", senders={}, contact="WeChat: trader01")
    assert closed.get("/api/config").json() == {
        "register_email": False, "register_sms": False, "login_email": False,
        "login_sms": False, "trial_days": 30, "contact": "WeChat: trader01", "vapid_public_key": "",
        "trial_approval": False, "bands": BANDS}
    refused = request_code(closed, "a@example.com")
    assert refused.status_code == 403 and refused.json()["detail"]["code"] == "channel_disabled"


def test_registration_by_email_starts_a_trial_on_this_device(server, admin_headers, mail):
    sent = request_code(server, "New.User@Example.com")
    assert sent.status_code == 202 and sent.json() == {"channel": "email", "expires_in": 600,
                                                       "resend_after": 60}
    assert mail.sent[0][0] == "new.user@example.com"
    wrong = register(server, "new.user@example.com", "000000")
    assert wrong.status_code == 400 and wrong.json()["detail"]["code"] == "code_invalid"
    body = register(server, "new.user@example.com", mail.last_code()).json()
    user = body["user"]
    assert (user["tier"], user["tier_label"], user["paid_until"], user["entitled"]) == (
        "trial", "尝鲜用户", "2026-12-04", True)
    assert server.get("/api/signals", headers=bearer(body["token"])).status_code == 200
    second = login(server, "new.user@example.com", device_id="device-0002")
    assert second.status_code == 409 and second.json()["detail"]["code"] == "device_limit"
    listed = server.get("/admin/users", headers=admin_headers).json()[0]
    assert listed["registered_via"] == "app" and listed["device_limit"] == 1
    # the code is checked before the account: registering says nothing about who exists
    spent = register(server, "new.user@example.com", mail.last_code(), "device-0003")
    assert spent.status_code == 400 and spent.json()["detail"]["code"] == "code_expired"


def test_the_trial_ends_and_the_trader_sells_a_tier(server, admin_headers, mail, clock):
    body = registered(server, mail, "a@example.com")
    clock.advance(days=31)
    me = server.get("/api/me", headers=bearer(body["token"])).json()
    assert me["entitled"] is False and me["tier"] == "trial"
    server.patch("/admin/users/%d" % me["id"], headers=admin_headers,
                 json={"tier": "high", "paid_until": "2027-12-05"})
    assert server.get("/api/signals", headers=bearer(body["token"])).status_code == 200


def test_one_trial_per_device(server, mail):
    registered(server, mail, "a@example.com")
    assert request_code(server, "b@example.com").status_code == 202
    again = register(server, "b@example.com", mail.last_code())
    assert again.status_code == 409 and again.json()["detail"]["code"] == "trial_used"
    assert register(server, "b@example.com", mail.last_code(), "device-0002").status_code == 200


def test_sms_registration_needs_a_mainland_mobile_number(server, sms):
    bad = request_code(server, "85291234567")
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "account_invalid"
    body = registered(server, sms, "+86 139 0000 0001")
    assert body["user"]["phone"] == "13900000001" and sms.sent[0][0] == "13900000001"


def test_existing_accounts_cannot_register(server, admin_headers):
    add_user(server, admin_headers)
    taken = request_code(server, "13800000001")
    assert taken.status_code == 409 and taken.json()["detail"]["code"] == "account_exists"


def test_codes_are_rate_limited_and_expire(server, mail, clock):
    assert request_code(server, "a@example.com").status_code == 202
    soon = request_code(server, "a@example.com")
    assert soon.status_code == 429 and soon.json()["detail"] == {"code": "too_soon",
                                                                 "retry_after": 60}
    clock.advance(seconds=61)
    assert request_code(server, "a@example.com").status_code == 202
    clock.advance(minutes=11)
    late = register(server, "a@example.com", mail.last_code())
    assert late.status_code == 400 and late.json()["detail"]["code"] == "code_expired"
    for _ in range(8):
        clock.advance(seconds=61)
        assert request_code(server, "a@example.com").status_code == 202
    clock.advance(seconds=61)
    assert request_code(server, "a@example.com").json()["detail"]["code"] == "daily_limit"
    clock.advance(days=1)
    assert request_code(server, "a@example.com").status_code == 202


def test_five_wrong_codes_burn_the_code(server, mail):
    request_code(server, "a@example.com")
    for _ in range(5):
        assert register(server, "a@example.com", "999999").json()["detail"]["code"] == \
            "code_invalid"
    burnt = register(server, "a@example.com", mail.last_code())
    assert burnt.json()["detail"]["code"] == "code_expired"


def test_a_failed_send_gives_the_code_back(server, mail, clock):
    mail.fail = True
    failed = request_code(server, "a@example.com")
    assert failed.status_code == 502 and failed.json()["detail"]["code"] == "send_failed"
    mail.fail = False
    clock.advance(seconds=61)
    registered(server, mail, "a@example.com")


def test_registration_can_be_switched_off(make_server, mail):
    closed = make_server("closed", registration=False)
    assert closed.get("/api/config").json()["register_email"] is False
    assert closed.get("/api/config").json()["login_email"] is True
    assert request_code(closed, "a@example.com").status_code == 403
    assert register(closed, "a@example.com", "123456").status_code == 403


# ---- password reset ----
def test_password_reset_logs_out_everywhere(server, admin_headers, mail):
    add_user(server, admin_headers, phone=None, email="old@example.com")
    token = token_of(server, account="old@example.com")
    assert request_code(server, "old@example.com", "reset").status_code == 202
    reset = server.post("/api/password/reset", json={
        "account": "old@example.com", "code": mail.last_code(), "password": "brand-new-1"})
    assert reset.status_code == 200
    assert server.get("/api/me", headers=bearer(token)).status_code == 401
    assert login(server, "old@example.com").status_code == 401
    assert login(server, "old@example.com", password="brand-new-1").status_code == 200


def test_reset_of_an_unknown_account_sends_nothing(server, mail):
    assert request_code(server, "nobody@example.com", "reset").status_code == 202
    assert mail.sent == []
    refused = server.post("/api/password/reset", json={
        "account": "nobody@example.com", "code": "123456", "password": "brand-new-1"})
    assert refused.status_code == 400


# ---- API keys ----
def create_key(server, headers, name, scope, user_id=None):
    response = server.post("/admin/keys", headers=headers,
                           json={"name": name, "scope": scope, "user_id": user_id})
    assert response.status_code == 200, response.text
    return response.json()


def test_the_quant_system_publishes_with_a_publish_key(server, admin_headers):
    created = create_key(server, admin_headers, "quant", "publish")
    key = created["key"]
    assert key.startswith("fk_p_") and created["api_key"]["prefix"] == key[:10]
    assert key not in json.dumps(server.get("/admin/snapshot", headers=admin_headers).json())
    quant = bearer(key)
    assert trade(server, quant).status_code == 200
    assert server.post("/admin/watch", headers=quant,
                       json={"items": [{"code": "300750"}], "bands": ["b1"]}).status_code == 200
    assert server.get("/admin/positions", headers=quant).json()[0]["code"] == "600519.XSHG"
    assert server.get("/admin/stocks?q=gzmt", headers=quant).status_code == 200
    for path in ("/admin/users", "/admin/snapshot", "/admin/keys", "/admin/overview"):
        assert server.get(path, headers=quant).status_code == 401
    actors = {row["actor"] for row in server.get("/admin/audit", headers=admin_headers).json()
              if row["action"] == "signals_published"}
    assert actors == {"key:1 quant"}
    listed = server.get("/admin/keys", headers=admin_headers).json()[0]
    assert listed["last_used_at"] is not None and listed["revoked_at"] is None
    server.delete("/admin/keys/%d" % created["api_key"]["id"], headers=admin_headers)
    assert trade(server, quant, action="clear", pct=0).status_code == 401
    assert server.delete("/admin/keys/%d" % created["api_key"]["id"],
                         headers=admin_headers).status_code == 409


def test_resellers_read_the_signals_with_a_member_key(server, admin_headers):
    reseller = add_user(server, admin_headers, tier="reseller")["user"]
    member = add_user(server, admin_headers, phone="13800000002", tier="high")["user"]
    refused = server.post("/admin/keys", headers=admin_headers,
                          json={"name": "x", "scope": "member", "user_id": member["id"]})
    assert refused.status_code == 422
    assert server.post("/admin/keys", headers=admin_headers,
                       json={"name": "x", "scope": "member"}).status_code == 422
    assert server.post("/admin/keys", headers=admin_headers,
                       json={"name": "x", "scope": "publish", "bands": ["b1"]}).status_code == 422
    # no bands: the reseller's own
    made = create_key(server, admin_headers, "shop", "member", reseller["id"])
    assert made["key"].startswith("fk_m_") and made["api_key"]["bands"] == [reseller["band"]] == ["b1"]
    assert made["api_key"]["created_by"] == "admin"
    response = server.post("/admin/keys", headers=admin_headers, json={
        "name": "shop", "scope": "member", "user_id": reseller["id"], "bands": ["b2", "b3"]})
    key = response.json()["key"]
    assert server.get("/api/me", headers=bearer(made["key"])).status_code == 401
    trade(server, admin_headers)
    trade(server, admin_headers, bands=["b2"], code="000001.XSHE")
    trade(server, admin_headers, bands=["b4"], code="300750.XSHE")
    signals = server.get("/api/signals", headers=bearer(key))
    assert signals.status_code == 200
    assert [(s["band"], s["code"]) for s in signals.json()] == [("b2", "000001.XSHE")]
    assert [p["band"] for p in server.get("/api/positions", headers=bearer(key)).json()] == ["b2"]
    assert server.get("/api/statements?band=b1", headers=bearer(key)).status_code == 404
    assert server.get("/api/statements?band=b3", headers=bearer(key)).status_code == 200
    with server.websocket_connect("/ws?token=%s" % key) as socket:
        assert socket.receive_json()["type"] == "hello"
        trade(server, admin_headers, action="add", pct=30)
        trade(server, admin_headers, bands=["b3"], code="600036.XSHG")
        live = socket.receive_json()["signal"]
        assert (live["band"], live["code"]) == ("b3", "600036.XSHG")
        trade(server, admin_headers, action="add", pct=30, bands=["b2"], code="000001.XSHE")
        assert socket.receive_json()["signal"]["band"] == "b2"
    assert server.get("/admin/users", headers=bearer(key)).status_code == 401
    server.patch("/admin/users/%d" % reseller["id"], headers=admin_headers, json={"tier": "high"})
    assert server.get("/api/signals", headers=bearer(key)).status_code == 401


def test_an_admin_key_does_what_the_admin_token_does(server, admin_headers):
    key = create_key(server, admin_headers, "ops", "admin")["key"]
    assert key.startswith("fk_a_")
    assert server.get("/admin/users", headers=bearer(key)).status_code == 200
    assert server.get("/api/me", headers=bearer(key)).status_code == 401


def test_keys_and_trials_survive_a_restore(server, make_server, admin_headers, mail):
    reseller = add_user(server, admin_headers, tier="reseller")["user"]
    key = create_key(server, admin_headers, "shop", "member", reseller["id"])["key"]
    registered(server, mail, "a@example.com")
    snapshot = server.get("/admin/snapshot", headers=admin_headers).json()
    replacement = make_server("replacement")
    replacement.post("/admin/restore", headers=admin_headers, json={"snapshot": snapshot})
    assert replacement.get("/api/me", headers=bearer(key)).status_code == 200
    request_code(replacement, "b@example.com")
    again = register(replacement, "b@example.com", mail.last_code())
    assert again.json()["detail"]["code"] == "trial_used"


# ---- Tencent Cloud senders ----
class FakeTencentApi:
    def __init__(self, answer=None):
        self.requests = []
        self.answer = answer or {"RequestId": "r1"}

    def handler(self, request):
        self.requests.append(request)
        return httpx.Response(200, json={"Response": self.answer})


def cloud_for(api):
    return TencentCloud("AKIDtest", "secret-key", http=httpx.Client(
        transport=httpx.MockTransport(api.handler)), clock=lambda: 1767225600)


def test_ses_sends_the_template_with_a_signed_request():
    api = FakeTencentApi()
    sender = SesSender(cloud_for(api), "ap-hongkong", "跟仓助手 <noreply@dragon-quant0.site>",
                       {"register": "101", "reset": "102"}, {"register": "注册", "reset": "重置"})
    sender.send("a@example.com", "123456", "register", 10)
    request = api.requests[0]
    body = json.loads(request.content)
    assert request.url == "https://ses.tencentcloudapi.com/"
    assert (request.headers["X-TC-Action"], request.headers["X-TC-Version"],
            request.headers["X-TC-Region"]) == ("SendEmail", "2020-10-02", "ap-hongkong")
    assert body["Template"] == {"TemplateID": 101,
                                "TemplateData": '{"code": "123456", "minutes": "10"}'}
    assert body["Destination"] == ["a@example.com"] and body["Subject"] == "注册"
    expected = sign("AKIDtest", "secret-key", "ses", "ses.tencentcloudapi.com", "SendEmail",
                    request.content.decode(), 1767225600)
    assert request.headers["Authorization"] == expected
    assert expected.startswith("TC3-HMAC-SHA256 Credential=AKIDtest/2026-01-01/ses/tc3_request, "
                               "SignedHeaders=content-type;host;x-tc-action, Signature=")


def test_errors_of_the_cloud_become_send_errors():
    api = FakeTencentApi({"Error": {"Code": "AuthFailure.SignatureFailure", "Message": "bad"},
                          "RequestId": "r2"})
    with pytest.raises(SendError, match="AuthFailure"):
        SesSender(cloud_for(api), "ap-hongkong", "x", {"reset": "1"}, {"reset": "r"}).send(
            "a@example.com", "1", "reset", 10)
    api = FakeTencentApi({"SendStatusSet": [{"Code": "LimitExceeded.PhoneNumberDailyLimit",
                                             "Message": "daily limit"}]})
    sender = SmsSender(cloud_for(api), "ap-guangzhou", "1400000000", "跟仓助手",
                       {"register": "2001", "reset": "2002"})
    with pytest.raises(SendError, match="PhoneNumberDailyLimit"):
        sender.send("13800000001", "123456", "register", 10)
    body = json.loads(api.requests[0].content)
    assert body["PhoneNumberSet"] == ["+8613800000001"] and body["TemplateParamSet"] == [
        "123456", "10"]


class FakeAliyunApi:
    def __init__(self, answer=None, status=200):
        self.requests = []
        self.answer = answer or {"Code": "OK", "Message": "成功", "Success": True}
        self.status = status

    def handler(self, request):
        self.requests.append(request)
        return httpx.Response(self.status, json=self.answer)


def aliyun_for(api):
    return Aliyun("LTAItest", "secret-key", http=httpx.Client(
        transport=httpx.MockTransport(api.handler)), clock=lambda: 1767225600, nonce=lambda: "n1")


def test_aliyun_sms_sends_our_code_with_a_signed_request():
    api = FakeAliyunApi()
    sender = AliyunSmsSender(aliyun_for(api), "速通互联验证码",
                             {"register": "100001", "reset": "100003", "login": "100001"})
    sender.send("15200000001", "123456", "reset", 10)
    request = api.requests[0]
    assert request.method == "POST" and request.url.host == "dypnsapi.aliyuncs.com"
    params = dict(request.url.params)
    assert params == {"PhoneNumber": "15200000001", "SignName": "速通互联验证码",
                      "TemplateCode": "100003", "ValidTime": "600",
                      "TemplateParam": '{"code": "123456", "min": "10"}'}
    query = request.url.query.decode()
    assert "SignName=%E9%80%9F%E9%80%9A" in query and "+" not in query
    headers = {k: request.headers[k] for k in ("x-acs-action", "x-acs-version", "x-acs-date",
                                                "x-acs-signature-nonce", "x-acs-content-sha256")}
    assert headers["x-acs-action"] == "SendSmsVerifyCode"
    assert (headers["x-acs-version"], headers["x-acs-date"]) == ("2017-05-25", "2026-01-01T00:00:00Z")
    expected = aliyun_sign("LTAItest", "secret-key", "POST", "dypnsapi.aliyuncs.com", query, headers)
    assert request.headers["Authorization"] == expected
    assert expected.startswith("ACS3-HMAC-SHA256 Credential=LTAItest,SignedHeaders=host;"
                               "x-acs-action;x-acs-content-sha256;x-acs-date;"
                               "x-acs-signature-nonce;x-acs-version,Signature=")


def test_aliyun_refusals_become_send_errors():
    limited = FakeAliyunApi({"Code": "biz.FREQUENCY", "Message": "check frequency failed"})
    sender = AliyunSmsSender(aliyun_for(limited), "s", {"register": "100001"})
    with pytest.raises(SendError, match="biz.FREQUENCY"):
        sender.send("15200000001", "123456", "register", 10)
    denied = FakeAliyunApi({"Code": "Forbidden.NoPermission", "Message": "no", "RequestId": "r"},
                           status=403)
    with pytest.raises(SendError, match="Forbidden.NoPermission"):
        AliyunSmsSender(aliyun_for(denied), "s", {"register": "100001"}).send(
            "15200000001", "123456", "register", 10)


def test_sms_goes_through_aliyun_when_its_signature_is_set():
    aliyun = dict(secret=SECRET, data_key=DATA_KEY_B64, aliyun_access_key_id="i", aliyun_access_key_secret="k",
                  aliyun_sms_sign="速通互联验证码")
    senders = build_senders(Settings(**aliyun), None)
    assert type(senders["sms"]).__name__ == "AliyunSmsSender"
    assert senders["sms"].templates == {"register": "100001", "reset": "100003", "login": "100001"}
    Settings(**aliyun).validate()
    with pytest.raises(ValueError, match="not both"):
        Settings(sms_app_id="1400000000", sms_sign="x", sms_template_register="1",
                 sms_template_reset="2", tencent_secret_id="i", tencent_secret_key="k",
                 **aliyun).validate()
    with pytest.raises(ValueError, match="ALIYUN_ACCESS_KEY_ID"):
        Settings(secret=SECRET, data_key=DATA_KEY_B64, aliyun_sms_sign="x").validate()


# ---- login keys (fingerprint login) ----
def login_with_key(server, account, key, device_id=DEVICE):
    return server.post("/api/login/key", json={"account": account, "login_key": key,
                                               "device_id": device_id, "platform": "android"})


def test_a_login_key_logs_this_device_in_without_the_password(server, admin_headers):
    add_user(server, admin_headers, phone="13900000009")
    token = token_of(server, account="13900000009")
    key = server.put("/api/login-key", headers=bearer(token)).json()["login_key"]
    body = login_with_key(server, "13900000009", key).json()
    assert server.get("/api/me", headers=bearer(body["token"])).status_code == 200
    # each login on the device ends the one before on it
    assert server.get("/api/me", headers=bearer(token)).status_code == 401
    token = body["token"]
    assert login_with_key(server, "13900000009", key + "x").json()["detail"]["code"] == \
        "login_key_invalid"
    assert login_with_key(server, "13900000009", key, "device-0002").status_code == 401
    again = server.put("/api/login-key", headers=bearer(token)).json()["login_key"]
    assert login_with_key(server, "13900000009", key).status_code == 401
    token = login_with_key(server, "13900000009", again).json()["token"]
    assert server.delete("/api/login-key", headers=bearer(token)).json() == {"ok": True}
    assert login_with_key(server, "13900000009", again).status_code == 401
    via = [row["detail"].get("via") for row in server.get("/admin/audit", headers=admin_headers)
           .json() if row["action"] in ("login", "login_failed")]
    assert via.count("key") == 6


def test_login_keys_end_with_a_password_reset_or_an_unbind(server, admin_headers, mail):
    user = add_user(server, admin_headers, phone=None, email="k@example.com")["user"]
    token = token_of(server, account="k@example.com")
    key = server.put("/api/login-key", headers=bearer(token)).json()["login_key"]
    request_code(server, "k@example.com", "reset")
    assert server.post("/api/password/reset", json={
        "account": "k@example.com", "code": mail.last_code(), "password": "another1"}).json() == {
        "ok": True}
    assert login_with_key(server, "k@example.com", key).status_code == 401
    token = token_of(server, account="k@example.com", password="another1")
    key = server.put("/api/login-key", headers=bearer(token)).json()["login_key"]
    server.delete("/admin/users/%d/devices?device_id=%s" % (user["id"], DEVICE), headers=admin_headers)
    assert login_with_key(server, "k@example.com", key).status_code == 401


def test_failed_key_logins_count_towards_the_lockout(server, admin_headers):
    add_user(server, admin_headers, phone="13900000009")
    token = token_of(server, account="13900000009")
    key = server.put("/api/login-key", headers=bearer(token)).json()["login_key"]
    for _ in range(5):
        assert login_with_key(server, "13900000009", "w" * 43).status_code == 401
    assert login_with_key(server, "13900000009", key).status_code == 429


def test_an_api_key_gets_no_login_key(server, admin_headers):
    reseller = add_user(server, admin_headers, tier="reseller")["user"]
    key = create_key(server, admin_headers, "shop", "member", reseller["id"])["key"]
    assert server.put("/api/login-key", headers=bearer(key)).status_code == 403


# ---- login with a code ----
def login_with_code(server, account, code, device_id=DEVICE):
    return server.post("/api/login/code", json={"account": account, "code": code,
                                                "device_id": device_id, "platform": "android"})


def test_login_with_a_code_instead_of_the_password(server, admin_headers, sms):
    add_user(server, admin_headers, phone="13900000009")
    assert server.get("/api/config").json()["login_sms"] is True
    assert request_code(server, "+86 139 0000 0009", "login").status_code == 202
    assert sms.sent[-1][:3:2] == ("13900000009", "login")
    wrong = login_with_code(server, "13900000009", "000000")
    assert wrong.status_code == 400 and wrong.json()["detail"]["code"] == "code_invalid"
    body = login_with_code(server, "13900000009", sms.last_code()).json()
    assert server.get("/api/signals", headers=bearer(body["token"])).status_code == 200
    assert login_with_code(server, "13900000009", sms.last_code()).json()["detail"]["code"] == \
        "code_expired"
    via = [row["detail"].get("via") for row in server.get("/admin/audit", headers=admin_headers)
           .json() if row["action"] == "login"]
    assert via == ["code"]


def test_a_code_login_binds_the_phone_like_a_password_login(server, admin_headers, sms, clock):
    add_user(server, admin_headers, phone="13900000009")
    token_of(server, account="13900000009")
    clock.advance(seconds=61)
    request_code(server, "13900000009", "login")
    other = login_with_code(server, "13900000009", sms.last_code(), "device-0002")
    assert other.status_code == 409 and other.json()["detail"]["code"] == "device_limit"


def test_login_codes_need_an_account_and_are_not_registration_codes(server, admin_headers, mail):
    missing = request_code(server, "nobody@example.com", "login")
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "account_not_found"
    assert request_code(server, "new@example.com").status_code == 202
    assert login_with_code(server, "new@example.com", mail.last_code()).json()["detail"]["code"] \
        == "code_expired"
    user = add_user(server, admin_headers, phone=None, email="gone@example.com")["user"]
    server.patch("/admin/users/%d" % user["id"], headers=admin_headers, json={"status": "disabled"})
    assert request_code(server, "gone@example.com", "login").status_code == 404


def test_test_deployments_log_the_test_domains_and_send_the_rest():
    ses = dict(secret=SECRET, ses_from="x <noreply@dragon-quant0.site>", tencent_secret_id="i",
               tencent_secret_key="k", ses_template_register="1", ses_template_reset="2")
    assert {k: type(v).__name__ for k, v in build_senders(Settings(**ses), None).items()} == {
        "email": "SesSender"}
    senders = build_senders(Settings(log_codes=True, **ses), None)
    assert {k: type(v).__name__ for k, v in senders.items()} == {
        "email": "TestDeploymentSender", "sms": "TestDeploymentSender"}
    mailed = []
    senders["email"].real = type("Mail", (), {"send": lambda self, *args: mailed.append(args)})()
    senders["email"].send("cloud-test-1@example.com", "111111", "register", 10)
    senders["email"].send("517cuu@163.com", "222222", "reset", 10)
    senders["sms"].send("13900000001", "333333", "login", 10)
    assert mailed == [("517cuu@163.com", "222222", "reset", 10)]
    assert senders["email"].sent == {("cloud-test-1@example.com", "register"): "111111"}
    assert senders["sms"].sent == {("13900000001", "login"): "333333"}


def test_codes_stop_at_the_day_s_cap_for_everybody(make_server, mail, clock):
    # bots sending to many accounts from many addresses: the day's cap is what they can cost
    server = make_server(code_email_daily_cap=2)
    assert request_code(server, "a@example.com").status_code == 202
    assert request_code(server, "b@example.com").status_code == 202
    over = request_code(server, "c@example.com")
    assert over.status_code == 429 and over.json()["detail"]["code"] == "codes_exhausted"
    assert len(mail.sent) == 2
    # a reset for an unknown account sends nothing and counts nothing
    assert request_code(server, "nobody@example.com", "reset").status_code == 202
    codes = server.get("/admin/overview", headers={"Authorization": "Bearer " + "a" * 32}).json()["codes"]
    assert codes == {"sms": {"sent": 0, "cap": 100}, "email": {"sent": 2, "cap": 2}}
    clock.advance(days=1)
    assert request_code(server, "c@example.com").status_code == 202
