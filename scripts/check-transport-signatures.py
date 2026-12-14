#!/usr/bin/env python3
"""The transport profile's signature list is one asset, kept in the lifecycle's library.

Owner, 2026-12-14: the TLS 1.3 signature schemes a RealityEngine endpoint offers
are kept as an asset library entry within the localAssetStorageStack lifecycle
service, `lifecycle/library/transport-profile/signature-algorithms.json`, which
serves it at `GET /library/transport-profile/signature-algorithms` with the
SHA-256 of its RFC 8785 form. `config/transport-profile.json`
`tls.signatureAlgorithms` names that entry by name, version and SHA-256.

This gate fails when:
  - the profile's reference and the library entry disagree (an edit to one
    without the other);
  - an engine that sets the list itself carries anything but the entry's
    OpenSSL string. Today that is RealityEngine_LSP `src/tls.lisp`
    `+tls-signature-algorithms+` (RealityEngine_LSP#245) and RealityEngine_CPP
    `src/http.cpp` `kProfileSigalgs`. Go offers crypto/tls's defaults, the
    source of the entry. Scala and Rust set no list and offer their TLS
    library's default, which LibreSSL clients accept today.

Siblings are read from the workspace (RE_WORKSPACE, else this checkout's parent).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

CI = Path(__file__).resolve().parents[1]
WORKSPACE = Path(os.environ.get("RE_WORKSPACE") or CI.parent)
PROFILE = CI / "config" / "transport-profile.json"
ENTRY = WORKSPACE / "localAssetStorageStack" / "lifecycle" / "library" / "transport-profile" / "signature-algorithms.json"
LSP_TLS = WORKSPACE / "RealityEngine_LSP" / "src" / "tls.lisp"
LSP_CONSTANT = re.compile(r'\(defparameter \+tls-signature-algorithms\+\s+"([^"]*)"\)')
CPP_HTTP = WORKSPACE / "RealityEngine_CPP" / "src" / "http.cpp"
CPP_CONSTANT = re.compile(r'constexpr const char\* kProfileSigalgs =\s*"([^"]*)";')


def canonical(value) -> str:
    """RFC 8785 for the JSON the library holds: objects, arrays, strings, integers."""
    if isinstance(value, dict):
        return "{" + ",".join(f"{json.dumps(k, ensure_ascii=False)}:{canonical(value[k])}"
                              for k in sorted(value, key=lambda k: k.encode("utf-16-be"))) + "}"
    if isinstance(value, list):
        return "[" + ",".join(canonical(v) for v in value) + "]"
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return json.dumps(value, ensure_ascii=False)
    raise TypeError(f"the library holds no {type(value).__name__}")


def problems() -> list[str]:
    out: list[str] = []
    if not ENTRY.is_file():
        return [f"the library entry is missing: {ENTRY} (check out localAssetStorageStack beside RealityEngine_CI)"]
    entry = json.loads(ENTRY.read_text())
    sha = hashlib.sha256(canonical(entry).encode()).hexdigest()
    ref = json.loads(PROFILE.read_text()).get("tls", {}).get("signatureAlgorithms") or {}
    if ref.get("entry") != entry.get("name"):
        out.append(f"profile: tls.signatureAlgorithms.entry {ref.get('entry')!r} is not the library entry {entry.get('name')!r}")
    if ref.get("version") != entry.get("version"):
        out.append(f"profile: tls.signatureAlgorithms.version {ref.get('version')!r}, library {entry.get('version')!r}")
    if ref.get("sha256") != sha:
        out.append(f"profile: tls.signatureAlgorithms.sha256 {ref.get('sha256')!r}, library {sha}")
    schemes = entry.get("openssl", "").split(":")
    if len(schemes) != len(entry.get("iana") or []):
        out.append("library: openssl and iana do not name the same number of schemes")
    if LSP_TLS.is_file():
        m = LSP_CONSTANT.search(LSP_TLS.read_text())
        if not m:
            out.append(f"{LSP_TLS}: +tls-signature-algorithms+ not found")
        elif m.group(1) != entry.get("openssl"):
            out.append(f"RealityEngine_LSP +tls-signature-algorithms+ is not the library entry:\n  lsp     {m.group(1)}\n  library {entry.get('openssl')}")
    else:
        out.append(f"{LSP_TLS} is missing (check out RealityEngine_LSP beside RealityEngine_CI)")
    if CPP_HTTP.is_file():
        m = CPP_CONSTANT.search(CPP_HTTP.read_text())
        if not m:
            out.append(f"{CPP_HTTP}: kProfileSigalgs not found")
        elif m.group(1) != entry.get("openssl"):
            out.append(f"RealityEngine_CPP kProfileSigalgs is not the library entry:\n  cpp     {m.group(1)}\n  library {entry.get('openssl')}")
    else:
        out.append(f"{CPP_HTTP} is missing (check out RealityEngine_CPP beside RealityEngine_CI)")
    return out


def main() -> int:
    found = problems()
    for p in found:
        print(f"FAIL {p}")
    if found:
        return 1
    print("transport signature list: the profile, the lifecycle library, RealityEngine_LSP and RealityEngine_CPP agree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
