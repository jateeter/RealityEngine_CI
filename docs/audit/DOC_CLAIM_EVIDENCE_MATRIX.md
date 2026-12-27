# DOC-04 Cross-Repository Claim Evidence Matrix (`#1081`)

- **Authority plan:** [../DOCUMENTATION_SWEEP_PLAN.md](../DOCUMENTATION_SWEEP_PLAN.md)
- **Baseline:** [DOC_SWEEP_BASELINE.md](DOC_SWEEP_BASELINE.md) (`2026-12-27`, `RealityEngine_CI` `origin/main` `f2543b6`)
- **Findings register:** [DOC_SWEEP_FINDINGS.md](DOC_SWEEP_FINDINGS.md)

Every claim below is grounded in tracked source code, manifests, schemas, or gate output — never inferred from prose or unrun checks.

## 1. Voting Quorum & Runtime Roles

| Runtime | Repo & Revision | Quorum Role | Build / Validation Authority | API Surface Evidence | Notes / Limits |
| --- | --- | --- | --- | --- | --- |
| C++ (`cpp`) | `RealityEngine_CPP` (`497839d28b`) | **Voter** (5-of-5) | `RealityEngine_CI/scripts/regression-test.sh` (`BUILD_CONTROL_CONTRACT.md`) | `SURFACE_SPEC.md` pointer intact (`check-surface-specs.sh`) | Full RE/PE voter |
| Common Lisp (`lsp`) | `RealityEngine_LSP` (`37e7414b5a`) | **Voter** (5-of-5) | `RealityEngine_CI/scripts/regression-test.sh` | `SURFACE_SPEC.md` pointer intact | Full RE/PE voter |
| Scala (`scala`) | `RealityEngine_Scala` (`7a65e1e8f4`) | **Voter** (5-of-5) | `RealityEngine_CI/scripts/regression-test.sh` | `SURFACE_SPEC.md` pointer intact | Full RE/PE voter (Akka RE + standalone Scala PE) |
| Rust (`rust`) | `RealityEngine_Rust` (`03b941475c`) | **Voter** (5-of-5, `#839`) | Self-validates R0/R1 (`scripts/validate.sh`, owner exception); R2/R3 in CI | `conformance/SURFACE_STATUS.md`: RE `97/98`, PE `55/59`, RE-phase2 `6/6` (`158/163` implemented; remainder `declared-unsupported` 501) | Shipped `v0.0.2` as follower; voter from `v0.0.3` |
| Go (`go`) | `RealityEngine_GO` (`691e6c98f3`) | **Voter** (5-of-5, `#839`) | Hosted CI GitGuardian-only (owner ruling 2026-11-22); local R0/R1 (`scripts/validate.sh`) + CI regression | `conformance/SURFACE_STATUS.md`: **`163/163`** specified routes implemented (at `SURFACE_SPEC.md` `d7dbb213bfaa`) | `README.md` & `RELEASE_QUALIFICATION.md` repaired in DOC-05 (`DOC-F003`) |
| TypeScript PE (`ts`) | `RealityEngine_Manager` (`dbdee54175`) | **Non-voting conformance follower** (PE only) | Manager build (`visualizer/` + `perception-engine/`) + CI follower verdict (`#842`) | `SURFACE_SPEC.md` pointer intact (PE half only; no TS RE) | Measured against 5-of-5 quorum; never votes (`test-voting-set.sh`) |

- **Machine-checked quorum gate:** `bash scripts/tests/test-voting-set.sh` — PASS (`VOTING_RUNTIMES=(cpp lsp scala rust go)`, `QUORUM_NAME="5-of-5"`, no stray voter tuples in `*.py`, matches `e2e/lib/parity-surface.ts`).
- **Governance pointer gate:** `bash scripts/check-surface-specs.sh` — PASS (`10` masters in `RealityEngine_CI`, `24` pointers intact).

## 2. Service Ports, Discovery & Environment Names

| Surface | Authoritative Contract | Verified Current Behavior | Discrepancies Found & Disposition |
| --- | --- | --- | --- |
| Native fixed-port bands | `DEPLOYMENT_CONTRACT.md` | Scala `5000/5001`, CPP `5300/5301`, LSP `5600/5601`, Rust `5800/5801`, Go `5850/5851` | `INTEGRATED_SPECIFICATION.md` omitted Rust/Go (`DOC-F001`, fixed in DOC-05) |
| Dynamic port allocation | `scripts/allocate-ports.sh`, `CLAUDE.md` | `--free-ports` (`RE_FREE_PORTS=true`) assigns OS-free ports and writes `.universe-registry-url`; `RE_REGISTRY_URL` wins over `:5999` | Root `CLAUDE.md` verified; `INTEGRATED_SPECIFICATION.md` updated to note `--free-ports` |
| CI Docker public RE & Grafana | `DEPLOYMENT_CONTRACT.md:55-75` | Public RE = `https://localhost:5001`; Grafana TLS = `https://localhost:3000`; PE = `https://localhost:3004`; Manager backend = `:3001`; Manager frontend = `:5173` | `INTEGRATED_SPECIFICATION.md:60` wrongly claimed RE on `:3000` (`DOC-F001`, fixed in DOC-05) |
| Instance identity & clocks | `docs/QUORUM_CONTRACT.md`, `scripts/lib/instance_uuids.py` | Per-instance `INSTANCE_UUID`, `INSTANCE_CLOCK_DIR`, `INSTANCE_KLINE_DIR`, `INSTANCE_ISRE_DIR` | Aligned across CI & engine `AGENTS.md` |

## 3. Transport Security Profile & Accepted Deficiencies

- **Authority:** `docs/TRANSPORT_SECURITY.md`, `config/transport-profile.json`, `config/transport-inventory.json`.
- **Gate evidence:**
  - `python3 scripts/check-transport-inventory.py` — PASS (`72` links under `re-transport-2026.11`: `59` compliant, `8` tls, `5` plaintext; `43` with mTLS; `19` accepted deficiencies).
  - `python3 scripts/check-insecure-transport.py --root ..` — PASS (`1,340` recorded occurrences across `289` files, `0` new, `31` retired since baseline).
  - `python3 scripts/check-shared-service-versions.py --summary` — PASS (all 10 shared container images aligned: `loki 3.5.10`, `promtail 3.5.10`, `grafana 11.6.1`, `prometheus v3.15.1`, `qdrant v1.20.0`, `open-webui v0.11.3`, `community-server 7.3.1`, `nginx 1.30-alpine`, `nginx-unprivileged 1.30-alpine`, `redis 7.4-alpine`).
- **Discrepancy:** Root workspace `CLAUDE.md` listed plaintext `http://localhost:...` for expected live surfaces without noting the TLS 1.3 / mTLS suite profile (`DOC-F005`, fixed in `#611` refresh).

## 4. Agent Transition (`localLangChainStack` Replacing `localOpenClawStack`, `#847`)

| Profile / Release | Agent Provider | Authority / Evidence | Notes |
| --- | --- | --- | --- |
| Closed `release-v0.0.2` | `localOpenClawStack` (ACP / xACP) | `releases/release-v0.0.2.json`, `releases/release-v0.0.2.md` | Historical release record preserved intact; never rewritten |
| `release-v0.0.3` default (`#847`, `#1181`) | `localLangChainStack` (LangGraph + A2A 1.0, `nemotron-3-nano:4b-mlx`, no `format`) | `scripts/release-manifest.py` (`acs-a2a` required; `openclaw` removed from `REQUIRED_STAGES`, omittable via `--omission`), `release/init/reinit.py` (`--openclaw on\|off`, `compose.no-openclaw.yml`), `localLangChainStack/README.md` (`e634e7af30`) | `localOpenClawStack` remains available when `--openclaw on` is selected; `docs/OPENCLAW_INTEGRATION.md` and workspace `CLAUDE.md` updated to state this separation clearly (`DOC-F005`, `DOC-F007`) |

## 5. Optional BACnet Provider (`localBACnetStack`)

- **Owner naming ruling (2026-12-26, `DOC-F012`):** Standardize on **`localBACnetStack`** (matching `https://github.com/jateeter/localBACnetStack`), not `localBACnetSstack`. Discovery scripts retain fallback recognition for legacy `localBACnetSstack` checkouts while docs and `doc-audit.py` use `localBACnetStack`.
- **Scope & verification limit:** Independently owned optional provider (`docs/BACNET_INTEGRATION.md`). Component and isolated vertical-slice evidence exists (SC hub/plant, three Analog Inputs, isolated C++ PE, scripted MCP dispatch + readback + recovery), which does **not** constitute full FSGIM simulation, live multi-engine cold-start qualification, or Energy domain admission.

## 6. Machine Corpus & Domain Counts

- **Authoritative source:** `RealityEngine_Machines` (`origin/main` `c43b6c10a4`).
- **Observed tracked count:** **`1,582` machine JSON files across `15` domains**:
  - `agriculture` (`71`), `ai-governance-regime` (`18`), `ai-services` (`10`), `built-space` (`165`), `community-services` (`113`), `data-center` (`65`), `digital-logic` (`69`), `energy` (`187`), `health-personal` (`43`), `health-services` (`220`), `ifrs-accounting` (`225`), `legal-services` (`110`), `life-balance` (`110`), `threat-dynamics` (`11`), `transportation` (`165`).
- **Discrepancies:** `docs/EXAMPLE_DOMAIN_COMPENDIUM.md` & `wiki/Example-Machine-Compendium.md` (`1,327` machines / `14` domains, generated `2026-10-01`) and `wiki/System-Document-Index.md` (`1,006` machines / `11` domains) are stale (`DOC-F008`, `DOC-F009`, queued for regeneration & wiki sync PR after source docs land).

## 7. Release, Install & Historical Evidence Claims

- **Authoritative docs:** `RELEASE.md`, `INSTALL.md`, `releases/release-v0.0.1.{json,md}`, `releases/release-v0.0.2.{json,md}`.
- **Preservation rule verified:** Closed `release-v0.0.1` and `release-v0.0.2` manifests and release notes remain unmodified. Historical prototype `RealityEngine_AI` (`60` docs at `c89640c3c1`) remains explicitly excluded from active operational scope.
- **Unverified items (never reported as passing):** External HTTP/HTTPS remote link checks (`remoteLinksChecked=0` in offline audit); live multi-engine runtime certification runs are outside static documentation audit scope and remain governed by `scripts/regression-test.sh --execute`.
