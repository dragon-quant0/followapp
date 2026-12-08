import base64
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from conftest import DATA_KEY, DATA_KEY_B64, SECRET
from followapp.admin.cli import main as admin_main
from followapp.server.backup import (BackupError, BackupUploader, CosClient, cos_authorization,
                                     decrypt, encrypt, new_key)
from followapp.server.config import Settings
from followapp.server.store import SCHEMA_VERSION, Store
from test_server import add_user

KEY = base64.b64decode(new_key())


class FakeCos:
    def __init__(self):
        self.objects, self.requests = {}, []
        self.down = False

    def handler(self, request):
        self.requests.append(request)
        if self.down:
            return httpx.Response(503, text="SlowDown")
        if not request.headers["authorization"].startswith("q-sign-algorithm=sha1&q-ak=AKIDbak&"):
            return httpx.Response(403, text="AccessDenied")
        if request.method == "PUT":
            self.objects[request.url.path[1:]] = request.content
            return httpx.Response(200)
        return httpx.Response(200, content=self.objects.get(request.url.path[1:], b""))


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


@pytest.fixture
def cos():
    return FakeCos()


def cos_client(cos):
    return CosClient("AKIDbak", "backup-secret", "followapp-backup-1250000000", "ap-guangzhou",
                     http=httpx.Client(transport=httpx.MockTransport(cos.handler)),
                     clock=lambda: 1765180800)


def test_snapshots_are_encrypted_and_authenticated():
    snapshot = {"revision": 3, "users": [{"phone": "13800000001", "name": "王"}]}
    blob = encrypt(KEY, snapshot)
    assert b"13800000001" not in blob and blob[:4] == b"FAB1"
    assert decrypt(KEY, blob) == snapshot
    with pytest.raises(BackupError, match="wrong key"):
        decrypt(base64.b64decode(new_key()), blob)
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(BackupError):
        decrypt(KEY, tampered)


def test_cos_requests_are_signed_over_host_length_type_and_md5(cos):
    cos_client(cos).put_object("backups/2026-12-08/x.enc", b"abc")
    request = cos.requests[0]
    assert request.url == "https://followapp-backup-1250000000.cos.ap-guangzhou.myqcloud.com/" \
                          "backups/2026-12-08/x.enc"
    auth = dict(part.split("=", 1) for part in request.headers["authorization"].split("&"))
    assert auth["q-key-time"] == "1765180800;1765181400"
    assert auth["q-header-list"] == "content-length;content-md5;content-type;host"
    assert auth["q-signature"] == cos_authorization(
        "AKIDbak", "backup-secret", "PUT", "/backups/2026-12-08/x.enc", {},
        {"host": request.headers["host"], "content-length": "3", "content-type":
         "application/octet-stream", "content-md5": request.headers["content-md5"]},
        1765180800).rsplit("=", 1)[1]


def test_uploads_are_debounced_and_repeat_hourly(tmp_path, cos):
    store = Store(str(tmp_path / "db"), DATA_KEY)
    clock = Clock()
    uploader = BackupUploader(store, cos_client(cos), KEY, interval_seconds=300, clock=clock)
    # nothing yet: a new server must not replace the backup before its restore
    assert uploader.due() and uploader.run_once() is False and cos.objects == {}
    store.create_user({"phone": "13800000001", "name": "u", "password_hash": "x", "tier": "high",
                       "status": "active", "paid_until": "2027-01-01", "device_limit": 1})
    assert uploader.due() and uploader.run_once()
    assert list(cos.objects) == ["backups/latest.json.gz.enc"]
    assert decrypt(KEY, cos.objects["backups/latest.json.gz.enc"])["format"] == SCHEMA_VERSION
    store.create_api_key({"name": "k", "scope": "publish", "key_hash": "h", "prefix": "p"})
    clock.now += timedelta(seconds=299)
    assert not uploader.due()
    clock.now += timedelta(seconds=1)
    assert uploader.due() and uploader.run_once()
    clock.now += timedelta(minutes=59)
    assert not uploader.due()
    clock.now += timedelta(minutes=1)
    assert uploader.due()
    cos.down = True
    assert uploader.run_once() is False and "503" in uploader.status()["last_error"]
    assert uploader.status()["last_revision"] == 2


def test_the_server_notifies_the_uploader_after_each_write(make_server, admin_headers):
    class Spy:
        notified = 0

        def notify(self):
            self.notified += 1

        def status(self):
            return {"bucket": "b"}

    spy = Spy()
    server = make_server(backup=spy)
    add_user(server, admin_headers)
    assert spy.notified == 1
    assert server.get("/admin/overview", headers=admin_headers).json()["backup"] == {"bucket": "b"}


def test_the_owner_decrypts_a_downloaded_backup(tmp_path, monkeypatch, capsys):
    key = new_key()
    path = tmp_path / "080000Z-r7.json.gz.enc"
    path.write_bytes(encrypt(base64.b64decode(key), {"revision": 7, "users": []}))
    monkeypatch.setenv("FOLLOWAPP_BACKUP_KEY", key)
    admin_main(["backup-decrypt", str(path)])
    assert json.loads(capsys.readouterr().out) == {"revision": 7, "users": []}
    monkeypatch.setenv("FOLLOWAPP_BACKUP_KEY", new_key())
    with pytest.raises(SystemExit, match="wrong key"):
        admin_main(["backup-decrypt", str(path)])


@pytest.mark.parametrize("extra", [
    {"backup_bucket": "b"},
    {"backup_bucket": "b", "backup_region": "ap-guangzhou", "tencent_secret_id": "i",
     "tencent_secret_key": "k", "backup_key": "c2hvcnQ="},
    {"ses_from": "noreply@x", "tencent_secret_id": "i", "tencent_secret_key": "k"},
    {"sms_app_id": "1400000000"},
])
def test_cloud_settings_are_validated(extra):
    with pytest.raises(ValueError):
        Settings(secret=SECRET, data_key=DATA_KEY_B64, **extra).validate()


def test_a_presigned_link_carries_the_signature_of_a_plain_get():
    from urllib.parse import parse_qsl, urlsplit
    cos = CosClient("AKIDtest", "secret", "followapp-backup-1250000000", "ap-guangzhou",
                    clock=lambda: 1767225600)
    url = cos.presigned_url("tools/a b.zip", 86400)
    parts = urlsplit(url)
    assert parts.netloc == "followapp-backup-1250000000.cos.ap-guangzhou.myqcloud.com"
    assert parts.path == "/tools/a%20b.zip"
    assert "q-sign-time=1767225600%3B1767312000" in parts.query
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    expected = dict(pair.split("=", 1) for pair in cos_authorization(
        "AKIDtest", "secret", "GET", "/tools/a%20b.zip", {}, {"host": parts.netloc},
        1767225600, 86400).split("&"))
    assert query == expected and query["q-header-list"] == "host"
