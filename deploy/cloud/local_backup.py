"""deploy/cloud/local/ in a password-protected 7z (AES-256, file names encrypted too) when
7z itself is not installed (make local-backup), and back from one on another machine
(make local-restore): a file not here yet is added, one here already is left alone (when it
differs, it is named: the archive's copy is not taken over a newer one). Without IN.7z the
newest 7z in deploy/cloud/local/, else the newest ~/followapp-local-*.7z.

    uv run --no-project --with py7zr python deploy/cloud/local_backup.py OUT.7z
    uv run --no-project --with py7zr python deploy/cloud/local_backup.py --restore [IN.7z]
"""

import fnmatch
import getpass
import shutil
import sys
import tempfile
from pathlib import Path

import py7zr

LOCAL = Path(__file__).resolve().parent / "local"
# what the 7z of make local-backup leaves out too, and earlier archives
SKIP = ("commandline-tools-*.zip", ".tccli-*", "*.7z")


def newest_archive():
    found = sorted(LOCAL.glob("*.7z"), key=lambda p: p.stat().st_mtime) or \
        sorted(Path.home().glob("followapp-local-*.7z"), key=lambda p: p.stat().st_mtime)
    if not found:
        sys.exit("no 7z in %s or ~/followapp-local-*.7z: LOCAL_BACKUP=<the 7z of make local-backup>" % LOCAL)
    print("from %s" % found[-1])
    return found[-1]


def restore(archive_path):
    password = getpass.getpass("the archive's password: ")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            with py7zr.SevenZipFile(archive_path, "r", password=password) as archive:
                archive.extractall(tmp)
        except Exception as e:  # a wrong password comes out of py7zr as one of several errors
            sys.exit("%s: cannot open it (wrong password?): %s" % (archive_path, type(e).__name__))
        # this script's archives hold deploy/cloud/local/, those of the 7z command local/
        source = next((p for p in (Path(tmp) / "deploy" / "cloud" / "local", Path(tmp) / "local") if p.is_dir()), None)
        if source is None:
            sys.exit("%s is no archive of make local-backup (no deploy/cloud/local/ in it)" % archive_path)
        LOCAL.mkdir(mode=0o700, exist_ok=True)
        LOCAL.chmod(0o700)
        added, same, differ = [], 0, []
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            target = LOCAL / path.relative_to(source)
            if target.exists():
                if target.read_bytes() == path.read_bytes():
                    same += 1
                else:
                    differ.append(str(target.relative_to(LOCAL)))
                continue
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            target.chmod(0o600)
            added.append(str(target.relative_to(LOCAL)))
    print("%s: %d files added, %d the same here already" % (LOCAL, len(added), same))
    if differ:
        print("left alone, different here (move one away to take the archive's): " + ", ".join(differ))


def main():
    if sys.argv[1] == "--restore":
        restore(Path(sys.argv[2]).expanduser() if len(sys.argv) > 2 else newest_archive())
        return
    out = Path(sys.argv[1]).expanduser()
    password = getpass.getpass("the archive's password: ")
    if not password or password != getpass.getpass("again: "):
        sys.exit("the passwords differ (or are empty)")
    files = [path for path in sorted(LOCAL.rglob("*"))
             if path.is_file() and not any(fnmatch.fnmatch(path.name, pattern) for pattern in SKIP)]
    with py7zr.SevenZipFile(out, "w", password=password, header_encryption=True) as archive:
        for path in files:
            archive.write(path, "deploy/cloud/local/" + str(path.relative_to(LOCAL)))
    out.chmod(0o600)
    print("%s: %d files; copy it to a USB drive or a second disk, keep the password in a password manager"
          % (out, len(files)))


if __name__ == "__main__":
    main()
