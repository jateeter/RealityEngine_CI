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
  - any site that sets the list carries anything but the entry's list (SITES
    below). Owner, 2026-12-14: mTLS is the required standard and no endpoint
    offers its TLS library's default (RealityEngine_CI#1059). The sites are
    the five voters (LSP and C++ as the OpenSSL string, Rust and both Scala
    builds as the IANA names joined by `:`; Go, whose crypto/tls cannot set
    the list, through tls_front.py's front and egress relay), this
    repository's endpoints (the instance registry, the lane tls-proxy, the
    observability fronts, the release's Ollama front, the MCP gateway), and
    the siblings' (Manager and the TypeScript PE, localAIStack, the LangChain
    A2A service, PIM, dokieli's nginx, the OpenClaw CDP proxy), and the
    third-party listeners that cannot set it in code (RealityEngine_CI#1062):
    both Solid Community Servers, PIM's bootstrap, the native OpenClaw gateway
    and Redis read it from an OpenSSL config through OPENSSL_CONF, and Qdrant
    (rustls) sits behind an nginx front. A site must be found at least the
    number of times its row says.

`--sites` prints every file the gate reads, workspace-relative, for its tests.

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
# Every site that sets the list (owner, 2026-12-14: no endpoint offers its TLS
# library's default; RealityEngine_CI#1059): (repository, path in it, what it
# is, the pattern, the minimum number of matches, the form). Every match must be
# the entry, in the form named: "openssl" (OpenSSL's names, `openssl`) or "iana"
# (the IANA names, `iana`). A site whose repository is not checked out beside
# RealityEngine_CI is a failure, never a skip.
PY_CONST = r'^PROFILE_SIGALGS = "([^"]*)"$'
JS_CONST = r"^(?:export )?const PROFILE_SIGALGS = '([^']*)';$"
NGINX = r"^\s*(?:proxy_|grpc_)?ssl_conf_command\s+(?:Client)?SignatureAlgorithms\s+([^;\s]+);"
# An OpenSSL config read through OPENSSL_CONF (system_default): both lines.
OPENSSL_CNF = r"^(?:Client)?SignatureAlgorithms = (\S+)$"
SITES = [
    ("RealityEngine_LSP", "src/tls.lisp", "+tls-signature-algorithms+",
     r'\(defparameter \+tls-signature-algorithms\+\s+"([^"]*)"\)', 1, "openssl"),
    ("RealityEngine_CPP", "src/http.cpp", "kProfileSigalgs", r'constexpr const char\* kProfileSigalgs =\s*"([^"]*)";', 1, "openssl"),
    ("RealityEngine_Rust", "src/tls.rs", "PROFILE_SIGNATURE_SCHEMES",
     r'pub const PROFILE_SIGNATURE_SCHEMES: &str =\s*"([^"]*)";', 1, "iana"),
    ("RealityEngine_Scala", "src/main/scala/com/realityengine/tls/LaneTls.scala", "LaneTls.SignatureSchemes",
     r'val SignatureSchemes: String =\s*"([^"]*)"', 1, "iana"),
    ("RealityEngine_Scala", "perception-engine/src/main/scala/com/realityengine/tls/LaneTls.scala", "LaneTls.SignatureSchemes",
     r'val SignatureSchemes: String =\s*"([^"]*)"', 1, "iana"),
    # Go's crypto/tls cannot set the list (RealityEngine_GO#76): its listeners and
    # its outbound calls go through this OpenSSL front and its egress relay.
    ("RealityEngine_CI", "scripts/lib/tls_front.py", "tls_front.py PROFILE_SIGALGS (Go's lane front and egress relay)", PY_CONST, 1, "openssl"),
    ("RealityEngine_CI", "scripts/lib/re_tls_server.py", "re_tls_server.py PROFILE_SIGALGS (the instance registry, the OpenAPI portal)", PY_CONST, 1, "openssl"),
    ("RealityEngine_CI", "scripts/lib/tls_proxy_lane_conf.py", "tls_proxy_lane_conf.py PROFILE_SIGALGS (the lane tls-proxy)", PY_CONST, 1, "openssl"),
    ("RealityEngine_CI", "scripts/lib/obs_front_conf.py", "obs_front_conf.py PROFILE_SIGALGS (Loki, Prometheus, Grafana fronts)", PY_CONST, 1, "openssl"),
    ("RealityEngine_CI", "release/ollama-tls-front.mjs", "ollama-tls-front.mjs PROFILE_SIGALGS (the release's Ollama front)", JS_CONST, 1, "openssl"),
    ("RealityEngine_CI", "mcp/src/lane-tls.js", "mcp lane-tls.js PROFILE_SIGALGS (the MCP gateway)", JS_CONST, 1, "openssl"),
    ("RealityEngine_Manager", "visualizer/backend/src/laneTls.ts", "visualizer laneTls.ts PROFILE_SIGALGS", JS_CONST, 1, "openssl"),
    ("RealityEngine_Manager", "perception-engine/backend/src/laneTls.ts", "TypeScript PE laneTls.ts PROFILE_SIGALGS", JS_CONST, 1, "openssl"),
    ("localAIStack", "services/api/core/lane_tls.py", "lane_tls.py PROFILE_SIGALGS (the API, its clients, Ollama's front)", PY_CONST, 1, "openssl"),
    ("localLangChainStack", "lane_tls.py", "lane_tls.py PROFILE_SIGALGS (the A2A listener and clients)", PY_CONST, 1, "openssl"),
    ("OpenCommons-Health---Personal-Information-Management", "src/laneTls.ts", "laneTls.ts PROFILE_SIGALGS", JS_CONST, 1, "openssl"),
    ("localAssetStorageStack", "dokieli/nginx.conf", "dokieli nginx SignatureAlgorithms", NGINX, 2, "openssl"),
    ("localOpenClawStack", "docker/browser/cdp-proxy-tls.conf", "CDP proxy nginx SignatureAlgorithms", NGINX, 2, "openssl"),
    # Third-party listeners (RealityEngine_CI#1062): an OpenSSL config where the
    # program has no setting, a front where its TLS library has none.
    ("localAssetStorageStack", "css/openssl-profile.cnf", "assets-css OPENSSL_CONF", OPENSSL_CNF, 2, "openssl"),
    ("OpenCommons-Health---Personal-Information-Management", "config/openssl-profile.cnf",
     "PIM's CSS and bootstrap OPENSSL_CONF", OPENSSL_CNF, 2, "openssl"),
    ("localOpenClawStack", "scripts/lib/openssl-profile.cnf", "native OpenClaw gateway OPENSSL_CONF", OPENSSL_CNF, 2, "openssl"),
    ("localAIStack", "config/openssl-profile.cnf", "Redis OPENSSL_CONF", OPENSSL_CNF, 2, "openssl"),
    ("localAIStack", "config/qdrant-front.conf", "Qdrant's front (REST and gRPC, both hops)", NGINX, 8, "openssl"),
    ("RealityEngine_CI", "release/config/openssl-profile.cnf", "release OPENSSL_CONF (CSSes, PIM's bootstrap, Redis)",
     OPENSSL_CNF, 2, "openssl"),
    ("RealityEngine_CI", "release/config/qdrant-front.conf", "release Qdrant's front (vendored)", NGINX, 8, "openssl"),
]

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
    forms = {"openssl": entry.get("openssl"), "iana": ":".join(entry.get("iana") or [])}
    for repo, rel, name, pattern, least, form in SITES:
        path = (CI if repo == "RealityEngine_CI" else WORKSPACE / repo) / rel
        if not path.is_file():
            out.append(f"{repo}/{rel} is missing (check out {repo} beside RealityEngine_CI)")
            continue
        found = re.findall(pattern, path.read_text(), re.M)
        if len(found) < least:
            out.append(f"{repo}/{rel}: {name} not found ({len(found)} of {least})")
            continue
        for value in found:
            if value != forms[form]:
                out.append(f"{repo} {name} ({rel}) is not the library entry:\n  {repo}  {value}\n  library {forms[form]}")
    return out


def main() -> int:
    if sys.argv[1:] == ["--sites"]:
        # For the gate's tests: every file it reads, workspace-relative.
        for repo, rel, *_ in SITES:
            print(f"{repo}/{rel}")
        return 0
    found = problems()
    for p in found:
        print(f"FAIL {p}")
    if found:
        return 1
    print(f"transport signature list: the profile, the lifecycle library and the {len(SITES)} sites that set the list agree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
