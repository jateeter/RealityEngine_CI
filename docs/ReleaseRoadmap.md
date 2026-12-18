# Release Roadmap: Release 0.01 / MVP (`release-v0.0.1`)

Last reviewed: 2026-10-30

This is the task tracker for the first MVP release of the integrated RealityEngine
application. It is the one place where release work is listed, ordered and
checked off. Everything here is a task with an ID, an owner area, its
dependencies and a definition of done.

[`MVP_ROADMAP.md`](MVP_ROADMAP.md) keeps the gate history (G1–G4) and the
evidence behind it. [`../RELEASE.md`](../RELEASE.md) defines how a release is
built, certified, cut, installed and rolled back. This file brings the
evaluation tasks R01–R15 (PR #560, merged into `MVP_ROADMAP.md` on 2026-10-21) into one sequence
together with the work the primary target adds; the
[mapping](#mapping-from-r01r15) shows where each R-task went.

**Decisions A1–A11 were made on 2026-10-17** (below). Work proceeds A → B → C →
D → E → F, followed by the full release documentation.

**`release-v0.0.1` was released on 2026-10-30** (F4): candidate `-rc6`
promoted by digest, every repo tagged, recorded in
[`releases/release-v0.0.1.json`](../releases/release-v0.0.1.json) with notes in
[`releases/release-v0.0.1.md`](../releases/release-v0.0.1.md). F5's released-set
smoke and the full documentation set remain.

## The release target

> **A Mac with Apple Silicon running macOS 26 or later can download versioned
> RealityEngine Docker images and install, with one command, a full working
> deployment of the RealityEngine suite.**

A full deployment means all of the following, running from published images and
needing no source checkout, compiler or build toolchain on the Mac:

| Component | Runs as |
|---|---|
| C++, Common Lisp and Scala Reality Engines and Perception Engines, **as many instances of each as the operator configures at start-up** (A7, A9) | containers |
| Machine corpus: the **regression corpus**, plus dynamic loading of further machines from `RealityEngine_Machines` after deployment (A8) | data image and a catalog volume |
| Instance registry, MCP server, integrations config, instance UUID allocation | containers (today host processes, C2) |
| Manager: Visualizer backend and frontend | containers |
| localAIStack API, Qdrant, Redis | containers |
| OpenClaw browser sidecar, Open WebUI | containers |
| OpenClaw gateway | **native on the host**: the Mac's own `openclaw` under a LaunchAgent (#592) |
| PIM and the Solid Community Server (the authoritative POD) | containers |
| Prometheus, Loki, Promtail, Grafana (one stack) | containers |
| TLS front end | container |
| Ollama with `nemotron-3-nano:4b-mlx` (#593) | **native on the host**, so it uses the Apple GPU (A6) |
| HealthKit bridge | iPhone app built with Xcode: an **untested development deployment** in `release-v0.0.1` (A10); certified on the release install, mirror from the phone included, from `release-v0.0.2` (#808) |

## Where we are, 2026-10-12

| Area | State | Evidence |
|---|---|---|
| Source build of all ten repos | **Green.** Every repo builds through CI at `origin/main` | local run `20261008T215059Z` |
| Hosted nightly regression | **Green 8 nights running** (2026-10-05 → 10-12). Parity stages pass on cpp/lsp/scala. MQTT Yuma skips nightly (broker timeout); localAI, OpenClaw, PIM mirror and HealthKit are refused by the hosted profile | `regression-tests.yml`, latest scheduled run 2026-10-12 at CI `7f6849f` |
| Weekly full-corpus cycle | **Green 3 weeks running.** 1,327 machines and 12 domains, nothing skipped; all three runtimes load 1,327 at event dimension 16,944; 1,322 agents rebuilt and matched | run 38113606637, 2026-10-11 |
| Local-lane certification | **Last candidate predates current main.** `20261008T215059Z` passed 17 live stages and skipped 3 (iPhone, Yuma, arbiter sweep), with the deployment suite not run. CI#561, Manager#257 and localAIStack#122/#123 merged after it | `.regression-tests/runs/20261008T215059Z/` |
| **Downloadable images** | **None.** Every RealityEngine image builds from a sibling checkout (`build: ../RealityEngine_*`). No image is published, except PIM's `:latest` on main. localAIStack's release workflow builds with `push: false` | `docker-compose.yml`; workflows |
| **Self-contained deployment** | **No.** The Docker path needs `MACHINES_DIR` and bind-mounts `./config`, `./certs`, `nginx/` and `../localAIStack/data/machines`. The instance registry, MCP and Ollama run on the host | `startUniverse.sh`, `docker-compose.yml` |
| **One deployment** | **No: four compose stacks** (CI, localAIStack, localOpenClawStack, PIM). `scripts/check-shared-service-versions.py` reports 8 divergences from `config/shared-service-versions.json`: Loki, Promtail, Grafana and Prometheus in CI's compose, Qdrant in `Dockerfile.qdrant`, and Open WebUI (`:main` in localAIStack, v0.9.6 in localOpenClawStack). No workflow runs the checker | compose files; the checker |
| Engines in containers | **Fixed trio only.** The Docker path runs `cpp:1,lsp:1,scala:1` as six hand-written services, live-verified on this Mac on 2026-10-03 (#516). Multi-instance is native-only | `docker-compose.yml`, CI#165 |
| Release model | **Commits, not artifacts**, until 2026-10-17. `RELEASE.md` is now revised for A2 | `RELEASE.md` §What a release is |

## How to track this file

- Each task has a status: `open`, `in progress`, `blocked`, `done` or `decided`.
  Change it in the same PR that changes the underlying state, and name the PR,
  run ID or issue that proves it. A task marked done without a reference is the
  failure mode `MVP_ROADMAP.md` warns about.
- When a task gets its own GitHub issue, add the issue number in the Tracking
  column.
- An unchecked task is open even when the code behind it has merged. Acceptance
  is evidence, not a merge.
- Anything found during the work but not fixed is recorded under the task as
  *noticed, not chased* (engineering contract).

### Status summary

| ID | Task | Area | Depends on | Status | Tracking |
|---|---|---|---|---|---|
| **A1** | Release version: `release-v0.0.1` | owner | — | decided 2026-10-17 | |
| **A2** | A release includes its images | owner | — | decided 2026-10-17 | |
| **A3** | Public GHCR, `ghcr.io/jateeter/re-<component>` | owner | A2 | decided 2026-10-17 | |
| **A4** | Apple Silicon only | owner | — | decided 2026-10-17 | |
| **A5** | Docker Desktop | owner | — | decided 2026-10-17 | |
| **A6** | Ollama native on the host | owner | — | decided 2026-10-17 | |
| **A7** | Instances configured at each start | owner | — | decided 2026-10-17 | |
| **A8** | Regression corpus shipped; dynamic loading from Machines | owner | — | decided 2026-10-17 | |
| **A9** | Scala, LSP and C++ instances all in the release | owner | — | decided 2026-10-17 | |
| **A10** | HealthKit bridge as an untested Xcode development deployment | owner | — | decided 2026-10-17 | |
| **A11** | #562/#563/#564/#317 are next-release features | owner | — | decided 2026-10-17 | |
| **B1** | One Dockerfile per image, and the image catalog | CI + repos | A2 | in progress | |
| **B2** | Self-contained images | CI + repos | B1 | open | |
| **B3** | Pin and unify third-party images | CI + repos | — | in progress | OCS#58, localAIStack#129, PIM#84 |
| **B4** | Native arm64 builds | CI | A4, B1 | in progress | |
| **B5** | Release image workflow | CI | A3, B4 | done: `release-v0.0.1-rc1`, `-rc2`, `-rc3` (12 images: the gateway image left with #592), then `-rc4` (rc3 plus the Grafana fix #650) `-rc5` (rc4 plus Manager#304, loaded machines' test sequences on every PE) and `-rc6` (rc5 plus Manager#306/#307, Machines/Perception navigation and graph refresh after a load), all public and anonymously pullable; rc6 promoted to `release-v0.0.1` by digest | runs 39300675853, 39315175811, 40605186263, 40802198200, 40821825935, 40928992020; promotion 41001743259 |
| **B6** | Image hygiene | all | B1 | open | |
| **C1** | Release compose, engines generated from the instance spec | CI | B2, B3 | in progress: live on the developer Mac |  |
| **C2** | Instance registry, MCP, config and UUIDs in containers | CI | B2 | in progress: live on the developer Mac |  |
| **C3** | Installer CLI | CI | C1, C2, A5, A6 | in progress: live on the developer Mac |  |
| **C4** | Persistence and lifecycle | CI | C1 | in progress: down/up and spec change verified |  |
| **C5** | Install documentation | CI/docs | C3, A2 | in progress: `INSTALL.md` drafted |  |
| **C6** | Dynamic machine loading from `RealityEngine_Machines` | CI + Manager | C2 | in progress: live on the developer Mac | Manager#276 |
| **D1** | Runtime and observability soak, multi-instance | CI/engines | C3 | in progress: multi-instance soak passed | LSP#165, Scala#191 |
| **D2** | 2D/3D UI acceptance | Manager | C3 | open | |
| **D3** | localAI reaches every engine | localAI/CI | C2 | in progress: passes on the install | |
| **D4** | PIM mirror in the deployment; bridge as development deployment | PIM/bridge | C3, A10 | in progress: mirror passes on the install | |
| **D5** | MQTT disposition | CI/MQTT | A11 | in progress: Yuma answering; stage passes | CI#578 |
| **D6** | Release asset checks | Machines/OpenClaw/CI | A8 | in progress | |
| **D7** | Deployment suite | CI | C3 | in progress: live suites green on the install | CPP#171, Scala#190, LSP#164, Machines#217 |
| **E1** | `local-containerized` lane on published images | CI | B5, C3 | done: certifying form green on `release-v0.0.1-rc6` (`e1-rc6-cert-20261029a`, 0 new failures, no change from rc5's `e1-rc5-cert-20261029a`, 44 machines per engine); before it rc5 (`e1-rc5-cert-20261029a`, no change from rc4's `e1-rc4-cert-20261029a`) and rc4 (`e1-rc4-cert-20261029a`, no change from rc3's `e1-rc3-cert-20261028a`, 44 machines per engine); development form from the same commits `e1-rc3-20261027b`. Earlier: rc2 `e1-rc2-20261019a` | CI#165, CI#590, localAIStack#159 |
| **E2** | Native vs containerized comparison | CI | E1 | done for the release: `f1-native-rc6-20261029a` vs `e1-rc6-cert-20261029a`, 53/57 reports identical, 4 explained (`releases/release-v0.0.1.md`). Before it rc3: `e2-native-rc3-20261027b` vs `e1-rc3-20261027b`, 52/57, 5 explained; the first pair (`e1-rc3-20261027a`) found the release image missing localAI's 11 domain machines, fixed by localAIStack#159 | |
| **E3** | Clean-Mac install test | CI/operator | B5, C3, C4 | done on `release-v0.0.2` (2026-11-20 and 21, owner, second Mac): install (78 min), asset smoke and IFRS chain, HealthKit on the install's new CA, machine load (#829), spec change, upgrade and uninstall (#831) passed; the documented rollback to v0.0.1 failed (#830), and passed with v0.0.1's own CLI and manual steps; recorded in `releases/release-v0.0.2.md`. Before it, done on `release-v0.0.1-rc6` (2026-10-29, owner, second Mac) except the full wipe: upgrade from rc5, uninstall, fresh install, machine load, spec change and uninstall all succeeded; the host tools were already present, so their from-scratch installation was not exercised (below). The first rc3 attempt found the No Data dashboards (#650) and a reinstall over leftover volumes failing `pim-bootstrap` (`uninstall.sh`, #649) | |
| **E4** | Release eligibility enforced | CI tooling | A1, A2, B5 | done (2026-10-29): `release-manifest.py check` and `published`, run by `cut-release.sh`; `--images`, `--native-run-dir` for F2 | |
| **E5** | Release documentation aligned | CI/docs | A1, A2 | done (2026-10-30): no step pending in `RELEASE.md`; `INSTALL.md`, README and the roadmaps checked against the release | CI#679 |
| **F1** | Freeze and final certification | release operator | D*, E1–E5 | done (2026-10-30): native `f1-native-rc6-20261029a` at rc6's commits, with E1 `e1-rc6-cert-20261029a` | |
| **F2** | Versioned manifest with image digests | release operator | F1 | done: `releases/release-v0.0.1.json`, 10 repos and 12 digests, not provisional | CI#664 |
| **F3** | Cut rehearsal | release operator | F2 | done: no drift, 22/22 tags and images clear | CI#665 |
| **F4** | Publish tags and images | release owner | F3 | done (2026-10-30): 10 tags pushed, 12 images promoted (run 41001743259), 22/22 resolve to the manifest | |
| **F5** | Release notes, full release documentation, released-set smoke | CI/docs | F4 | in progress: notes published; operator guide, full documentation set and released-set smoke open | |

---

## A. Decisions, made 2026-10-17

Each is reflected in `RELEASE.md` where it changes the process.

- [x] **A1 — Version: SemVer `0.0.1`, tagged `release-v0.0.1`.** The milestone
  name is "Release 0.01". The tag is inside D1's `release-vN.M.Z` namespace, so
  `release-manifest.py` and `cut-release.sh` accept it unchanged; it cannot
  collide with the local `v0.0.1-baseline` tag.
- [x] **A2 — A release is the certified commit set plus the images built from
  those commits, pinned by digest in the release manifest.** `RELEASE.md` is
  revised accordingly.
- [x] **A3 — Public GHCR, `ghcr.io/jateeter/re-<component>`.** Public images
  need no login on the Mac. A new GHCR package is private until its visibility
  is changed once in the package settings; that is an owner step the first
  time each image is pushed (B5).
- [x] **A4 — Apple Silicon only (M1 and later).** Images are `linux/arm64`; no
  `amd64` image is released, and an Intel Mac is not supported.
- [x] **A5 — Docker Desktop.** The minimum version is set by E3. Other runtimes
  are not tested.
- [x] **A6 — Ollama native, not in Docker,** so it uses the Apple GPU. Containers
  reach it at `host.docker.internal:11434`. The installer checks for it and for
  the universe model `nemotron-3-nano:4b-mlx` (and the embedding model), the
  models the local lane pins.
- [x] **A7 — Not a fixed trio: each start-up configures its own instance
  deployment,** as `startUniverse.sh --engines=cpp:N,lsp:N,scala:N` does
  natively. The engine services are generated from that spec (C1), each
  instance with its own UUID (#296) and instance-registry entry (C2).
- [x] **A8 — The shipped corpus is the regression corpus**
  (`config/regression-corpus.txt`). After deployment, machines can be loaded
  dynamically from `RealityEngine_Machines`, which is expected to grow and
  change over time (C6).
- [x] **A9 — Scala, LSP and C++ instances are all available in the release.**
  The legacy TLS-proxied pair (Scala `reality-engine` plus the TypeScript PE) is
  not an engine instance (#363) and stays in the development compose only.
- [x] **A10 — The HealthKit bridge is a Swift app for the iPhone, released now as
  an untested development deployment that needs Xcode to build and install.**
  The iPhone leg is not a release requirement; the PIM mirror it feeds stays
  release-blocking (decision D2 in `MVP_ROADMAP.md`).
- [x] **A11 — #562, #563, #564 and #317 are feature enhancements prepared for
  the next release.** None is part of `release-v0.0.1`. The release makes no
  LLM-drift-evaluation or MQTT-parity claim.

## B. Images: build and publish

- [ ] **B1 — One Dockerfile per image, and the image catalog.** Commit
  `release/images.json`: for every image, its name, source repo, build context,
  Dockerfile and the commit it is built from. Remove the duplicates: CI
  `docker/visualizer-*` and `docker/perception-engine-*` (Manager's own
  Dockerfiles are the ones the compose uses), and `RealityEngine_Scala/Dockerfile`
  and Scala's `perception-engine/Dockerfile` (CI's `docker/scala*` are the ones
  the compose uses).
  - Image set: `re-cpp`, `re-lsp`, `re-scala`, `re-scala-pe`,
    `re-visualizer-backend`, `re-visualizer-frontend`, `re-localai-api`,
    `re-mcp`, `re-pim`, `re-css`, `re-init` and `re-registry` (C2), and
    `re-corpus` (A8). rc3 dropped `re-openclaw-gateway`: the gateway runs on
    the Mac (#592).
  - **Done:** the catalog is committed, and each image builds from exactly one
    Dockerfile.
  - **Progress (2026-10-17):** `release/images.json` is committed with 13
    images, validated by `scripts/check-release-images.py` and its unit test in
    the Scripts Unit Tests job. CI's unused `docker/visualizer-*` and
    `docker/perception-engine-*` are removed, and Scala's own drifted copies
    (RealityEngine_Scala#189, merged).
- [ ] **B2 — Self-contained images.**
  - Bake configuration, nginx configuration and Grafana dashboards into the
    images.
  - `re-corpus` carries the regression corpus, materialized by
    `scripts/materialize-machine-corpus.sh` from `RealityEngine_Machines` and
    `localAIStack/data/machines` at the release pins. Engines and the OpenClaw
    agents load the same corpus from it.
  - Replace the bind mounts (`MACHINES_DIR`, `./config`, `nginx/`,
    `../localAIStack/data/machines`) with `re-corpus` and named volumes.
  - Generate certificates and secrets at first run (C3); never put them in a
    layer.
  - **Done:** every image starts with no host path mounted except named volumes
    and the generated certificate and secret volume.
- [ ] **B3 — Pin and unify third-party images.**
  - Converge every declaration on `config/shared-service-versions.json`. Today
    there are 8 divergences: CI's Loki, Promtail, Grafana and Prometheus;
    `Dockerfile.qdrant`; Open WebUI in localAIStack (`:main`) and
    localOpenClawStack. Then pin each by digest in the release compose.
  - Wire `scripts/check-shared-service-versions.py` into a workflow so a new
    divergence or floating tag fails a PR.
  - Base images follow the owner's rules: PIM moves from `node:22` to Node 26.8.
    Check the Scala builder/runtime JDK pairing (Temurin 17 builder, Temurin 25
    runtime).
  - **Done:** the checker passes and runs on every PR; no floating tag in any
    release image or compose file.
  - **Progress (2026-10-17):**
    - CI's compose is on Loki/Promtail 3.4.2, Grafana 11.6.1 and Prometheus
      v2.53.4. `config/loki-config.yml` is migrated for 3.x (`shared_store`
      removed, `delete_request_store` added). Verified in an isolated compose
      project: Loki 3.4.2 starts on fresh storage and on a copy of the existing
      2.9 volume, a pushed line queries back, Promtail ships the native cpp,
      lsp and scala logs, Grafana loads all 8 dashboards, and both data sources
      connect.
    - `Dockerfile.qdrant` was used by no compose file and is removed; the
      engines use localAIStack's Qdrant.
    - Open WebUI is v0.11.3 everywhere: localOpenClawStack#58 (merged; v0.11.3
      migrates a copy of the v0.9.6 data and keeps what `sync-webui-admin.sh`
      needs) and localAIStack#129 (merged; `:main` already reported 0.11.3).
      The checker passes across all ten repos.
    - The checker now always scans its own repo, says which repos it scanned,
      and includes PIM. It used to resolve the workspace from the real path,
      so a worktree run scanned nothing and passed. It runs in the Scripts
      Unit Tests job.
    - PIM on Node 26.8, non-root with a health check, runners pinned
      (PIM#84).
    - **Open:** digest pins in the release compose (C1).
- [ ] **B4 — Native arm64 builds** (A4). Build every image on `ubuntu-24.04-arm`,
  available to these public repos. No QEMU emulation and no amd64 image. Fix
  PIM's `ubuntu-latest` runner pin.
  - **Done:** every image builds green on a hosted arm64 run.
  - **Progress (2026-10-17):** `release/build-images.py` builds the catalog
    natively for `linux/arm64`. Locally, on an Apple Silicon Mac, all 11
    buildable images built: `re-cpp` 167 MB, `re-lsp` 249 MB, `re-scala`
    701 MB, `re-scala-pe` 590 MB, `re-visualizer-backend` 268 MB,
    `re-visualizer-frontend` 104 MB, and the rest. `re-visualizer-frontend`
    first failed on a stale cached `npm install` layer (TypeScript 7 without
    its linux-arm64 binary), from a tree that builds cleanly without the
    cache. A pushed build therefore always uses `--no-cache --pull`, and
    Manager's Dockerfiles should move from `npm install` to `npm ci` (B6).
    `release-images.yml` builds every image on `ubuntu-24.04-arm` for any PR
    that touches the image build.
- [x] **B5 — Release image workflow** (`release-images.yml`). From a candidate
  manifest it checks out each repo at its pinned commit and builds every image
  in the catalog. It pushes to `ghcr.io/jateeter/re-<component>` tagged with
  the candidate tag (`release-v0.0.1-rcN`) and the commit SHA. It adds OCI
  labels (`source`, `revision`, `version`), SBOM and provenance attestations,
  and writes every digest to `images.json`. A `promote` mode retags certified
  candidate digests as `release-v0.0.1` without rebuilding. Pull-request builds
  don't push.
  - **Done:** a candidate build produces images whose `revision` labels equal
    the manifest's pins, and every package is public (A3).
  - **Progress (2026-10-17):** `release-images.yml`, `release/build-images.py`
    and `release/promote-images.py`. A dispatch with a candidate tag builds
    from `pins` (default: each repo's main), pushes with SBOM and provenance,
    and uploads the images file. A dispatch with `promote_from` retags the
    candidates by digest and refuses to move an existing release tag. A
    release tag can only be promoted, never built.
  - **Done (2026-10-19):** run 39300675853 pushed `release-v0.0.1-rc1`, 13
    images for linux/arm64, from each repo's `origin/main` at dispatch (owner's
    choice, rather than `e1-20261019f`'s pins: since that run the mains took
    only Dependabot bumps and Node 26.12; CPP, LSP and Scala are unchanged).
    Every image's `revision` equals its pin, and every package answers an
    anonymous manifest pull, so all are public. The images file is the run's
    `release-images-release-v0.0.1-rc1` artifact. Pins: CI `7de8f8c`, CPP
    `9704061`, LSP `45b721e`, Scala `f02cd03`, Machines `b77bf98`, Manager
    `65eb0dc`, localAIStack `d0c9cf6`, localOpenClawStack `1b876c0`, PIM
    `521e1d9`.
  - Run 39315175811 pushed `release-v0.0.1-rc2` with the same pins except CI
    `a260777` (CI#590, the Open WebUI fix E1 found). Its images file is the
    run's `release-images-release-v0.0.1-rc2` artifact.
  - Run 40605186263 pushed `release-v0.0.1-rc3` on
    2026-10-28: 12 images (Ollama and the OpenClaw gateway run on the Mac,
    #592, so `re-openclaw-gateway` is gone). Pins are the commits E1 and E2
    ran, each `origin/main` at dispatch: CI `fc60831`, CPP `1a66823`, LSP
    `de28483`, Scala `e5d1745`, Machines `7d9bf07`, Manager `af99f99`,
    localAIStack `f894e0f`, localOpenClawStack `ef036c9`, PIM `521e1d9`. Every
    package answers an anonymous manifest pull at its digest. The images file
    is the run's `release-images-release-v0.0.1-rc3` artifact (sha256
    `1b78605b…`, expires 2027-01-25), committed as
    `release/candidates/release-v0.0.1-rc3.images.json` (#646).
  - Run 40802198200 pushed `release-v0.0.1-rc4`, the current candidate, on
    2026-10-29: rc3's pins with CI at `d8851ef`, which fixes the four Grafana
    dashboards that showed No Data in a release install (#650). Only `re-init`
    and `re-mcp` are built from new source. Every package answers an anonymous
    manifest pull at its digest, and each `release-v0.0.1-rc4` tag resolves to
    it. Its images file is `release/candidates/release-v0.0.1-rc4.images.json`
    (sha256 `0df2d168…`).
  - Run 40821825935 pushed `release-v0.0.1-rc5`, the current candidate, on
    2026-10-29: rc4's pins with Manager at `2ea8d52`, which interns a loaded
    machine's test sequences as sources on the PE paired with every RE the
    load reached (RealityEngine_Manager#304), and CI at `b0f8b4b` (since
    `d8851ef` only documentation, `install.sh` and host-requirements' release
    field). Every package answers an anonymous manifest pull at its digest,
    and each `release-v0.0.1-rc5` tag resolves to it. Its images file is
    `release/candidates/release-v0.0.1-rc5.images.json` (sha256 `c6db5c71…`).
    An earlier dispatch, run 40821660838, pinned CI at `d8851ef` and was
    cancelled before it finished: E1's provenance check compares each image's
    revision with the run's worktree, which is `origin/main`, so every pin
    has to be its repo's `origin/main` when the certifying run starts.
  - Run 40928992020 pushed `release-v0.0.1-rc6`, the current candidate, on
    2026-10-29: rc5's pins with Manager at `c134d78` (RealityEngine_Manager#308:
    Machines/Perception navigation at the upper left with the Interconnection
    view removed, #306, and the graph refreshing after a load, #307) and CI at
    `5213088`. Every package answers an anonymous manifest pull at its digest,
    each `release-v0.0.1-rc6` tag resolves to it, and every revision label
    equals its pin. Its images file is
    `release/candidates/release-v0.0.1-rc6.images.json` (sha256 `a747159b…`).
    The hosted parity job then failed on the candidate PR (#658): two of this
    repository's e2e specs still drove Manager's removed Interconnect and back
    buttons. #659 moved them to the new navigation; it changes only
    `e2e/tests/`, which no image contains, so rc6's images and certification
    are unaffected.
  - Noticed, not fixed: `release-images.yml`'s pull-request paths omit
    `release/compose.yml`, which `re-init` carries, so CI#590 merged without
    its image being built; the rc2 dispatch built it.
- [ ] **B6 — Image hygiene.** Each image runs as a non-root user, has a
  `HEALTHCHECK`, contains no secrets, and stays within a size budget recorded
  per image. Today localAI is 1.44 GB and the OpenClaw browser 4.4 GB.
  - **Done:** a hygiene check in the image workflow passes for every image.

## C. Install bundle for macOS

- [ ] **C1 — Release compose, with the engines generated from the instance
  spec.**
  - `release/compose.yml` holds the fixed services, by image digest only, with
    no `build:` and no sibling path. It merges the CI, localAIStack,
    localOpenClawStack and PIM stacks into one project, with one monitoring
    stack, one Open WebUI and one Qdrant.
  - The engine services are not hand-written. `re-init` generates them from the
    operator's spec (`--engines=cpp:2,lsp:1,scala:1`, default
    `cpp:1,lsp:1,scala:1`) as `compose.engines.yml`. It writes one RE and one PE
    service per instance (`engine-cpp-1-re`, `engine-cpp-1-pe`, …) and the
    matching Prometheus targets.
  - **Ports:** published in bands per engine type and stride 10 per instance
    (PE then RE): scala 6100/6101, 6110/6111, …; cpp 6300/6301, …; lsp
    6600/6601, …. That allows up to 20 instances of a type without overlap, and
    the bands avoid what macOS holds (5000/7000, AirPlay Receiver).
  - **Done:** `docker compose config` validates for several specs, and `up`
    brings every service healthy with nothing but images and volumes.
- [ ] **C2 — Instance registry, MCP, config and UUIDs in containers.** Today
  `startUniverse.sh` serves the instance registry from a host shim, runs MCP as
  a host `node` process, generates `config/integrations.json`, and allocates
  instance UUIDs (`scripts/lib/instance_uuids.py`) into `~/.reality-engine/`.
  - Move all of it into `re-init`, a one-shot job, plus `re-registry`, a small
    instance-registry service. `re-init` reuses `instance_uuids.py` and the
    `registry_add` entry shape unchanged.
  - UUIDs persist in a named volume, and #296's rules still hold: one UUID per
    instance, never shared, kept across restarts. An instance removed from the
    spec keeps its UUID for when it returns.
  - The instance registry is served in two views of the same instances: host
    addresses (`localhost:<port>`) at `/re-registry.json`, which
    `registry_url()` and its helpers resolve, and container-network addresses
    for the services inside the deployment.
  - **Done:** for a multi-instance spec, the instance registry lists every
    instance with its UUID and no host process; `instance_uuids.py
    check-registry` passes.

**Progress on C1–C4 and C6, 2026-10-17.** `release/compose.yml`,
`release/init/` (`re-init`), `release/corpus/` (`re-corpus`), `release/config/`
and `release/realityengine` were installed live on the developer Mac (Apple
Silicon, macOS 26.6, Docker Desktop 29.8) from locally built arm64 images,
with `realityengine install --local`:

- **Everything up.** All 26 services healthy or completed (20 fixed, plus the trio's 6 engine services): the engines,
  instance registry, localAI with Qdrant and Redis, OpenClaw with its browser
  and Open WebUI, PIM with CSS and its bootstrap, MCP, Manager behind the TLS
  proxy, Loki, Promtail, Prometheus and Grafana.
- **Every surface answered, against the install itself:**
  - each engine RE and PE healthy, with the 23-machine regression corpus;
  - the instance registry's two views; `check-registry` passes;
  - each engine's `/api/engine/clock` reports the UUID `re-init` allocated;
  - Manager's UI over TLS, `/api/engines` listing every instance, and
    `/api/pe/*` proxied to the active PE;
  - the Load Machines catalog: 1,335 machines;
  - localAI `ok`, with `bridge_engines` equal to the instance registry;
  - the Open WebUI admin signs in with the generated credentials;
  - PIM reports `podAccess: true`;
  - MCP `ok`;
  - all engine targets up in Prometheus, 8 dashboards in Grafana, and every
    container's logs in Loki through Promtail's Docker discovery.
- **A7, the spec changed live** from `cpp:1,lsp:1,scala:1` to
  `cpp:2,lsp:1,scala:1`: `cpp-2` joined on its band ports (6310/6311) with a
  fresh UUID, every existing UUID was kept, and localAI picked it up.
- **C4: `down`, then `up`** kept the UUIDs and their Lamport clocks (0 →
  1024), a record written to the Solid pod, and the loaded machines, which are
  replayed into every instance.
- **C6:**
  - `machines load --domain ai-services` loaded 9 machines into all four
    instances and refreshed every PE;
  - `machines sync` replaced the catalog with RealityEngine_Machines `main`
    (`dde5f97c3f06`, 1,327 files) in 5 seconds;
  - a bad ref is refused with the catalog unchanged.
- **Memory:** the default trio uses about 3.9 GB of Docker memory when idle.
  Open WebUI is the largest (1.3 GB); each engine container is under 200 MB
  idle. The installer warns below 8 GB. Under-load figures are D1's.

Found and fixed on the way:
- **localOpenClawStack#59:** three scripts named `claude.md` for the tracked
  `CLAUDE.md`. `harden-config.sh` therefore failed on any case-sensitive
  filesystem, and `start.sh --fresh` deleted the file.
- **Manager#276:** Load Machines decided presence by id. C++ and Scala mint
  ids, so a repeated load gave them `<name> v2` copies and left LSP without
  them: three runtimes holding different machine sets.
- **localAI must restart when the instance spec changes.** It registers its
  machines with each engine at start, so `cpp-2` lacked them until localAI
  carried `RE_ENGINES` in its environment.
- **An image built while Docker's disk was full** (`re-visualizer-frontend`)
  had an empty nginx config and site, with the build reporting success.
  Rebuilt.

**Open:** a clean Mac (E3), installing `release-v0.0.1-rc6`,
and `upgrade` between two published versions.
- [ ] **C3 — Installer CLI** (`realityengine install | up | down | status |
  upgrade | uninstall | machines`).
  - It is a small shell script that runs on the stock macOS `/bin/bash` (3.2),
    because a clean Mac has nothing else; the logic runs in `re-init`.
  - **Checks first:** macOS ≥ 26, Apple Silicon, Docker Desktop and its version
    (A5), the memory and disk given to Docker, and free ports.
  - **First run:**
    - Generate the local CA and certificates (from
      `certs/generate-dev-certs.sh`) and offer to trust the CA in the Keychain.
    - Generate the secrets: the HealthKit ingest token, the OpenClaw gateway
      token and the Grafana admin login.
    - Check native Ollama and pull the model (A6).
    - Run `re-init` for the instance spec, then `docker compose pull`, `up`,
      wait for health, and print the URLs.
  - It never writes into a source checkout. The incident behind the rule "never
    run workflow setup on the real checkout" is the reason.
  - **Done:** on a prepared Mac, `realityengine install` reaches a healthy suite
    and `status` reports every component and instance.
- [ ] **C4 — Persistence and lifecycle.**
  - Named volumes for instance UUIDs and clocks, the localAI state directory
    (`llm-drift.jsonl` and the removal record), Qdrant, Redis, the PIM/Solid
    PODs, Grafana, Prometheus and the machine catalog (C6).
  - `up --engines=` changes the instance spec of an installed release.
    `upgrade` moves to new digests and keeps the data; `upgrade --to <previous>`
    rolls back; `uninstall` keeps the data unless `--purge` is given.
  - **Done:** changing the spec, upgrading from a candidate to the release, and
    rolling back all keep the UUIDs and the POD contents.
- [ ] **C5 — Install documentation.** `INSTALL.md`: prerequisites, install,
  first run, choosing instances, URLs, loading machines (C6), troubleshooting
  (ports, Docker memory, Ollama, certificate trust), upgrade, uninstall, and the
  HealthKit bridge as an Xcode development deployment (A10).
  `DOCKER_QUICKSTART.md` becomes the development path and points to
  `INSTALL.md` for users.
  - **Done:** reviewed, and followed word for word in E3.
- [ ] **C6 — Dynamic machine loading from `RealityEngine_Machines`** (A8).
  - `realityengine machines sync [--ref <git ref>]` downloads
    `RealityEngine_Machines` at a ref (default `main`) from GitHub into the
    catalog volume. It validates the machines against the schema before
    accepting them. No git or checkout is needed on the Mac.
  - Manager's Load Machines modal offers the whole catalog, every domain, from
    that volume (`MACHINES_CATALOG_DIR`, Manager#257).
  - `realityengine machines load <name…> | --domain <d> | --all` loads machines
    into **every** running engine through the RE API, as
    `RealityEngine_Machines/scripts/seed-machines.sh` does, then refreshes PE
    sources (`scripts/pe-source-bootstrap.sh`). Loading the same set into every
    instance keeps the engines in parity.
  - The installed state records the catalog's ref and commit, and which
    machines were loaded beyond the shipped corpus.
  - **Done:** a machine merged to Machines `main` after the release is synced,
    loaded into a running multi-instance install, and reported identically by
    every engine.

## D. Product acceptance, run on the installed images

- [ ] **D1 — Runtime and observability soak, multi-instance** (was R04).
  - **Spec:** the default `cpp:1,lsp:1,scala:1` and a multi-instance spec,
    `cpp:2,lsp:2,scala:2` (A7).
  - **Checks:** every RE/PE health endpoint, unique stable instance UUIDs,
    machine-load counts, and that the running image digests match the manifest.
  - **Soak:** at least ten minutes of stepping, stream heartbeats and metric
    scrapes with no stream loss, health starvation or orphaned container.
  - **Observability:** Prometheus targets are up for every instance, engine logs
    reach Loki, and the Grafana panels show live data (CI#557/#558); idle or
    disabled panels are explained.
  - **Done:** a soak log and an endpoint/UUID inventory for both specs, tied to
    the image digests.
- [ ] **D2 — 2D/3D UI acceptance** (was R05). Engine switching across cpp, lsp
  and scala instances in both views; arcs and arrowheads, state changes, popup
  placement, no stale activity after a switch. Across themes and small
  viewports.
  - **Criteria:** arc/arrowhead contrast ≥ 3:1 and labels ≥ 4.5:1.
  - **Manager#254's gaps:** the matched ring is 2.4:1 under Light, 32×32 nodes
    open no tooltip, and Firefox/WebKit are untested.
  - The Load Machines modal offers the whole catalog and every domain (C6,
    Manager#257).
  - **Done:** a matrix with screenshots; each gap fixed or recorded as a
    limitation.
- [ ] **D3 — localAI reaches every engine** (was R06). localAI fans out to every
  engine instance on the container network. `verify_localai_reach` passes:
  every engine holds the same localAI machines and sensors, and
  `bridge_engines` equals the instance registry.
  - An in-scope 3-of-3 disagreement on identical deterministic input blocks
    the release.
  - LLM drift is collected (`/observations/drift`) but not evaluated (A11).
  - **Done:** the check passes on the containerized lane for both D1 specs.
- [ ] **D4 — PIM mirror in the deployment; the bridge as a development
  deployment** (was R07).
  - **Mirror cases, required (D2):** an approved batch is written; a conflict
    leaves the POD unchanged; no owner approval gives 403; changing the metric
    scope at run time is honoured. Run against the containerized PIM and Solid
    server.
  - **Bridge (A10):** document building and installing it from source with
    Xcode against the installed PE, including the TLS/CA trust and the ingest
    token. Not tested for this release; an iPhone run, if one happens, is
    recorded as extra evidence.
  - **Done:** green mirror results at the release commits, and the bridge's
    development-deployment instructions in `INSTALL.md`.
- [ ] **D5 — MQTT disposition** (was R08). Yuma has timed out on every nightly
  and on the last local run. Re-probe it on its own: record a pass, or record
  the named external-broker limitation. No MQTT-parity claim (A11).
  - **Done:** a Yuma result or limitation recorded at the release commits.
- [ ] **D6 — Release asset checks** (was R09). All eight families at the release
  corpus fingerprint: corpus validation (ROBOT, SHACL, QUDT, nothing skipped),
  JSON Schema, oracles, cesgen bindings, OpenAPI and its mirrors, CES contract
  shards, OWL baselines, and the OpenClaw agent index
  (`--require-current-digest`).
  - Count corpus machines (1,327) and JSON artifacts (1,337) separately.
  - **In progress:** the weekly cycle of 2026-10-11 (run 38113606637) is current
    full-corpus evidence: static sweep, load parity and agent corpus. It is not
    yet at the release pins.
  - **Done:** 8/8 at the release commits, tied to the corpus fingerprint.
- [ ] **D7 — Deployment suite** (was R10). Run the deployment suites against the
  installed bundle and its instance registry. Report availability, instance
  registry alignment, contract parity, byte equivalence and integration success
  separately, and let no in-scope failure hide behind a summary pass.
  - **Done:** an exact-pin report attached to the release evidence.

**Phase D progress, 2026-10-18/19**, on the install (`cpp:2,lsp:1,scala:1`),
from images built at the current mains. Each defect found was fixed at the
source, the image rebuilt, and the check re-run.

- **D7, the live suites, all green:**
  - CI multi-engine e2e: 26 passed, 0 failed, including every byte-equivalence
    surface of `tree-to-pe-manager-equivalence`.
  - RealityEngine_Machines smoke, integration and e2e: 63 passed, 0 failed,
    including the new declared-id 3-of-3.
  - Manager frontend e2e: all pass, `openclaw-portal` 6/6 against the
    install's own OpenClaw config.
  - Not exercised on this lane: `pe-source-arcs` (3 tests) posts to Manager's
    reported `pe_url`, the instance registry's container view, and Manager
    has no proxy route for `/api/sensors`.
- **Defects the suites found, fixed:**
  - C++ and Scala minted an id for every POST, while LSP reused a held one,
    replacing the resident machine. Owner rule 2026-10-18, "POST
    /api/machines keeps a declared id": CPP#171, Scala#190, LSP#164; 3-of-3
    guard Machines#217.
  - Scala's runtime lost machines under concurrent loads, from an
    unsynchronized machine map (Scala#191).
  - localAI's embed model: `ternary-bonsai:4` is not an embedding model, so
    the release uses `nomic-embed-text`.
  - PEs and localAI did not restart when their dependency was recreated; they
    now do (`restart: true`).
  - OpenClaw's agents did not follow machines loaded at runtime; they now do.
  - The CLI's port check was missing on `up`.
- **D1, the 10-minute soak, passed with 0 problems** (`release/soak.py`):
  - every PE push succeeded, median 63 ms on C++ and Scala and 231 ms on LSP;
  - every RE streamed 600–641 frames, with a longest gap of 3.1 s;
  - health clean, clocks monotonic, no container restarted, every engine
    target up in Prometheus;
  - peak memory 4.77 GiB. The Scala RE (832 MiB) and the LSP RE (760 MiB) grew
    toward their heap limits; a longer soak decides whether that is warm-up.
  - The soak's first run found **LSP's SSE streams sent nothing at all**: text
    written to Hunchentoot's binary stream, and `"\n"` is not an escape in Lisp.
    So Manager never saw LSP's live activity (LSP#165).
- **D3:** `verify_localai_reach`'s conditions hold. Every engine holds
  localAI's machines and sensors, and `bridge_engines` equals the instance
  registry, including after a spec change and after an engine image upgrade.
- **D4:** the bridge's `PIMWireTests` pass against the installed PIM and CSS:
  the approved batch, the conflict leaving the POD unchanged, no approval 403,
  a stale set 409, and a wrong token 401. The POD status counts the mirrored
  records, and every PE holds PIM's scope generation (D2b).
- **D5:** Yuma answers again (CONNACK in 0.3 s). The universe now boots without
  a broker, and the live MQTT stage runs after every universe measurement
  (CI#578). Branch run 39140096263, with Yuma live, passed, and the MQTT stage
  passed on all three engines. Noticed for #317: Scala declares a source per
  mapping when enabled, C++ and LSP on a mapping's first message.
- **Open:** D2 (UI matrix; noticed: the engine switcher shows container
  addresses), D6 at the release pins (the weekly cycle of 2026-10-18 at CI
  `f415302` is green), and a soak on the default trio.

## E. Certify the image product

- [x] **E1 — `local-containerized` lane on published images** (CI#165).
  `scripts/regression-test.sh --profile local-containerized`. It installs the
  candidate's **published** images through C3, not local builds, for the given
  `--engines=` spec, then runs the local lane's stages. Same corpus and instance
  registry contract as the native lane.
  - **Done:** a green run that recorded the image digests it ran.
  - **Progress (2026-10-19).**
    - The lane is in `scripts/lib/containerized-lane.sh` (CI#578, CI#579).
      Without `--images` it builds the images from the run's worktrees as
      `dev-<run id>` and installs them, the development form; with
      `--images FILE` it installs a published candidate, the certifying form.
      Either way each image's revision label must equal the run's pin.
    - Run `e1-20261019b` (development form, `cpp:1,lsp:1,scala:1`): 15 of 20
      stages passed, including machine-set, export, engine-process and
      reset-contract parity, MCP, localAI, OpenClaw, MQTT and `pim-mirror`.
      `healthkit-bridge` skipped: no iPhone connected.
    - It found two release defects, fixed in CI#580:
      - **No arbitration or semantic-bus registry in any engine image.** The
        engines read `domains/` from beside `MACHINES_DIR`; natively they
        found it only through a fallback to the sibling Machines checkout,
        which a container does not have. Every engine booted with 0 of 2,837
        arbitration entries, which failed `trajectory-parity` and
        `arbitration-retention`. `materialize-machine-corpus.sh` now copies
        `domains/`.
      - **No engine PE could reach Ollama.** The PEs defaulted to
        `localhost:11434`, the container itself. re-init now sets
        `OLLAMA_BASE_URL` to the host.
    - The other three failures were the lane assuming native paths:
      - service inventory probed a Swagger UI the release does not ship; it is
        now recorded as not checked, with the reason;
      - `universal-vectors` read the native materialized corpus; the lane now
        materializes its own;
      - the arbiter refused the new lane name.
    - Noticed, not chased: `local-ai` passed while every PE reported Ollama
      unreachable, so that stage does not require PE reachability.
    - Run `e1-20261019c`, after CI#580: all 20 stages passed (development
      form), `healthkit-bridge` and `arbiter-sweep` skipped with reasons.
      Trajectory parity ran over the 2,837 contended cells, and every PE
      reaches Ollama.
    - Its `local-ai` report said failed while the stage recorded passed: the
      stage returned only its last command's status, and the probe listed
      Ollama's models at `host.docker.internal`, which the Mac does not
      resolve. Both are fixed in CI#581, as is the same status defect in
      `engine-process-parity`, which hid nothing in these runs.
    - Runs `e1-20261019d` and `-e` did not reach the stages. In `-d`, the
      native run's localAI, OpenClaw and observability stacks still held
      their ports; `stopUniverse.sh` stops only the engines. In `-e`, PIM's
      bootstrap got a CSS 403: run c's volumes outlived its pruned run
      directory, so the lane's directory-based cleanup missed them. The lane
      now removes its compose project by label (CI#582).
    - Run `e1-20261019f`: 20/20 again, with `local-ai` genuinely passing (4
      models listed).
    - Run `e1-rc1-20261019a` (certifying form, `release-v0.0.1-rc1`) never
      reached its stages: the install timed out after 900s waiting for Open
      WebUI, whose default embedding engine downloaded
      `sentence-transformers/all-MiniLM-L6-v2` from HuggingFace on its fresh
      volume for 16 minutes. Every clean install, E3's included, would have
      depended on that download. CI#590 embeds through the host Ollama with
      `nomic-embed-text` instead; a fresh start is healthy in about 30s with
      no HuggingFace request. `compose.yml` is in `re-init`, hence rc2.
  - **Done (2026-10-19):** run `e1-rc2-20261019a`, certifying form on
    `release-v0.0.1-rc2` (`cpp:1,lsp:1,scala:1`, regression corpus): 19
    stages passed, `arbiter-sweep` and `healthkit-bridge` skipped with reasons
    (no iPhone connected), no change from `e1-20261019f`. Its
    `reports/images.json` is the rc2 images file, every revision label
    matched the run's pins, and every running container's image digest is
    rc2's.
  - **Done (2026-10-28):** run `e1-rc3-cert-20261028a`, certifying form on
    `release-v0.0.1-rc3`: completed, 0 new failures, 44 machines on each
    engine, no change from `e2-native-rc3-20261027b`; `arbiter-sweep` and
    `healthkit-bridge` skipped with reasons. Before the push, the development
    form (`e1-rc3-20261027a`) ran 33 machines per engine against the native
    lane's 44: the `re-localai-api` image lacked
    `config/domain-machines.index.json`, so localAI skipped its 11 generated
    domain machines. localAIStack#159 copies it, with a test of the image's
    contents; `e1-rc3-20261027b` then matched the native lane.
  - **Done (2026-10-29):** run `e1-rc4-cert-20261029a`, certifying form on
    `release-v0.0.1-rc4`: completed, 0 new failures, 0 changed sections or
    measures against `e1-rc3-cert-20261028a`. On that install, built from the
    images alone, the `bridge-metrics` service reports the gateway, localAI
    (7 services), Ollama (4 models) and Qdrant (2 collections), and Loki
    answers the dashboards' `source=~"host|compose"` selectors (#650).
  - **Done (2026-10-29):** run `e1-rc5-cert-20261029a`, certifying form on
    `release-v0.0.1-rc5`: completed, 0 new failures, 0 changed sections or
    measures against `e1-rc4-cert-20261029a`, 44 machines per engine. On that
    install, `Ag Atmospheric Controller` (a domain machine no engine held)
    loaded through Manager's `POST /api/corpus/load` with `allEngines` got its
    test source on the scala-1, cpp-1 and lsp-1 PEs, each under its own engine's id,
    and Manager's `e2e/corpus-load-interns-sequences.spec.ts` passed against it
    (Manager#304). Each native PE reported `created: 3` for that load: they
    read no `machineIds` and intern every RE machine they lack, so two
    resident machines without a source were interned as well, identically on
    all three.
  - **Done (2026-10-29):** run `e1-rc6-cert-20261029a`, certifying form on
    `release-v0.0.1-rc6`: completed, 0 new failures, 0 changed sections or
    measures against `e1-rc5-cert-20261029a`, 44 machines per engine. On that
    install, Manager's e2e specs for the changed surfaces ran against its own
    Manager: 40 passed, including `graph-refresh-after-load.spec.ts` (a domain
    machine no engine held appeared in the graph without a reload, then was
    removed from all three engines), the navigation assertions and
    `pe-manager.spec.ts` on all three engines. Two failed and also fail on
    `main`'s Manager (rc5) with the same errors, so they predate rc6:
    `openclaw-portal.spec.ts:174` (18 of 18 machine-corpus agents not loaded in
    OpenClaw) and `tree-to-pe-manager-equivalence.spec.ts` (API response byte
    mismatches across engines). Neither is chased here.
- [x] **E2 — Native vs containerized comparison.** Run the native local lane
  and E1 at the same commits and spec on the same Mac and compare the parity
  stages.
  - A disagreement that is still there after a re-run blocks the release; this
    comparison is the evidence that the images are the product.
  - **Done:** a comparison report with no unexplained difference.
  - **Progress (2026-10-19).**
    - `scripts/compare-lane-runs.py` (CI#581) compares what two runs measured,
      not their stage statuses. `regression-report.py --compare-run` compares
      statuses only, so it reports two lanes that pass the same stages as
      identical whatever they measured. The script masks values that differ
      between any two runs (times, epochs, UUIDs, origins, paths, run and
      generated ids, previews) and sorts lists whose order is the instance
      registry's.
    - Native `e2-native-20261019b` (`RE_FREE_PORTS=true`: macOS AirPlay holds
      5000, the Scala PE's fixed port) against containerized `e1-20261019c`,
      the same commit in all 10 repos: 20/20 stages on both, and 54 of 56
      shared reports and responses identical. Both remaining differences are
      explained:
      - `local-ai`: the probe defect above;
      - `service-inventory`: the release does not ship the Swagger UI or the
        host-side OpenClaw adapter metrics exporter (`bridge-metrics`, :7342,
        optional), which the native universe starts.
    - After CI#581/#582, `e2-native-20261019b` against `e1-20261019f` (the same
      commits except the CI harness fixes): 53 of 56 identical. All three
      differences are explained:
      - `service-inventory`: Swagger and `bridge-metrics`, as above;
      - `local-ai`: localAI's bridge targets the first instance in the
        instance registry, and the order differs by lane. Native follows the
        `--engines` spec (cpp first); re-init orders by port band (scala
        first). Noticed, not changed;
      - `mqtt-yuma-cpp-1`: live Yuma broker traffic counts, which differ
        between any two runs by design.
    - **Done for the development form.** F1 repeats the comparison on the
      certified candidate's images.
- [x] **E3 — Clean-Mac install test.** A Mac with Apple Silicon on macOS 26 with
  no checkouts, toolchains or cached images, and only Docker Desktop and native
  Ollama installed. Follow `INSTALL.md` word for word, run the smoke tests and
  D7, sync and load a machine (C6), then change the spec, upgrade, roll back
  and uninstall.
  - Use a second Mac or a clean user account with the Docker data reset;
    Docker inside a macOS VM is not reliable on Apple Silicon.
  - **Done:** a timed transcript, with the Docker Desktop minimum version
    recorded.
  - **Progress (2026-10-29): `install.sh` upgrade, rc5 to rc6, on a second
    Mac.** A Mac Studio, M1 Max, 32 GB, macOS 27.0.1, Docker Desktop 29.9.2
    with 16 GB, holding the owner's earlier rc5 install. `bash install.sh`
    reported "upgrade from release-v0.0.1-rc5" and took about 15 minutes. It
    kept the Mac's own Ollama 0.40.6 (0.40.13 current: warned, not changed)
    with both models already pulled, Node 26.12.1, and OpenClaw 2026.10.7
    (2026.10.9 current: warned, not changed). The installer and images file
    matched their certified sha256. All service checks passed: the instance
    registry, the RE and PE of scala-1, cpp-1 and lsp-1, Manager, localAI and
    the OpenClaw gateway. The owner reports nothing went wrong.
    - Then, on the same Mac, the owner ran the rest of E3 on rc6 and reports
      all of it finished: `uninstall.sh`, a fresh `install.sh`, a domain
      loaded in Manager (machines in the graph without a reload, their test
      sources in the Perception view), a spec change
      (`--engines cpp:2,lsp:1,scala:1`) and `realityengine uninstall`.
    - Not exercised, by decision: the full wipe (a new macOS user or an erased
      Mac), so the from-scratch installation of Docker Desktop, Ollama, Node
      and OpenClaw and the model pulls ran only in their keep-what-is-there
      form. Ollama 0.40.6 and OpenClaw 2026.10.7 were behind the current
      releases and kept, with a warning each; the owner leaves them for this
      release (no pin either way).
    - Docker Desktop 29.9.2 is the first version recorded working on a second
      Mac (A5).
  - **release-v0.0.2 (2026-11-20 and 21, owner's MacBook, macOS 27.0.1,
    Docker Desktop 29.9.2 with 16 GB).** The previous install was removed with
    `uninstall.sh --images`, Docker pruned and `~/.realityengine` deleted; the
    Ollama models, Node and OpenClaw were kept. Every leg ran:
    - install: 78 minutes, 64 of them image pulls, after a rerun past the
      OpenClaw EACCES (#823);
    - asset smoke 10/10 and IFRS chain 22/22, 3-of-3 identical;
    - HealthKit bridge on the new CA: the phone synchronized into PIM's Pod
      (its profile's root has to be enabled in Certificate Trust Settings);
    - machine load (`ai-services`) on every engine, after which the gateway lost
      its TLS (#829);
    - spec change to `cpp:1,lsp:2,scala:1,rust:1` and back;
    - rollback to v0.0.1 as documented failed (#830); with v0.0.1's CLI and
      manual gateway steps it passed;
    - upgrade back to v0.0.2, then uninstall, which leaves the CA key and
      secrets (#831).

    The per-phase transcript and the deficiencies with their avoidances are in
    `releases/release-v0.0.2.md`.
- [x] **E4 — Release eligibility enforced** (was R03, extended). The release
  cutter refuses when:
  - an image digest is missing, or an image's `revision` differs from its pin;
  - the E1 lane is missing or not green;
  - the `pim-mirror` stage is skipped or failed (decision D2 in
    `MVP_ROADMAP.md`, 2026-09-25);
  - a required stage is missing, or the run is provisional. Stage status comes
    from the structured stage results, never from `stage-results.tsv`, which
    records a skipped stage's wrapper exit as success;
  - the parity stages in the run summary are missing from the manifest's stage
    map.
  - Tag text is generated from the manifest; today `cut-release.sh` always
    writes "hosted profile".
  - Tag collisions are checked on every remote, not only locally, and image-tag
    collisions in GHCR.
  - Failed tag or image pushes are aggregated into a nonzero result.
  - **Done:** positive and refusal tests for each case.
  - **Done (2026-10-29).** `release-manifest.py check` derives eligibility from
    the manifest alone; `generate` refuses an ineligible manifest unless
    `--allow-unverified` stamps it provisional, and `cut-release.sh` runs
    `check` before anything else. The rules are in `RELEASE.md`, step 4.
    `generate --images` records every image digest and the images file's
    sha256 and requires the certifying run to have run exactly those images;
    `--native-run-dir` records the native lane (required for a release, not a
    candidate), with `--native-drift REPO=REASON` for a repo it ran at another
    commit; `--omission STAGE=REASON` records each accepted skip, and a
    required stage (`pim-mirror` and every `*parity*` among them) cannot be
    omitted. Stage status is read from `reports/regression-status.json`.
    `release-manifest.py published` checks every origin with `git ls-remote`
    and every image in the registry: `--expect absent-or-equal` before the
    cut (a remote or registry it cannot read is a refusal),
    `--expect equal` after F4. The tag text comes from the manifest, and a
    failed push fails the cut, naming each repo.
    `scripts/tests/test-release-manifest.sh` covers each case, positive and
    refusal, against local bare remotes and a stub registry (108 checks).
    Checked against the live remotes and GHCR on rc6: 22/22 clear.
- [x] **E5 — Release documentation aligned** (was R02). `RELEASE.md` covers the
  ten-repo inventory, the image model (A2), the platform (A4–A6), the two
  certifying lanes, and the command order. `docs/README.md` indexes this file
  and `INSTALL.md`.
  - **In progress:** `RELEASE.md` revised for A1–A11 on 2026-10-17; steps whose
    tooling is not yet built are marked *pending* with their task.
  - **Done:** no step marked pending, and no contradiction between
    `RELEASE.md`, this file and `MVP_ROADMAP.md`.
  - **Done (2026-10-30), CI#679**, checked against the release as published:
    `RELEASE.md`'s pending markers removed and its steps 3, 7 and 8 written
    as run (the lane comparison, the images file, `install.sh` and the GitHub
    release); `INSTALL.md`'s by-hand install downloads the release's real
    asset, `release-v0.0.1.images.json` (it named `images.json`, which 404s),
    and checks both hashes; the image download size corrected to about
    4.5 GB everywhere (measured from the registry: 1.0 GB first-party,
    3.25 GB third-party); `MVP_ROADMAP.md` no longer names `release-v0.1.0`
    or rc3 as current; the README's wiki links and corpus counts; the known
    limitations below brought level with the notes.

## F. Freeze, cut and publish

- [x] **F1 — Freeze and final certification** (was R11). Every accepted fix is
  merged; every repo is clean and current with `origin/main`. Then run, at the
  same commits:
  - the native local lane:
    `RE_FREE_PORTS=true bash scripts/regression-test.sh --execute --profile local --run-id <final>`;
  - E1 on the candidate images built from those commits.
  - **Done:** both runs are non-provisional, with no required skip or failure,
    clean provenance, and a recorded decision for every optional omission.
    Any runtime change after this needs recertification.
- [x] **F2 — Versioned manifest** (was R12). Run
  `scripts/release-manifest.py generate --run-dir .regression-tests/runs/<final> --images <candidate images.json> --version release-v0.0.1 --out releases/release-v0.0.1.json`.
  `--images` records every image digest and is added for this task.
  - Never hand-edit a pin, and never pass `--allow-unverified`.
  - Keep the certifying runs' evidence somewhere run-history pruning can't reach;
    that is how `main-1007` was lost.
  - `releases/v0.1.0-rc1.json` (8 repos, 2026-08-09) is historical and is
    superseded.
  - **Done:** ten full SHAs and every image digest, with no provisional marker.
- [x] **F3 — Cut rehearsal** (was R13). `release-manifest.py verify` and the
  cutter without `--execute`, with E4's collision checks.
  - Generate the manifest without moving CI's HEAD; the record is committed
    after the cut through a docs PR.
  - **Done:** no drift, no conflicting tag or image, and the dry run names the
    certified set.
- [x] **F4 — Publish tags and images** (was R14). Create the tags with
  `--execute` and review them; push with `--execute --push`; promote the
  candidate images to `release-v0.0.1` by digest, without rebuilding. Attach the
  installer to the GitHub release.
  - **Done:** every remote tag resolves to its manifest SHA and every release
    image to its manifest digest. A partial publication is not a release.
- **Done (2026-10-30), F1–F4.** The owner chose `release-v0.0.1` (A1) for rc6
  and asked for E4, F1 and F2's tooling first.
  - F1: `f1-native-rc6-20261029a`, the native lane with every engine,
    corpus and service repo at rc6's pins: completed, 0 new failures, no change
    from `e1-rc6-cert-20261029a`. `RealityEngine_CI` ran at `2d0f5ac`, past
    the pin `5213088` by docs, the e2e spec update #659, `install.sh` and
    host-requirements' `release` field; the manifest records it with that
    reason. E2 on the pair: 53 of 57 reports identical, the 4 others the
    explained ones (LLM answer length and bridge target, agent-tools
    activation timing, Swagger and the unpublished bridge-metrics port).
  - F2: generated with `--images` (the rc6 images file), `--native-run-dir`,
    and an `--omission` for each of `healthkit-bridge` (A10), `arbiter-sweep`
    and the deployment suite. Both runs' evidence is also kept outside run
    history, in `~/.reality-engine/release-evidence/release-v0.0.1/` on the
    developer Mac.
  - F3: from `main`, against a workspace with `RealityEngine_CI` as a
    worktree at its pin (RELEASE.md step 5); the first rehearsal found the
    cutter skipping a worktree (CI#665).
  - F4: `cut-release.sh --execute`, the tag text reviewed, then `--push`: 10
    of 10 pushed. `release-images.yml` promoted `-rc6` to `release-v0.0.1`
    (run 41001743259); `published --expect equal` 22/22, and all 12 images
    pull anonymously. The promoted images file is
    `release/candidates/release-v0.0.1.images.json`, and `install.sh` points
    at the release.
- [ ] **F5 — Release notes, full release documentation, and released-set
  smoke** (was R15).
  - Publish the release notes: the manifest and the certifying run IDs, the
    evidence for D1–D7 and E1–E3, and the known limitations below.
  - Complete the release documentation set: `INSTALL.md` (C5), `RELEASE.md`
    (E5), an operator guide (instances, machine loading, monitoring, data and
    backup, upgrade and rollback), the HealthKit bridge development-deployment
    guide (A10), the architecture and service map of the deployment, and the
    API references (`docs/openapi/`).
  - Smoke-test the released set by repeating E3 from the published release.
  - **Done:** all ten tags and every image verified, the notes and
    documentation published, and G1–G4 in `MVP_ROADMAP.md` marked accepted with
    references.

---

## Sequence

| Phase | Tasks | Exit |
|---|---|---|
| A. Decide | A1–A11 | **done 2026-10-17** |
| B. Images | B1–B6 | every image builds natively on arm64 and is pushed as a candidate |
| C. Install bundle | C1–C2, then C3–C6 | the bundle installs from images on the developer Mac, for any instance spec |
| D. Accept | D1–D7 | acceptance evidence or a recorded limitation for each |
| E. Certify | E1–E5 | `local-containerized` green; native and containerized agree; clean-Mac install passes |
| F. Release | F1 → F2 → F3 → F4 → F5 | tags and images published and verified; full documentation published |

**Biggest risks**, each unproven today, so start with them:
1. ~~**C2:** the deployment has never run without the host-side instance
   registry shim, MCP process and config generation.~~ Proven live 2026-10-17.
2. ~~**C1:** engine services generated per instance have never run.~~ Proven live
   2026-10-17, including a spec change from three to four instances.
3. **B4:** the LSP (SBCL) and Scala builds on hosted arm64 runners.
4. **E3:** the first install on a Mac that has never seen a checkout.

## Known limitations for the release notes

- Apple Silicon Macs on macOS 26 or later only; no Intel or Linux images (A4).
- Docker Desktop is the only tested container runtime (A5).
- Ollama runs natively on the host and must be installed first (A6).
- The HealthKit bridge is an untested development deployment, built and
  installed with Xcode (A10).
- Hosted checks don't cover Ollama, OpenClaw, the PIM mirror or the iPhone.
  Certification comes from the local and containerized lanes.
- MQTT Yuma availability is external (D5); no MQTT-parity claim (A11).
- LLM drift is recorded but not evaluated (A11).
- Ollama and OpenClaw are kept at whatever the Mac has, with a warning when
  behind the current release; from the next release they are updated (#663).
- Data in motion is not fully encrypted: Manager is HTTPS, most other links
  are plain HTTP. A gate for `release-v0.0.2` (#668).
- Manager e2e: `openclaw-portal.spec.ts:174` and
  `tree-to-pe-manager-equivalence.spec.ts` fail, as before rc6.
- The native PEs intern every RE machine lacking a source on a bootstrap and
  ignore `machineIds` (Manager#304).

The published list is the one in
[`releases/release-v0.0.1.md`](../releases/release-v0.0.1.md).

## Next release (A11) and backlog

**Prepared for the next release** (feature enhancements, owner 2026-10-17):

- CI#562: difference-net training, after the Reality Event ↔ LLM Node
  isomorphism.
- CI#563: drift record in a full universe; cap the drift file.
- CI#564: gate order: `dynamic_validation_test` and MCP calls from later suites.
- CI#317: the deterministic MQTT parity stage.

**`release-v0.0.2`: released 2026-11-21 from rc5, closed 2026-11-21.** It is
supported for bug collection and avoidance directives only; its defects and
open limitations are on the `release-v0.0.3` milestone. The record below is
kept as it stood.

**In scope for `release-v0.0.3`** (owner, 2026-11-22):

- `RealityEngine_GO`, a Go RE and PE: first-class dFSA engines with the full
  RE and PE surface (machine loading and transitions, the output fold, the
  ISRE/OSRE step, clones, K-lines, the whole PE), on the suite's TLS profile.
  They ship as image `re-go`, a **non-voting conformance follower** like Rust
  (`QUORUM_CONTRACT.md` section 1). Promotion to a voter is a separate change
  after the release. The Go repository's CI stays minimal: no second
  exception to the engineering contract. Ports come from `--free-ports`, and
  5850/5851 are reserved where a fixed port is required. The plan is
  [`GO_ENGINE_ROADMAP.md`](GO_ENGINE_ROADMAP.md): phases G0–G6, the Go
  repository's issues #1–#14 and the suite-side items C1–C4 (CI#836–#839).

- **Followers block the release** (owner, 2026-11-22; CI#842). Go and Rust
  must agree with the voters on every parity stage of the certifying run. A
  follower that differs, is unsupported or is unavailable blocks the release.
  Followers stay non-voting. This reverses 2026-11-18 (#793).

- **K-lines with full parity and follower compliance** (owner, 2026-11-22):
  the K-line store (CI#603) and snapshots and restore (CI#287), 3-of-3 among
  the voters, with Go and Rust (Rust#81) agreeing.

- **The agent gateway is A2A** (owner, 2026-11-22; CI#841). Compatible
  services are integrated through the A2A standard, replacing OpenClaw, which
  is sunset in v0.0.3. **The integration is a RealityEngine A2A framework**
  (owner, 2026-11-23) for dispatch and ingress. Its specification, contracts
  and conformance kit live in RealityEngine_CI and are published. Each engine
  implements it in its own repository and language, inside its PE with no
  internal HTTP, and every mapping to the underlying APIs (ACS, A2A's
  bindings, MCP wrapping, OpenTelemetry) is contained there. Continuations and
  asset references cross the boundary exactly, verified 3-of-3 with the
  followers agreeing. **The agents run on LangGraph over A2A, with LangChain
  in the flow, from a new repository, `localLangChainStack`,** which replaces
  `localOpenClawStack` (owner, 2026-11-23). One plan with OWASP ACS
  governance:
  [`OWASP_ACS_ROADMAP.md`](OWASP_ACS_ROADMAP.md) § A2A, tasks K1–K14.

- **Leftovers of earlier releases are in v0.0.3** (owner, 2026-11-23).
  release-v0.0.2 is complete, and v0.0.3 is the next release. Every item left
  open by release-v0.0.1 or release-v0.0.2 is carried and must be resolved in
  v0.0.3, by being done or by an owner decision recorded on its issue. On
  2026-11-23, 60 open issues across ten repositories were moved to their
  `release-v0.0.3` milestones:
  - **RealityEngine_CI:**
    - the post-rc3 milestone: #607, #610, #611;
    - the TLS follow-ups #728 and #732;
    - #707, #715, #808;
    - the regression failures #577, #686, #797;
    - the parity discrepancies #677, #678, #681;
    - #592, #636, #165.
  - **RealityEngine_Rust:** the post-rc3 P2 and P3 work (#11, #12, #14, #17,
    #20), its tracker #2, and #81. Followers block the release, so Rust's
    full surface is a release item.
  - **RealityEngine_Manager:** #248, #250, #298, #324.
  - **RealityEngine_Machines:** #117, #164, #225, #229, #231, #233, #240,
    #257–#259.
  - **RealityEngine_CPP:** #181–#183. **RealityEngine_LSP:** #102, #190, #191.
    **RealityEngine_Scala:** #200.
  - **localAIStack:** #134, #139, #160–#163, #173.
  - **localOpenClawStack:** #68, #82–#85, #91. These are dispositioned by the
    OpenClaw sunset: migrated to `localLangChainStack` or closed with the
    reason.
  - **localAssetStorageStack:** #4, #8.

  Already on the milestone: the v0.0.2 deficiencies and carried limitations
  (`releases/release-v0.0.2.md`) and the A11 features (#317, #562–#564).

  The release-v0.0.1 task table below still shows B1–B4, B6, C1–C6, D1–D7
  and F5 as open or in progress. Each is either confirmed done by v0.0.2's
  certification and ticked, or carried as a v0.0.3 task.

  Not moved, because the owner set them aside earlier:
  - the unscheduled backlog: CI#256, #526, PIM#68 and #69,
    localHealthkitBridge#40, localAIStack#113;
  - research issues never scoped to a release: CI#639, #672, #675;
  - CI#839, which is after the release by its own decision.

  New automated failures and host-update notices are triaged as they come.

- **Scope rulings** (owner, 2026-12-02; from the gap review
  [`V0_0_3_GAP_REVIEW.md`](V0_0_3_GAP_REVIEW.md), #952):
  - **The ACS Guardian (#928) is in, folded into the A2A framework's K7 and
    K8.** It is not a separate track (`OWASP_ACS_ROADMAP.md` A15).
  - **K14 stands:** no ACS orchestrator or ACS endpoint goes in Manager.
    Manager#382–#388 are re-homed into K7/K8.
  - **energyInfrastructure is out.** Machines#264 and EI04–EI24 moved to
    Machines `release-v0.0.4`.
    Energy-specific V0.0.3 bookkeeping is complete under [#1087](https://github.com/jateeter/RealityEngine_CI/issues/1087): [scoped release note and completed checklist](../releases/release-v0.0.3-energy-infrastructure.md). This retains the accepted nominal workflow proof without asserting domain admission or suite release.
  - **New OpenClaw/ACP work migrates to A2A or closes**
    (`OWASP_ACS_ROADMAP.md` A16):
    - #851 is closed: the A2A ingress handler (K5) behind the governance port
      (K7) does admission. This supersedes the 2026-11-23 proxy decision.
    - localOpenClawStack#108 moved to localLangChainStack#16 (K10).
    - #592 is closed as done and overtaken.
  - **On-hold issues** (owner, 2026-12-02):
    - #562 moved to `release-v0.0.4`.
    - #678: the representative pick has a canonical order (sequences by id,
      then events by id). `machineOutput` is compared field by field, with
      timestamps, clocks and engine-specific content left out. The work is
      #955, RealityEngine_LSP#223 and RealityEngine_Scala#242.
    - #681 is closed, settled by #678.
    - #677, option C: `GET /api/machines/json/list` is a catalog of files
      (`filename`, `relFile` and the semantics fields by path key). The five
      fields the engines split on are removed. The work is #956, CPP#229,
      LSP#224, Scala#243, Rust#97 and GO#52.
  - **K-line store** (owner, 2026-12-02): an engine reads its K-line store
    after the machine corpus has loaded, and only on demand. Until
    `release-v0.0.3`, `stopUniverse.sh` removes the stores by default
    (`--keep-klines` keeps them). Cause: a ~900 MB store read at boot kept
    cpp-1 from answering its health check, so a full regression run could not
    start. The work is #959, CPP#232, LSP#227 and Scala#246; Rust#98 and GO#53
    are filed.
  - Still to rule: whether #611's stale-detection script stays in scope.

**`release-v0.0.3` task table** (updated 2026-12-15; first written
2026-12-02). Order and exit conditions:
[`V0_0_3_GAP_REVIEW.md`](V0_0_3_GAP_REVIEW.md) § 5. An item is done on
evidence, not on a merge.

Rust and Go became voters on 2026-12-09 (#839), so quorum is 5-of-5 and the
TypeScript PE is the only follower. Where V2 says "followers", read it as the
2026-12-02 framing.

| ID | Task | Tracking | Phase | Status |
|---|---|---|---|---|
| V1 | Scope rulings and milestone cleanup | #952 | 0 | close-out: the 2026-12-02 rulings are applied and the voter promotion (#839) is recorded; #611's scope is still to rule |
| V2 | Followers block the release: verdict, exit status, `release-manifest.py` refusal, tests | #842 | 1 | close-out: the gate landed and now applies to the TypeScript PE only; #842 closes on the certifying run |
| V3 | Voter defects repeated on all three engines | #674, #691, #692, #693, #697 and their engine issues | 1 | done: the C++, LSP and Scala issues are closed (CPP#180, #185–#188 and their LSP and Scala counterparts) |
| V4 | Memory under autopush and full-corpus load | CPP#204, Scala#222, LSP#191 | 1 | in progress: Scala#222 and LSP#191 closed 2026-12-14; CPP#204 open |
| V5 | Install, uninstall and rollback deficiencies of v0.0.2 | #810, #817, #819, #825–#831, #834, #835 | 1 | close-out: all closed 2026-12-07 (#1006, #1007) except #835 (hosted scala-1 health) |
| V6 | Go: surface, conformance validation, packaging | Go#1, #2, #14, #68; #838 | 1 | blocked: `re-go` packaged on 5850/5851 (#838, closed 2026-12-13); in the 2026-12-15 release probe go-1 declares 25 test sources where the other voters declare 53 (GO#68 under #1024), and nine stages fail on it |
| V7 | Rust: the three remaining surface rows, load baseline | Rust#2, #14, #81, #116; #1014 | 1 | in progress: passes every stage of the 2026-12-15 release probe; aws-lc-rs and X25519MLKEM768 landed (Rust#109, #110); the PQ re-probe #1014 is open |
| V8 | A2A specification and kit frozen: K1–K3, K7, K8 (with the Guardian), K12, `acs-a2a` | #841, #928 | 2 | done: frozen (`re-a2a-v0.1`); `conformance/a2a/` and `scripts/regression-acs-a2a.py` landed |
| V9 | A2A framework in every PE: K4–K11 | `docs/A2A_PHASE3_HANDOFF.md`; #841, #850, #928, #934 | 3 | close-out: K2–K11 landed in all six PEs 2026-12-07 (CPP#243, LSP#238, Scala#256, Rust#104, GO#60, Manager#403); ACS #929–#933 closed; `acs-a2a` passes 5-of-5 in the release probe; #841, #850 and the Guardian epic #928 close on evidence |
| V10 | localLangChainStack in the suite; OpenClaw migration (L1, L2, K14) | #847 | 3 | close-out: the localLangChainStack and localOpenClawStack milestones are closed (13/13, 9/9); OpenClaw is optional on the host (#1036), but the release probe's service inventory still requires it |
| V11 | Asset workflow and IFRS chain | #715, Machines#229, #231, #240, localAI#160–#163 | 4 | in progress: asset-workflow and the asset chain pass in the release probe; lass#8 ruled (review rules live in `RealityEngine_Machines/domains/review-rules/`, 2026-12-14) and closed with lass#37, lass#54 and #1056 |
| V12 | Transport: release gate on the shared PKI; remaining links | #668, #730, #854, #1037, #1039 | 4 | in progress: #729 closed 2026-12-13; the mTLS signature list is on every suite endpoint (#1059, #1062); the transport probe passes |
| V13 | Parity discrepancies and full-corpus drift | #1024, #1025 | 4 | in progress: #677, #678, #681 and #686 closed; the corpus resolution contract #1024 is open in every engine (CPP#247, LSP#242, Scala#261, Rust#116, GO#68) |
| V14 | Remaining leftovers | gap review § 4 | 4 | open: about 40 issues (Machines 12, C++ 10, localAI 6, LSP 5, Scala 3, CI 8 more), each to be done or ruled into `release-v0.0.4` |
| V15 | Certifying run with `acs-a2a` passing; cut and notes | #1073 | 5 | blocked: the release probe `probe-release-20261215b` failed 11 of 31 stages: nine on go-1 (V6), snapshots and sandbox on the release-lane PKI (#1073), and service inventory on OpenClaw readiness (V10); the deployment suite did not run |

**Milestone totals** (2026-12-15): 74 open and 180 closed across 13
repositories, against 129 open and 44 closed on 2026-11-27.

**Carried from the `release-v0.0.1` task table** (2026-12-02). The table above
it is kept as it stood.
- **Confirmed done by the v0.0.2 certification** (`releases/release-v0.0.2.md`):
  - B1 and B4: images built natively for arm64 from the image catalog;
  - C1–C4 and C6: release compose, instance registry and UUIDs in containers,
    installer, persistence, dynamic loading, all on the clean-Mac install;
  - C5: `INSTALL.md` updated for v0.0.2 (#824);
  - D3: localAI reaches every engine;
  - D4: the PIM mirror and the bridge on the install (#808).
- **Carried as v0.0.3 tasks:**
  - B3 → #707;
  - D1 → V4;
  - D2 → Manager#248, #250;
  - D5 → #317;
  - D7: the deployment suite, which v0.0.2 did not certify → V14;
  - F5: operator guide and released-set smoke → V15.
- **Still to confirm against the v0.0.2 images:** B2 (self-contained images),
  B6 (image hygiene) and D6 (release asset checks). Each is confirmed and ticked
  or carried into V14.

**Gates for `release-v0.0.2`** (owner, 2026-10-29 and 2026-10-30):

- CI#663: Ollama and OpenClaw always updated to current; minimum floors kept,
  `OPENCLAW_VERSION` pin dropped, Node stays exact.
- CI#668: all data in motion encrypted, TLS 1.3 only, loopback included,
  outside parties held strictly.

**In scope for `release-v0.0.2`** (owner, 2026-11-04):

- `RealityEngine_Rust` ships (owner, 2026-11-13; CI#772): the RE and PE as
  image `re-rust`, still a **non-voting conformance follower**
  (`docs/QUORUM_CONTRACT.md` section 1). Every native regression run, local and
  the hosted daily run, includes it (R3, CI#708, #784), its build provenance is
  checked with the voters', and its verdict is shown under each voters' parity
  result in `summary.md` (owner, 2026-11-18). A Rust divergence is reported,
  never a failure of the run: the certification stays the voters' 3-of-3.

- `localAssetStorageStack` joins the release: dokieli asset storage (Solid
  Community Server, the dokieli UI, the document lifecycle API). Done: it is in
  the focus set and the engineering contract, `regression-test.sh` clones and
  pins it on every lane, runs the lifecycle tests, and builds both its images
  (lifecycle and dokieli) on the local lane. dokieli builds from a pinned commit
  with Yarn 4 (localAssetStorageStack#5, closed 2026-11-04). Its Node moves
  with the suite's through `advance-node.sh` (localAssetStorageStack#6).
  Still open:
  - CI#707: one version for each common service image. Its Solid Community
    Server is `solidproject/community-server:7`, a floating major, where PIM's
    is `7.1.8`, and neither is in `config/shared-service-versions.json`. The
    version is unified; the instances are not. The suite runs several Solid
    Community Servers, each at its own address (owner, 2026-11-04);
  - its images in `release/images.json` and the release compose, or a decision
    that it ships as source;
  - `startUniverse.sh` / `stopUniverse.sh` starting it (`node scripts/up.js`
    picks its own ports and writes its own `runtime/registry.json`);
  - its Solid Community Server stays a separate instance from PIM's, at its
    own address, discoverable from the stack's `runtime/registry.json`;
  - the ISRE/OSRE, PE and OpenClaw runtime integration its README lists as
    pending;
  - the sixteen findings of the gaps review (identity, pod read-back, the
    review gate, receipts, append-only storage, the IFRS model and more). The
    solutions and milestones A0–A9 are in localAssetStorageStack `ROADMAP.md`
    (localAssetStorageStack#7). Owner decisions (2026-11-04):
    - the IFRS `document_workflow` is IFRS's lifecycle; other domains bring
      their own workflows;
    - pod writes go only through the lifecycle service, for now;
    - where the review rules live (corpus machines or the service) is a
      separate discussion, localAssetStorageStack#8, held during this cycle,
      not after it;
  - CI#668 covers it: its services are plain HTTP today.

**Backlog, not scheduled:**

- CI#526: unnamed-provider review and trust ranking.
- CI#287: engine snapshots, phase 2.
- CI#256: the two-stage fold.
- PIM #68/#69 (UX).
- localHealthkitBridge#40 (silence watchdog).
- localAIStack#113 (Lang* docs).

## Mapping from R01–R15

| Draft task (PR #560) | Here |
|---|---|
| R01 version and scope | A1, A7, A10, A11 |
| R02 release docs | E5, C5, F5 |
| R03 enforced eligibility | E4 |
| R04 six-instance soak | D1 (on images, default and multi-instance specs) |
| R05 2D/3D acceptance | D2 |
| R06 CI#518 disposition | D3; #518 closed 2026-10-09, follow-ups in A11 |
| R07 iPhone and PIM | D4, A10 |
| R08 MQTT | D5 |
| R09 release assets | D6 |
| R10 deployment acceptance | D7 |
| R11–R15 certify, cut, publish | F1–F5, extended with images |
