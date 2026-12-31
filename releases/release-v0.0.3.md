# RealityEngine release-v0.0.3 (Release 0.03)

The third release of the integrated RealityEngine application: the fourteen
repositories at the commits below, and the eighteen `linux/arm64` images built
from exactly those commits, pinned by digest in
[`release-v0.0.3.json`](release-v0.0.3.json). It is candidate
`release-v0.0.3-rc1` (build run `52173179908`), promoted by digest without
rebuilding (promotion run `52187328272`).

New since `release-v0.0.2`:
- **5-of-5 voting quorum** (`#839`, `docs/QUORUM_CONTRACT.md` v2.0):
  `RealityEngine_Rust` (`re-rust`) and `RealityEngine_GO` (`re-go`, first
  release, `GO#1`, `GO#14`) are promoted from conformance followers to full
  voters alongside C++, Common Lisp, and Scala. Manager's TypeScript PE
  (`re-ts-pe`) remains the single non-voting conformance follower (`#842`).
- **OWASP ACS v0.1.5 Guardian & 5-voter signed vote orchestration** (`#928`,
  `#1169`, `#1175`, `#1187`, `#1188`): fail-closed ACS Guardian enforcement on
  wrapped MCP/A2A boundaries, per-instance Ed25519 signed engine votes verified
  across all five voters (`allow`, `deny`, `ask`) without committing state, and
  durable ACS ask review.
- **Agent transition to `localLangChainStack` (`re-langchain`)** (`#847`,
  `#1181`): LangGraph agents served over A2A 1.0 (`nemotron-3-nano:4b-mlx`, no
  `format`) replace `localOpenClawStack` as the default agent path. `acs-a2a` is
  a required release stage; `openclaw` is optional (`--openclaw on|off`) and
  sunset from the default release path.
- **Authored clone composition & K-line durability** (`#324` / `#1113`,
  `#603`): five-voter and follower parity for authored clone composition and
  on-demand K-line stores.
- **Cross-repository documentation audit & recurring CI gate** (`#1081`,
  `#611`): tracked audit baseline, 988-asset index, claim evidence matrix,
  reconciled CI wiki (`da08298`), and deterministic `doc-audit.py` PR gate.

## Install

On an Apple Silicon Mac with macOS 26 or later, 16 GB of memory and 30 GB free:

```bash
curl -fsSL -o install.sh https://raw.githubusercontent.com/jateeter/RealityEngine_CI/main/install.sh
bash install.sh
```

`INSTALL.md` covers prerequisites, first run, upgrade and uninstall. Each
install generates its own CA, service secrets and asset-storage accounts. An
iPhone running the HealthKit bridge must trust the install's CA and be given its
bridge token.

## What is in it

| Repository | Commit | Role |
| --- | --- | --- |
| `RealityEngine_CI` | `b0a18d8d5943` | Orchestration, contracts, installer, MCP gateway |
| `RealityEngine_CPP` | `b1c3fda2a95a` | C++ RE/PE (voter) |
| `RealityEngine_LSP` | `37e7414b5ae2` | Common Lisp RE/PE (voter) |
| `RealityEngine_Scala` | `7a65e1e8f426` | Scala/Akka RE & Scala PE (voter) |
| `RealityEngine_Rust` | `eb82d8224553` | Rust RE/PE (voter) |
| `RealityEngine_GO` | `97ffb5056a30` | Go RE/PE (voter, first release) |
| `RealityEngine_Machines` | `ec1c89de8f52` | Machine corpus, schemas, contracts |
| `RealityEngine_Manager` | `0295e9fc326e` | Visualizer, ACS Guardian orchestrator, TypeScript PE (follower) |
| `localAIStack` | `38bd5aedae21` | Local AI/RAG/Qdrant/Redis bridge |
| `localLangChainStack` | `e634e7af30fc` | LangGraph A2A 1.0 agent service (default agent path) |
| `localOpenClawStack` | `4e83e8055727` | OpenClaw ACP stack (optional `--openclaw on` / legacy) |
| `localAssetStorageStack` | `d59bb145ec09` | Solid PODs, dokieli UI, lifecycle & egress provenance API |
| `OpenCommons-Health---Personal-Information-Management` | `1c214a303434` | Authoritative health PIM + Solid POD |
| `localHealthkitBridge` | `53adb962ce3b` | iOS HealthKit → PE/PIM bridge (Xcode/source; no container image) |

Images (`ghcr.io/jateeter/<name>:release-v0.0.3`, `linux/arm64`, 18 total):
`re-cpp`, `re-lsp`, `re-scala`, `re-scala-pe`, `re-rust`, `re-go`, `re-ts-pe`,
`re-visualizer-backend`, `re-visualizer-frontend`, `re-localai-api`, `re-mcp`,
`re-pim`, `re-css`, `re-dokieli`, `re-lifecycle`, `re-langchain`, `re-init`,
`re-corpus`. Digests are pinned in [`release-v0.0.3.json`](release-v0.0.3.json)
and [`release-v0.0.3.images.json`](../release/candidates/release-v0.0.3.images.json)
(sha256 `02f8b9248da387a5d6aecda5b06acf2f5bf3d4ea8da0fbd507d6032d5daafb0a`).

Every repository carries the tag `release-v0.0.3` at its commit above.
`scripts/release-manifest.py published --expect equal` confirmed all **32/32**
repository tags and promoted GHCR image digests resolve identically to the
manifest.

## How it was certified

| Check | Run | Result |
| --- | --- | --- |
| Containerized lane on pushed `release-v0.0.3-rc1` images (E1, certifying run) | `v003-release-rc1-20261227T213700Z` | `completed`, `31/31` executed stages passed (`0` failures), `18/18` image provenance verified |
| Native local lane at identical commits | `v003-native-20261227T170700Z` | `completed`, `33/33` executed stages passed (`0` failures), `ts-1` follower `laneExit: 0` (`8/8` `agrees`) |
| Native vs containerized comparison (`compare-lane-runs.py`) | the two runs above | `53` of `93` shared files identical after normalization; `40` explained lane/clock/instance-order differences (`0` engine parity disagreements) |
| Release manifest eligibility (`release-manifest.py check`) | `release-v0.0.3.json` | `eligible` (`14` repos, `18` images, non-provisional) |

Both lanes ran `cpp:1,lsp:1,scala:1,rust:1,go:1` on the regression corpus with
`RE_FREE_PORTS=true`, `RE_TLS=on`, `RE_ACS_VOTE_ORCHESTRATOR=on`, and
`--no-openclaw`, with localAI, Ollama (`nemotron-3-nano:4b-mlx`),
`localLangChainStack`, the asset storage stack, the PIM mirror, the live Yuma
MQTT broker, and physical `John's iPhone` (`iPhone SE`) running the HealthKit
bridge.

Highlights verified live on both lanes:
- **5-of-5 parity:** `service-inventory`, `machine-set-parity`, `export-parity`,
  `pe-step-contract`, `trajectory-parity`, `escalation-dispatch`,
  `universal-vectors`, `engine-process-parity`, `machine-output-parity`,
  `arbiter`, `arbitration-retention`, `mqtt-yuma`, `mqtt-parity`,
  `reset-contract`, `reset-trace-clean`, `clock-causality`, `snapshots`,
  `redeploy`, `live-trace`, `local-ai`, `localai-machines`, `asset-workflow`.
- **ACS Guardian & signed votes:** `acs-a2a` verified **40 real signed votes**
  across all five voters (8 golden inputs each: `allow 10`, `ask 5`, `deny 25`,
  `0` failures, no key material in receipts). `mcp` passed **57 tool calls**
  (`11` × 5 engines + `2` lifecycle, `0` failures) and the live deployed Manager
  ACS Guardian orchestrator returned `"5-of-5 quorum agreed on 'ask'"` on both
  native and containerized lanes.
- **HealthKit & PIM (`#808`):** `pim-mirror` passed all 7 legs over HTTPS on
  both lanes. On E1, `healthkit-bridge` drove `John's iPhone` against the
  release `scala-1` PE (`3` live HealthKit sensors), verified bidirectional
  Lamport clock advancement, synchronized with PIM, and mirrored `2` records
  from the phone through PIM into the Solid Pod (`0` conflicts).

### Recorded omissions

| Stage | Reason |
| --- | --- |
| `openclaw` | Sunset for `release-v0.0.3` (`#847`, `#1181`); replaced by `localLangChainStack` verified in `acs-a2a`. |
| `arbiter-sweep` | Optional all-rule sweep not requested; default `arbiter` and `arbitration-retention` passed on both lanes. |
| `acs-ask-review` | Native-lane-only stage; passed in `v003-native-20261227T170700Z`. |
| `sandbox` | Native-lane-only stage (`#947`); passed in `v003-native-20261227T170700Z`. |
| `section:deployment` | Playwright deployment suite is not wired into local regression lanes (same owner-accepted omission as `release-v0.0.2`). |

### Explained lane differences and known limits

No engine parity disagreement occurred between the lanes. Differences in
`compare-lane-runs.py` are lane-specific:
- **Per-lane clocks, UUIDs, signatures & live counters:** `universal-vectors`
  (25 files, `commit` counter only), `acs-a2a` (commit counters, `chainHash`,
  and per-lane signatures; decisions identical), `clock-causality`,
  `mqtt-yuma-*` (live broker byte/ping/push counts), `local-ai` (LLM answer
  length and registry instance ordering), `service-inventory`, `snapshots`,
  `reset-trace-clean`, and `transport-probe` (different link sets deployed per
  lane).
- **`frame-starter` (E1 coverage limit):** Passed on native; on E1 reported
  `not-applicable` because the check looks for the lifecycle starter key in the
  dev secrets home rather than the release install's state directory. Certified
  on native only.
- **`kline-boundaries` restart leg (E1 coverage limit):** Passed with
  `notEvaluated: 0` on native; on E1 the restart check reported `notEvaluated`
  for the five voters because release K-lines live inside the `engine-klines`
  Docker volume rather than `~/.reality-engine/klines/`. Certified on native
  only.
- **`asset-smoke`:** 15 checks passed on native vs 10 on E1 because the release
  install closes Solid pod self-registration by design.
- **HealthKit device target:** The device leg drives one PE per lane (`cpp-1`
  on native, `scala-1` on E1), not all five simultaneously.
- **`mqtt-parity` non-gating count:** `scala-1` reported
  `observedMqttSourceCount=13` while `cpp`/`lsp`/`rust`/`go` reported `9` (all
  five agreed on `mappingCount=13` and `enableAcceptedCount=13`); tracked for
  post-release follow-up.

## Security gap found after release

*Recorded 2026-12-30; patch targeted for `release-v0.0.4` (`#1271`).*

The `re-lsp` image (`RealityEngine_LSP` at `37e7414`) reads numbers from
outside the process with the Lisp reader's evaluation switched on, so a
`#.(form)` string is evaluated inside the engine (`RealityEngine_LSP#289`).
The other four engines are not affected. LSP `main` fixes it in `#287`
(`071b923`) and `#290` (`29d3e3a`); no release-v0.0.3 image carries the fix.

| Entry point | Reachable in an install by |
| --- | --- |
| RE `GET /api/governance/route?values=` | With `--tls on` (the default): a holder of a lane client certificate. With `--tls off`: any client that can reach the RE's published port. |
| PE Ollama/OpenAI dispatch, provider reply content | Whatever shapes the model's reply (a prompt-injected record, or a substituted provider). |
| MQTT `raw`/`csv-float` extract | Not reachable: MQTT integrations are disabled in this release. |
| CLI `parse-float` | Local command line only. |

Until `release-v0.0.4`:
- keep `--tls on`;
- don't expose the engine host ports beyond the Mac;
- dispatch only to the bundled local provider.

## Transport profile

Certified under **`re-transport-2026.11`** (`check-transport-inventory.py --require-compliant`
PASS: `compliant: true`, `gaps: []`). All inter-engine links (`cpp`, `lsp`,
`scala`, `rust`, `go`) pass TLS 1.3 with `X25519MLKEM768` and mutual TLS,
refusing TLS 1.2, non-profile cipher suites, and plaintext.

Owner-accepted transport deficiencies recorded in
`config/transport-inventory.json` remain unchanged:
- `go-front-to-go` and `go-to-egress-relay` (`RealityEngine_GO#6`, `#76`): Go
  loopback hops behind the suite OpenSSL front / egress relay (Go stdlib cannot
  restrict TLS 1.3 cipher suites; Go's public `go-re-pe` link is compliant).
- `localai-to-qdrant`, `qdrant-front-to-qdrant`, `re-to-qdrant-snapshots`
  (`localAIStack#172`, `#900`, `#1062`): TLS without mTLS on the loopback
  Qdrant backend hop.
- `loki-front-to-loki`, `prometheus-front-to-prometheus`,
  `grafana-front-to-grafana` (`#729`): TLS without mTLS on backend hops behind
  observability fronts.
- `ollama-front-to-ollama` (`localAIStack#172`) and `release-to-ollama`
  (`#729`): loopback/host plaintext to native Ollama.
- `browser-to-openwebui` (`#729`), `pe-to-openclaw`, `openclaw-webui`,
  `browser-cdp-proxy-to-chromium`, `openclaw-version-check`
  (`localOpenClawStack#92`, `#663`): OpenClaw / Open WebUI exceptions.
- `pim-to-css` (`PIM#86`) and `lifecycle-to-assets-css` (`lass#15`): TLS 1.3
  without client-certificate verification on Solid Community Server.
- `mqtt-yuma` (`#730`) and `pim-to-epic` (`PIM#86`): external third-party
  endpoints.
