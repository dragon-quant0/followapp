"""A project's copy of kario-tcloud checked against its lock file (kario-tcloud.lock beside the copy, written by
kario-tcloud's vendor.py): the commit it was copied from and the SHA-256 of its files, so that a change made to the
copy instead of to kario-tcloud is found.

  python3 -m kario_tcloud.vendored [LOCK]   the copy this module is in against LOCK (default: kario-tcloud.lock
                                            beside it)
"""

import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def files(d):
    d = Path(d)
    return sorted(p for p in d.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")


def digest(d):
    """The SHA-256 of sha256sum's lines of every file under d (paths relative to d, sorted)."""
    d = Path(d)
    lines = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(d).as_posix()}\n" for p in files(d))
    return hashlib.sha256(lines.encode()).hexdigest()


def read_lock(path):
    out = {}
    for line in Path(path).read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def check(lock, d=HERE):
    """"" when the copy d is what lock names, else what differs."""
    want = read_lock(lock)
    if not want.get("commit") or not want.get("files"):
        return f"{lock}: no commit= or files="
    have = digest(d)
    if have != want["files"]:
        return (f"{d} is not kario-tcloud {want['commit'][:12]} as {lock} says (files {have[:12]}, not "
                f"{want['files'][:12]}): change kario-tcloud and vendor it again (its vendor.py), not the copy")
    return ""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    lock = Path(argv[0]) if argv else HERE.parent / "kario-tcloud.lock"
    if not lock.exists():
        print(f"kario-tcloud: no {lock}", file=sys.stderr)
        return 2
    err = check(lock)
    if err:
        print(f"kario-tcloud: {err}", file=sys.stderr)
        return 1
    v = read_lock(lock)
    print(f"kario-tcloud {v.get('version', '?')} at {v['commit'][:12]}, as {lock.name} says")
    return 0


if __name__ == "__main__":
    sys.exit(main())
