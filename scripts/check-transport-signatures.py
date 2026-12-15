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
  - an engine carries anything but the entry's list. mTLS is the required
    standard (owner, 2026-12-14), so every engine but Go sets it:
    RealityEngine_LSP `src/tls.lisp` `+tls-signature-algorithms+`
    (RealityEngine_LSP#245) and RealityEngine_CPP `src/http.cpp`
    `kProfileSigalgs` as the OpenSSL string; RealityEngine_Rust `src/tls.rs`
    `PROFILE_SIGNATURE_SCHEMES` and RealityEngine_Scala `LaneTls.SignatureSchemes`
    (both sbt builds) as the IANA names joined by `:`. Go offers crypto/tls's
    defaults, the source of the entry.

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
RUST_TLS = WORKSPACE / "RealityEngine_Rust" / "src" / "tls.rs"
RUST_CONSTANT = re.compile(r'pub const PROFILE_SIGNATURE_SCHEMES: &str =\s*"([^"]*)";')
SCALA_TLS = [WORKSPACE / "RealityEngine_Scala" / sub / "src" / "main" / "scala" / "com" / "realityengine" / "tls" / "LaneTls.scala"
             for sub in (".", "perception-engine")]
SCALA_CONSTANT = re.compile(r'val SignatureSchemes: String =\s*"([^"]*)"')
# Go's crypto/tls cannot set the list (RealityEngine_GO#76); a Go listener is
# reached on the lane through this OpenSSL front, which sets it.
GO_FRONT = CI / "scripts" / "lib" / "tls_front.py"
GO_FRONT_CONSTANT = re.compile(r'^PROFILE_SIGALGS = "([^"]*)"$', re.M)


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
    m = GO_FRONT_CONSTANT.search(GO_FRONT.read_text()) if GO_FRONT.is_file() else None
    if not GO_FRONT.is_file():
        out.append(f"{GO_FRONT} is missing")
    elif not m:
        out.append(f"{GO_FRONT}: PROFILE_SIGALGS not found")
    elif m.group(1) != entry.get("openssl"):
        out.append(f"RealityEngine_CI tls_front.py PROFILE_SIGALGS (Go's lane front) is not the library entry:\n  front   {m.group(1)}\n  library {entry.get('openssl')}")
    iana = ":".join(entry.get("iana") or [])
    for repo, path, pattern, name in [("RealityEngine_Rust", RUST_TLS, RUST_CONSTANT, "PROFILE_SIGNATURE_SCHEMES")] + \
            [("RealityEngine_Scala", p, SCALA_CONSTANT, "LaneTls.SignatureSchemes") for p in SCALA_TLS]:
        if not path.is_file():
            out.append(f"{path} is missing (check out {repo} beside RealityEngine_CI)")
            continue
        m = pattern.search(path.read_text())
        if not m:
            out.append(f"{path}: {name} not found")
        elif m.group(1) != iana:
            out.append(f"{repo} {name} ({path.relative_to(WORKSPACE)}) is not the library entry:\n  {repo}  {m.group(1)}\n  library {iana}")
    return out


def main() -> int:
    found = problems()
    for p in found:
        print(f"FAIL {p}")
    if found:
        return 1
    print("transport signature list: the profile, the lifecycle library, and the lists set for the five voters (LSP, C++, Rust, Scala, and Go's lane front) agree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
