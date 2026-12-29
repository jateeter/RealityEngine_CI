# Fresh shared-PE qualification on merged heads — 29 December 2026

This additive V0.0.4 packet records fresh builds and actual execution at the five exact engine merge commits. Default branches subsequently advanced; later main heads are outside this result. Earlier qualification packets remain immutable historical evidence.

## Observed result

- **166 PASS checks:** 33 required cases per voter plus the complete-matrix gate; no missing, duplicate, failed or skipped cases.
- **25 numerical measures agree 5-of-5.** The declared output oracle is also asserted, so agreement cannot excuse a uniformly wrong output.
- **55 native negative probes returned the expected HTTP 409.**
- Every voter passed actual PE restart between Source and state readbacks with HOLD retained, TTL expiry, scoped owned-cache retirement, late-reply fencing, replay refusal, foreign live/cached/cursor continuity, interrupted writes, quarantine and explicit successor recovery.
- All task-owned children stopped. TLS 1.3/mTLS health and pinned participant identities passed. The ordinary provenance gate ran without an override; no global reset was used.

[Raw synthetic summary](fresh-run/summary.json), [numerical agreement](fresh-run/numeric-agreement.json), [source and artifact provenance](fresh-run/source-provenance.json) and [hashed index](evidence.json) are portable.

## Exact merge commits

| Voter | Commit |
|---|---|
| cpp | [5c24a9a916d1](https://github.com/jateeter/RealityEngine_CPP/commit/5c24a9a916d1c4cb49128543de30b1ef34722630) |
| lsp | [0057151c331e](https://github.com/jateeter/RealityEngine_LSP/commit/0057151c331e1f2865b10362699adc82bf0cf2b4) |
| scala | [cac6b7ff0dc1](https://github.com/jateeter/RealityEngine_Scala/commit/cac6b7ff0dc104ef07a2aae25c4d6f6f6890bcc5) |
| rust | [b65547f15999](https://github.com/jateeter/RealityEngine_Rust/commit/b65547f15999d87dbb31a3b116a2d14f2ec838a8) |
| go | [3c7efab575eb](https://github.com/jateeter/RealityEngine_GO/commit/3c7efab575eb628a38e8a6b876ff88dac2787b6f) |

[All source pins](pins.json) include CI and Machines. [Build results](build-results.json) record successful C++, Rust release, pinned Go, saved Lisp image and both independent Scala assemblies. CI controlled the native commands; existing toolchains and caches were used, with Rust and sbt dependency resolution offline. No package installation, Docker change or shared-service configuration occurred. [Actual toolchain versions](toolchains.json) are recorded rather than inferred from directory names.

Eleven shared-receiver regressions, three matrix/oracle guards and the freshly built C++ scoped-retirement regression pass. These support the result; they do not constitute every repository's full unit suite or a full regression. All **285 indexed files** in the three earlier qualification packets verify unchanged.

## Reproduction and integrity

Build the exact pins using the canonical native commands in [BUILD_CONTROL_CONTRACT](../../../BUILD_CONTROL_CONTRACT.md). The executed [build controller](executed-source/build-controller.py.txt) records orchestration. Use the unchanged runner and [recorded arguments](qualification-command.json), substituting your isolated checkout paths and a new private output directory. Set RE_FREE_PORTS=true, select the recorded JDK/toolchains and keep provenance enabled. The [shared-PE guide](../SHARED_PE_SOURCE_QUALIFICATION.md#reproduce) provides the portable command form. Executed source snapshots are data, not a second maintained implementation.

From any full CI checkout, run:

    python3 docs/handoffs/energy-infrastructure/shared-source-merged-heads-20261229/verify.py

Hash consistency does not establish independent certification. Private PKI, SQLite stores, binaries and raw build/process logs remain in protected task storage outside Git. Public synthetic observations and log digests are retained here; the original runtime directory is unnecessary for portable verification.

## Scope and remaining work

V0.0.3 stays CLOSED; all new work remains V0.0.4. Remaining [Mosquitto work](../MOSQUITTO_REMAINING_V004.md) stays OPEN. The fixture supplies validated synthetic telemetry at the receiver boundary. No new MQTT-wire ingress, LoRaWAN radio, physical-equipment, production principal/region authorization, arbitrary remapping, remote-clock or host/power-loss qualification is implied. Full energy corpus/AC01–AC43 acceptance, organizational certification, domain admission and electricity-carbon-intensity qualification remain separate.

The implementation PRs are merged. This new evidence packet is submitted for review through its own PR; no new independent review, certification or production authorization is inferred from the pass.
