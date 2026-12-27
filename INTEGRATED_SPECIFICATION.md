# Integrated RealityEngine Specification

This document is the cross-repository specification index for the deployable
RealityEngine system. The `_CI/wiki` gitlink is the primary authoritative
documentation surface for the deployable system. `DEPLOYMENT_CONTRACT.md`
remains the executable service, port, and environment contract. `SURFACE_SPEC.md`
remains the executable RE/PE HTTP surface for the runtimes that carry it. This
file ties those contracts together and records the documentation roadmap needed
for a full integrated deployment.

## Repository Roles

| Repository | Role | Primary specification documents |
| --- | --- | --- |
| `RealityEngine_CI` | Deployment orchestrator, Docker public endpoints, native runtime registry, full-system gates, primary wiki gitlink | `wiki/Deployable-System-Documentation.md`, `DEPLOYMENT_CONTRACT.md`, `docs/QUORUM_CONTRACT.md`, this file |
| `RealityEngine_CPP` | Native C++ RE/PE voting runtime and adapter CLI | `SURFACE_SPEC.md` (pointer), `README.md`, `docs/INTEGRATION_ARCHITECTURE.md` |
| `RealityEngine_Scala` | Scala/Akka RE/PE voting runtime | `SURFACE_SPEC.md` (pointer), `README.md`, `perception-engine/docs/HEALTHKIT_SPEZI_BRIDGE.md` |
| `RealityEngine_LSP` | Common Lisp RE/PE voting runtime | `SURFACE_SPEC.md` (pointer), `README.md`, `docs/CONFIGURATION_EQUIVALENCE.md` |
| `RealityEngine_Rust` | Rust RE/PE voting runtime (`#839`, 5-of-5 quorum) | `README.md`, `AGENTS.md`, `conformance/SURFACE_STATUS.md` |
| `RealityEngine_GO` | Go RE/PE voting runtime (`#839`, 5-of-5 quorum) | `README.md`, `AGENTS.md`, `conformance/SURFACE_STATUS.md` |
| `RealityEngine_Manager` | Visualizer, operator controls, registry-aware runtime switching, TypeScript PE (non-voting conformance follower) | `SURFACE_SPEC.md` (pointer), `README.md` |
| `RealityEngine_Machines` | Authoritative machine corpus, domain policy, trigger contracts, machine validation | `README.md`, `docs/REALITY_PERCEPTION_OPERATIONS.md`, `docs/ARCHITECTURE_AUDIT.md` |

For the complete 15-repository workspace inventory (including `localAIStack`, `localLangChainStack`, `localOpenClawStack`, `localHealthkitBridge`, `OpenCommons-Health---Personal-Information-Management`, `localAssetStorageStack`, and optional `localBACnetStack`), see [README.md](README.md#running-from-source).

## Authoritative Contract Stack

1. `RealityEngine_CI/wiki/Deployable-System-Documentation.md`
   Defines the primary published documentation surface for deployable-system
   operations and links to the executable contract files.

2. `RealityEngine_CI/DEPLOYMENT_CONTRACT.md`
   Defines service ownership, port bands, environment names, native runtime
   pairs, Docker public endpoints, localAIStack ports, OpenClaw ports, and
   normative deployment rules.

3. `RealityEngine_CI/SURFACE_SPEC.md`
   Defines the canonical RE and PE API surfaces. It lives as a single master
   in `RealityEngine_CI`; runtime repositories hold short pointers verified by
   `scripts/check-surface-specs.sh` (never forked copies).

4. `RealityEngine_Machines/docs/REALITY_PERCEPTION_OPERATIONS.md`
   Defines how machines, perceptual regions, RE transitions, PE sources,
   dispatch, and write-back operate as one system.

5. Runtime-local README and integration docs
   Explain local build and operator usage, but must not override the documents
   above.

## Deployment Contract Summary

Reserved fixed native runtime ports (under `--free-ports`, ports are OS-assigned
and discovered from `RE_REGISTRY_URL` / `.universe-registry-url`; see
`DEPLOYMENT_CONTRACT.md`):

| Runtime | Role | PE | RE |
| --- | --- | ---: | ---: |
| Scala | Voter | `5000` | `5001` |
| CPP | Voter | `5300` | `5301` |
| LSP | Voter | `5600` | `5601` |
| Rust | Voter | `5800` | `5801` |
| Go | Voter | `5850` | `5851` |

CI Docker public endpoints (per `DEPLOYMENT_CONTRACT.md` and `docs/TRANSPORT_SECURITY.md`):

| Service | URL |
| --- | --- |
| Reality Engine API | `https://localhost:5001` |
| RealityEngine Grafana TLS | `https://localhost:3000` |
| Manager / Visualizer backend | `https://localhost:3001` |
| Perception Engine API | `https://localhost:3004` |
| Manager frontend | `https://localhost:5173` |

Shared support services (local dev defaults; see `docs/TRANSPORT_SECURITY.md` for suite TLS 1.3 / mTLS lane configuration):

| Service | URL |
| --- | --- |
| localAI API | `http://localhost:4000` |
| Qdrant REST | `http://localhost:4333` |
| Ollama | `http://localhost:11434` |
| localLangChainStack A2A (v0.0.3 default) | `http://127.0.0.1:8090` |
| OpenClaw gateway (legacy / `--openclaw on`) | `http://localhost:18789` |

## Required Environment Names

Every deployment-facing script and runtime should support these names:

| Variable | Purpose |
| --- | --- |
| `REALITY_ENGINE_PORT` | Native RE bind port |
| `PERCEPTION_ENGINE_PORT` | Native PE bind port |
| `REALITY_ENGINE_URL` | PE target for RE |
| `PERCEPTION_ENGINE_URL` / `PE_URL` | Tool target for PE |
| `RE_REGISTRY_URL` | Multi-engine registry URL for Manager and tests |
| `VECTOR_DIMENSION` | Dense compatibility floor for RE/PE vectors |
| `MACHINES_DIR` | Machine corpus path |
| `QDRANT_URL` | Shared Qdrant REST URL |
| `LOCAL_AI_API_URL` / `LOCAL_AI_BASE_URL` | localAIStack API URL |
| `INTEGRATIONS_CONFIG` | PE source and provider registry |
| `HEALTHKIT_BRIDGE_ID`, `HEALTHKIT_BRIDGE_TOKEN` | HealthKit bridge identity and optional token |

## Documentation Audit Findings

Current state:

- Runtime startup defaults are aligned to the canonical native port bands.
- HealthKit bridge templates use runtime-specific PE ports: Scala `5000`,
  CPP `5300`, LSP `5600`.
- `RealityEngine_Machines` owns the machine corpus and validates with zero hard
  corpus errors in compatibility mode.
- `RealityEngine_Manager` supports registry-aware runtime switching through
  `RE_REGISTRY_URL`.

Remaining documentation gaps:

- Historical examples still exist in some runtime docs. These must be labeled
  as deprecated compatibility examples when they mention `3299`, `3300`, or
  `VECTOR_DIMENSION=768`.
- The surface specification is maintained as a single master in
  `RealityEngine_CI/SURFACE_SPEC.md`, with pointers in runtime repositories
  enforced by `scripts/check-surface-specs.sh`.
- Machine operations need to be described from the point of view of both RE
  and PE. That specification lives in
  `RealityEngine_Machines/docs/REALITY_PERCEPTION_OPERATIONS.md`.
- Multi-engine conformance requires the full 5-of-5 voting quorum (`cpp`, `lsp`,
  `scala`, `rust`, `go`; `docs/QUORUM_CONTRACT.md`, `#839`), with the TypeScript
  PE measured as a non-voting conformance follower. Single-engine smoke remains
  a separate test class.

## Full Deployment Gates

The integrated system is deployable only when all of the following pass from a
clean source state:

| Gate | Command |
| --- | --- |
| CPP build | `make all` in `RealityEngine_CPP` |
| CPP unit tests | `make test` in `RealityEngine_CPP` |
| CPP HealthKit e2e | `make e2e-healthkit-spezi` in `RealityEngine_CPP` |
| Scala RE compile | `sbt compile` in `RealityEngine_Scala` |
| Scala PE compile | `sbt compile` in `RealityEngine_Scala/perception-engine` |
| Scala HealthKit e2e | `make e2e-healthkit-spezi` in `RealityEngine_Scala/perception-engine` |
| LSP build | `make build` in `RealityEngine_LSP` |
| LSP tests | `make test` in `RealityEngine_LSP` |
| LSP HealthKit e2e | `make e2e-healthkit-spezi` in `RealityEngine_LSP` |
| Manager frontend build | `npm run build` in `RealityEngine_Manager/visualizer/frontend` |
| Machines corpus validation | `bash scripts/validate-corpus.sh` in `RealityEngine_Machines` |
| Ingress/egress semantic guardrails | `bash scripts/validate-guardrails.sh` in `RealityEngine_Machines` |
| CI shell lint | `bash -n startUniverse.sh stopUniverse.sh statusUniverse.sh scripts/*.sh scripts/tests/*.sh` in `RealityEngine_CI` |
| Surface spec drift | `bash scripts/check-surface-specs.sh` in `RealityEngine_CI` |
| Multi-engine conformance | `_CI/startUniverse.sh --no-openclaw --skip-seed --engines=scala:1,lsp:1` plus `RealityEngine_Machines/tests/integration/multi-instance.spec.ts` |
| Corpus exit criteria | `python3 scripts/check-corpus-exit-criteria.py --machines RealityEngine_Machines --openclaw localOpenClawStack` in `RealityEngine_CI` |
| OWL reasoning, minimal corpus | `npm run owl:reason:corpus` in `RealityEngine_Machines` (ELK + HermiT, ~5s) |
| OWL reasoning, every domain | `npm run owl:reason:domains` in `RealityEngine_Machines` — **cyclic, not per-PR** |
| Arbiter conformance, 9a | `bash scripts/regression-test.sh --execute --profile hosted --machine-corpus=arbiter-fixture` in `RealityEngine_CI` |
| Arbiter conformance, 9b | `bash scripts/regression-test.sh --execute --profile local --machine-corpus=arbiter-fixture` in `RealityEngine_CI` |

**Routine validation never loads the full corpus.** The regression lanes boot a
minimal provable corpus — chosen to be provable rather than merely small, since
it carries the machine classes, the bus and the fixtures the contracts are
stated against. Full-corpus validation runs manually or on a cycle: every domain
and the corpus-wide merge both live in the weekly `owl-corpus-wide` workflow.

That separation is load-bearing as the corpus grows. Domains, machines and CES
all expand at MVP, and a gate whose cost scales with the thing it guards is a
gate that eventually gets switched off — worse than a smaller gate that keeps
running.

Both arbiter gates need the fixture corpus, not `standard-deployment`. That
corpus has zero contended cells, so a run against it reports success whether or
not an arbiter exists — the gap RealityEngine_CI#123 was filed about, and the
reason the stage refuses to claim a pass on a corpus it cannot exercise.

**The two fixtures belong to different lanes, by design.** 9a is machine/machine
contention: it needs the corpus and the engines and nothing else, so it runs on
both lanes. 9b is machine/provider contention, and its declared non-machine
writer is an ACP source — so it needs the **full system**, and OpenClaw, Ollama
and the HealthKit bridge run **only on the local lane**. The hosted profile
refuses all three outright.

Replaying the contribution rather than taking it from a live agent run, which
`ARBITER_CONTRACT.md` §8.0 requires, removes the need for a live *gateway*. It
does not conjure a PE integration surface the lane never started. A hosted run
reporting 9b unexercised is therefore complete, not partial, and
machine/provider contention is proven on the local lane or not at all.

## Historical Validation Snapshot (2026-06-16)

Historical record as of 2026-06-16 (three-engine baseline prior to the 2026-12-09
promotion of Rust and Go to 5-of-5 quorum in `#839`; see `docs/audit/` and
`releases/` for current release evidence):

- CPP build: `make all`
- CPP unit tests: `make test`
- CPP HealthKit Spezi e2e: `make e2e-healthkit-spezi`
- CPP full corpus e2e: `make e2e` — previously blocked by a Boost.Beast
  8 MB HTTP response body limit that caused the PE to silently bootstrap
  0 machines from the ~10 MB `/api/machines` response; resolved in
  `RealityEngine_CPP` commit `85f3632` by switching both HTTP and HTTPS
  read paths to `response_parser` with an unlimited body limit
- Scala RE compile: `sbt compile`
- Scala PE compile: `sbt compile`
- LSP build: `make build`
- Manager frontend build: `npm run build`
- Manager backend build: `npm run build`
- Machines corpus validation: `bash scripts/validate-corpus.sh`
- Ingress/egress semantic guardrails: `bash scripts/validate-guardrails.sh` — validates the
  projected 941-lane ingress graph and the 50-case decision-parity suite against
  `semantics/shapes/re-guardrails.shacl.ttl`. Skips with exit 0 when pyshacl is absent,
  so CI containers must install it for the gate to be real.
- CI shell lint: `bash -n startUniverse.sh stopUniverse.sh statusUniverse.sh scripts/check-surface-specs.sh scripts/*.sh scripts/tests/*.sh`
- Surface spec drift: `bash scripts/check-surface-specs.sh`

No known deployment blockers remain.

## Roadmap To Full Integrated Specifications

### Phase 1: Freeze Contract Sources

- Treat the `_CI/wiki` gitlink as the primary deployable-system documentation
  surface, backed by `DEPLOYMENT_CONTRACT.md`, `SURFACE_SPEC.md`, and this file
  as executable contract artifacts.
- Enforce the single-master contract pointer model (`scripts/check-surface-specs.sh`) so governance docs are never forked into copies.
- Keep runtime README files descriptive and link back to these authorities.

### Phase 2: Remove Documentation Drift

- Replace old native examples that use `3299/3300` with canonical runtime
  ports, or explicitly mark them as deprecated compatibility examples.
- Standardize all references to `VECTOR_DIMENSION=7680` as the deployment
  floor. Smaller values may appear only in algorithm examples or test fixtures
  that are clearly scoped.
- Keep HealthKit Spezi bridge examples runtime-specific.

### Phase 3: Enforce Runtime Parity

- Require all runtime builds and HealthKit BP/exercise/sleep e2e tests.
- Keep smoke scripts in each runtime repo and use the same `--target` and
  `--pe-target` argument names.
- Promote failures in startup scripts, registry loading, source ingest, and
  multi-engine routing to hard failures.

### Phase 4: Validate Multi-Engine Deployment

- Start one runtime at a time through `_CI/startUniverse.sh`.
- Seed `RealityEngine_Machines`.
- Verify Manager reads `RE_REGISTRY_URL` and can switch active runtime.
- Run the 5-of-5 voting-quorum multi-instance conformance lane (`--engines=cpp:1,lsp:1,scala:1,rust:1,go:1`).

### Phase 5: Publish Release Contract

- Tag the six repositories at compatible commits.
- Record the deployment contract version and surface spec hash in release
  notes.
- Keep the machine corpus validation summary with the release artifact.
