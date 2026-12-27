Later correction: [Source transport profile qualification and unchanged release-gate verification](MQTT_SOURCE_TRANSPORT_CORRECTION.md). The new 70-check run supersedes only the earlier Source-link transport qualification limit below. Original 57-check evidence and packet remain unchanged; native PE/TTL/production limits still apply.

# V0.0.3 durable MQTT receiver and Source restart reconciliation

The connector now persists replay watermarks, observation intents, delivery/readback receipts and reconciliation receipts. It passed **57/57 live component checks**, **13 regression tests** and **3 resource guards**. [Portable result](mqtt-receiver-reconciliation.json) and [final process transcript](mqtt-receiver-reconciliation-evidence/summary.json).

The live lane uses the actual pinned Mosquitto broker over TLS/mTLS, separate receiver processes and an independently persistent **synthetic Source API service** over pinned TLS 1.3/mTLS. Two explicit Source configurations are enrolled; one receives observations. This service implements the existing native-compatible Source endpoint shapes, but is **not a native RealityEngine PE**. Native-engine/all-voter ingress, full corpus, production restart and operating authority are not qualified by this packet. This qualification ships in V0.0.3 (owner, 2026-12-24); the native, production and remaining Mosquitto work it does not qualify stays V0.0.4 under CI #1092/#1066.

## Implemented contract

`scripts/lib/energy_mqtt_receiver.py` composes the unchanged Machines `TelemetryReceiver` with a private SQLite inbox and the existing `PEClient` transport. The caller must supply an independently authenticated MQTT session and the original pinned Source transport; the library does not infer identity from payload claims or authorize an LLM to reconcile.

- Initial provisioning requires all mapped Source IDs/cells to be absent. A random enrollment marker, exact configuration checksum, mapping/owner/session/collector-epoch/peer binding and creation stages are recorded. Matching names are not adopted. Unconfirmed/ambiguous creation requires accountable disposition, not retry.
- A single original receiver process owns an exclusive OS lock. Every reopen begins on HOLD. Missing state is refused rather than silently replaced; changed identity, mapping, endpoint or enrollment fails closed.
- A validated observation's replay watermark and PREPARED intent commit together **before** the separate sensor write. The Source write is issued once. Configuration, active state and normalized value are independently read back before a COMMITTED receipt is stored. Expiry is rechecked before writing and after readback.
- An interrupted or ambiguous delivery stays blocked. Explicit reconciliation preflights every enrolled Source, checks each again before invalidating it, and verifies all are inactive. It never replays the sensor write, recreates missing Sources, adopts foreign ones, restores an operation permission or delivers a command.
- Quarantine, its durable reconciliation receipt and local phase change commit together. A crash after that commit but before response can be resolved through inspect; a second explicit reconciliation has no old write to replay. Original replay watermarks remain consumed. Only a higher-sequence fresh observation can activate its Source again after explicit reconciliation.

Inbox, Source-service state and any external audit system remain separate transactions. There is no distributed atomicity claim: ambiguous external work is reconciled through HOLD, readback and quarantine. Delivery receipts describe historical observation/readback, not durable broker commits, actuator completion, independent authorization or certification.

## Actual restart qualification

The receiver was killed with **SIGKILL** in four delivery windows: after intent commit, after Source write, after Source readback and after delivery-receipt commit. A fifth SIGKILL occurred after reconciliation-receipt commit. The separate Source process was also killed/restarted with its own retained database.

The final durable state contains six observation intents: three COMMITTED and three QUARANTINED. The already committed delivery remains inspectable after losing its response. Quarantined observations and duplicates do not produce another Source write. The lost reconciliation response retains both the quarantine and its receipt. After Source-service restart, exact owned Sources reconcile inactive; a genuinely new observation is accepted without command authority.

Public worker outputs include [lost-response reconciliation inspection](mqtt-receiver-reconciliation-evidence/inspect-lost-reconciliation.stdout), [Source restart](mqtt-receiver-reconciliation-evidence/source-restart-reconcile.stdout) and [final durable inspection](mqtt-receiver-reconciliation-evidence/final-inspect.stdout). The worker's new-process inspection itself begins on HOLD; that phase does not invalidate the retained historical receipts.

Regression tests additionally cover changed/absent Sources, changed endpoint/session/epoch, missing original database, second-owner exclusion, enrollment corruption, database outage before delivery, stale/retained input and expiry during preflight. Missing Source state is held for new accountable enrollment; it is not automatically provisioned on restart.

## Trust and qualification limits

The privileged Source API and its writers remain in a trusted service zone, consistent with the BACnet Source enrollment/cleanup contract. Its API has no conditional mutation primitive against a hostile concurrent privileged writer; configuration checks are not a per-Source authorization mechanism.

The synthetic Source fixture preserves configurations and write counts across process restart; it does not implement native Source TTL expiration, vector assembly or native runtime identity. The original payload lifetime and native Source TTL are separate clocks. Expiry checks around delivery do not establish continuous Source lifetime enforcement after the write. These native-time/lease behaviors remain OPEN for actual-engine qualification.

The new test-only Source link is inventoried as `tls`, with observed mTLS and the measured version/cipher. Full cipher/group/signature/revocation profile qualification is not asserted. Production identities, accountable reviewer binding and the actual connector supervisor/subscription lifecycle remain separate integrations.

No host/VM/power-loss, database rollback/loss/corruption recovery or hostile privileged-store protection is claimed by SQLite FULL synchronous mode and these process-crash tests. Prior broker persistence findings remain unchanged: QoS1/PUBACK is not a durability receipt. Compiled-binary security, off-host fleet retirement, production persistence/receipt policy, native Source delivery, BACnet wrapper and LoRaWAN integration remain OPEN.

## Reproduction and evidence retention

```bash
export ENERGY_MQTT_IMAGE=ghcr.io/jateeter/ei-mosquitto@sha256:9ed886a56cea251900e5e5b3b495a5127d98c6b592502b19a293a2c7d872da6f
python3 scripts/tests/test-mqtt-receiver-reconciliation.py --machines /path/to/RealityEngine_Machines
python3 scripts/test-energy-mqtt-receiver.py \
  --run-dir /fresh/task-owned/run --machines /path/to/RealityEngine_Machines
```

The runner requires cached approved images, an existing parent with at least 4 GiB free and a fresh run directory. Its private PKI, Source/receiver databases and runtime connection spec remain in protected execution storage and are not claimed portable. Only public synthetic observations, receipts, summaries and exact executed-source bytes are tracked. Earlier development summaries remain separate from the final run.

All 16 original Docker container IDs/states and historical finding/qualification packets were verified unchanged; owned broker/network/Source-process resources were stopped. No shared service, image, volume or old evidence was deleted. The ARM64 hosted workflow reproduces the same isolated lane and uploads public logs without PKI or databases. Independent review, admission and certification remain separate gates.

## Release boundary

The owner moved this work from V0.0.4 into V0.0.3 on 2026-12-24 (PR #1156). The two evidence packets, [mqtt-receiver-reconciliation.json](mqtt-receiver-reconciliation.json) and [mqtt-source-transport-correction.json](mqtt-source-transport-correction.json), are kept exactly as recorded, including their `release-v0.0.4` milestone field: the correction packet pins the receiver packet by SHA-256, so the record of what was measured is not rewritten. Everything listed above as OPEN stays in V0.0.4.
