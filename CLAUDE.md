# RealityEngine_CI Guidance

Durable Energy Infrastructure integration handoff: [docs/handoffs/energy-infrastructure/README.md](docs/handoffs/energy-infrastructure/README.md). Persistent work assets follow [ENGINEERING_CONTRACT.md](docs/ENGINEERING_CONTRACT.md).

Last reviewed: 2026-11-22

**The academic view of RealityEngine is [V0.21](docs/manuscript/README.md)**
(`docs/manuscript/RealityEngine_V0.21.pdf`, owner, 2026-12-29): the
authoritative rollup of its theory, architecture, release accounting and the
status and target of every component (Table 16,
`docs/manuscript/V0.21_mapping_table.md`). Read it for the why. Where it and a
repository disagree on a fact, the repository wins, and the drift goes to the
open corrections issue for the next version (#1252).

See `/Users/johnt/workspace/GitHub/CLAUDE.md` for the integrated application map. Update both this file and the root map when orchestration, instance registry, environment, or e2e responsibilities change.

Manager per-window companion MCP profile and on-demand live lane: [docs/MANAGER_MCP.md](docs/MANAGER_MCP.md). Dedicated certificate-scoped mode, ACS admission and durable audit; legacy gateway mode remains separate.

Mosquitto backlog 5/6: [scoped fleet receipts and BACnet/ChirpStack joins](docs/handoffs/energy-infrastructure/MQTT_FLEET_BACNET_LORAWAN.md). Mac Studio is the owner-selected off-host scope; authenticated read-only inspection found its declared scopes clear; full LoRaWAN network-server gates remain open.

MQTT session ownership follow-up: [CI #1280 implementation and qualification gates](docs/handoffs/energy-infrastructure/mqtt-1280-implementation/README.md). CONNECT-time plugin, bounded durable grants, corroborated denials and clean client teardown; Linux image/plugin-loader qualification passes; operational session-wire qualification remains pending.

Session-wire packet and execution gates: [2027-01-01 qualification](docs/handoffs/energy-infrastructure/session-wire-20270101/README.md). Integrated image/plugin and exact packet/window binding; owner-authorized isolated simulation pending Claude packet review.

## Role

This repo is the integration and operations control plane for the RealityEngine universe. It owns native/Docker stack lifecycle, instance registry generation, CI integration config, and full-stack e2e entrypoints.

## Key Commands

```bash
npm run test
npm run test:e2e
npm run test:all
npm run test:deployment
./startUniverse.sh --engines=cpp:1,lsp:1,scala:1,rust:1,go:1 --openclaw --machine-load=runtime --pe-source-bootstrap=auto --warn-only
# With the dokieli asset storage stack and Manager's workflow instantiation:
./startUniverse.sh --engines=cpp:1,lsp:1,scala:1,rust:1,go:1 --assets --machine-load=runtime --warn-only
# With localLangChainStack (replaces OpenClaw in release-v0.0.3, #847):
./startUniverse.sh --engines=cpp:1,lsp:1,scala:1,rust:1,go:1 --langchain --machine-load=runtime --warn-only
# K-lines off at boot unless configured (owner, 2026-11-27); this boots both
# halves capturing. Either way they switch at runtime through each engine's API.
./startUniverse.sh --engines=cpp:1,lsp:1,scala:1,rust:1,go:1 --kline-capture --machine-load=runtime --warn-only
# A sandboxed replica of one instance, seeded from its near-miss K-lines (#605;
# TLS lane; starts nothing else): docs/SANDBOX_EXPERIMENTS.md.
python3 scripts/sandbox.py export --registry "$(cat .universe-registry-url)" --from cpp-1 --out near.jsonl
./startUniverse.sh --sandbox-from=cpp-1 --bundle=near.jsonl
./stopUniverse.sh   # everything the universe uses: engines, Docker stacks, gateway,
                    # re-regression, host Ollama; --keep-docker / --keep-ollama opt out

# Incremental corpus parity: boot with one machine, then add one corpus machine
# per iteration over the RE/PE APIs and re-check trajectory parity after each.
# Iteration n drives the engines with machines 1..n interned sequences merged.
# See scripts/CLAUDE.md for what it measures and what a sweep costs.
./scripts/test-corpus-parity-loop.sh --stop-on-fail

# The nightly full live regression of origin/main on the long-run Mac (owner,
# 2026-12-30), from a workspace of its own; see scripts/CLAUDE.md.
./scripts/install-nightly-regression-agent.sh            # print the plist; --execute installs
./scripts/nightly-regression.sh --dry-run                # sync and preflight only
```

## Runtime Contract

- Opt-in secure MQTT/native shared-PE qualification uses
  `scripts/test-energy-mqtt-native-shared.py`: MQTT5/mTLS subscription, durable
  Source delivery/readback and committed RE effects across all five voters.
  The isolated broker has no host-published port. Production services, compiled
  legacy MQTT clients and domain admission remain separate; see
  [wire scope and reproduction](docs/handoffs/energy-infrastructure/SECURE_MQTT_NATIVE_SHARED.md).

- Hosted shared-core E2E/parity runs only on explicit `workflow_dispatch` (owner,
  2026-12-28). Automatic PR/push runs retain static/unit/corpus/security checks
  and report runtime parity as not requested. See [hosted CI policy](docs/HOSTED_CI_POLICY.md).

- Installer follow-up (owner, 2026-12-28): exact cached image reuse, minimum-based
  default host updates, explicit current-version updates, and sticky opt-in
  OpenClaw deployment. See [installer policy](docs/INSTALLER_REUSE_POLICY.md).

- Hosted shared-core requires real observability application readiness (Loki HTTPS with CA verification) and zero-skip execution of the accepted energy addressing case in both contract invocations. See [readiness and energy correction](docs/handoffs/energy-infrastructure/SHARED_CORE_READINESS_ENERGY.md).

- Hosted shared-core derives all voters from `scripts/lib/voting_set.sh`, retains cpp-2 for same-runtime tests, and requires actual successful parity records through `scripts/verify-parity-execution.py`. See [shared-core correction](docs/handoffs/energy-infrastructure/SHARED_CORE_FIVE_VOTERS.md).

- V0.0.4 shared-PE energy Source retirement uses `scripts/test-energy-shared-source.py` and the opt-in [shared-PE contract](docs/contracts/SHARED_PE_SOURCE_RETIREMENT_V1.md); [source-pinned handoff](docs/handoffs/energy-infrastructure/SHARED_PE_SOURCE_QUALIFICATION.md). Shared bindings cannot invoke global reset; production principal/region authorization and domain admission remain separate.

- Local certification keeps engine-signed vote evidence inside the `acs-a2a` receipt (`scripts/lib/acs_vote_probe.py`): the deployment policy/key map is required, all five voter runtimes must answer, and committing counters must stay unchanged. `docs/V0_0_3_CERTIFICATION_PLAN.md` records the coordinated native/release run plan and its remaining acceptance gates.

- V0.0.4 native energy Source reconciliation: `scripts/test-energy-native-source.py` qualifies synthetic, exclusively owned PE/RE pairs across the canonical five voters; policy and evidence are in [NATIVE_SOURCE_QUALIFICATION.md](docs/handoffs/energy-infrastructure/NATIVE_SOURCE_QUALIFICATION.md). It does not authorize shared-PE reset, production recovery or domain admission.

- Energy Infrastructure candidate verification is `scripts/energy-acceptance.py`: source-pinned package/completion, inventory/BOM, bounded advisory, actual isolated provider transport and simulated accounting execution. It preserves all 43 dispositions and cannot grant admission; see `docs/ENERGY_ACCEPTANCE_LANE.md`.

- IFRS candidate connector verification is `scripts/verify-ifrs-workflows.py`: real local embedding/RAG services, transactional document sidecar, optional private OpenClaw gateway/model tool use, and explicit synthetic accounting cases. It uses isolated ports/state and stops only its child processes. Its connector receipt does not establish native parity or domain admission; those remain separate canonical gates.

- Prefer `RE_REGISTRY_URL` for Manager, Machines, and CI e2e tests.
- **Secrets have one home** (owner, 2026-11-14): `$RE_SECRETS_DIR/<repo>/`, default
  `~/.reality-engine/secrets/<repo>/` (`scripts/lib/secrets-home.sh`), outside every
  repository and shared by every checkout. `regression-test.sh` resolves and exports
  `RE_SECRETS_DIR`, and `startUniverse.sh` and the repositories it starts read the
  same directory, so cold-start worktrees, the operator's checkout and ad hoc
  worktrees agree. A secret never goes into a checkout. An old in-checkout copy is
  copied there once, verified, and kept for the operator to delete.
- **The universe model is `nemotron-3-nano:4b-mlx`**, the MLX build of NVIDIA
  Nemotron 3 Nano 4B from the Ollama library (`ollama pull
  nemotron-3-nano:4b-mlx`; the stack needs Ollama 0.40.13+). The plain `:4b` tag is the GGUF
  build and runs on llama.cpp, so it breaks the MLX owner rule (#593); on 2026-11-13/14 it
  slowed every agent turn until the `-mlx` tag was restored (owner, 2026-11-14). The local
  lane pins it through `OLLAMA_MODEL`, and `localAIStack`, the native OpenClaw
  gateway and the release bundle default to it. It calls tools and has a 256K
  context that holds an OpenClaw agent prompt. The PEs omit `format` (JSON or
  schema), and the OpenAI route's `text.format`, for the `nemotron-3-nano`
  family. Ollama 0.40.13's MLX runner refuses structured output (it was
  accepted on 0.40.11), and the completion-contract prompt carries the keys
  instead (see `docs/OLLAMA_INTEGRATION.md`). It replaced `tinyllama-mlx` (2048-token
  context) and the interim `gemma3:4b`, which had no tools. The engines'
  own built-in default is the universe model too; nothing defaults to or
  requests `llama3.1:8b` (owner direction, 2026-11-01).
- **The instance registry is on :5999 only with fixed ports.** Under
  `--free-ports` it is OS-assigned; `startUniverse.sh` records the address in
  `.universe-registry-url` and `stopUniverse.sh` removes it. A consumer
  resolves it with `scripts/lib/registry-url.sh` / `registry_url.py`
  (`RE_REGISTRY_URL`, then that file, then `:5999`), never a literal;
  `scripts/check-registry-url-literals.sh` fails a new one.
- Pass CI-generated `config/integrations.json` to PE services with `INTEGRATIONS_CONFIG`.
- **Node is one minor across every repo and it tracks upstream.** Each repo
  holds it in `.nvmrc`; workflows, `scripts/lib/node-env.sh` and
  `regression-test.sh` read it, and images name it. A Dependabot node-image PR
  fails `scripts/tests/test-node-env.sh` until `scripts/advance-node.sh
  --execute` has moved every repo and the local nvm with it (see
  `scripts/CLAUDE.md`).
- Keep OpenClaw defaults aligned with `ACP_ENABLED=true`, `ACP_GATEWAY_URL` or `OPENCLAW_GATEWAY_URL`, `ACP_SESSION_KEY`, `ACP_TARGET_AGENT`, and `ACP_COMPLETION_SOURCE_MAPPING_ID=acp-openclaw-completion`.
- **`localLangChainStack` (`re-a2a-v0.1`, #847, A13/A14):** open-source `langgraph` + `a2a-sdk` agent stack replacing `localOpenClawStack` in `release-v0.0.3`. `startUniverse.sh --langchain` starts it via `docker compose`, records `.universe-langchain`, and writes `a2a.agents.localLangChainStack` into `config/integrations.json`; `stopUniverse.sh` stops it; `regression-test.sh` runs `test_check_deps` / full container unit tests and builds `re-langchain`.
- **K-line history has one home** (owner, 2026-11-27): the archive at
  `$RE_KLINE_ARCHIVE_DIR`, default `~/.reality-engine/kline-archive`, outside
  every repository and install, never removed by a stop or purge.
  `scripts/lib/kline_archive.py export --registry <file|url>` archives each
  participant's new K-lines and ISRE compositions, sha256-verified and
  read-only; `list` and `verify` read it (SURFACE_SPEC "The historical archive").
  K-line capture itself is off at boot unless configured (`--kline-capture`) and
  switched at runtime.
- **Instance identity (#296).** A UUID belongs to an instance, never an engine
  type or image, and no two instances of any engine type may share one.
  - `scripts/lib/instance_uuids.py` allocates a v7 UUID per `<lane>/<id>`
    (`native/cpp-1`, `docker/cpp-1` — the lanes are different instance sets) in
    `$RE_INSTANCE_STATE_DIR/instance-uuids.json` (default `~/.reality-engine/`),
    durably, so an instance keeps its UUID and its Lamport clock across
    universes. A table holding a duplicate is refused, never repaired.
  - Native spawns pass `INSTANCE_UUID` and `INSTANCE_CLOCK_DIR`
    (`<state>/clock`); the Docker REs load `<state>/docker/<id>.env` through
    `env_file`, so a container recreated by any tool keeps its UUID, and keep
    their clocks on the `<state>/clock-docker` bind mount.
  - The K-line and ISRE composition stores (#603) sit beside the clock:
    `INSTANCE_KLINE_DIR` (RE, `<state>/klines`) and `INSTANCE_ISRE_DIR` (PE,
    `<state>/isre`), one directory per participant UUID; on the Docker lane
    `<state>/klines-docker` and `<state>/isre-docker`, in a release install the
    `engine-klines` and `pe-isre` volumes. **`stopUniverse.sh` keeps
    the native K-line and ISRE stores** (owner, 2026-12-29, #1215; until
    release-v0.0.3 it removed them, owner 2026-12-02). `--purge-klines` removes
    both and `--purge-isre` the ISRE stores, except one whose instance is still
    running; `--keep-klines` is still accepted. `regression-test.sh` purges
    explicitly so each run starts empty. The Docker lane's and a release
    install's stores stay until `realityengine uninstall --purge` or
    `uninstall.sh`. Engines read the
    K-line store on demand, after the corpus loads, never at boot.
  - `registry_add` records `instance_uuid` and refuses a UUID another instance
    holds; `instance_uuids.py check-registry` checks a whole instance registry.
  - A replica booted from another instance's K-lines (#603, #605) is allocated
    in the `sandbox` lane (`sandbox/<replica>/<id>`): a UUID of its own, never
    the source's. `registry_add` and `check-registry` refuse a sandbox UUID in
    a production registry; a replica's own registry is written with
    `RE_REGISTRY_SANDBOX=1` and checked with `check-registry --sandbox`.
  - The engine enforces it too: an instance holding an allocated UUID takes an
    exclusive lock for its life, so a second live process with the same UUID
    refuses to boot.
  - An id names an instance within one universe, not across universes running
    at once (#637). Allocation reuses `<lane>/<id>`'s UUID only when no live
    process holds its lock (`F_GETLK` on `<clock>/<uuid>.lock`) and no other
    starting universe leases it; otherwise the instance gets its own UUID,
    kept as `<lane>/<id>#<n>`. `instance_uuids.py live` lists every held lock.
  - `startUniverse.sh` refuses to start while the instance registry it would
    replace lists a running engine (free ports no longer collide to stop it),
    and `stopUniverse.sh` names any engine still holding an instance lock that
    its instance registry did not list. The hosted profile stops the previous
    universe's engines before starting, and `regression-test.sh` sets
    `RE_OWNED_STACK_ROOTS` to its run history so an earlier run's localAI or
    OpenClaw stack is replaced rather than refused as another checkout's.
- The Docker path (no `--engines`) runs the same engine set as
  `--engines=cpp:1,lsp:1,scala:1,rust:1,go:1`: compose services `engine-{scala,cpp,lsp}-{re,pe}`
  (images in `docker/scala`, `docker/scala-perception-engine`, `docker/cpp`,
  `docker/lsp`), on 6100/6101, 6300/6301, 6600/6601 (PE/RE), registered as
  `scala-1`, `cpp-1`, `lsp-1`: plain HTTP by default, TLS 1.3 with mTLS under
  `RE_TLS=on` from the docker lane's own CA (#732; the Manager pair is not on
  the lane yet). Rust and Go vote beside them (5-of-5 since 2026-12-09, #839),
  registered without a role: `rust-1` (`engine-rust-{re,pe}`, 6901/6900) and `go-1`
  (`engine-go-{re,pe}`, 5851/5850, its reserved ports (owner, 2026-12-13); image `docker/go`, #968). Under `RE_TLS=on`
  go-1's binaries stay on the container's loopback (public port + 10000)
  behind `scripts/lib/tls_front.py` on the public port, as on the native lane
  (RealityEngine_GO#6); off the lane they bind `0.0.0.0` (`RE_BIND_HOST`).
  The TLS-proxied `reality-engine` +
  TypeScript PE pair stays Manager's and is not an engine instance (#363).
- `startUniverse.sh --openclaw` delegates to `localOpenClawStack/scripts/start.sh`; keep hardening, immutable image pins, WebUI bootstrap, and live verification authoritative in that native stack entrypoint.
  - **The gateway runs natively by default (#592):** `--openclaw-runtime=native` passes `--native`, so the host's `openclaw` runs as the LaunchAgent `org.realityengine.openclaw-gateway` on 127.0.0.1:18789 with its home in `~/.realityengine/openclaw`; Open WebUI and the browser sidecar stay in Docker. `--openclaw-runtime=container` is the `openclaw-gateway` compose service. Startup cleanup unloads the LaunchAgent, and `stopUniverse.sh` stops it.
- Keep e2e results separated by availability, instance registry alignment, contract parity, byte equivalence, and integration success.
- **`--assets` (localAssetStorageStack ROADMAP phase 11).** Multi-engine mode
  starts the asset storage stack (assets-css, assets-dokieli, the lifecycle API)
  through its own `scripts/up.js`, before Manager:
  - with `RE_TLS=on` it passes the instance registry, so the lifecycle reaches the
    engines (continuation rule 7, frame lanes);
  - it writes the lifecycle's engine token to the secrets home (`$RE_SECRETS_DIR/RealityEngine_CI/`, 0600)
    and gives Manager `INSTANTIATION_ENABLED`, `LIFECYCLE_URL` and
    `LIFECYCLE_ENGINE_TOKEN_FILE`;
  - it records the stack's addresses as `assetStorage` in `config/integrations.json`;
  - `stopUniverse.sh` stops the stack and keeps its volumes (pods and frames
    survive at the same addresses): the one `.universe-assets` names, else a
    running `localassetstoragestack` compose project, since a regression run's
    stamp is in its run worktree (owner, 2026-12-25; #1170).

  `regression-test.sh` passes `--assets` on the local lane when the repo is in the
  run and Docker is up. Its `asset-workflow` stage runs the stack's
  `scripts/smoke.js` and `scripts/chain-regression.js`: the IFRS chain on three
  engines, compared N-of-N (#715). The regression corpus carries the chain's two
  IFRS templates.

  **ACS asks are reviewed in the lifecycle** (#1187, localAssetStorageStack#77).
  With `--assets`, `startUniverse.sh` gives Manager the lifecycle's
  `GUARDIAN_TOKEN` (`LIFECYCLE_GUARDIAN_TOKEN_FILE`). A Solid-OIDC reviewer
  decides each ask there, and the MCP proxy passes a retry's `x-acs-ask-id` to the
  Guardian, which admits it once on a verified receipt for that very call. The
  `acs-ask-review` stage (`scripts/regression-acs-ask-review.mjs`) runs it end to
  end after `asset-workflow`, writing nothing. Release init provisions the token
  and the ask ledger (`test-release-init.sh` asserts both).

  **Each workflow step's agent is dispatched over A2A** (#841): with `--assets`
  (which starts localLangChainStack and refuses `--no-langchain`), Manager runs
  every step with `INSTANTIATION_AGENT=a2a` and `INSTANTIATION_A2A_URL`. The
  release install does the same (`compose.assets.yml`), and its langchain-agent
  derives against the `agent-corpus` volume the corpus job seeds.
  - The driver reads the clone from its engine and creates a per-clone assistant
    from it; localLangChainStack derives the behavior (`derive.py`).
  - The message carries the re-a2a-v0.1 frame profile (instance UUID, envelope,
    continuation and generation). The § 6.4 return's echo must match, or the
    step fails.

  **Per-clone OpenClaw agents** (lass ROADMAP phase 8, localOpenClawStack#91):
  - `INSTANTIATION_AGENT=openclaw` remains a Manager driver, and startUniverse
    no longer selects it. The step's agent is a copy of the template machine's
    agent, loaded and unloaded through localOpenClawStack's
    `scripts/clone-agents.mjs`, queued FIFO in Manager.
  - The driver reads the frame and documents and writes the return. The agent
    holds no lifecycle credential.
  - The driver uses its own variables: `INSTANTIATION_OPENCLAW_URL` and
    `INSTANTIATION_OPENCLAW_TOKEN_FILE`. `OPENCLAW_GATEWAY_URL` is the PE's ACP
    `ws(s)` URL.
  - Without `--openclaw`, the simulated agent runs the steps.

  **Grafana's Asset Workflow dashboard** (`config/dashboards/asset-workflow.json`,
  #723, lass phase 10) follows each asset from frame to clone to review to head
  close. It reads:
  - the lifecycle's `/metrics` and Manager's `/api/instantiation/metrics`, which
    `generate_prometheus_file_sd` writes as `asset-workflow-targets.json` when
    `--assets` started the stack (the lane Prometheus job `asset-workflow`);
  - the lifecycle's event lines in Loki, through Promtail's `asset-storage` job,
    which selects containers by `org.realityengine.stack=localassetstoragestack`.

  Lane TLS only: the lifecycle is TLS-only, so `config/prometheus.yml` has no
  asset-workflow job.
- **Quorum is 5-of-5** (`docs/QUORUM_CONTRACT.md` v2.0): C++, LSP, Scala, Rust
  and Go vote, since 2026-12-09 (owner, #839). The set is named once,
  `scripts/lib/voting_set.py` (`voting_set.sh` for shell), and the default
  universe everywhere is `cpp:1,lsp:1,scala:1,rust:1,go:1`. Rust and Go are
  started through `scripts/engine-instance.sh` and registered without a role.
- **The one conformance follower is the TypeScript PE** in RealityEngine_Manager
  (PE only, since 2026-11-06). It is bound to Manager: it follows Manager's lead
  first, is measured against the voters second, and its deviations are decided
  case by case (owner, 2026-11-22). The follower lane and gate
  (`follower-conformance.sh`, `lib/follower_gate.py`) remain for an engine
  follower; none exists today.
- **RealityEngine_Rust validates itself (owner decision, 2026-10-30)**, in
  addition to voting: its own self-contained lane (R0 static, R1 corpus
  replay), with R2 beside a universe. Tiers and cadence:
  `docs/RUST_VALIDATION_WORKFLOW.md`; the bounded exception:
  `docs/ENGINEERING_CONTRACT.md`.
- **RealityEngine_GO, a Go RE and PE, ships in release-v0.0.3** (owner,
  2026-11-22; `docs/GO_ENGINE_ROADMAP.md`) as image `re-go`, in the default
  install as `go-1` beside `rust-1` (owner, 2026-12-03; #968). It has the full
  RE/PE surface and K-lines, votes, and takes no CI exception. Its ports come from `--free-ports`, with 5850 (PE) and
  5851 (RE) reserved where a fixed port is required.
- **No parity or proof run against engines that are not built from current source.**
  `scripts/verify-build-provenance.py` gates this, and both `startUniverse.sh`
  (before the multi-engine spawn) and `scripts/regression-test.sh` (before the
  start phase) call it. It checks each engine repo is on `main`, clean of
  uncommitted source, not behind origin, and that every launched artifact is
  newer than both its newest source file and the HEAD commit.
  - The override is `RE_SKIP_PROVENANCE=1`, deliberately **not** `--warn-only` —
    the regression harness passes `--warn-only` on every run, so reusing it
    would disable the check on the lane that needs it most.
  - Engines only. The corpus and service repos run from source and cannot go
    stale this way. LSP's `bin/reality-engine-lsp` is an optional artifact: a
    source-mode run has none, but a stale image is refused, because
    `LSP_LAUNCH_MODE=auto` prefers it (RealityEngine_LSP#62).
  - Why it exists: on 2026-08-22 both Scala jars predated that morning's merge
    (`perception-engine.jar` by 5h39m). `startUniverse.sh` launches each repo's
    checked-in artifact while the harness rebuilds only inside throwaway
    worktrees, so a stale main-repo artifact survives a "rebuilt everything"
    run. The resulting three-engine divergence was investigated and filed as an
    engine defect before the build skew was found.

## Release bundle

`release/` turns a certified commit set into the images a Mac installs
(`docs/ReleaseRoadmap.md`, `RELEASE.md`, `INSTALL.md`; see `release/CLAUDE.md`).
`release/build-images.py` builds them natively for linux/arm64; `re-init`
generates an install's engine services per instance spec, its instance UUIDs (lane
`release`) and instance registry; `release/realityengine` is the installer CLI.
`install.sh` (repository root) is the one command a fresh Mac runs: host
prerequisites, then `realityengine install`, against five pinned release
constants that move with each candidate (RELEASE.md §2,
`scripts/tests/test-install-sh.sh`). `uninstall.sh` is its inverse. It finds
an install, whole or partial, by its compose project's labels and names, its
directory's markers and the gateway plist's OpenClaw home. It never removes the
`realityengine_ci` stack's volumes or a development `~/.realityengine/openclaw`,
and it keeps the host tools.

From `release-v0.0.2` the HealthKit bridge is certified on the release install
(owner, 2026-11-19; #808): the containerized lane's `healthkit-bridge` stage
drives the iPhone against the install's PEs by the Mac's LAN address and, with
TLS on, mirrors from the phone through PIM's device listener (PIM#91,
`RE_PORT_PIM_DEVICE`); each install adopts the release lane's persistent CA
(`~/.reality-engine/pki/release`, `re_pki.py adopt`) so the phone trusts it
once, and `release-manifest.py` requires the stage.

## Editing Rules

- Do not stage generated `e2e-report`, `test-results`, local runtime manifests, or logs unless explicitly requested.
- Keep `startUniverse.sh` compatible with native multi-engine and legacy Docker paths.
- When adding a live-stack test, make it resolve endpoints from the instance registry (`RE_REGISTRY_URL`) instead of hard-coding legacy single-engine ports.

## Standing rules

The standing rules are in
`docs/ENGINEERING_CONTRACT.md`, which is
authoritative. They are not listed or summarised here, so this file never
falls behind the contract. Read it before changing anything here.

- BACnet universe provider: `--bacnet`, `--bacnet-repo`, `--bacnet-url`, `--bacnet-managed-config` and `--no-bacnet` select the independently owned `localBACnetStack` simulated plant/Source provider. CI owns `scripts/build-bacnet-stack.py` and `scripts/test-bacnet-btm.py`; see `docs/BACNET_INTEGRATION.md`. Optional MCP control attachment is separate from native BACnet Source delivery and governed actuation; no full simulation/admission claim is implied.

- Managed BACnet operator: `scripts/bacnet-service.py` and `scripts/lib/bacnet_universe.py` implement explicit private-config startup, owner/session-bound status/stop and confirmed Source retirement. The configured native PE is an isolated existing endpoint; full universe cold-start and PE-to-RE/all-engine proof remain separate. BACnet is the owner-selected FSGIM working surrogate; formal text access does not block current work.

- MQTT restart connector: `scripts/lib/energy_mqtt_receiver.py` persists synthetic inbox/replay and Source readback/reconciliation receipts. `scripts/test-energy-mqtt-receiver.py` qualifies real broker transport with a separate synthetic Source API, not native PE ingress. See `docs/handoffs/energy-infrastructure/MQTT_RECEIVER_RECONCILIATION.md`.

- Supervised MQTT collector: `scripts/energy-mqtt-collector.py` uses private owner control, cooperative subscription ownership and explicit native Source reconciliation. The isolated five-voter qualification and limits are in CI `docs/handoffs/energy-infrastructure/MQTT_SUPERVISED_COLLECTION.md`; no automatic reconnect/regrant or production authority is implied. V0.0.4 only.

- MQTT operating preparation: CI `scripts/energy-mqtt-operations.py` prepares exact-topic ACLs, offline certificate/issuance-ledger checks, health observations and rotation plans; it grants no production run permission. See CI `docs/handoffs/energy-infrastructure/MQTT_OPERATING_CONTROLS.md` and `MQTT_PRODUCTION_RUN_PLAN.md`.
