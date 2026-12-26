# V0.0.4 native Source, TTL, restart and PE-to-RE qualification

This successor qualifies the durable telemetry receiver against actual C++, Lisp,
Scala, Rust and Go PE/RE pairs in an isolated, synthetic, exclusively owned lane.
V0.0.3 remains CLOSED. Existing receipts, release records and earlier MQTT/BACnet
packets are retained; this work does not reopen or reinterpret their release scope.

The final run passed **126 native checks** (25 per voter plus matrix completion)
and **14 unanimous input/output measures**. Local regressions passed 20 durable
receiver tests, two matrix guards, three resource guards and 36 transport-inventory
checks; the unchanged transport release gate passed.

The final results and raw observations are indexed in
[native-source-qualification/evidence.json](native-source-qualification/evidence.json).
The earlier [synthetic Source-service qualification](MQTT_RECEIVER_RECONCILIATION.md)
remains historical evidence, not evidence of native behavior.

## Integration corrections

Two native behaviors require more than `PATCH active=false`:

1. A reset can reactivate a retained sample while it remains inside native TTL.
2. Deactivating an expired Source can leave its previous sample in the PE's
   persistent assembled vector. The expanded test observed input `0.5` and output
   `1` after deactivation on **all five voters**. This is preserved as a failed
   integration observation, rather than relabeled as a successful recovery.

`DurableReceiver(..., reconciliation_policy='native-ttl-drain')` durably binds the
native policy into the original database identity. Reopening it with the fixture
policy fails; historical fixture databases are not silently upgraded.
`reconcile()` refuses native databases. The explicit native entry point is
`reconcile_native(producer_quiesced=True, exclusive_pe=True, now_ms=...,
clock_uncertainty_ms=...)`.

The native path requires accountable ownership of the **entire PE run state**,
a quiesced producer, and an exact inventory containing only the original confirmed
Sources. It checks that every retained observation is strictly expired even at
the lower bound of the declared same-host wall clock. Unknown, non-finite,
future or live timestamps remain HOLD. It invalidates each owned Source, refuses
running PE auto-push, resets only that owned PE, and independently reads back
zero assembled cells, cleared lastPush/globalStep, unchanged Source membership
and inactive Sources. The reset does not clear audit history, push the RE, write
fake zero observations, recreate Sources or authorize operations.

Only then do quarantine and the reconciliation receipt commit together. A lost
reply or any failed check leaves delivery on HOLD. Old sequences remain consumed;
a genuinely new observation is necessary. The receipt records the policy binding,
clock bound, Source readback digest and reset/state readback proof. READY means
permission to validate telemetry delivery, never permission to actuate.

A missing or replaced Source does not regain membership through reconciliation.
After actual PE process death/restart, the original receiver remains HOLD. The
fixture separately and explicitly creates a new receiver/session/collector epoch,
rejects old-scope telemetry, and proves a fresh observation reaches the RE.
This is owner-controlled new enrollment, not automatic recovery or adoption.

## What the lane measures

`scripts/test-energy-native-source.py` starts sequential, private native PE/RE
pairs on OS-assigned loopback ports. It records and resolves endpoints through
each task-owned instance registry. Current-source provenance and artifact hashes
are required before any engine starts. Every PE has its own persistent participant
identity, verified before and after its real SIGKILL/restart. The Go pair uses the
existing profile-enforcing inbound fronts and outbound relay.

The lane enrolls all 49 mapped synthetic Sources. It delivers a representative
PCC observation into a separately authored 64-cell fixture machine: input `0.5`
produces output `1`; stale/reconciled input produces output `0`. It reads the RE's
committed ISRE/OSRE pair by the push's actual step number, rather than accepting
an HTTP ACK, cached response or debug projection as an effect. Each oracle check
must pass, and the canonical numeric-agreement judge additionally requires all
five voters to agree. Missing, skipped or duplicated matrix entries cannot qualify.

Coverage includes live-TTL reconciliation refusal, the actual reset/reactivation
hazard, zero input after expiry, zero input after recovery, durable replay refusal,
explicit receiver reopen, interruption after native Source write/before receipt,
quarantine without sensor replay, new observation after recovery, actual PE
process restart, original-scope HOLD, and separate successor enrollment.
The write/receipt interruption is a deliberate exception followed by database
reopen; it is not presented as a receiver-process SIGKILL. The PE restart is a
real process SIGKILL. All task-owned children are stopped after the run.

## Scope and remaining work

- **Qualified:** the indexed native, same-host, synthetic, exclusive-PE fixture
  and the representative PCC Source/TTL/restart/PE-to-RE workflow on all voters.
- **Not qualified:** a shared PE, remote clock domains, production ownership
  fencing, RE-process/host/power-loss recovery, every asset point's complete
  operating behavior, the full energy corpus or AC01–AC43 completion.
- Native TTL begins at sensor ingress. MQTT envelope expiry uses collector
  receipt time. They remain separate leases; this result does not establish a
  hard end-to-end physical-age limit. The lane uses the pinned 5,000 ms native
  TTL and an explicit 100 ms same-host clock uncertainty, with a wall/monotonic
  consistency check. This is not a remote time-synchronization qualification.
- This lane supplies validated synthetic messages at the receiver boundary.
  It is **not** a new broker-wire, physical BACnet or radio test. Historical
  Mosquitto/ChirpStack wire evidence remains separate. Remaining Mosquitto,
  deployed retirement, compiled-binary review and production work remain OPEN.
- A caller must enforce exclusive ownership and quiescence independently. The
  boolean API assertions and inventory checks do not create an ownership lock
  against unrelated authenticated writers. Shared-PE reset is prohibited.
- Independent certification, operational authorization and domain admission are
  not granted. No electricity carbon-intensity or physical-performance claim
  follows from these synthetic observations.

The native-only lane has a 1 GiB free-space floor for a tiny corpus and bounded
observations. The first attempt retained its 4 GiB refusal before this separate
floor was selected; existing Docker/MQTT fixture floors are unchanged. No global
installation, trust store, foreign universe or historical evidence was changed.

## Reproduction

Build/pin all five source checkouts with the existing CI build contract. Supply
those paths explicitly; the runner refuses stale artifacts and never installs a
toolchain or downloads a model. From this CI checkout:

```bash
ei_workspace=/absolute/path/to/workspace
ei_builds=/absolute/path/to/pinned-built-checkouts
ei_native_parent=$(mktemp -d)
RE_FREE_PORTS=true python3 scripts/test-energy-native-source.py \
  --output "$ei_native_parent/run" \
  --machines "$ei_workspace/RealityEngine_Machines" \
  --cpp "$ei_builds/RealityEngine_CPP" \
  --lsp "$ei_builds/RealityEngine_LSP" \
  --scala "$ei_builds/RealityEngine_Scala" \
  --rust "$ei_builds/RealityEngine_Rust" \
  --go "$ei_builds/RealityEngine_GO"
python3 scripts/tests/test-mqtt-receiver-reconciliation.py \
  --machines "$ei_workspace/RealityEngine_Machines"
python3 scripts/tests/test-energy-native-source-lane.py
```

The new hosted workflow exercises policy and matrix-completeness guards; it does
not claim to rebuild or execute five native runtimes. Exact native results,
source pins, artifact hashes and public raw observations are published with this
handoff. Private PKI, SQLite databases and runtime logs remain in the protected
task directory and are not distributed as repository evidence. Historical attempts
are indexed separately, including preflight and harness failures. No assertion is
made that unknown worktrees or off-host deployments were audited.
