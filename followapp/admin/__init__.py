"""Admin console: API client with local backup mirror, CLI and local web UI."""

import functools
import hashlib
import os

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

# the console page's policy, the same served locally (admin/web.py) and by the server
# (server/routes/console.py): inline style attributes are in the markup; the QR code is
# read from a blob: URL of the picked file and kept as a data: URL
CONSOLE_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
               "img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; "
               "base-uri 'none'; form-action 'self'")


@functools.lru_cache(maxsize=1)
def console_build():
    """A digest of the console's files: a page open since before a deployment carries the old
    one and the server's overview the new, so the page asks to be reloaded."""
    digest = hashlib.sha256()
    for root, dirs, files in sorted(os.walk(STATIC_DIR)):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(root, name)
            digest.update(os.path.relpath(path, STATIC_DIR).encode())
            with open(path, "rb") as handle:
                digest.update(handle.read())
    return digest.hexdigest()[:12]
