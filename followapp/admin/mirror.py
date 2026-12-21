"""Local backup of the server's admin-managed data.

All users and signals are created by the admin console, so after every
write the console pulls a full snapshot (the data is tiny) and keeps it
here: latest.json plus a rolling history.  If the server is lost, a new
server is filled from latest.json with `followapp-admin restore`.

A snapshot names its database (`dataset`): the same database at a lower revision than the
copy here lost data and is refused; another database (the server reset, or a new one) is
taken only when asked (adopt), the copy here moving aside into previous/ first, never
overwritten.
The files contain password hashes: keep the directory private.
"""

import json
import os
import tempfile
from datetime import datetime, timezone

SAVED, OTHER, OLDER = "saved", "other", "older"


class Mirror:
    def __init__(self, directory, keep=200):
        self.directory = directory
        self.keep = keep
        os.makedirs(os.path.join(directory, "history"), exist_ok=True)

    @property
    def latest_path(self):
        return os.path.join(self.directory, "latest.json")

    def load_latest(self):
        if not os.path.exists(self.latest_path):
            return None
        with open(self.latest_path, encoding="utf-8") as handle:
            return json.load(handle)

    def latest_revision(self):
        snapshot = self.load_latest()
        return snapshot["revision"] if snapshot else None

    def save(self, snapshot, adopt=False):
        """Store a snapshot: SAVED; OTHER for another database than the copy here (stored
        with adopt); OLDER for the same one at a lower revision (not stored)."""
        latest = self.load_latest()
        if latest is not None and latest.get("dataset", "") != snapshot.get("dataset", ""):
            if not adopt:
                return OTHER
            self._set_aside(latest)
        elif latest is not None and snapshot["revision"] < latest["revision"]:
            return OLDER
        snapshot = dict(snapshot, mirrored_at=datetime.now(timezone.utc).isoformat(
            timespec="seconds"))
        self._write(self.latest_path, snapshot)
        self._write(os.path.join(self.directory, "history",
                                 "snapshot-%08d.json" % snapshot["revision"]), snapshot)
        self._prune()
        return SAVED

    def _set_aside(self, latest):
        """The copy here (latest.json and its history) into previous/<when>-revision-<n>/."""
        target = os.path.join(self.directory, "previous", "%s-revision-%d" % (
            datetime.now().strftime("%Y%m%d-%H%M%S"), latest["revision"]))
        os.makedirs(target)
        os.replace(self.latest_path, os.path.join(target, "latest.json"))
        os.replace(os.path.join(self.directory, "history"), os.path.join(target, "history"))
        os.makedirs(os.path.join(self.directory, "history"))

    def set_aside(self):
        """The copy moved aside last: {directory, revision, users} or None."""
        previous = os.path.join(self.directory, "previous")
        names = sorted(os.listdir(previous)) if os.path.isdir(previous) else []
        if not names:
            return None
        directory = os.path.join(previous, names[-1])
        with open(os.path.join(directory, "latest.json"), encoding="utf-8") as handle:
            snapshot = json.load(handle)
        return {"directory": directory, "revision": snapshot["revision"], "users": len(snapshot.get("users") or [])}

    def _write(self, path, data):
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1)
        os.replace(tmp, path)

    def _prune(self):
        history = os.path.join(self.directory, "history")
        files = sorted(name for name in os.listdir(history) if name.startswith("snapshot-"))
        for name in files[:-self.keep]:
            os.remove(os.path.join(history, name))
