V0.0.4 extension: [native operational-retirement publication](PUBLICATION.md) adds separate signed publication, native outbox delivery and local readback confirmation. Earlier pending-publication/audit-HOLD-only statements below describe their original stage; the original HTTP INTENT is never relabeled as completion.

# Production validator binding and operational reconciliation — V0.0.4

The owner selected the existing non-author validator used by ai-governance-regime and threat-dynamics. Live GitHub inspection identified `johnt-opencommons` (stable numeric account ID **370036696**), with exact-head APPROVED reviews 6382063210 on [Machines #573](https://github.com/jateeter/RealityEngine_Machines/pull/573) and 6404564647 on [Machines #575](https://github.com/jateeter/RealityEngine_Machines/pull/575). Their PR author was `jateeter`. This is a distinct authenticated account, not evidence of a distinct human or professional competence. Earlier CI #1079/#1080 have no reviews and are not the appointment evidence.

The disabled [identity policy](operational-identity-policy.DISABLED.json) retains that account and provenance. It cannot execute. No PEM signing identity is invented from a GitHub account, no token is copied, and no account switch or approval submission is performed. Native audit authority/reviewer signature policies remain separate.

## Operational bridge

`scripts/energy-operational-reconciliation.py` exposes `source-lock`, `prepare`, `apply`, and `inspect`. It imports the existing Machines nominal reconciler only after verifying an explicit source-file lock and its operator-pinned SHA-256. Frozen V0.0.3 files are untouched. All new implementation and evidence belong to V0.0.4.

An enabled, expiring owner-pinned policy must name the deployment, exact audit scope, original Source/authority/enrollment/writer/plant identities, client certificate and API service/method. Wildcards, empty appointments, identity changes and arbitrary operation labels refuse. The original command bytes and digest are checked against the original intent store.

The bridge retrieves the consumed operation-to-receipt binding from the native audit API using TLS 1.3, CA/hostname verification, an exact server certificate pin and the assigned client certificate. Private TLS keys stay in the existing secrets home. It follows no redirects and never retries an operation. A caller-provided receipt UUID alone cannot authorize the CLI.

Preparation holds the existing original-store read transactions and runs `_snapshot_nominal`: same-boot ended original owner/workers, durable authority revocation, source implementation pins, exact service/intent/utility/plant joins, plant reconstruction and ACK consistency. The proposal contains evidence hashes, original operation/audit receipt, deployment-policy hash and an exact GitHub PR head. It expires within ten minutes.

The appointed reviewer must issue a **new** APPROVED review on that exact candidate head and include this complete line, replacing the placeholder with the printed hash:

```
EI-OPERATIONAL-RECONCILIATION-SHA256: <proposal SHA-256>
```

The gate authenticates read-only GitHub API responses using the existing `gh` credential resolver against `github.com`. It requires the appointed numeric ID and login, excludes the PR author by numeric ID, refuses active changes requests, dismissed/stale approvals, changed/draft candidates, failed/pending/skipped checks and missing required checks. Prior domain approvals never count as approval of a new operation. The proposal and exact evidence must be available to the reviewer before approval.

Application captures the fresh forge witness, reopens the original service transaction, rechecks original evidence under retained read locks and compares the exact proposed facts. It atomically commits **original service RETIRED + reconciliation receipt + local publication outbox**. It does not invent an ACK, replay commands, alter plant/intent/utility state, restore authority, activate Sources or authorize a new operating scope. Outcomes distinguish no local commit, committed completion with ACK still missing, and existing ACK preserved. Duplicate inspection recovers the original receipt; conflicting decisions refuse. Source/authority/time/host and owner-controlled rollback limits remain those of the existing pinned nominal adapter.

This is a local service transaction with independently checked other stores, not a distributed transaction with GitHub or PostgreSQL. Forge review is a bounded captured authorization witness, not an atomic lease on GitHub review state. The original operational receipt retains its historical **PENDING_EXPLICIT_EXPORT** snapshot. The separate publication record tracks current delivery. The qualified native publication path now records nominal retirement and clears only its bounded operational-reconciliation flag; the original HTTP INTENT/completion-unknown state is retained. Lost responses recover via `inspect` without command replay.

## Supported boundary and deployment prerequisites

The implemented operational adapter supports only `PINNED_AC01_FIRST_WINDOW_LOCAL_SIMULATION`. It performs real durable service retirement beyond audit HOLD, while its original native Source history and plant remain the established nominal simulation. Production *identity binding* does not qualify deployed hardware, later-step recovery, arbitrary BACnet/LoRaWAN actuation or an external authority adapter. Unsupported profiles refuse.

A live deployment still needs its actual audit origin/CA/server pin/client key and exact permitted identities, a pinned enabled policy, original request/checkpoint/backend source lock, an actual unresolved receipt and a fresh operation-specific review. No current deployment has been appointed by the disabled template. Generalized external operational adapters and actual production binding remain open; the bounded native publication path is now qualified. No human approval, certification or domain admission is generated by tests.

## Reproducible qualification

`scripts/test-energy-operational-reconciliation.py --machines <source> --run-dir <fresh-directory>` runs actual loopback mTLS, original SQLite transactions, plant reconstruction, authority/process checks, immutable external-store checks and process-exit crash windows. GitHub reviews are injected synthetic REST snapshots; they are never represented as real approvals. Native Source histories use the existing nominal fixture. The hosted workflow uses the pinned Machines commit and lock-pinned, lifecycle-disabled task-local dependencies; artifacts include checks, source hashes and boundaries without private keys.

The first TLS attempts correctly refused incomplete fixture certificates (missing authority-key identifier, then CA key usage). The fixture extensions were repaired; strict chain/hostname verification was retained. These attempts did not qualify a live deployment.

Mosquitto findings remain **OPEN**; V0.0.3 remains **CLOSED**. All work and outstanding deployment tasks remain V0.0.4.
