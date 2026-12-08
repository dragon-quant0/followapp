"""deploy/cloud/local/ in a password-protected 7z (AES-256, file names encrypted too) when
7z itself is not installed; make local-backup runs it through uv with py7zr.

    uv run --no-project --with py7zr python deploy/cloud/local_backup.py OUT.7z
"""

import fnmatch
import getpass
import sys
from pathlib import Path

import py7zr

LOCAL = Path(__file__).resolve().parent / "local"
# what the 7z of make local-backup leaves out too, and earlier archives
SKIP = ("commandline-tools-*.zip", ".tccli-*", "*.7z")


def main():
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
