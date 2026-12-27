#!/usr/bin/env python3
"""Cross-repository documentation audit, indexer, and mechanical validator (#1081, #611).

Implements the deterministic tooling for docs/DOCUMENTATION_SWEEP_PLAN.md:
  - baseline (DOC-01): freeze commit/branch, wiki gitlink, release manifests,
    dirty-state notes, and explicit exclusions across the suite.
  - index    (DOC-02): enumerate and classify tracked documentation assets with
    repo, path, revision, role, authority, and reviewStatus.
  - check    (DOC-03 + #611): validate local/sibling links, heading anchors,
    exact filename case (case-sensitive even on APFS), master/pointer integrity,
    deliberately historical links, optional remote links (bounded retries,
    categorizing unreachable targets as unavailable rather than passing),
    current-scope conflicts, and root workspace CLAUDE.md staleness (#611).

Exit codes:
  0  All executed checks passed with no blocking findings or unavailable targets
     (or --report-only was requested).
  1  One or more blocking findings detected.
  2  One or more required/checked targets were unavailable or inaccessible
     (never reported as passing).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

CI_DIR_DEFAULT = pathlib.Path(os.path.abspath(__file__)).parent.parent
if str(CI_DIR_DEFAULT / "scripts" / "lib") not in sys.path:
    sys.path.insert(0, str(CI_DIR_DEFAULT / "scripts" / "lib"))

try:
    from voting_set import QUORUM_NAME, VOTING_RUNTIMES
except Exception:  # pragma: no cover - fallback only if lib moved
    VOTING_RUNTIMES = ("cpp", "lsp", "scala", "rust", "go")
    QUORUM_NAME = "5-of-5"

# Canonical 15 current/related repositories (per RealityEngine_CI/README.md)
# plus the separately scoped historical prototype (RealityEngine_AI).
CURRENT_REPOS: list[dict[str, Any]] = [
    {"name": "RealityEngine_CI", "role": "control-plane", "optional": False, "aliases": []},
    {"name": "RealityEngine_Manager", "role": "control-plane-ui-ts-pe", "optional": False, "aliases": []},
    {"name": "RealityEngine_Machines", "role": "machine-corpus", "optional": False, "aliases": []},
    {"name": "RealityEngine_CPP", "role": "voter-runtime", "optional": False, "aliases": []},
    {"name": "RealityEngine_LSP", "role": "voter-runtime", "optional": False, "aliases": []},
    {"name": "RealityEngine_Scala", "role": "voter-runtime", "optional": False, "aliases": []},
    {"name": "RealityEngine_Rust", "role": "voter-runtime", "optional": False, "aliases": []},
    {"name": "RealityEngine_GO", "role": "voter-runtime", "optional": False, "aliases": []},
    {"name": "localAIStack", "role": "support-ai", "optional": False, "aliases": []},
    {"name": "localOpenClawStack", "role": "legacy-agent-provider", "optional": False, "aliases": []},
    {"name": "localLangChainStack", "role": "a2a-agent-provider", "optional": False, "aliases": []},
    {"name": "localHealthkitBridge", "role": "healthkit-bridge", "optional": False, "aliases": []},
    {"name": "OpenCommons-Health---Personal-Information-Management", "role": "health-pim", "optional": False, "aliases": []},
    {"name": "localAssetStorageStack", "role": "asset-storage", "optional": False, "aliases": []},
    {
        "name": "localBACnetStack",
        "role": "optional-bacnet-provider",
        "optional": True,
        "aliases": ["localBACnetSstack"],
    },
]

HISTORICAL_REPOS: list[dict[str, Any]] = [
    {"name": "RealityEngine_AI", "role": "historical-prototype", "optional": True, "aliases": []},
]

# Registered single-master governance contracts (mirrors scripts/check-surface-specs.sh).
DEFAULT_POINTER_CONTRACTS: list[tuple[str, list[tuple[str, str]]]] = [
    (
        "SURFACE_SPEC.md",
        [
            ("RealityEngine_CPP", "SURFACE_SPEC.md"),
            ("RealityEngine_LSP", "SURFACE_SPEC.md"),
            ("RealityEngine_Scala", "SURFACE_SPEC.md"),
            ("RealityEngine_Manager", "SURFACE_SPEC.md"),
        ],
    ),
    (
        "docs/ARBITER_CONTRACT.md",
        [
            ("RealityEngine_Machines", "docs/ARBITER_CONTRACT.md"),
            ("RealityEngine_CPP", "docs/ARBITER_CONTRACT.md"),
            ("RealityEngine_LSP", "docs/ARBITER_CONTRACT.md"),
            ("RealityEngine_Scala", "docs/ARBITER_CONTRACT.md"),
            ("RealityEngine_Manager", "docs/ARBITER_CONTRACT.md"),
        ],
    ),
    ("docs/PE_METRICS_CONTRACT.md", [("RealityEngine_Machines", "docs/PE_METRICS_CONTRACT.md")]),
    ("docs/SEMANTIC_AUDIT_CONTRACT.md", [("RealityEngine_Machines", "docs/SEMANTIC_AUDIT_CONTRACT.md")]),
    ("docs/SEMANTIC_GUARDRAIL_CONTRACT.md", [("RealityEngine_Machines", "docs/SEMANTIC_GUARDRAIL_CONTRACT.md")]),
    (
        "ARBITER_ARCHITECTURE.md",
        [
            ("RealityEngine_CPP", "ARBITER_ARCHITECTURE.md"),
            ("RealityEngine_LSP", "ARBITER_ARCHITECTURE.md"),
            ("RealityEngine_Scala", "ARBITER_ARCHITECTURE.md"),
        ],
    ),
    (
        "MACHINE_CONCEPT.md",
        [
            ("RealityEngine_CPP", "MACHINE_CONCEPT.md"),
            ("RealityEngine_LSP", "MACHINE_CONCEPT.md"),
            ("RealityEngine_Scala", "MACHINE_CONCEPT.md"),
        ],
    ),
    (
        "docs/INTEGRATION_ARCHITECTURE.md",
        [
            ("RealityEngine_CPP", "docs/INTEGRATION_ARCHITECTURE.md"),
            ("RealityEngine_LSP", "docs/INTEGRATION_ARCHITECTURE.md"),
            ("RealityEngine_Scala", "perception-engine/docs/INTEGRATION_ARCHITECTURE.md"),
        ],
    ),
    (
        "docs/BUILD_CONTROL_CONTRACT.md",
        [
            ("RealityEngine_CPP", "BUILD_CONTROL_CONTRACT.md"),
            ("RealityEngine_LSP", "BUILD_CONTROL_CONTRACT.md"),
            ("RealityEngine_Scala", "BUILD_CONTROL_CONTRACT.md"),
        ],
    ),
]

POINTER_MAX_BYTES = 4096

SKIP_DIR_PARTS = {
    ".git",
    "node_modules",
    "target",
    "build",
    "dist",
    "quicklisp",
    ".venv",
    "venv",
    "__pycache__",
    "vendor",
    "third_party",
    "test-results",
    "playwright-report",
    ".build",
    ".gradle",
    ".metals",
    ".bloop",
}

HISTORICAL_PATH_RE = re.compile(
    r"(?:^|/)(?:releases/release-v0\.0\.[0-9]+|archive/|historical/|deprecated/|legacy/)",
    re.IGNORECASE,
)

# Markdown links: inline [text](target) and reference definitions [id]: target (excluding footnotes [^id]:)
MD_LINK_RE = re.compile(r"(!?)\[([^\]]*)\]\(([^)\n]+)\)")
MD_REF_DEF_RE = re.compile(r"^\s*\[(?!\^)([^\]]+)\]:\s*(\S+)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
HTML_ANCHOR_RE = re.compile(r"""<a\s+[^>]*(?:id|name)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")

# Scope conflict patterns for current (non-historical) normative/guidance docs
SCOPE_CONFLICT_RULES: list[dict[str, Any]] = [
    {
        "id": "stale-surface-copy-policy",
        "pattern": re.compile(
            r"Copies must be byte-identical across|must enforce byte-for-byte\s+equality\s+so\s+doc\s+drift",
            re.IGNORECASE,
        ),
        "message": "Claims SURFACE_SPEC.md is maintained as byte-identical copies; single-master pointer gate (scripts/check-surface-specs.sh) governs.",
        "authority": "RealityEngine_CI/scripts/check-surface-specs.sh",
    },
    {
        "id": "stale-three-engine-quorum",
        "pattern": re.compile(
            r"\b(?:3-of-3\s+(?:quorum|IFRS\s+chain|agreement)|all\s+three\s+(?:native\s+)?engines|three\s+native\s+engines)\b",
            re.IGNORECASE,
        ),
        "message": f"References 3-of-3 / three engines instead of active {QUORUM_NAME} voting set ({', '.join(VOTING_RUNTIMES)}).",
        "authority": "RealityEngine_CI/docs/QUORUM_CONTRACT.md",
    },
    {
        "id": "stale-two-runtime-gate",
        "pattern": re.compile(r"at least two registered engines in the\s+multi-engine job", re.IGNORECASE),
        "message": f"Claims multi-engine conformance requires two registered engines instead of {QUORUM_NAME} voting quorum.",
        "authority": "RealityEngine_CI/docs/QUORUM_CONTRACT.md",
    },
]

ROOT_MAP_STALE_PATTERNS: list[dict[str, Any]] = [
    {
        "id": "root-map-langchain-being-built",
        "pattern": re.compile(r"localLangChainStack\s*\(being built", re.IGNORECASE),
        "message": "Root map still labels localLangChainStack as '(being built' despite active A2A provider implementation.",
        "authority": "RealityEngine_CI/README.md",
    },
    {
        "id": "root-map-openclaw-active-default",
        "pattern": re.compile(r"--openclaw\s+--machine-load|ACP_ENABLED=true", re.IGNORECASE),
        "message": "Root map still presents OpenClaw / ACP_ENABLED=true as the active default workflow (superseded by #847 / #1181).",
        "authority": "RealityEngine_CI/docs/DOCUMENTATION_SWEEP_PLAN.md",
    },
    {
        "id": "root-map-three-engines",
        "pattern": re.compile(r"\b(?:all three engines|3-of-3 IFRS chain)\b", re.IGNORECASE),
        "message": f"Root map retains stale 3-engine reference (active quorum is {QUORUM_NAME}).",
        "authority": "RealityEngine_CI/docs/QUORUM_CONTRACT.md",
    },
    {
        "id": "root-map-plaintext-expected-surfaces",
        "pattern": re.compile(r"-\s+(?:Manager frontend|Manager backend|localAIStack API|OpenClaw gateway):\s+`http\x3a//localhost:", re.IGNORECASE),
        "message": "Root map lists plaintext localhost URLs for expected live surfaces without TLS 1.3 profile note (TRANSPORT_SECURITY.md).",
        "authority": "RealityEngine_CI/docs/TRANSPORT_SECURITY.md",
    },
]


def run_git(repo_dir: pathlib.Path, args: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def resolve_repo_dir(workspace: pathlib.Path, ci_dir: pathlib.Path, spec: dict[str, Any]) -> tuple[pathlib.Path | None, str]:
    """Resolve a repository directory in workspace, honoring aliases."""
    name = spec["name"]
    if name == "RealityEngine_CI" and ci_dir.is_dir():
        return ci_dir, "ci-dir"
    direct = workspace / name
    if direct.is_dir():
        return direct, "direct"
    for alias in spec.get("aliases", []):
        candidate = workspace / alias
        if candidate.is_dir():
            return candidate, f"alias:{alias}"
    return None, "absent"


def pick_git_ref(repo_dir: pathlib.Path, preferred: str | None) -> str | None:
    """Choose the git ref to inspect (origin/main -> origin/master -> HEAD)."""
    candidates = [preferred] if preferred else ["origin/main", "origin/master", "HEAD"]
    for ref in candidates:
        if not ref:
            continue
        rc, _, _ = run_git(repo_dir, ["rev-parse", "--verify", f"{ref}^{{commit}}"])
        if rc == 0:
            return ref
    return None


def git_tracked_files(repo_dir: pathlib.Path, ref: str) -> list[str]:
    rc, out, _ = run_git(repo_dir, ["ls-tree", "-r", "--name-only", ref])
    if rc != 0 or not out:
        return []
    return [line for line in out.splitlines() if line]


def git_read_text(repo_dir: pathlib.Path, ref: str, rel_path: str) -> str | None:
    rc, out, _ = run_git(repo_dir, ["show", f"{ref}:{rel_path}"])
    if rc != 0:
        return None
    return out


def git_blob_size(repo_dir: pathlib.Path, ref: str, rel_path: str) -> int | None:
    rc, out, _ = run_git(repo_dir, ["cat-file", "-s", f"{ref}:{rel_path}"])
    if rc != 0:
        return None
    try:
        return int(out.strip())
    except ValueError:
        return None


def is_excluded_path(rel_path: str) -> tuple[bool, str]:
    parts = pathlib.PurePosixPath(rel_path).parts
    for part in parts[:-1]:
        if part in SKIP_DIR_PARTS:
            return True, f"excluded-dir:{part}"
    return False, ""


def is_doc_asset(rel_path: str) -> bool:
    p = pathlib.PurePosixPath(rel_path)
    name = p.name
    lower = name.lower()
    if lower.endswith(".md") or lower.endswith(".markdown"):
        return True
    if name in {"README", "README.txt", "AGENTS.md", "CLAUDE.md"}:
        return True
    if rel_path.startswith("docs/openapi/") and (lower.endswith(".yaml") or lower.endswith(".yml") or lower.endswith(".json")):
        return True
    if rel_path in {
        "config/transport-inventory.json",
        "config/transport-profile.json",
        "config/shared-service-versions.json",
        "config/insecure-transport-baseline.json",
        "conformance/surface-status.json",
        "conformance/known-failures.json",
    }:
        return True
    if rel_path.startswith("releases/") and (lower.endswith(".json") or lower.endswith(".md")):
        return True
    return False


def classify_asset(repo_name: str, rel_path: str, is_historical_repo: bool = False) -> tuple[str, str, str]:
    """Return (role, authority, reviewStatus) per DOC-02 rules."""
    if is_historical_repo:
        return "historical", "historical-prototype", "historical"

    lower = rel_path.lower()
    if HISTORICAL_PATH_RE.search(rel_path) or lower.startswith("wiki/archive/") or "/archive/" in lower:
        role = "evidence" if rel_path.startswith("releases/") else "historical"
        return role, repo_name, "historical"

    if rel_path.startswith("releases/") or rel_path.startswith("docs/audit/") or rel_path.startswith("reports/"):
        return "evidence", repo_name, "inventoried"

    if (
        rel_path.startswith("docs/openapi/")
        or rel_path.endswith("Example-Machine-Compendium.md")
        or rel_path.endswith("Machine-Interconnection-Index.md")
        or rel_path.endswith("Contract-Snapshot.md")
        or rel_path.startswith("conformance/surface-status")
        or rel_path.endswith("/generated/")
    ):
        return "generated", repo_name, "inventoried"

    normative_names = {
        "SURFACE_SPEC.md",
        "DEPLOYMENT_CONTRACT.md",
        "INTEGRATED_SPECIFICATION.md",
        "ARBITER_ARCHITECTURE.md",
        "MACHINE_CONCEPT.md",
        "AGENTS.md",
        "CLAUDE.md",
    }
    base = pathlib.PurePosixPath(rel_path).name
    if (
        base in normative_names
        or "CONTRACT" in base
        or "SPEC" in base
        or "POLICY" in base
        or base in {"TRANSPORT_SECURITY.md", "OWASP_ACS_ROADMAP.md", "CONTINUATIONS_APPROVAL_CHAIN.md", "DOCUMENTATION_SWEEP_PLAN.md"}
        or rel_path.startswith("config/")
    ):
        authority = "RealityEngine_CI" if repo_name == "RealityEngine_CI" else repo_name
        # Pointer files point to RealityEngine_CI as authority.
        for master, pointers in DEFAULT_POINTER_CONTRACTS:
            if any(r == repo_name and p == rel_path for r, p in pointers):
                return "normative", f"RealityEngine_CI/{master}", "inventoried"
        return "normative", authority, "inventoried"

    return "descriptive", repo_name, "inventoried"


def gfm_slugify(heading: str) -> str:
    """Approximate GitHub Flavored Markdown heading anchor slug."""
    # Strip markdown links [label](url) -> label
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", heading)
    # Strip inline code backticks and emphasis markers
    text = text.replace("`", "").replace("*", "").replace("_", "")
    # Strip simple HTML tags
    text = re.sub(r"<[^>]+>", "", text)
    text = text.strip().lower()
    # Keep word chars, spaces, hyphens; drop punctuation
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"\s", "-", text)
    return text


def extract_anchors(md_text: str) -> set[str]:
    """Extract all valid heading and explicit HTML anchors from a Markdown file."""
    anchors: set[str] = set()
    counts: dict[str, int] = {}
    in_fence = False
    fence_char = ""
    for line in md_text.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            ch = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_char = ch
            elif stripped.startswith(fence_char):
                in_fence = False
            continue
        if in_fence:
            continue
        for m in HTML_ANCHOR_RE.finditer(line):
            anchors.add(m.group(1))
        hm = HEADING_RE.match(line)
        if hm:
            base = gfm_slugify(hm.group(2))
            if not base:
                continue
            n = counts.get(base, 0)
            slug = base if n == 0 else f"{base}-{n}"
            counts[base] = n + 1
            anchors.add(slug)
    return anchors


def iter_markdown_links(md_text: str) -> list[tuple[int, str, str]]:
    """Return list of (line_no, label, raw_target) skipping fenced code and inline code."""
    results: list[tuple[int, str, str]] = []
    in_fence = False
    fence_char = ""
    for lineno, line in enumerate(md_text.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            ch = stripped[:3]
            if not in_fence:
                in_fence = True
                fence_char = ch
            elif stripped.startswith(fence_char):
                in_fence = False
            continue
        if in_fence:
            continue
        # Mask inline code spans and inline/display LaTeX math so `[p](\mathcal H)` isn't parsed as a link.
        masked = re.sub(r"`[^`]*`", lambda m: " " * len(m.group(0)), line)
        masked = re.sub(r"\$\$[^$]*\$\$|\$[^$\n]+\$", lambda m: " " * len(m.group(0)), masked)
        ref_m = MD_REF_DEF_RE.match(masked)
        if ref_m:
            target = ref_m.group(2).strip("<>")
            results.append((lineno, ref_m.group(1), target))
            continue
        for m in MD_LINK_RE.finditer(masked):
            raw = m.group(3).strip()
            if not raw:
                continue
            # Strip optional title: (path "title")
            if raw.startswith("<") and ">" in raw:
                target = raw[1 : raw.index(">")]
            else:
                target = raw.split()[0]
            results.append((lineno, m.group(2), target))
    return results


def exact_case_path_exists(root: pathlib.Path, rel_path: str) -> tuple[bool, bool, str | None]:
    """Case-sensitive existence check even on case-insensitive filesystems (APFS).

    Returns (exists_exact, exists_ci_only, actual_rel_path_if_case_mismatch).
    """
    parts = [p for p in pathlib.PurePosixPath(rel_path).parts if p not in ("", ".")]
    cur = root
    actual_parts: list[str] = []
    case_mismatch = False
    for part in parts:
        if not cur.is_dir():
            return False, False, None
        try:
            entries = os.listdir(cur)
        except OSError:
            return False, False, None
        if part in entries:
            actual_parts.append(part)
            cur = cur / part
            continue
        # Check case-insensitive match
        lower_map = {e.lower(): e for e in entries}
        if part.lower() in lower_map:
            actual_parts.append(lower_map[part.lower()])
            cur = cur / lower_map[part.lower()]
            case_mismatch = True
            continue
        return False, False, None
    if case_mismatch:
        return False, True, "/".join(actual_parts)
    return True, False, "/".join(actual_parts)


def collect_baseline(workspace: pathlib.Path, ci_dir: pathlib.Path, preferred_ref: str | None) -> dict[str, Any]:
    """DOC-01: Freeze exact baseline metadata across all 15 repos + historical + wiki."""
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    repos_info: list[dict[str, Any]] = []
    exclusions: list[dict[str, str]] = []

    for group_name, specs in [("current", CURRENT_REPOS), ("historical", HISTORICAL_REPOS)]:
        for spec in specs:
            repo_dir, resolution = resolve_repo_dir(workspace, ci_dir, spec)
            entry: dict[str, Any] = {
                "repo": spec["name"],
                "scope": group_name,
                "role": spec["role"],
                "optional": spec["optional"],
                "resolution": resolution,
                "directory": str(repo_dir) if repo_dir else None,
            }
            if repo_dir is None:
                entry["status"] = "absent"
                exclusions.append(
                    {
                        "target": spec["name"],
                        "reason": "checkout absent in workspace" + (" (optional)" if spec["optional"] else " (required)"),
                    }
                )
                repos_info.append(entry)
                continue

            rc_b, branch, _ = run_git(repo_dir, ["rev-parse", "--abbrev-ref", "HEAD"])
            rc_h, head_sha, _ = run_git(repo_dir, ["rev-parse", "HEAD"])
            rc_r, remote_url, _ = run_git(repo_dir, ["remote", "get-url", "origin"])
            ref = pick_git_ref(repo_dir, preferred_ref)
            ref_sha = None
            if ref:
                _, ref_sha, _ = run_git(repo_dir, ["rev-parse", ref])
            _, status_out, _ = run_git(repo_dir, ["status", "--porcelain"])
            dirty_lines = [l for l in status_out.splitlines() if l.strip()] if status_out else []
            _, tags_out, _ = run_git(repo_dir, ["tag", "-l", "release-*", "--sort=-v:refname"])
            tags = [t for t in tags_out.splitlines() if t.strip()]

            entry.update(
                {
                    "status": "present" if group_name == "current" else "historical-excluded",
                    "localBranch": branch if rc_b == 0 else None,
                    "localHead": head_sha if rc_h == 0 else None,
                    "auditedRef": ref,
                    "auditedRevision": ref_sha,
                    "originRemote": remote_url if rc_r == 0 else None,
                    "dirtyCount": len(dirty_lines),
                    "dirtySample": dirty_lines[:5],
                    "releaseTags": tags,
                }
            )
            if group_name == "historical":
                exclusions.append(
                    {
                        "target": spec["name"],
                        "reason": "historical prototype excluded from active normative scope per workspace AGENTS.md and DOCUMENTATION_SWEEP_PLAN.md",
                    }
                )
            repos_info.append(entry)

    # Wiki gitlink & local submodule checkout
    ci_ref = pick_git_ref(ci_dir, preferred_ref) or "HEAD"
    _, gitlink_out, _ = run_git(ci_dir, ["ls-tree", ci_ref, "wiki"])
    gitlink_sha = None
    if gitlink_out:
        parts = gitlink_out.split()
        if len(parts) >= 3:
            gitlink_sha = parts[2]
    wiki_dir = ci_dir / "wiki"
    if not (wiki_dir / ".git").exists():
        # Worktrees do not auto-populate submodules; check canonical CI checkout beside workspace.
        alt_wiki = workspace / "RealityEngine_CI" / "wiki"
        if (alt_wiki / ".git").exists():
            wiki_dir = alt_wiki
    wiki_local_sha = None
    wiki_status = "absent"
    if (wiki_dir / ".git").exists():
        rc_w, w_sha, _ = run_git(wiki_dir, ["rev-parse", "HEAD"])
        if rc_w == 0:
            wiki_local_sha = w_sha
            wiki_status = "present"

    # Release manifests in RealityEngine_CI/releases/
    releases_files = [p for p in git_tracked_files(ci_dir, ci_ref) if p.startswith("releases/")]

    # Workspace root untracked guidance files
    root_files = []
    for fname in ("CLAUDE.md", "AGENTS.md"):
        fpath = workspace / fname
        if fpath.is_file():
            raw = fpath.read_bytes()
            root_files.append(
                {
                    "path": fname,
                    "bytes": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
            )

    return {
        "generatedAt": now,
        "workspace": str(workspace),
        "ciDir": str(ci_dir),
        "votingRuntimes": list(VOTING_RUNTIMES),
        "quorum": QUORUM_NAME,
        "repositories": repos_info,
        "wiki": {
            "gitlinkRef": ci_ref,
            "gitlinkSha": gitlink_sha,
            "localCheckout": str(wiki_dir) if wiki_status == "present" else None,
            "localHeadSha": wiki_local_sha,
            "gitlinkMatchesLocal": bool(gitlink_sha and wiki_local_sha and gitlink_sha == wiki_local_sha),
            "status": wiki_status,
        },
        "releaseManifests": releases_files,
        "workspaceGuidanceFiles": root_files,
        "exclusions": exclusions,
    }


def build_asset_index(workspace: pathlib.Path, ci_dir: pathlib.Path, preferred_ref: str | None) -> dict[str, Any]:
    """DOC-02: Enumerate and classify every tracked documentation asset."""
    baseline = collect_baseline(workspace, ci_dir, preferred_ref)
    assets: list[dict[str, Any]] = []
    excluded_counts: dict[str, int] = {}

    for repo_entry in baseline["repositories"]:
        repo_name = repo_entry["repo"]
        repo_dir_str = repo_entry.get("directory")
        if not repo_dir_str:
            continue
        repo_dir = pathlib.Path(repo_dir_str)
        ref = repo_entry.get("auditedRef") or "HEAD"
        rev = repo_entry.get("auditedRevision") or repo_entry.get("localHead") or "unknown"
        is_hist = repo_entry["scope"] == "historical"

        for rel_path in git_tracked_files(repo_dir, ref):
            excl, reason = is_excluded_path(rel_path)
            if excl:
                excluded_counts[reason] = excluded_counts.get(reason, 0) + 1
                continue
            if not is_doc_asset(rel_path):
                continue
            role, authority, review_status = classify_asset(repo_name, rel_path, is_historical_repo=is_hist)
            assets.append(
                {
                    "repo": repo_name,
                    "path": rel_path,
                    "revision": rev,
                    "role": role,
                    "authority": authority,
                    "reviewStatus": review_status,
                }
            )

    # Index CI wiki pages if present
    wiki_info = baseline["wiki"]
    if wiki_info["status"] == "present" and wiki_info["localCheckout"]:
        wiki_dir = pathlib.Path(wiki_info["localCheckout"])
        wiki_rev = wiki_info["localHeadSha"] or "unknown"
        for rel_path in git_tracked_files(wiki_dir, "HEAD"):
            if not is_doc_asset(rel_path):
                continue
            role, authority, review_status = classify_asset("RealityEngine_CI/wiki", rel_path, is_historical_repo=False)
            if rel_path.startswith("archive/"):
                role, review_status = "historical", "historical"
            assets.append(
                {
                    "repo": "RealityEngine_CI/wiki",
                    "path": rel_path,
                    "revision": wiki_rev,
                    "role": role,
                    "authority": authority,
                    "reviewStatus": review_status,
                }
            )

    # Workspace-level untracked root maps (#611)
    for wf in baseline["workspaceGuidanceFiles"]:
        assets.append(
            {
                "repo": "workspace-root",
                "path": wf["path"],
                "revision": f"untracked:{wf['sha256'][:12]}",
                "role": "normative",
                "authority": "RealityEngine_CI",
                "reviewStatus": "inventoried",
            }
        )

    role_counts: dict[str, int] = {}
    repo_counts: dict[str, int] = {}
    for a in assets:
        role_counts[a["role"]] = role_counts.get(a["role"], 0) + 1
        repo_counts[a["repo"]] = repo_counts.get(a["repo"], 0) + 1

    return {
        "generatedAt": baseline["generatedAt"],
        "totalAssets": len(assets),
        "byRole": role_counts,
        "byRepo": repo_counts,
        "excludedTrackedEntries": excluded_counts,
        "exclusions": baseline["exclusions"],
        "wiki": wiki_info,
        "assets": assets,
    }


def check_remote_url(url: str, timeout: float = 5.0, retries: int = 1, mock_map: dict[str, int] | None = None) -> tuple[str, str]:
    """Return ('ok'|'inaccessible-remote', detail)."""
    if mock_map is not None:
        code = mock_map.get(url)
        if code is None:
            return "inaccessible-remote", "mock: unreachable / not in mock_map"
        if 200 <= code < 400:
            return "ok", f"mock HTTP {code}"
        return "inaccessible-remote", f"mock HTTP {code}"

    last_err = ""
    for _ in range(retries + 1):
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "RealityEngine-DocAudit/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if 200 <= resp.status < 400:
                    return "ok", f"HTTP {resp.status}"
                last_err = f"HTTP {resp.status}"
        except urllib.error.HTTPError as e:
            if e.code in (405, 403):
                # Some servers reject HEAD; try lightweight GET
                try:
                    req_get = urllib.request.Request(url, method="GET", headers={"User-Agent": "RealityEngine-DocAudit/1.0"})
                    with urllib.request.urlopen(req_get, timeout=timeout) as resp2:
                        if 200 <= resp2.status < 400:
                            return "ok", f"HTTP {resp2.status}"
                        last_err = f"HTTP {resp2.status}"
                except Exception as e2:
                    last_err = str(e2)
            else:
                last_err = f"HTTP {e.code}"
        except Exception as e:
            last_err = str(e)
    return "inaccessible-remote", last_err


def load_repo_content_provider(
    repo_dir: pathlib.Path,
    use_working_tree: bool,
    preferred_ref: str | None,
) -> tuple[str | None, list[str], dict[str, str]]:
    """Return (git_ref_or_none, tracked_paths, lowercase_map)."""
    if not use_working_tree and (repo_dir / ".git").exists():
        ref = pick_git_ref(repo_dir, preferred_ref)
        if ref:
            files = git_tracked_files(repo_dir, ref)
            return ref, files, {f.lower(): f for f in files}
    # Working-tree scan (used for non-git fixture directories or explicit --working-tree)
    files = []
    for dirpath, dirnames, filenames in os.walk(repo_dir):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIR_PARTS)
        for fname in sorted(filenames):
            rel = (pathlib.Path(dirpath) / fname).relative_to(repo_dir).as_posix()
            files.append(rel)
    return None, files, {f.lower(): f for f in files}


def read_from_provider(repo_dir: pathlib.Path, ref: str | None, rel_path: str) -> str | None:
    if ref is not None:
        return git_read_text(repo_dir, ref, rel_path)
    target = repo_dir / rel_path
    try:
        return target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def size_from_provider(repo_dir: pathlib.Path, ref: str | None, rel_path: str) -> int | None:
    if ref is not None:
        return git_blob_size(repo_dir, ref, rel_path)
    target = repo_dir / rel_path
    try:
        return target.stat().st_size
    except OSError:
        return None


def check_root_map(
    root_map_path: pathlib.Path,
    workspace: pathlib.Path,
    ci_dir: pathlib.Path,
    expected_repos: list[str] | None = None,
) -> list[dict[str, Any]]:
    """#611: Validate workspace root CLAUDE.md freshness and scope consistency."""
    findings: list[dict[str, Any]] = []
    if not root_map_path.is_file():
        findings.append(
            {
                "category": "unavailable-target",
                "severity": "P2",
                "repo": "workspace-root",
                "path": str(root_map_path),
                "line": 0,
                "message": "Root workspace CLAUDE.md not found.",
                "authority": "RealityEngine_CI#611",
            }
        )
        return findings

    text = root_map_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    # 1. Check Last reviewed header
    if not re.search(r"^Last reviewed:\s*\d{4}-\d{2}-\d{2}\s*$", text, re.MULTILINE):
        findings.append(
            {
                "category": "stale-root-map",
                "severity": "P2",
                "repo": "workspace-root",
                "path": root_map_path.name,
                "line": 1,
                "message": "Missing 'Last reviewed: YYYY-MM-DD' header in workspace CLAUDE.md.",
                "authority": "RealityEngine_CI#611",
            }
        )

    # 2. Every active suite repository must be mentioned in the root map
    repos_to_require = expected_repos or [r["name"] for r in CURRENT_REPOS]
    for repo in repos_to_require:
        # Allow legacy localBACnetSstack alias only when explicitly checking historical docs
        if repo == "localBACnetStack":
            if "localBACnetStack" not in text:
                findings.append(
                    {
                        "category": "scope-conflict",
                        "severity": "P1",
                        "repo": "workspace-root",
                        "path": root_map_path.name,
                        "line": 1,
                        "message": f"Root map omits active/optional suite repository '{repo}'.",
                        "authority": "RealityEngine_CI/README.md",
                    }
                )
            continue
        if repo not in text:
            findings.append(
                {
                    "category": "scope-conflict",
                    "severity": "P1",
                    "repo": "workspace-root",
                    "path": root_map_path.name,
                    "line": 1,
                    "message": f"Root map omits active suite repository '{repo}'.",
                    "authority": "RealityEngine_CI/README.md",
                }
            )

    # 3. Check known stale claims (#611 + #839 + #847 + TRANSPORT_SECURITY)
    for lineno, line in enumerate(lines, 1):
        for rule in ROOT_MAP_STALE_PATTERNS:
            if rule["pattern"].search(line):
                findings.append(
                    {
                        "category": "stale-root-map",
                        "severity": "P1",
                        "repo": "workspace-root",
                        "path": root_map_path.name,
                        "line": lineno,
                        "rule": rule["id"],
                        "message": rule["message"],
                        "authority": rule["authority"],
                    }
                )

    # 4. Check backtick-referenced repo paths like `RealityEngine_CI/scripts/foo.sh`
    repo_names = {r["name"] for r in CURRENT_REPOS} | {"localBACnetStack"}
    backtick_path_re = re.compile(r"`([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+\.[A-Za-z0-9]+)`")
    for lineno, line in enumerate(lines, 1):
        for m in backtick_path_re.finditer(line):
            candidate = m.group(1)
            if "*" in candidate or "<" in candidate or ">" in candidate:
                continue
            head, _, tail = candidate.partition("/")
            if head not in repo_names or not tail:
                continue
            # Skip runtime-generated gitignored dotfiles/state paths
            if tail.startswith(".") or tail.startswith("runtime/") or tail.startswith("config/integrations.json"):
                continue
            base_dir = ci_dir if head == "RealityEngine_CI" else (workspace / head)
            if not base_dir.is_dir():
                continue
            exact_ok, ci_only, actual = exact_case_path_exists(base_dir, tail)
            if ci_only:
                findings.append(
                    {
                        "category": "wrong-case",
                        "severity": "P2",
                        "repo": "workspace-root",
                        "path": root_map_path.name,
                        "line": lineno,
                        "message": f"Referenced path `{candidate}` has wrong case (actual: `{head}/{actual}`).",
                        "authority": "RealityEngine_CI#611",
                    }
                )
            elif not exact_ok:
                findings.append(
                    {
                        "category": "missing-link",
                        "severity": "P2",
                        "repo": "workspace-root",
                        "path": root_map_path.name,
                        "line": lineno,
                        "message": f"Referenced path `{candidate}` does not exist in {head}.",
                        "authority": "RealityEngine_CI#611",
                    }
                )

    return findings


def run_checks(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    workspace = pathlib.Path(os.path.abspath(args.root))
    ci_dir = pathlib.Path(os.path.abspath(args.ci_dir))
    use_wt = args.working_tree
    preferred_ref = None if use_wt else args.git_ref

    findings: list[dict[str, Any]] = []
    historical_notes: list[dict[str, Any]] = []
    unavailable: list[dict[str, Any]] = []
    stats = {
        "filesScanned": 0,
        "linksChecked": 0,
        "remoteLinksChecked": 0,
        "pointersChecked": 0,
    }

    remote_mock: dict[str, int] | None = None
    if args.remote_mock_json:
        remote_mock = json.loads(pathlib.Path(args.remote_mock_json).read_text(encoding="utf-8"))

    # Build repo providers
    repo_providers: dict[str, dict[str, Any]] = {}
    if args.single_repo:
        s_dir = pathlib.Path(os.path.abspath(args.single_repo))
        ref, files, lmap = load_repo_content_provider(s_dir, use_working_tree=True, preferred_ref=None)
        repo_providers[s_dir.name] = {
            "dir": s_dir,
            "ref": ref,
            "files": set(files),
            "lmap": lmap,
            "historical": False,
        }
    else:
        repos_to_scan = CURRENT_REPOS
        if args.repos:
            wanted = set(args.repos.split(","))
            repos_to_scan = [r for r in CURRENT_REPOS if r["name"] in wanted]
        for spec in repos_to_scan:
            rdir, res = resolve_repo_dir(workspace, ci_dir, spec)
            if rdir is None:
                unavailable.append(
                    {
                        "category": "unavailable-repo",
                        "repo": spec["name"],
                        "optional": spec["optional"],
                        "message": f"Repository checkout '{spec['name']}' is absent from {workspace}.",
                    }
                )
                continue
            ref, files, lmap = load_repo_content_provider(rdir, use_wt, preferred_ref)
            repo_providers[spec["name"]] = {
                "dir": rdir,
                "ref": ref,
                "files": set(files),
                "lmap": lmap,
                "historical": False,
                "resolution": res,
            }
            for alias in spec.get("aliases", []):
                repo_providers[alias] = repo_providers[spec["name"]]

        # Also include CI wiki if present and not filtered out
        if not args.repos or "wiki" in args.repos.split(","):
            wiki_dir = ci_dir / "wiki"
            if not (wiki_dir / ".git").exists():
                alt = workspace / "RealityEngine_CI" / "wiki"
                if (alt / ".git").exists():
                    wiki_dir = alt
            if (wiki_dir / ".git").exists():
                wref, wfiles, wlmap = load_repo_content_provider(wiki_dir, use_wt, "HEAD")
                repo_providers["RealityEngine_CI/wiki"] = {
                    "dir": wiki_dir,
                    "ref": wref,
                    "files": set(wfiles),
                    "lmap": wlmap,
                    "historical": False,
                }

    anchor_cache: dict[tuple[str, str], set[str]] = {}

    def get_anchors(rname: str, rel: str) -> set[str]:
        key = (rname, rel)
        if key not in anchor_cache:
            prov = repo_providers[rname]
            txt = read_from_provider(prov["dir"], prov["ref"], rel) or ""
            anchor_cache[key] = extract_anchors(txt)
        return anchor_cache[key]

    # Deduplicate alias entries when iterating primary repos
    seen_dirs: set[pathlib.Path] = set()
    primary_repos: list[tuple[str, dict[str, Any]]] = []
    for rname, prov in repo_providers.items():
        if prov["dir"] in seen_dirs:
            continue
        seen_dirs.add(prov["dir"])
        primary_repos.append((rname, prov))

    # 1. Link, anchor, case, historical, remote, and scope-conflict checks
    remote_cache: dict[str, tuple[str, str]] = {}
    for rname, prov in primary_repos:
        for rel in sorted(prov["files"]):
            excl, _ = is_excluded_path(rel)
            if excl or not (rel.lower().endswith(".md") or rel.lower().endswith(".markdown")):
                continue
            text = read_from_provider(prov["dir"], prov["ref"], rel)
            if text is None:
                continue
            stats["filesScanned"] += 1
            is_hist_doc = bool(
                HISTORICAL_PATH_RE.search(rel)
                or (rname == "RealityEngine_CI/wiki" and rel.startswith("archive/"))
                or "<!-- doc-audit: historical -->" in text
            )

            # Scope conflict check on active normative CI docs (or fixture docs when --check-scope)
            if args.check_scope and not is_hist_doc:
                is_ci_normative = (
                    rname == "RealityEngine_CI"
                    and (
                        rel in {"INTEGRATED_SPECIFICATION.md", "SURFACE_SPEC.md", "DEPLOYMENT_CONTRACT.md"}
                        or rel.startswith("docs/")
                    )
                ) or bool(args.single_repo)
                if is_ci_normative and rel != "docs/DOCUMENTATION_SWEEP_PLAN.md" and not rel.startswith("docs/audit/"):
                    # Check across unwrapped lines (joining consecutive non-empty prose lines)
                    # so wrapped sentences like "Copies must be byte-identical\nacross" match accurately.
                    raw_lines = text.splitlines()
                    para_start = 1
                    para_buf: list[str] = []
                    paragraphs: list[tuple[int, str]] = []
                    in_fence = False
                    for idx, ln in enumerate(raw_lines, 1):
                        st = ln.lstrip()
                        if st.startswith("```") or st.startswith("~~~"):
                            if para_buf:
                                paragraphs.append((para_start, " ".join(para_buf)))
                                para_buf = []
                            in_fence = not in_fence
                            continue
                        if in_fence:
                            continue
                        if not st:
                            if para_buf:
                                paragraphs.append((para_start, " ".join(para_buf)))
                                para_buf = []
                        else:
                            if not para_buf:
                                para_start = idx
                            para_buf.append(st)
                    if para_buf:
                        paragraphs.append((para_start, " ".join(para_buf)))
                    for p_line, p_text in paragraphs:
                        for rule in SCOPE_CONFLICT_RULES:
                            if rule["pattern"].search(p_text):
                                findings.append(
                                    {
                                        "category": "scope-conflict",
                                        "severity": "P1",
                                        "repo": rname,
                                        "path": rel,
                                        "line": p_line,
                                        "rule": rule["id"],
                                        "message": rule["message"],
                                        "authority": rule["authority"],
                                    }
                                )

            # Links check
            for lineno, _label, raw_target in iter_markdown_links(text):
                if raw_target.startswith("mailto:") or raw_target.startswith("tel:") or raw_target.startswith("javascript:"):
                    continue
                stats["linksChecked"] += 1

                scheme_m = SCHEME_RE.match(raw_target)
                if scheme_m:
                    scheme = scheme_m.group(1).lower()
                    if scheme in ("http", "https"):
                        if args.check_remote:
                            stats["remoteLinksChecked"] += 1
                            if raw_target not in remote_cache:
                                remote_cache[raw_target] = check_remote_url(
                                    raw_target,
                                    timeout=args.remote_timeout,
                                    retries=args.remote_retries,
                                    mock_map=remote_mock,
                                )
                            r_status, r_detail = remote_cache[raw_target]
                            if r_status != "ok":
                                entry = {
                                    "category": "inaccessible-remote",
                                    "severity": "P2",
                                    "repo": rname,
                                    "path": rel,
                                    "line": lineno,
                                    "target": raw_target,
                                    "message": f"Remote target unreachable ({r_detail}).",
                                }
                                if is_hist_doc:
                                    entry["category"] = "historical"
                                    historical_notes.append(entry)
                                else:
                                    unavailable.append(entry)
                    continue

                # Relative path or same-file anchor
                path_part, _, frag = raw_target.partition("#")
                path_part = urllib.parse.unquote(path_part)
                frag = urllib.parse.unquote(frag)

                if not path_part:
                    # Same-file anchor
                    if frag:
                        anchors = get_anchors(rname, rel)
                        if frag not in anchors and frag.lower() not in anchors:
                            rec = {
                                "category": "historical" if is_hist_doc else "bad-anchor",
                                "severity": "P2",
                                "repo": rname,
                                "path": rel,
                                "line": lineno,
                                "target": raw_target,
                                "message": f"Anchor '#{frag}' not found in {rel}.",
                            }
                            (historical_notes if is_hist_doc else findings).append(rec)
                    continue

                # Resolve relative path from source document directory
                src_dir = pathlib.PurePosixPath(rel).parent
                norm = os.path.normpath((src_dir / path_part).as_posix())
                if norm.startswith("./"):
                    norm = norm[2:]

                target_repo = rname
                target_rel = norm

                if norm.startswith("../"):
                    # Potential sibling repo link (e.g., ../RealityEngine_Machines/docs/foo.md)
                    stripped = norm
                    up_levels = 0
                    while stripped.startswith("../"):
                        stripped = stripped[3:]
                        up_levels += 1
                    sib_repo, _, sib_path = stripped.partition("/")
                    if up_levels == 1 and sib_repo in repo_providers:
                        target_repo = sib_repo
                        target_rel = sib_path
                    elif up_levels == 1 and sib_repo in {r["name"] for r in HISTORICAL_REPOS}:
                        historical_notes.append(
                            {
                                "category": "historical",
                                "repo": rname,
                                "path": rel,
                                "line": lineno,
                                "target": raw_target,
                                "message": f"Reference to historical prototype repository '{sib_repo}'.",
                            }
                        )
                        continue
                    elif up_levels == 1 and sib_repo in {r["name"] for r in CURRENT_REPOS}:
                        unavailable.append(
                            {
                                "category": "unavailable-sibling",
                                "repo": rname,
                                "path": rel,
                                "line": lineno,
                                "target": raw_target,
                                "message": f"Sibling repository '{sib_repo}' is not checked out; link unverified.",
                            }
                        )
                        continue
                    else:
                        rec = {
                            "category": "historical" if is_hist_doc else "missing-link",
                            "severity": "P2",
                            "repo": rname,
                            "path": rel,
                            "line": lineno,
                            "target": raw_target,
                            "message": f"Relative link escapes repository root to unknown target '{norm}'.",
                        }
                        (historical_notes if is_hist_doc else findings).append(rec)
                        continue

                # Check existence + exact case in target_repo
                tprov = repo_providers[target_repo]
                if not target_rel or target_rel == ".":
                    continue
                target_rel = target_rel.rstrip("/")

                # Directory reference? Check if any tracked file sits under target_rel/
                is_dir_target = any(f.startswith(target_rel + "/") for f in tprov["files"])
                if not is_dir_target and tprov["ref"] is None and (tprov["dir"] / target_rel).is_dir():
                    exact_d, ci_d, actual_d = exact_case_path_exists(tprov["dir"], target_rel)
                    if exact_d:
                        is_dir_target = True
                    elif ci_d:
                        rec = {
                            "category": "historical" if is_hist_doc else "wrong-case",
                            "severity": "P2",
                            "repo": rname,
                            "path": rel,
                            "line": lineno,
                            "target": raw_target,
                            "message": f"Directory link case mismatch: '{target_rel}' vs actual '{actual_d}'.",
                        }
                        (historical_notes if is_hist_doc else findings).append(rec)
                        continue

                if is_dir_target:
                    continue

                if target_rel in tprov["files"]:
                    # Exact tracked match — verify anchor if present
                    if frag and (target_rel.lower().endswith(".md") or target_rel.lower().endswith(".markdown")):
                        anchors = get_anchors(target_repo, target_rel)
                        if frag not in anchors and frag.lower() not in anchors:
                            rec = {
                                "category": "historical" if is_hist_doc else "bad-anchor",
                                "severity": "P2",
                                "repo": rname,
                                "path": rel,
                                "line": lineno,
                                "target": raw_target,
                                "message": f"Anchor '#{frag}' not found in {target_repo}/{target_rel}.",
                            }
                            (historical_notes if is_hist_doc else findings).append(rec)
                elif (target_repo.endswith("/wiki") or target_repo.endswith("-wiki") or target_repo == "wiki") and (target_rel + ".md") in tprov["files"]:
                    # GitHub Wiki extensionless page link (e.g. [Home](Home) -> Home.md)
                    wiki_file = target_rel + ".md"
                    if frag:
                        anchors = get_anchors(target_repo, wiki_file)
                        if frag not in anchors and frag.lower() not in anchors:
                            rec = {
                                "category": "historical" if is_hist_doc else "bad-anchor",
                                "severity": "P2",
                                "repo": rname,
                                "path": rel,
                                "line": lineno,
                                "target": raw_target,
                                "message": f"Anchor '#{frag}' not found in {target_repo}/{wiki_file}.",
                            }
                            (historical_notes if is_hist_doc else findings).append(rec)
                elif target_rel.lower() in tprov["lmap"]:
                    actual = tprov["lmap"][target_rel.lower()]
                    rec = {
                        "category": "historical" if is_hist_doc else "wrong-case",
                        "severity": "P2",
                        "repo": rname,
                        "path": rel,
                        "line": lineno,
                        "target": raw_target,
                        "message": f"Filename case mismatch: linked '{target_rel}', actual '{actual}'.",
                    }
                    (historical_notes if is_hist_doc else findings).append(rec)
                else:
                    # Also check working tree exact case in case of non-tracked dir/file in fixture
                    if tprov["ref"] is None:
                        exact_ok, ci_only, actual = exact_case_path_exists(tprov["dir"], target_rel)
                        if ci_only:
                            rec = {
                                "category": "historical" if is_hist_doc else "wrong-case",
                                "severity": "P2",
                                "repo": rname,
                                "path": rel,
                                "line": lineno,
                                "target": raw_target,
                                "message": f"Filename case mismatch: linked '{target_rel}', actual '{actual}'.",
                            }
                            (historical_notes if is_hist_doc else findings).append(rec)
                            continue
                        if exact_ok:
                            continue
                    rec = {
                        "category": "historical" if is_hist_doc else "missing-link",
                        "severity": "P2",
                        "repo": rname,
                        "path": rel,
                        "line": lineno,
                        "target": raw_target,
                        "message": f"Broken link target '{target_rel}' not found in {target_repo}.",
                    }
                    (historical_notes if is_hist_doc else findings).append(rec)

    # 2. Master / pointer checks
    if args.check_pointers or args.pointers_manifest:
        contracts = DEFAULT_POINTER_CONTRACTS
        if args.pointers_manifest:
            raw_m = json.loads(pathlib.Path(args.pointers_manifest).read_text(encoding="utf-8"))
            contracts = [(item["master"], [(p["repo"], p["path"]) for p in item["pointers"]]) for item in raw_m]
        for master_rel, pointers in contracts:
            ci_prov = repo_providers.get("RealityEngine_CI")
            if ci_prov and master_rel not in ci_prov["files"]:
                findings.append(
                    {
                        "category": "stale-pointer",
                        "severity": "P1",
                        "repo": "RealityEngine_CI",
                        "path": master_rel,
                        "line": 0,
                        "message": f"Governance master 'RealityEngine_CI/{master_rel}' is missing.",
                    }
                )
            for p_repo, p_rel in pointers:
                p_prov = repo_providers.get(p_repo)
                if not p_prov:
                    unavailable.append(
                        {
                            "category": "unavailable-sibling",
                            "repo": p_repo,
                            "path": p_rel,
                            "message": f"Pointer repo '{p_repo}' absent; pointer '{p_rel}' unverified.",
                        }
                    )
                    continue
                stats["pointersChecked"] += 1
                if p_rel not in p_prov["files"]:
                    findings.append(
                        {
                            "category": "stale-pointer",
                            "severity": "P1",
                            "repo": p_repo,
                            "path": p_rel,
                            "line": 0,
                            "message": f"Missing pointer to RealityEngine_CI/{master_rel}.",
                        }
                    )
                    continue
                sz = size_from_provider(p_prov["dir"], p_prov["ref"], p_rel)
                if sz is not None and sz > POINTER_MAX_BYTES:
                    findings.append(
                        {
                            "category": "stale-pointer",
                            "severity": "P1",
                            "repo": p_repo,
                            "path": p_rel,
                            "line": 0,
                            "message": f"Pointer exceeds {POINTER_MAX_BYTES} bytes ({sz} bytes); appears re-forked from RealityEngine_CI/{master_rel}.",
                        }
                    )
                    continue
                ptxt = read_from_provider(p_prov["dir"], p_prov["ref"], p_rel) or ""
                marker = f"RealityEngine_CI/{master_rel}"
                if marker not in ptxt:
                    findings.append(
                        {
                            "category": "stale-pointer",
                            "severity": "P1",
                            "repo": p_repo,
                            "path": p_rel,
                            "line": 0,
                            "message": f"Pointer does not name canonical master '{marker}'.",
                        }
                    )

    # 3. Root workspace CLAUDE.md staleness check (#611)
    if args.check_root_map:
        rm_path = pathlib.Path(args.root_map) if args.root_map else (workspace / "CLAUDE.md")
        expected = args.expected_repos.split(",") if args.expected_repos else None
        rm_findings = check_root_map(rm_path, workspace, ci_dir, expected_repos=expected)
        for rf in rm_findings:
            if rf["category"] == "unavailable-target":
                unavailable.append(rf)
            else:
                findings.append(rf)

    # 4. Apply explicit waiver policy if provided (--waivers PATH)
    waived: list[dict[str, Any]] = []
    if args.waivers:
        raw_waivers = json.loads(pathlib.Path(args.waivers).read_text(encoding="utf-8"))
        waiver_entries = raw_waivers.get("waivers", raw_waivers) if isinstance(raw_waivers, dict) else raw_waivers
        kept: list[dict[str, Any]] = []
        for f in findings:
            matched_waiver = None
            for w in waiver_entries:
                if w.get("category") and w["category"] != f.get("category"):
                    continue
                if w.get("repo") and w["repo"] != f.get("repo"):
                    continue
                if w.get("path") and w["path"] != f.get("path"):
                    continue
                if w.get("rule") and w["rule"] != f.get("rule"):
                    continue
                matched_waiver = w
                break
            if matched_waiver is not None:
                waived.append({**f, "waiverReason": matched_waiver.get("reason", ""), "waiverIssue": matched_waiver.get("issue", "")})
            else:
                kept.append(f)
        findings = kept

    by_category: dict[str, int] = {}
    for f in findings:
        by_category[f["category"]] = by_category.get(f["category"], 0) + 1

    result = {
        "stats": stats,
        "findingCount": len(findings),
        "waivedCount": len(waived),
        "byCategory": by_category,
        "unavailableCount": len(unavailable),
        "historicalCount": len(historical_notes),
        "findings": findings,
        "waived": waived,
        "unavailable": unavailable,
        "historical": historical_notes,
    }

    if args.report_only:
        return result, 0
    if findings:
        return result, 1
    if unavailable:
        # Optional absent repos alone do not fail unless required; inaccessible remotes always fail with exit 2.
        blocking_unavail = [u for u in unavailable if not u.get("optional", False)]
        if blocking_unavail:
            return result, 2
    return result, 0


def format_baseline_md(data: dict[str, Any]) -> str:
    lines = [
        "# DOC-01 Evidence Baseline",
        "",
        f"- Generated (UTC): `{data['generatedAt']}`",
        f"- Active voting set (`scripts/lib/voting_set.py`): `{', '.join(data['votingRuntimes'])}` (`{data['quorum']}`)",
        "",
        "## Repository Checkout Baseline",
        "",
        "| Repository | Scope | Resolution | Local Branch | Local HEAD | Audited Ref | Audited Revision | Dirty Files | Release Tags |",
        "| --- | --- | --- | --- | --- | --- | --- | ---: | --- |",
    ]
    for r in data["repositories"]:
        tags = ", ".join(r.get("releaseTags") or []) or "—"
        lh = (r.get("localHead") or "—")[:10]
        ar = (r.get("auditedRevision") or "—")[:10]
        lines.append(
            f"| `{r['repo']}` | `{r['scope']}` | `{r['resolution']}` | `{r.get('localBranch') or '—'}` | `{lh}` | `{r.get('auditedRef') or '—'}` | `{ar}` | {r.get('dirtyCount', 0)} | {tags} |"
        )
    w = data["wiki"]
    lines.extend(
        [
            "",
            "## CI Wiki Submodule",
            "",
            f"- Gitlink (`{w['gitlinkRef']}`): `{w['gitlinkSha']}`",
            f"- Local wiki checkout HEAD: `{w['localHeadSha']}` (`status: {w['status']}`, `matchesGitlink: {w['gitlinkMatchesLocal']}`)",
            "",
            "## Release Manifests (`RealityEngine_CI/releases/`)",
            "",
        ]
    )
    for mf in data["releaseManifests"]:
        lines.append(f"- `{mf}`")
    lines.extend(["", "## Exclusions", ""])
    if data["exclusions"]:
        for ex in data["exclusions"]:
            lines.append(f"- `{ex['target']}`: {ex['reason']}")
    else:
        lines.append("- None")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="RealityEngine cross-repository documentation audit tool (#1081, #611).")
    parser.add_argument("--root", default=str(CI_DIR_DEFAULT.parent), help="Workspace root directory containing sibling repos.")
    parser.add_argument("--ci-dir", default=str(CI_DIR_DEFAULT), help="RealityEngine_CI checkout/worktree directory.")
    parser.add_argument("--git-ref", default=None, help="Preferred git ref to audit (default: origin/main -> origin/master -> HEAD).")
    parser.add_argument("--format", choices=("text", "json", "markdown"), default="text")
    parser.add_argument("--output", default=None, help="Write output to path instead of stdout.")

    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("baseline", help="DOC-01: capture repository, wiki, and release baseline.")
    sub.add_parser("index", help="DOC-02: enumerate and classify all tracked documentation assets.")

    p_chk = sub.add_parser("check", help="DOC-03 + #611: run mechanical link, anchor, case, pointer, scope, and root-map checks.")
    p_chk.add_argument("--working-tree", action="store_true", help="Read files from working tree instead of git objects.")
    p_chk.add_argument("--single-repo", default=None, help="Scan a single repository/fixture directory.")
    p_chk.add_argument("--repos", default=None, help="Comma-separated subset of repository names to scan.")
    p_chk.add_argument("--check-pointers", action="store_true", help="Verify governance master/pointer integrity.")
    p_chk.add_argument("--pointers-manifest", default=None, help="JSON manifest of custom master/pointer contracts (fixtures).")
    p_chk.add_argument("--check-remote", action="store_true", help="Verify external HTTP/HTTPS links with bounded retries.")
    p_chk.add_argument("--remote-timeout", type=float, default=5.0)
    p_chk.add_argument("--remote-retries", type=int, default=1)
    p_chk.add_argument("--remote-mock-json", default=None, help="JSON map of URL -> HTTP status for deterministic remote link tests.")
    p_chk.add_argument("--check-scope", action="store_true", help="Check active normative docs for current-scope conflicts.")
    p_chk.add_argument("--check-root-map", action="store_true", help="Check workspace root CLAUDE.md for staleness (#611).")
    p_chk.add_argument("--root-map", default=None, help="Explicit path to workspace root CLAUDE.md.")
    p_chk.add_argument("--expected-repos", default=None, help="Comma-separated repo names expected in root map.")
    p_chk.add_argument("--waivers", default=None, help="JSON waiver file of explicitly accepted/deferred findings.")
    p_chk.add_argument("--report-only", action="store_true", help="Always exit 0 while reporting full findings.")

    args = parser.parse_args()
    workspace = pathlib.Path(os.path.abspath(args.root))
    ci_dir = pathlib.Path(os.path.abspath(args.ci_dir))

    rc = 0
    if args.cmd == "baseline":
        data = collect_baseline(workspace, ci_dir, args.git_ref)
        rendered = format_baseline_md(data) if args.format == "markdown" else json.dumps(data, indent=2) + "\n"
    elif args.cmd == "index":
        data = build_asset_index(workspace, ci_dir, args.git_ref)
        rendered = json.dumps(data, indent=2) + "\n"
    else:
        data, rc = run_checks(args)
        if args.format == "json":
            rendered = json.dumps(data, indent=2) + "\n"
        else:
            lines = [
                f"doc-audit: scanned={data['stats']['filesScanned']} links={data['stats']['linksChecked']} "
                f"pointers={data['stats']['pointersChecked']} findings={data['findingCount']} "
                f"waived={data.get('waivedCount', 0)} unavailable={data['unavailableCount']} "
                f"historical={data['historicalCount']}"
            ]
            for f in data["findings"]:
                lines.append(f"FAIL [{f['category']}] {f['repo']}/{f['path']}:{f.get('line', 0)} — {f['message']}")
            for u in data["unavailable"]:
                lines.append(f"UNAVAILABLE [{u['category']}] {u.get('repo', '')}/{u.get('path', '')} — {u['message']}")
            for h in data["historical"][:20]:
                lines.append(f"HISTORICAL {h.get('repo', '')}/{h.get('path', '')}:{h.get('line', 0)} — {h['message']}")
            rendered = "\n".join(lines) + "\n"

    if args.output:
        out_path = pathlib.Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
