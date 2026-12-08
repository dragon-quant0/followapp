import json
import sqlite3
from pathlib import Path

import pytest

from conftest import DATA_KEY
from followapp.server.fields import FieldCrypto, FieldKeyError, mask, mask_detail
from followapp.server.store import Store
from test_server import add_user, login

PHONE, EMAIL, ADDRESS = "13800000001", "wang@example.com", "上海市浦东新区某路 88 号"


def test_values_seal_and_open_under_their_column_only():
    crypto = FieldCrypto(DATA_KEY)
    sealed = crypto.seal(PHONE, "users.phone")
    assert sealed.startswith("enc1:") and sealed != crypto.seal(PHONE, "users.phone")
    assert crypto.open(sealed, "users.phone") == PHONE
    assert crypto.seal(sealed, "users.phone") == sealed and crypto.seal("", "users.phone") == ""
    assert crypto.open(PHONE, "users.phone") == PHONE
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


def test_an_older_database_is_encrypted_in_place(tmp_path):
    path = str(tmp_path / "v6.db")
    Store(path, DATA_KEY).close()
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO users (phone, email, name, password_hash, tier, status, address, "
                 "created_at, updated_at) VALUES (?, ?, '', 'x', 'high', 'active', ?, 't', 't')",
                 (PHONE, EMAIL, ADDRESS))
    conn.execute("INSERT INTO partners (name, kind, contact, created_at) VALUES ('p', 'team', "
                 "'微信 abc', 't')")
    conn.execute("INSERT INTO audit (at, actor, action, detail) VALUES ('t', 'admin', 'user_updated', ?)",
                 (json.dumps({"phone": PHONE}),))
    conn.execute("INSERT INTO codes (account, purpose, code_hash, expires_at, sent_at, day) "
                 "VALUES (?, 'login', 'h', 'e', 's', 'd')", (PHONE,))
    conn.execute("UPDATE meta SET value = '6' WHERE key = 'schema'")
    conn.commit()
    conn.close()
    store = Store(path, DATA_KEY)
    raw = store._conn.execute("SELECT phone, email, address, phone_idx FROM users").fetchone()
    assert all(str(value).startswith("enc1:") for value in raw[:3]) and raw[3]
    assert store.get_user_by_account("phone", PHONE)["address"] == ADDRESS
    assert store.list_partners()[0]["contact"] == "微信 abc"
    assert store.list_audit()[0]["detail"] == {"phone": "138****0001"}
    assert store._conn.execute("SELECT COUNT(*) FROM codes").fetchone()[0] == 0
    store.close()
    raw_files = b"".join(p.read_bytes() for p in Path(path).parent.glob("v6.db*"))
    for value in (PHONE, EMAIL, ADDRESS, "微信 abc"):
        assert value.encode() not in raw_files, value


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


def test_a_snapshot_from_before_the_encryption_is_encrypted_on_restore(make_server, admin_headers):
    old = make_server("old")
    add_user(old, admin_headers, phone=PHONE, email=EMAIL)
    snapshot = old.get("/admin/snapshot", headers=admin_headers).json()
    crypto = old.app.state.store.crypto
    for row in snapshot["users"]:
        row["phone"], row["email"] = crypto.open(row["phone"], "users.phone"), crypto.open(row["email"], "users.email")
        row.pop("phone_idx")
        row.pop("email_idx")
    fresh = make_server("fresh")
    assert fresh.post("/admin/restore", headers=admin_headers, json={"snapshot": snapshot}).status_code == 200
    assert PHONE.encode() not in database_bytes(fresh)
    assert login(fresh, account=EMAIL).status_code == 200
