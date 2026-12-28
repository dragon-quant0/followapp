"""Encrypted snapshots in a private, versioned COS bucket.

The server encrypts every snapshot itself (AES-256-GCM, gzip first) with
FOLLOWAPP_BACKUP_KEY and puts it at backups/latest.json.gz.enc; the bucket
only ever holds ciphertext. Each upload replaces the object; the bucket's
versioning keeps the replaced versions for noncurrent_days (infra.toml
[storage]). The server's CAM key may only add objects (cos:PutObject on
backups/*): a stolen server can neither read nor delete a version, and what
it writes over the backup leaves the earlier versions in place. The owner
lists and downloads with tccli cos and decrypts with
`followapp-admin backup-decrypt`.

Uploads run on a thread: after a change (debounced to one upload per
interval) and once an hour regardless, for the app-written rows (logins,
acks) that do not bump the revision.
"""

import base64
import gzip
import hashlib
import hmac
import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from urllib.parse import quote

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from followapp.bands import DEFAULT_BANDS
from followapp.plans import default_plans

logger = logging.getLogger("followapp.backup")

MAGIC = b"FAB1"
AAD = b"followapp-backup-v1"
PREFIX = "backups/"
OBJECT = PREFIX + "latest.json.gz.enc"
HEARTBEAT_SECONDS = 3600


def object_for(env):
    """The backup object of an environment (FOLLOWAPP_ENV, cloud.sh's CLOUD_ENV): one each, so
    two never write over each other; "" (a run outside cloud.sh): OBJECT."""
    return "%s%s/latest.json.gz.enc" % (PREFIX, env) if env else OBJECT

# audit actions that empty a server on purpose (the tests' data removed; an empty start,
# cloud.sh start-empty): its empty snapshot is uploaded, and a restore stops at it instead
# of going back to older data
EMPTIED = frozenset(["test_data_removed", "restored"])


# what a new server makes itself (store._seed_plans, _seed_bands), with the columns' defaults
SEEDS = {"plans": ("tier", default_plans, {"capacity": 0}),
         "bands": ("key", lambda: DEFAULT_BANDS, {"capacity": 0, "enabled": 1})}


def _seeded(table, rows):
    key, defaults, columns = SEEDS[table]
    wanted = {row[key]: {**columns, **row} for row in defaults()}
    return not rows or (len(rows) == len(wanted) and all(
        row.get(key) in wanted and all(row.get(name) == value for name, value in wanted[row[key]].items())
        for row in rows))


def has_data(snapshot):
    """Anything a new server does not make itself: a row beyond its audit trail, or plans and
    bands other than the defaults (the trader's prices alone are worth a restore)."""
    if any(rows for table, rows in snapshot.items()
           if isinstance(rows, list) and table not in SEEDS and table != "audit"):
        return True
    return not all(_seeded(table, snapshot.get(table) or []) for table in SEEDS)


def emptied(snapshot):
    """An empty snapshot of a server emptied on purpose, not of a new one before its restore."""
    return not has_data(snapshot) and any(row.get("action") in EMPTIED for row in snapshot.get("audit") or [])


class BackupError(Exception):
    pass


def new_key():
    return base64.b64encode(os.urandom(32)).decode()


def encrypt(key, snapshot):
    nonce = os.urandom(12)
    plain = gzip.compress(json.dumps(snapshot, ensure_ascii=False).encode())
    return MAGIC + nonce + AESGCM(key).encrypt(nonce, plain, AAD)


def decrypt(key, blob):
    if blob[:4] != MAGIC:
        raise BackupError("not a followapp backup")
    try:
        plain = AESGCM(key).decrypt(blob[4:16], blob[16:], AAD)
    except Exception:
        raise BackupError("wrong key, or the backup was changed")
    return json.loads(gzip.decompress(plain))


def _sha1_hmac(key, text):
    return hmac.new(key.encode(), text.encode(), hashlib.sha1).hexdigest()


def _pairs(items):
    pairs = sorted((quote(key.lower(), safe="-_.~"), quote(str(value), safe="-_.~"))
                   for key, value in items.items())
    return ";".join(key for key, _ in pairs), "&".join("%s=%s" % pair for pair in pairs)


def cos_authorization(secret_id, secret_key, method, path, params, headers, start, seconds=600):
    """The Authorization header of a COS XML API request (q-sign-algorithm=sha1)."""
    key_time = "%d;%d" % (start, start + seconds)
    param_list, param_string = _pairs(params)
    header_list, header_string = _pairs(headers)
    http_string = "%s\n%s\n%s\n%s\n" % (method.lower(), path, param_string, header_string)
    to_sign = "sha1\n%s\n%s\n" % (key_time, hashlib.sha1(http_string.encode()).hexdigest())
    signature = _sha1_hmac(_sha1_hmac(secret_key, key_time), to_sign)
    return ("q-sign-algorithm=sha1&q-ak=%s&q-sign-time=%s&q-key-time=%s&q-header-list=%s"
            "&q-url-param-list=%s&q-signature=%s" % (secret_id, key_time, key_time, header_list,
                                                     param_list, signature))


class CosClient:
    """The few COS calls followapp makes, signed with a CAM sub-user's key."""

    def __init__(self, secret_id, secret_key, bucket, region, http=None, clock=time.time):
        self._id, self._key, self.bucket, self.region = secret_id, secret_key, bucket, region
        self.host = "%s.cos.%s.myqcloud.com" % (bucket, region)
        self._http = http or httpx.Client(timeout=30)
        self._clock = clock

    def request(self, method, key="", params=None, body=b"", headers=None):
        path = "/" + quote(key, safe="/-_.~")
        params = params or {}
        headers = dict(headers or {}, host=self.host)
        if method in ("PUT", "POST"):
            headers["content-length"] = str(len(body))
        if body:
            headers["content-md5"] = base64.b64encode(hashlib.md5(body).digest()).decode()
        headers["authorization"] = cos_authorization(self._id, self._key, method, path, params,
                                                     {k: v for k, v in headers.items()
                                                      if k != "authorization"},
                                                     int(self._clock()))
        try:
            response = self._http.request(method, "https://%s%s" % (self.host, path),
                                          params=params, content=body, headers=headers)
        except httpx.HTTPError as exc:
            raise BackupError("COS unreachable: %s" % exc)
        if response.status_code >= 300:
            raise BackupError("COS %s %s: %s %s" % (method, path, response.status_code,
                                                    response.text[:300]))
        return response

    def put_object(self, key, body, content_type="application/octet-stream"):
        self.request("PUT", key, body=body, headers={"content-type": content_type})

    def get_object(self, key, version_id=None):
        return self.request("GET", key, params={"versionId": version_id} if version_id else None).content

    def object_versions(self, key):
        """The version ids of key, newest first (the first 1000)."""
        text = self.request("GET", params={"versions": "", "prefix": key}).text
        versions = []
        for block in re.findall(r"<Version>(.*?)</Version>", text, re.S):
            name = re.search(r"<Key>([^<]*)</Key>", block)
            version = re.search(r"<VersionId>([^<]*)</VersionId>", block)
            if name and version and name.group(1) == key:
                versions.append(version.group(1))
        return versions

    def head_object(self, key):
        return self.request("HEAD", key).headers

    def presigned_url(self, key, seconds):
        """A GET link to key that works for seconds with no other credentials."""
        path = "/" + quote(key, safe="/-_.~")
        auth = cos_authorization(self._id, self._key, "GET", path, {}, {"host": self.host},
                                 int(self._clock()), seconds)
        query = "&".join("%s=%s" % (name, quote(value, safe=""))
                         for name, value in (pair.split("=", 1) for pair in auth.split("&")))
        return "https://%s%s?%s" % (self.host, path, query)

    def list_objects(self, prefix):
        return self.request("GET", params={"prefix": prefix}).text

    def put_versioning(self):
        body = (b"<VersioningConfiguration><Status>Enabled</Status>"
                b"</VersioningConfiguration>")
        self.request("PUT", params={"versioning": ""}, body=body,
                     headers={"content-type": "application/xml"})

    def get_versioning(self):
        return self.request("GET", params={"versioning": ""}).text

    def put_lifecycle(self, noncurrent_days):
        """Replaced versions go noncurrent_days later; the current backup stays (it is the
        only copy of the data)."""
        body = ("<LifecycleConfiguration><Rule><ID>followapp-backups</ID>"
                "<Filter><Prefix>%s</Prefix></Filter><Status>Enabled</Status>"
                "<NoncurrentVersionExpiration><NoncurrentDays>%d</NoncurrentDays>"
                "</NoncurrentVersionExpiration></Rule></LifecycleConfiguration>"
                % (PREFIX, noncurrent_days)).encode()
        self.request("PUT", params={"lifecycle": ""}, body=body,
                     headers={"content-type": "application/xml"})


class BackupUploader:
    def __init__(self, store, cos, key, interval_seconds=300, clock=None, object_key=OBJECT):
        self.store, self.cos, self.key, self.object_key = store, cos, key, object_key
        self.interval = interval_seconds
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.last_revision, self.last_upload, self.last_error, self.last_key = None, None, "", ""
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None

    def notify(self):
        self._wake.set()

    def status(self):
        return {"bucket": self.cos.bucket, "last_upload": self.last_upload.isoformat(
            timespec="seconds") if self.last_upload else None,
                "last_revision": self.last_revision, "last_object": self.last_key,
                "last_error": self.last_error}

    def due(self):
        if self.last_upload is None:
            return True
        age = (self.clock() - self.last_upload).total_seconds()
        if self.store.revision() != self.last_revision:
            return age >= self.interval
        return age >= HEARTBEAT_SECONDS

    def run_once(self):
        snapshot = self.store.export_snapshot()
        # a new server before its restore: its empty snapshot must not become the backup
        if not has_data(snapshot) and not emptied(snapshot):
            return False
        at = self.clock()
        key = self.object_key
        try:
            self.cos.put_object(key, encrypt(self.key, snapshot))
        except BackupError as exc:
            self.last_error = str(exc)
            logger.warning("backup to COS failed: %s", exc)
            return False
        self.last_revision, self.last_upload, self.last_key, self.last_error = (
            snapshot["revision"], at, key, "")
        logger.info("backup revision %s to cos://%s/%s", snapshot["revision"], self.cos.bucket,
                    key)
        return True

    def _loop(self):
        while not self._stop.is_set():
            if self.due():
                self.run_once()
            self._wake.wait(min(self.interval, 60))
            self._wake.clear()

    def start(self):
        self._thread = threading.Thread(target=self._loop, name="backup", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=10)
