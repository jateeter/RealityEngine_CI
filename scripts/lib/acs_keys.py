#!/usr/bin/env python3
"""Per-instance ACS signing keys (SURFACE_SPEC 1.7.0, RealityEngine_CI#1175).

Each voter signs its ACS vote with a key of its own (INSTANCE_ACS_KEY_FILE),
and Manager verifies with the map of every instance's key
(RE_ACS_INSTANCE_KEYS_FILE). A key belongs to an instance UUID, as the clock
does, and is kept across universes beside it: $RE_INSTANCE_STATE_DIR/acs-keys/
(default ~/.reality-engine/acs-keys/), each file 0600 in a 0700 directory.

    acs_keys.py ensure <uuid>   print the instance's key file, creating it, and
                                rewrite the map
    acs_keys.py map             print the map file, rewriting it
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import secrets
import sys
from pathlib import Path

UUID_RE = re.compile(r"^[0-9A-Za-z-]{1,64}$")
HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def keys_dir() -> Path:
    base = Path(os.environ.get("RE_INSTANCE_STATE_DIR") or Path.home() / ".reality-engine")
    d = base / "acs-keys"
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    return d


def write_private(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def rewrite_map(d: Path) -> Path:
    keys = {}
    for f in sorted(d.glob("*.key")):
        hex_key = f.read_text().strip()
        if HEX_RE.match(hex_key):
            keys[f.stem] = hex_key
    out = d / "instance-keys.json"
    write_private(out, json.dumps(keys, indent=2, sort_keys=True) + "\n")
    return out


def ensure(uuid: str) -> Path:
    if not UUID_RE.match(uuid):
        raise SystemExit(f"acs_keys: not an instance UUID: {uuid!r}")
    d = keys_dir()
    with open(d / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = d / f"{uuid}.key"
        if not (path.exists() and HEX_RE.match(path.read_text().strip())):
            write_private(path, secrets.token_hex(32) + "\n")
        rewrite_map(d)
    return path


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "ensure":
        print(ensure(argv[1]))
        return 0
    if argv == ["map"]:
        d = keys_dir()
        with open(d / ".lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            print(rewrite_map(d))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
