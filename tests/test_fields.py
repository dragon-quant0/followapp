from pathlib import Path

import pytest

from conftest import DATA_KEY
from followapp.server.fields import FieldCrypto, FieldKeyError, mask, mask_detail
from test_server import add_user, login

PHONE, EMAIL, ADDRESS = "13800000001", "wang@example.com", "上海市浦东新区某路 88 号"


def test_values_seal_and_open_under_their_column_only():
    crypto = FieldCrypto(DATA_KEY)
    sealed = crypto.seal(PHONE, "users.phone")
    assert sealed.startswith("enc1:") and sealed != crypto.seal(PHONE, "users.phone")
    assert crypto.open(sealed, "users.phone") == PHONE
    assert crypto.seal("", "users.phone") == ""
    # what only looks sealed (typed by a member) is sealed like anything else, and opens again
    lookalike = "enc1:x"
    assert crypto.open(crypto.seal(lookalike, "users.address"), "users.address") == lookalike
    with pytest.raises(FieldKeyError):
        crypto.open(lookalike, "users.address")
    with pytest.raises(FieldKeyError):
        crypto.open(PHONE, "users.phone")
    with pytest.raises(FieldKeyError):
        crypto.open(sealed, "users.email")
    with pytest.raises(FieldKeyError):
        FieldCrypto(bytes(32)).open(sealed, "users.phone")
    assert crypto.index("phone", PHONE) == FieldCrypto(DATA_KEY).index("phone", PHONE)
    assert crypto.index("phone", PHONE) != crypto.index("account", PHONE)
    assert crypto.index("phone", None) is None


def test_masks():
    assert mask("phone", PHONE) == "138****0001"
    assert mask("email", EMAIL) == "w***@example.com"
    assert mask("address", ADDRESS) == "***"
    assert mask_detail({"phone": PHONE, "payment": {"contact": "微信 abc"}, "tier": "vip"}) == {
        "phone": "138****0001", "payment": {"contact": "***"}, "tier": "vip"}


def database_bytes(server):
    path = Path(server.app.state.ctx.settings.db_path)
    return b"".join(p.read_bytes() for p in path.parent.glob(path.name + "*"))


def test_the_database_holds_no_contact_detail_in_plain_text(server, admin_headers):
    user = add_user(server, admin_headers, phone=PHONE, email=EMAIL, address=ADDRESS)["user"]
    server.post("/admin/partners", headers=admin_headers, json={
        "name": "老客户", "kind": "customer", "user_id": user["id"], "commission_pct": 10,
        "contact": "微信 laokehu88"})
    server.patch("/admin/users/%d" % user["id"], headers=admin_headers, json={"phone": "13900000002"})
    server.post("/api/codes", json={"account": EMAIL, "purpose": "login"})
    raw = database_bytes(server)
    for value in (PHONE, "13900000002", EMAIL, ADDRESS, "laokehu88"):
        assert value.encode() not in raw, value
    assert login(server, account="13900000002").status_code == 200
    assert login(server, account=EMAIL).status_code == 200
    listed = server.get("/admin/users", headers=admin_headers).json()[0]
    assert (listed["phone"], listed["email"], listed["address"]) == ("13900000002", EMAIL, ADDRESS)
    assert server.get("/admin/partners", headers=admin_headers).json()[0]["contact"] == "微信 laokehu88"
    changed = [row["detail"] for row in server.get("/admin/audit", headers=admin_headers).json()
               if row["action"] == "user_updated"]
    assert changed == [{"phone": "139****0002"}]


def test_a_phone_or_email_still_belongs_to_one_member(server, admin_headers):
    add_user(server, admin_headers, phone=PHONE, email=EMAIL)
    again = server.post("/admin/users", headers=admin_headers, json={
        "phone": PHONE, "password": "secret123", "tier": "high"})
    assert again.status_code == 409 and "phone" in again.json()["detail"]
    other = add_user(server, admin_headers, phone="13800000002")["user"]
    taken = server.patch("/admin/users/%d" % other["id"], headers=admin_headers, json={"email": EMAIL})
    assert taken.status_code == 409


def test_a_restore_needs_the_same_data_key(make_server, admin_headers):
    first = make_server("first")
    add_user(first, admin_headers, phone=PHONE, address=ADDRESS)
    snapshot = first.get("/admin/snapshot", headers=admin_headers).json()
    assert snapshot["users"][0]["phone"].startswith("enc1:")
    second = make_server("second")
    assert second.post("/admin/restore", headers=admin_headers,
                       json={"snapshot": snapshot}).status_code == 200
    assert login(second, account=PHONE).status_code == 200
    other = make_server("other")
    other.app.state.store.crypto = FieldCrypto(bytes(32))
    refused = other.post("/admin/restore", headers=admin_headers, json={"snapshot": snapshot})
    assert refused.status_code == 409 and "FOLLOWAPP_DATA_KEY" in refused.json()["detail"]


def test_a_snapshot_with_a_contact_detail_in_plain_text_is_refused(make_server, admin_headers):
    old = make_server("old")
    add_user(old, admin_headers, phone=PHONE, email=EMAIL)
    snapshot = old.get("/admin/snapshot", headers=admin_headers).json()
    snapshot["users"][0]["phone"] = PHONE
    fresh = make_server("fresh")
    refused = fresh.post("/admin/restore", headers=admin_headers, json={"snapshot": snapshot})
    assert refused.status_code == 409 and "FOLLOWAPP_DATA_KEY" in refused.json()["detail"]
    assert fresh.app.state.store.is_empty()

