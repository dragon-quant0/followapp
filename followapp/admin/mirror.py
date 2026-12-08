"""Local backup of the server's admin-managed data.

All users and signals are created by the admin console, so after every
write the console pulls a full snapshot (the data is tiny) and keeps it
here: latest.json plus a rolling history.  If the server is lost, a new
server is filled from latest.json with `followapp-admin restore`.
The files contain password hashes: keep the directory private.
"""

import json
import os
import tempfile
from datetime import datetime, timezone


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

    def save(self, snapshot):
        """Store a snapshot; returns False when it is older than the local copy."""
        local = self.latest_revision()
        if local is not None and snapshot["revision"] < local:
            return False
        snapshot = dict(snapshot, mirrored_at=datetime.now(timezone.utc).isoformat(
            timespec="seconds"))
        self._write(self.latest_path, snapshot)
        self._write(os.path.join(self.directory, "history",
                                 "snapshot-%08d.json" % snapshot["revision"]), snapshot)
        self._prune()
        return True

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
