# BACnet behind-the-meter universe provider

The owner-selected `localBACnetStack` is the existing sibling fork `localBACnetSstack` (`jateeter/localBACnetSstack`). Both checkout spellings are recognized; `--bacnet-repo=PATH` overrides discovery. The fork is independent, not a CI submodule. CI owns orchestration/build/test decisions; the fork owns its BACnet simulated plant and protocol implementation; Machines owns semantic contracts, Source allocation and admission.

The required architecture is **simulated behind-meter asset → BACnet/SC Source → RealityEngine → governed agentic dispatch → authorized simulator actuation → BACnet readback**. ASHRAE FSGIM is the umbrella; retain OPC UA DI and BEDES/BuildingSync mappings. Full behind-meter asset and operation coverage is the target. A generic scalar object, MCP capability response or signed test receipt cannot establish that coverage.

## Universe selection

```bash
RE_FREE_PORTS=true ./startUniverse.sh --engines=cpp:1,lsp:1,scala:1 --bacnet --dry-run
# Optional, independently owned agent-control endpoint:
BACNET_CA_FILE=/private/ca.pem BACNET_CLIENT_CERT_FILE=/private/client.pem BACNET_CLIENT_KEY_FILE=/private/client.key \
RE_FREE_PORTS=true ./startUniverse.sh --engines=cpp:1,lsp:1,scala:1 --bacnet-url=https://HOST:PORT/mcp
```

`--bacnet` registers the provider selection and reports REGISTERED_NOT_RUNNING without a live endpoint; it does not pretend to start a full plant or provision native Sources. `--no-bacnet` opts out. The optional control endpoint uses TLS1.3/mTLS MCP initialization/tools discovery before attachment. No tools are invoked by discovery; default allowedTools is empty. Only a probed URL is published as `services.bacnet-agent-control` in the instance registry. Existing MQTT behavior remains unchanged.

This follows MQTT's separately owned provider and explicit mapping pattern. BACnet source identities must bind device/object/property, unit, sign/scale, precision, quality, timestamps, epoch/sequence and TTL to an existing authorized native Source allocation. There is no implicit mapping or vector allocation. Agent control and Source ingestion are separate paths: nativeSourceDeliveryVerified and actuationVerified remain false until their own end-to-end evidence exists. An attached MCP endpoint does not make them true.

The provider is externally owned, like the MQTT broker. Universe stop does not kill it or delete its data. Managed plant/source-collector lifecycle is still part of the fork's BNS roadmap; the explicit isolated runner starts/stops only its own children. No existing universe is stopped or altered to execute the component test.

## Approved isolated build and real SC component test

The task-owned toolchain pins CMake3.31.10, pkgconf3.0.11 and libwebsockets4.3.10 (`2288cf200bc1c28680765bd4f07e437356106c2d`), built with LWS_MAX_SMP=32, against existing OpenSSL. Acquisition hashes, logs and receipts remain in the private task evidence directory. No global installation or trust-store change is needed.

```bash
python3 scripts/build-bacnet-stack.py --source ../localBACnetSstack --output /private/new-build --prefix /private/toolchain-prefix --cmake /private/venv/bin/cmake --openssl /existing/openssl
python3 scripts/test-bacnet-btm.py --repo ../localBACnetSstack --build /private/new-build --output /private/new-run
python3 scripts/tests/test-bacnet-provider.py
```

The native test builds/uses actual BACnet/SC hub, read-only BTM publisher and read/write clients. It issues a task CA and distinct hub/plant/observer certificates, starts a loopback-only topology, reads 3kW import, applies a signed-harness storage dispatch and reads 0kW through SC. It tests remote write denial with unchanged readback, stale publisher reliability, unsafe certificate-bypass refusal, TLS1.3 acceptance and TLS1.2 refusal. Earlier failed datalink-selection and sandbox-relative-PKI attempts remain retained; core file-access protections were preserved.

This is actual native protocol/component evidence for three Analog Inputs, not real PE ingestion, live agentic dispatch, full FSGIM simulation, physical qualification or Energy AC01–AC43 acceptance. Complete fork BNS07/BNS11/BNS12 and domain EI04/EI05/EI09/EI10/EI12/EI18 integration/coverage requirements before promoting those claims. A2A/MCP operational dispatch must traverse independent native authorization and safety, then correlate command acknowledgment with actual BACnet readback. No private certificate key belongs in receipts or source.

## Actual native Source → MCP dispatch → BACnet readback

The next isolated vertical slice is runnable with an existing native C++ PE and
the approved SC build (now including `bacrpm`). Use Python 3.15+ so the shared
`tls_front.py` context can enforce the canonical cipher suites and groups:

```bash
/opt/homebrew/bin/python3.15 scripts/test-bacnet-source-readback.py \
  --repo ../localBACnetSstack --build /private/bacnet-build \
  --output /private/new-source-readback-run \
  --cpp ../RealityEngine_CPP --machines ../RealityEngine_Machines
```

The runner owns its native PE, BACnet hub/plant, MCP endpoint, private PKI,
intent store and explicit TEST_ONLY three-cell allocation. It never resets a
shared universe. The existing native PE currently binds its port to every IPv4
interface; its fresh private CA, certificate pin and mTLS restrict access. This
is explicitly recorded rather than described as a loopback-only PE listener.
The runner hashes the existing PE executable; it does not claim a fresh native
source build or voting-engine parity. No RE perception push or canonical domain
activation occurs. The model-facing caller is a scripted MCP client, not an LLM.

Native observations prove 3 kW PCC import / -2 kW PV / 0 kW battery before
actuation and 0 / -2 / -3 kW after a separately authorized 3 kW battery dispatch.
The PE's [0,1] vectors are explicitly normalized to [.65,.4,.5] and [.5,.4,.35].
Twenty-one integrated checks include inactive provisioning, actual Source assembly,
pinned peer/Origin refusal, unsigned/revision-invalid commands, durable pending
reservation, replay and pre-actuation readback rejection, deliberately mismatched
actual readback staying PENDING, matching readback acknowledgement, durable ACK
reopening, actual native TTL expiry, stale BACnet quality invalidation and Source
retirement. The earlier eight SC component checks also remain in the same run.

Raw reports are `source-readback-report.json`, `mcp-readback-receipt.json`,
`native-state-before.json` and the SC `report.json`; private keys remain local.
The initial setup failures are retained separately. System LibreSSL emitted
explicit EC parameters rejected by strict OpenSSL verification; this runner
selects the existing approved OpenSSL 3.5 binary before calling the canonical
PKI helper, without weakening validation or changing system configuration.

This extends BNS07/BNS11 component evidence. Full FSGIM coverage, live specialist
LLM/A2A dispatch, complete simulator crash-boundary qualification and existing operating-service
integration remain pending; no formal Energy/BSAC acceptance is promoted.

The [BACnet loop workflow](BACNET_WORKFLOW.md) specifies normal and failure handoffs. Four additional cases verify wrong-intent refusal, actual unreachable-device readback failure with Source invalidation, replay refusal after that failure, and terminal ACK/dispatch replay refusal. Readback-route recovery never reapplies the actuator.

Three additional actuator-refusal cases qualify expiry, envelope and protection checks after reservation; each denies false completion and newly authorized reuse of the consumed intent. The [remaining-work summary](BACNET_REMAINING_WORK.md) separates unheld provisioning/model/runtime tasks from the live-specialist hold and specifically authorized BACnet recovery.

## Managed provider recovery component

`scripts/test-bacnet-service.py` uses the same arguments as the Source/readback
runner. It adds two independently certificated devices, five explicitly allocated
Sources, private owner/model bindings, a recorded Source enrollment tied to the
pinned PE certificate, and the actual domain intent store. A Source name alone
never establishes recovery ownership. The SQLite model commits its effect and
receipt together before publishing observations; recovery never dispatches.

The five service cases cover readiness, PENDING after committed actuation,
process SIGKILL/reopen without repeated effect, fresh native readback ACK, and
owned-only retirement. The enclosing 21 Source/control and eight SC checks also
run. `service-report.json` records the service cases. `test-bacnet-topology.py`
separately checks exclusive ownership, CA continuity, CRL-triggered context
replacement, and native children exiting after supervisor death, including during
initialization. All state and private keys remain outside git checkouts.

These fixtures exercise a scripted owner caller and an existing hashed C++ PE
binary. They do not establish every crash boundary, full asset coverage,
current-source engine parity, universe lifecycle wiring or domain admission.
BACnet recovery is specifically authorized; live specialists remain held until
organizational responsibilities and the agent boundaries are defined.

## Working coverage authority and recovery refinement

Owner direction on 8 December 2026 selects BACnet as the surrogate for FSGIM asset/attribute coverage; formal FSGIM text does not block the present implementation. The fork records a source-pinned ten-family surrogate policy with explicit partial/native evidence dispositions. Full family qualification still requires executable models and correlated native observations/control/readback. No formal FSGIM equivalence is inferred.

Recovery now adds signed owner abandonment for verified unapplied reservations, a permanent model-side fence on abandoned intent IDs, and tests at model commit, readback evidence and acknowledgement boundaries. Original consumed ledgers are retained, not reset or falsely acknowledged. No automatic replay or distributed atomic transaction is introduced. The missing-spec dependency is removed; actual runtime/model/security/acceptance evidence remains required.

## Explicit managed operator and universe hooks

`scripts/bacnet-service.py` offers `run --config`, `status --state --owner` and `stop --state --owner`. Configuration is a private, exact TEST_ONLY schema with a declared isolated native PE, pinned peer identities, canonical client/server TLS material, explicit manifest/build/state and an owner for reopen. State must be outside source checkouts. Status/stop use a private owner-bound Unix socket; no PID-file signalling or external-provider adoption is used. Readiness is live and stop requires a matching session-bound Source-retirement receipt. Stale status refuses.

`startUniverse.sh --bacnet-managed-config=/private/provider.json` starts this explicitly configured provider through the integration configuration preparation path; set `BACNET_PYTHON` to the approved Python 3.15+ interpreter and explicitly provide `BACNET_CA_FILE`, `BACNET_CLIENT_CERT_FILE`, `BACNET_CLIENT_KEY_FILE` for caller discovery. `--bacnet-url` retains external attach-only behavior. Managed mode does not create/adopt a native PE or infer Source allocation: its configured owned isolated PE must already be available. This is not automatic accepted-domain activation. `stopUniverse.sh` asks only the recorded owner/session to stop before engine shutdown, while the PE can confirm Source retirement. A startup-failure trap cleans only a managed provider started by that invocation.

The same start/stop helpers are exercised against actual native SC and an isolated PE, including foreign-owner refusal and exact retirement. A full cold-started multi-engine universe with PE-to-RE perception remains to be qualified. Three-engine general regression is not a substitute for BACnet-specific proof. Private operator configs, keys and mutable state are not committed.

For unapplied reservations, the owner first obtains `RecoveryJournal.reconciliation_snapshot(intent_id)`, independently signs an exact `OWNER_ABANDON_UNAPPLIED` decision with the held owner authority, and supplies it to `RecoverableControl.abandon_unapplied`. The decision binds owner, manifest, original context, applied-set digest, ledger state, peer, deadline and reason. This API is deliberately not exposed as a model-authorized MCP dispatch tool. A committed effect cannot be abandoned, old IDs remain fenced and no false ACK is created. Changed source/schema requires explicit owner migration or fresh state; old evidence is retained rather than silently reseeded.

## Complete nominal surrogate asset inventory

The fork's `all-assets-profile.json` and `asset-model-contract.json` now define actual reduced-order behavior for all sixteen declared kinds: PCC/meter, critical/flexible load, PV/inverter, battery, EV/EVSE, HVAC, thermal storage, transformer, breaker/protection, controller and clock. Generic templates preserve explicit dependencies, units/sign, conversion/thermal losses, capacity/reserve limits, signed dispatch and schedule derating. Each family has independent hand-derived energy/state oracles. This closes the previous placeholder-model gap for the selected nominal inventory; it does not assert all standards-defined equipment classes or operating modes.

`python3 scripts/test-bacnet-asset-models.py --repo FORK --build SC_BUILD --output NEW_PRIVATE_DIRECTORY --cpp CPP_REPO` runs actual SC RPM, Source delivery and signed scripted model-effect readback for 49 observations over three devices and a private 128-cell native PE. It requires the previously approved SC tooling and existing C++ PE binary. Sources retain a five-second TTL; explicit balanced device allocation, concurrent independent device reads and eight fixture-owned HTTP workers provide the tested resource profile. No PE write or actuation is automatically retried. See the [published evidence](handoffs/energy-infrastructure/bacnet-all-asset-model-evidence.json).

The native wire surface remains read-only Analog Inputs with explicit semantic mapping. New per-asset operations are model capabilities tested by signed scripted callers; the existing MCP grant/readback implementation remains storage-only. Extend the independently authorized MCP/A2A integrations separately before exposing other actuators to live specialists. Heat-pump ambient exchange, passive thermal evolution during disconnection and final-subinterval power versus integrated energy are explicit. Old private state is refused when model/source bindings change; no automatic reset/migration occurs.
