# DOC-01 Evidence Baseline

- Generated (UTC): `2026-12-27T06:35:19Z`
- Active voting set (`scripts/lib/voting_set.py`): `cpp, lsp, scala, rust, go` (`5-of-5`)

## Repository Checkout Baseline

| Repository | Scope | Resolution | Local Branch | Local HEAD | Audited Ref | Audited Revision | Dirty Files | Release Tags |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- |
| `RealityEngine_CI` | `current` | `ci-dir` | `docs/1081-doc-sweep-baseline` | `ce6a0af88e` | `origin/main` | `ce6a0af88e` | 2 | release-v0.0.2, release-v0.0.1 |
| `RealityEngine_Manager` | `current` | `direct` | `main` | `13bc44d91c` | `origin/main` | `dbdee54175` | 3 | release-v0.0.2, release-v0.0.1 |
| `RealityEngine_Machines` | `current` | `direct` | `main` | `c43b6c10a4` | `origin/main` | `c43b6c10a4` | 2 | release-v0.0.2, release-v0.0.1 |
| `RealityEngine_CPP` | `current` | `direct` | `main` | `8a49c07c1a` | `origin/main` | `497839d28b` | 1 | release-v0.0.2, release-v0.0.1 |
| `RealityEngine_LSP` | `current` | `direct` | `main` | `11a7eee41a` | `origin/main` | `37e7414b5a` | 1 | release-v0.0.2, release-v0.0.1 |
| `RealityEngine_Scala` | `current` | `direct` | `main` | `8a7a6d8cdc` | `origin/main` | `7a65e1e8f4` | 0 | release-v0.0.2, release-v0.0.1 |
| `RealityEngine_Rust` | `current` | `direct` | `main` | `bd242cb48c` | `origin/main` | `03b941475c` | 0 | release-v0.0.2 |
| `RealityEngine_GO` | `current` | `direct` | `main` | `cc7e6e2940` | `origin/main` | `691e6c98f3` | 0 | — |
| `localAIStack` | `current` | `direct` | `main` | `22a9abe0a5` | `origin/main` | `22a9abe0a5` | 0 | release-v0.0.2, release-v0.0.1 |
| `localOpenClawStack` | `current` | `direct` | `main` | `4e83e80557` | `origin/main` | `4e83e80557` | 0 | release-v0.0.2, release-v0.0.1 |
| `localLangChainStack` | `current` | `direct` | `main` | `e634e7af30` | `origin/main` | `e634e7af30` | 1 | — |
| `localHealthkitBridge` | `current` | `direct` | `main` | `53adb962ce` | `origin/main` | `53adb962ce` | 1 | release-v0.0.2, release-v0.0.1 |
| `OpenCommons-Health---Personal-Information-Management` | `current` | `direct` | `main` | `1c214a3034` | `origin/main` | `1c214a3034` | 3 | release-v0.0.2, release-v0.0.1 |
| `localAssetStorageStack` | `current` | `direct` | `main` | `e3e65c7ae5` | `origin/main` | `e3e65c7ae5` | 2 | release-v0.0.2 |
| `localBACnetSstack` | `current` | `alias:localBACnetStack` | `feat/bacnet-per-asset-control` | `f3863e7eb6` | `origin/master` | `05c61b6bac` | 7 | — |
| `RealityEngine_AI` | `historical` | `direct` | `main` | `c89640c3c1` | `origin/main` | `c89640c3c1` | 2 | — |

## CI Wiki Submodule

- Gitlink (`origin/main`): `b580ce9566a4183db13595aef33bd4039a4444fd`
- Local wiki checkout HEAD: `b580ce9566a4183db13595aef33bd4039a4444fd` (`status: present`, `matchesGitlink: True`)

## Release Manifests (`RealityEngine_CI/releases/`)

- `releases/release-v0.0.1.json`
- `releases/release-v0.0.1.md`
- `releases/release-v0.0.2-rc1.json`
- `releases/release-v0.0.2-rc3.json`
- `releases/release-v0.0.2-rc4.json`
- `releases/release-v0.0.2-rc5.json`
- `releases/release-v0.0.2.json`
- `releases/release-v0.0.2.md`
- `releases/release-v0.0.3-energy-infrastructure.md`
- `releases/v0.1.0-rc1.json`

## Exclusions

- `RealityEngine_AI`: historical prototype excluded from active normative scope per workspace AGENTS.md and DOCUMENTATION_SWEEP_PLAN.md
- Tracked non-documentation build/report artifacts excluded from DOC-02 asset counts (`30` entries across `test-results/`, `playwright-report/`, `__pycache__/`)
- External HTTP/HTTPS remote link checks were not executed in this offline DOC-01/DOC-02/DOC-03 pass (`remoteLinksChecked=0`); they remain unverified (never reported as passing) until the bounded-retry remote sweep.

## Existing CI Gate Results at Baseline

Executed locally at baseline `ce6a0af88e`:

- `bash scripts/check-surface-specs.sh` — **PASS** (`10 master(s) in RealityEngine_CI, 24 pointer(s) intact`)
- `bash scripts/tests/test-voting-set.sh` — **PASS** (`5-of-5`: `cpp, lsp, scala, rust, go`; no stray voter tuples)
- `python3 scripts/check-transport-inventory.py` — **PASS** (`72 links under re-transport-2026.11: 59 compliant, 8 tls, 5 plaintext; 43 with mTLS; 19 accepted deficiencies`)
- `python3 scripts/check-shared-service-versions.py --summary` — **PASS** (`every shared service declares the canonical version`)
- `python3 scripts/check-insecure-transport.py --root ..` — **PASS** (`1340 recorded occurrence(s) in 289 file(s), none new; 31 retired since baseline`)
- `bash scripts/tests/test-doc-audit.sh` — **PASS** (`12/12` fixture checks passing)

## Notes on Dirty Working Trees & Parallel Sessions

DOC-02 and DOC-03 audited each repository's tracked git ref (`origin/main` or `origin/master`) via `git ls-tree` / `git show` so uncommitted local files from parallel workstreams (energy-infrastructure and MCP/A2A parity) did not pollute the frozen baseline inventory. Local main checkout of `RealityEngine_CI` had 5 untracked/dirty files at capture time (`docs/openapi/*`, `data/`, `ert`); this audit PR was produced from an isolated worktree branched from `origin/main` (`ce6a0af88e`).

