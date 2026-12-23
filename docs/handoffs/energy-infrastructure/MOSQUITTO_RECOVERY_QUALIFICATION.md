# V0.0.4 Mosquitto persistence and process-crash qualification

The exact published ARM64 Mosquitto broker passed **59/59 live component checks**, including the existing MQTT/TLS behavior and new persistence/recovery cases. Four ownership/evidence guards, three resource guards and eight retirement guards also passed. The broker reports version **2.1.4**. [Portable result and hashes](mosquitto-recovery-qualification.json).

This is a synthetic, isolated process-crash qualification. It does not qualify production durability, host/VM/power-loss recovery, compiled-binary security, Source/receiver restart recovery or domain admission. V0.0.3/#1087 remains CLOSED; this work stays in V0.0.4/#1092/#1066.

## Actual behavior

| Scenario | Observed result |
| --- | --- |
| Retained A, explicit checkpoint, SIGKILL, restart | A restored with retained flag |
| QoS1-acknowledged retained B without another checkpoint, SIGKILL | Earlier A restored; B lost |
| Retained C followed by graceful stop/start | C restored |
| Clear retained topic, checkpoint, SIGKILL | Retained message remained absent |
| Persistent consumer disconnect, queue publication, checkpoint, SIGKILL | Same session received queued message after restart |
| Drain queue and reconnect | No further queued message in the bounded test window |
| One-second message expiry, checkpoint, wait, SIGKILL | Expired queue message absent after reconnect |
| Recovered retained data at telemetry receiver | Refused as fresh state; no receiver sequence or operational authority granted |
| Command publish and revoked certificate after recovery | Command ACL and revocation still refused access |
| New current synthetic telemetry after recovery | Accepted as observation, without actuation authority |

The raw [retained rollback](mosquitto-recovery-evidence/retained-after-uncheckpointed-crash.stdout), [graceful recovery](mosquitto-recovery-evidence/retained-after-graceful.stdout), [offline queue](mosquitto-recovery-evidence/offline-restored.stdout) and [broker transcript](mosquitto-recovery-evidence/broker.log) are preserved with the summary. Persistent client IDs are stable while per-observation filenames are distinct; later timeout reads do not overwrite positive queue readback.

**A QoS1/PUBACK receipt is not a persistence or operational-completion receipt.** The uncheckpointed-loss case is an explicit negative control. It establishes the need for an independently reviewed durable-operation/outbox/receipt policy; it does not create such a policy or make the broker a transaction coordinator.

## Test profile and isolation

The runner inherits the reviewed TLS fixture: internal-only Docker network, TLS 1.3/mTLS, explicit per-topic ACLs, private fixture PKI and host-UID runtime mounts. It adds a private 0700 state directory and explicit `persistence true`, `/state/mosquitto.db`, `autosave_interval 0`. USR1 requests checkpointing; file replacement and subsequent restart/readback evidence the tested checkpoint. KILL is delivered only after verifying the exact random owner label. Graceful stop is tested separately.

**The disabled autosave is a deterministic fault-injection profile, not a proposed production configuration.** No fsync/power-loss guarantee is inferred from file existence, hashes or container restart. Production service UID/mount provisioning remains separate from the fixture's non-root host UID.

The runner requires a fresh nonexistent run directory, an existing parent with at least 4 GiB free, the exact published broker digest and already cached approved images. Containers retain the inherited CPU/memory/PID limits. No new image, package or model installation was needed locally. Checkpoint files are bounded to 16 MiB for this small synthetic scenario.

Before/after audits inspected both local Docker-context aliases and all 16 original container IDs/states were preserved. No obsolete active broker was observed. Owned fixture containers/networks were removed; private fixture keys, database and raw runs remain in protected execution storage. They are not claimed portable merely because their hashes are published. No shared service, image, volume, historical report or foreign worktree was changed.

## Reproduction

```bash
export ENERGY_MQTT_IMAGE=ghcr.io/jateeter/ei-mosquitto@sha256:9ed886a56cea251900e5e5b3b495a5127d98c6b592502b19a293a2c7d872da6f
python3 scripts/test-energy-mosquitto-recovery.py \
  --run-dir /fresh/task-owned/run \
  --machines /path/to/RealityEngine_Machines
python3 scripts/tests/test-mosquitto-recovery.py
python3 scripts/tests/test-energy-runtime-guards.py
```

The new ARM64 hosted workflow pins the same image and existing TLS probe and publishes public logs/summary without PKI or database mounts. The final local result uses the archived runner matching its source hash. Earlier successful development runs (56 then 59 checks) and their executed sources are retained separately; they are not substituted for the final run's evidence.

## Remaining work

Production identity/ACL provisioning, autosave/checkpoint and receipt semantics, persistence migration/corruption/disk-full/host-loss cases, Source-side durable replay/reconciliation, and compiled-binary provenance/advisory review remain OPEN. The historical APK scan does not cover the manually compiled broker or become a fresh security assessment through these functional tests. Off-host/unregistered fleets and broader BACnet/LoRaWAN integration remain OPEN.

All six historical finding/qualification packets were rehashed unchanged. Earlier publication and local retirement records retain their original bytes; this packet adds only the tested process-crash scope. Independent review, certification and admission remain separate gates.
