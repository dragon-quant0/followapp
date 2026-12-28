"""The release version in every file that carries it.

    python3 deploy/version.py          shows it (and where it differs)
    python3 deploy/version.py 1.0.1    sets it everywhere (make version V=1.0.1)

make release then publishes the app at that version (docs/09_ci.md)."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# file, the version as group 1, how many places
PLACES = [
    ("pyproject.toml", r'^version = "([0-9.]+)"', 1),
    ("followapp/__init__.py", r'^__version__ = "([0-9.]+)"', 1),
    ("mobile/app.config.ts", r'APP_VERSION \?\? "([0-9.]+)"', 1),
    ("mobile/package.json", r'^  "version": "([0-9.]+)"', 1),
    # the lock's own entry and its root package's (the first one nested in "packages")
    ("mobile/package-lock.json", r'^  "version": "([0-9.]+)"', 1),
    ("mobile/package-lock.json", r'^      "version": "([0-9.]+)"', 1),
    (".github/workflows/apps.yml", r"vars\.APP_VERSION \|\| '([0-9.]+)'", 2),
    ("uv.lock", r'^name = "followapp"\nversion = "([0-9.]+)"', 1),
]


def found():
    """[(file, versions found)] in PLACES' order."""
    out = []
    for name, pattern, count in PLACES:
        versions = re.findall(pattern, (ROOT / name).read_text(), re.M)
        if len(versions) < count:
            sys.exit("%s: the version not found where expected" % name)
        out.append((name, versions[:count]))
    return out


def main():
    if len(sys.argv) < 2:
        places = found()
        versions = {v for _, vs in places for v in vs}
        if len(versions) == 1:
            print(versions.pop())
        else:
            for name, vs in places:
                print("%s: %s" % (name, ", ".join(vs)))
            sys.exit("the files differ: make version V=x.y.z")
        return
    new = sys.argv[1]
    if not re.fullmatch(r"\d+\.\d+\.\d+", new):
        sys.exit("a version is x.y.z, not %s" % new)
    for name, pattern, count in PLACES:
        path = ROOT / name
        text = path.read_text()
        changed, n = re.subn(pattern, lambda m: m.group(0)[:m.start(1) - m.start(0)] + new + m.group(0)[m.end(1) - m.start(0):],
                             text, count=count, flags=re.M)
        if n != count:
            sys.exit("%s: %d of %d places found" % (name, n, count))
        path.write_text(changed)
    print("%s everywhere; commit and push, then make release" % new)


if __name__ == "__main__":
    main()
