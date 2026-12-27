#!/usr/bin/python3
"""mac-ipad-control launcher. Load a local release with isolated Python."""

import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path


def verify(path, directory):
    s = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(s.st_mode) or s.st_mode & 0o022 or s.st_uid != os.geteuid():
        raise SystemExit("Unexpected file type, owner or permissions in the local installation.")


def release_id(files):
    manifest = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:20]


def verify_release(package, name):
    verify(package, True)
    files = {}
    for item in package.iterdir():
        verify(item, False)
        if item.suffix not in (".py", ".dylib") or item.stat().st_size > 4_000_000:
            raise SystemExit("Unexpected file in local release.")
        files[item.name] = item.read_bytes()
    required = {"__init__.py", "server.py", "pixels.dylib"}
    if not required.issubset(files) or release_id(files) != name:
        raise SystemExit("Local release is incomplete or changed. Review before reinstalling.")


def launch():
    os.umask(0o077)
    sys.dont_write_bytecode = True
    base = Path.home() / "Library/Application Support/Local iPad Control"
    verify(base, True)
    marker = base / "active-release"
    verify(marker, False)
    name = marker.read_text().strip()
    if not re.fullmatch(r"[a-f0-9]{20}", name):
        raise SystemExit("Invalid local release.")
    root = base / "releases" / name
    for item in (root.parent, root):
        verify(item, True)
    verify_release(root / "ipad_control", name)
    sys.path.insert(0, str(root))
    from ipad_control.server import main

    if sys.argv[1:] not in ([], ["--wechat-only"]):
        raise SystemExit("Unexpected launcher arguments.")
    main(compat=bool(sys.argv[1:]))


if __name__ == "__main__":
    launch()
