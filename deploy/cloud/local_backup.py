"""deploy/cloud/local/ in a password-protected 7z (AES-256, file names encrypted too: make
local-backup) and back from one on another machine (make local-restore). With it goes a copy
of infra.toml's SSH key pair (from ~/.ssh, kept in local/ssh/: the VM takes no password); a
restore puts the pair back into ~/.ssh when it is missing there. A file not here yet is added,
one here already is left alone (when it differs, it is named: the archive's copy is not taken
over a newer one). The 7z command does the packing when it is installed (no network); else
py7zr, through uv.

    python3 deploy/cloud/local_backup.py --keep-ssh-key      the key pair into local/ssh/
    python3 deploy/cloud/local_backup.py --archive [IN.7z]   IN.7z, or the newest 7z in
                                                             deploy/cloud/local/, else in ~
    python3 deploy/cloud/local_backup.py --restore-dir DIR   an archive unpacked into DIR
    uv run --no-project --with py7zr python deploy/cloud/local_backup.py OUT.7z
    uv run --no-project --with py7zr python deploy/cloud/local_backup.py --restore IN.7z
"""

import fnmatch
import getpass
import os
import shutil
import sys
import tempfile
from pathlib import Path

from infra import settings

LOCAL = Path(os.environ.get("CLOUD_LOCAL") or Path(__file__).resolve().parent / "local")
# what the archive leaves out, and earlier archives
SKIP = ("commandline-tools-*.zip", ".tccli-*", "*.7z")


def ssh_key():
    """infra.toml's SSH key and its .pub, where they are on this machine."""
    key = Path(os.path.expanduser(settings(LOCAL)["ssh"]["key"]))
    return key, key.with_name(key.name + ".pub")


def put(source, target, mode, added, same, differ):
    """source to target unless target is there already (the same, or different: left alone)."""
    if target.exists():
        (same if target.read_bytes() == source.read_bytes() else differ).append(target)
        return
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    target.chmod(mode)
    added.append(target)


def keep_ssh_key():
    """The key pair into local/ssh/, replacing the copy there: what the archive takes along."""
    pair = [path for path in ssh_key() if path.is_file()]
    if len(pair) < 2:
        print("no SSH key pair at %s: the archive goes without one" % ssh_key()[0])
        return
    folder = LOCAL / "ssh"
    folder.mkdir(mode=0o700, exist_ok=True)
    for path, mode in zip(pair, (0o600, 0o644)):
        shutil.copyfile(path, folder / path.name)
        (folder / path.name).chmod(mode)
    print("the SSH key pair goes along (local/ssh/)")


def newest_archive(given=""):
    if given:
        return Path(given).expanduser()
    found = sorted(LOCAL.glob("*.7z"), key=lambda p: p.stat().st_mtime) or \
        sorted(Path.home().glob("followapp-local-*.7z"), key=lambda p: p.stat().st_mtime)
    if not found:
        sys.exit("no 7z in %s or ~/followapp-local-*.7z: LOCAL_BACKUP=<the 7z of make local-backup>" % LOCAL)
    return found[-1]


def restore_dir(unpacked):
    """Merge an unpacked archive (its deploy/cloud/local/, or local/ of the 7z command) into
    local/, then the SSH key pair into ~/.ssh."""
    unpacked = Path(unpacked)
    source = next((p for p in (unpacked / "deploy" / "cloud" / "local", unpacked / "local") if p.is_dir()), None)
    if source is None:
        sys.exit("no archive of make local-backup (no local/ in it)")
    LOCAL.mkdir(mode=0o700, exist_ok=True)
    LOCAL.chmod(0o700)
    added, same, differ = [], [], []
    for path in sorted(source.rglob("*")):
        if path.is_file():
            put(path, LOCAL / path.relative_to(source), 0o600, added, same, differ)
    print("%s: %d files added, %d the same here already" % (LOCAL, len(added), len(same)))
    key, pub = ssh_key()
    copies = [(LOCAL / "ssh" / target.name, target, mode) for target, mode in ((key, 0o600), (pub, 0o644))]
    if all(path.is_file() for path, _, _ in copies):
        key_added = []
        for path, target, mode in copies:
            put(path, target, mode, key_added, [], differ)
        print("the SSH key %s: %s" % (key, "added" if key_added else "here already"))
    else:
        print("no SSH key in the archive (one from before it took the key along)")
    if differ:
        print("left alone, different here (move one away to take the archive's): " + ", ".join(map(str, differ)))


def py7zr_restore(archive_path):
    import py7zr
    password = getpass.getpass("the archive's password: ")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            with py7zr.SevenZipFile(archive_path, "r", password=password) as archive:
                archive.extractall(tmp)
        except Exception as e:  # a wrong password comes out of py7zr as one of several errors
            sys.exit("%s: cannot open it (wrong password?): %s" % (archive_path, type(e).__name__))
        restore_dir(tmp)


def py7zr_backup(out):
    import py7zr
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


def main():
    command, rest = sys.argv[1], sys.argv[2:]
    if command == "--keep-ssh-key":
        keep_ssh_key()
    elif command == "--archive":
        print(newest_archive(rest[0] if rest else ""))
    elif command == "--restore-dir":
        restore_dir(rest[0])
    elif command == "--restore":
        py7zr_restore(newest_archive(rest[0] if rest else ""))
    else:
        py7zr_backup(Path(command).expanduser())


if __name__ == "__main__":
    main()
