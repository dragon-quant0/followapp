import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from followapp.admin.cli import resolve_stock
from followapp.admin.client import AdminClient, AdminError, StaleServer
from followapp.admin.mirror import Mirror
from followapp.admin.web import STATIC_DIR, create_admin_ui

from conftest import ADMIN_TOKEN


@pytest.fixture
def mirror(tmp_path):
    return Mirror(str(tmp_path / "backup"), keep=3)


@pytest.fixture
def client(server, mirror):
    return AdminClient("http://testserver", ADMIN_TOKEN, mirror=mirror, http=server)


def test_every_write_is_mirrored(client, mirror):
    user = client.create_user("13800000001", "secret123", "high", amount=12000, name="a")
    assert mirror.latest_revision() == 1
    client.update_user(user["id"], {"note": "vip"})
    client.renew(user["id"], 12, amount=10000)
    client.publish_watch([{"code": "300750.XSHE", "name": "catl"}], days=3)
    client.publish_signal("follow", "600519.XSHG", 20, 1500.0, name="maotai")
    latest = mirror.load_latest()
    assert latest["revision"] == 5
    assert latest["users"][0]["note"] == "vip"
    assert [p["amount"] for p in latest["payments"]] == [12000, 10000]
    assert [s["action"] for s in latest["signals"]] == ["watch", "follow"]


def test_mirror_keeps_a_bounded_history(client, mirror):
    for i in range(5):
        client.create_user("1380000000%d" % i, "secret123", "mid")
    history = sorted(os.listdir(os.path.join(mirror.directory, "history")))
    assert history == ["snapshot-00000003.json", "snapshot-00000004.json",
                       "snapshot-00000005.json"]


def test_restore_a_lost_server_from_the_local_backup(client, mirror, make_server):
    client.create_user("13800000001", "secret123", "vip")
    client.publish_signal("follow", "600519.XSHG", 20, 1500.0)
    replacement = make_server("replacement")
    new_client = AdminClient("http://testserver", ADMIN_TOKEN, mirror=mirror, http=replacement)
    with pytest.raises(StaleServer):
        new_client.backup()
    assert new_client.restore() == 2
    assert new_client.backup() == 2
    assert [u["tier"] for u in new_client.list_users()] == ["vip"]
    assert new_client.positions()[0]["code"] == "600519.XSHG"


def test_errors_are_reported(client):
    with pytest.raises(AdminError):
        client.update_user(99, {"note": "x"})
    with pytest.raises(AdminError):
        client.publish_signal("clear", "600519.XSHG", 0, 10.0)


def test_cli_resolves_pinyin_and_codes(client):
    assert resolve_stock(client, "gzmt") == "600519.XSHG"
    assert resolve_stock(client, "300750") == "300750.XSHE"
    assert resolve_stock(client, "sh510300") == "510300.XSHG"
    with pytest.raises(AdminError, match="no stock matches"):
        resolve_stock(client, "zzzz")
    signal = client.publish_signal("follow", resolve_stock(client, "ndsd"), 10)
    assert (signal["name"], signal["price_ref"]) == ("宁德时代", 250.10)


def test_partner_flow(client):
    member = client.create_user("13800000001", "secret123", "high", amount=1000)
    partner = client.create_partner("team a", "team", commission_pct=20)
    client.create_user("13800000002", "secret123", "high", amount=5000,
                       referred_by=partner["id"])
    report = client.partner_report(partner["id"])
    assert report["commission"] == 1000
    assert member["id"] not in [u["id"] for u in report["users"]]


def test_the_quant_system_uses_a_publish_key_without_a_mirror(client, server, monkeypatch):
    key = client.create_key("quant", "publish")["key"]
    monkeypatch.setenv("FOLLOWAPP_SERVER_URL", "http://testserver")
    monkeypatch.setenv("FOLLOWAPP_API_KEY", key)
    quant = AdminClient.from_env()
    assert quant.mirror is None
    quant._http = server
    signal = quant.publish_signal("follow", "600519.XSHG", 20, client_id="s3-1")
    assert signal["price_ref"] == 1448.04
    with pytest.raises(AdminError, match="401"):
        quant.list_users()
    assert [k["scope"] for k in client.api_keys()] == ["publish"]


def test_web_ui_requires_ui_token_and_localhost(client):
    ui = TestClient(create_admin_ui(client, ui_token="t" * 20), base_url="http://127.0.0.1")
    page = ui.get("/")
    assert page.status_code == 200 and "t" * 20 in page.text
    assert '<meta name="console" content="local">' in page.text
    for asset in re.findall(r'(?:href|src)="(static/[^"]+)"', page.text):
        assert ui.get("/" + asset).status_code == 200, asset
    script = ui.get("/static/js/main.js")
    assert "javascript" in script.headers["content-type"]
    imported = re.findall(r'from "\./([a-z0-9]+\.js)"', script.text)
    modules = {path.name for path in (Path(STATIC_DIR) / "js").glob("*.js")} - {"main.js"}
    assert set(imported) == modules and all(ui.get("/static/js/" + name).status_code == 200 for name in imported)
    assert ui.get("/local/state").status_code == 403
    headers = {"X-UI-Token": "t" * 20}
    assert ui.get("/local/state", headers=headers).json()["overview"]["users"] == 0
    created = ui.post("/local/admin/users", headers=headers, json={
        "phone": "13800000001", "password": "secret123", "tier": "mid"})
    assert created.status_code == 200
    user_id = created.json()["user"]["id"]
    renewed = ui.post("/local/admin/users/%d/renew" % user_id, headers=headers, json={"months": 3})
    assert renewed.json()["user"]["paid_until"] == "2027-05-04"
    assert ui.get("/local/admin/payments?user_id=%d" % user_id, headers=headers).json()[1]["kind"] == "renewal"
    assert ui.get("/local/state", headers=headers).json()["backup_in_sync"] is True
    hits = ui.get("/local/admin/stocks?q=gzmt", headers=headers).json()
    assert [(h["code"], h["price"]) for h in hits] == [("600519.XSHG", 1448.04)]
    published = ui.post("/local/admin/signals", headers=headers, json={
        "action": "follow", "code": "600519.XSHG", "position_pct": 10})
    assert published.json()["signal"]["price_ref"] == 1448.04
    settings = ui.patch("/local/admin/settings", headers=headers, json={"trial_days": 7})
    assert settings.json()["trial_days"] == 7
    assert len(ui.get("/local/admin/plans", headers=headers).json()) == 6
    assert ui.get("/local/admin/orders?status=pending", headers=headers).json() == []
    assert ui.get("/local/admin/snapshot", headers=headers).status_code == 404
    assert ui.post("/local/admin/restore", headers=headers, json={}).status_code == 404
    assert ui.get("/local/admin/users/../snapshot", headers=headers).status_code == 404
    evil = TestClient(create_admin_ui(client, ui_token="t" * 20), base_url="http://evil.example")
    assert evil.get("/local/admin/users", headers=headers).status_code == 403
