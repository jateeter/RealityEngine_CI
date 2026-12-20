Current V0.0.4 result: [native operational publication passed 66 checks across all four nominal origins](NATIVE_OPERATIONAL_PUBLICATION_QUALIFICATION.md). Native commit/readback and Redis delivery are qualified within that bounded path. Original HTTP completion remains unknown; no ACK/replay/authority restoration occurs. Production binding remains disabled; Mosquitto findings remain OPEN and V0.0.3 closed. Earlier stage limitations below retain their historical scope.

# V0.0.4 governed audit identity and reconciliation qualification

[Hosted qualification](https://github.com/jateeter/RealityEngine_CI/actions/runs/50657259159) passed all **57 checks** on commit `e85cb984b0b04e6882791eac38ff3ffa60c0576b`. This comprises 50 governance checks and seven setup/cleanup checks. The same candidate passed transport (34), storage/migrations (53), and outbox (44) regressions. These overlapping component suites are not general domain acceptance cases.

## Implemented and observed

Authority-signed registration binds an original CommandIntentStore command digest and governed operation ID to the exact API route, client certificate and identities. A caller label alone grants nothing. Registration, consumed-ID reservation and audit INTENT are transactionally joined; lost-response lookup recovers the receipt without replay. The fixture confirms original external intent-store bytes remain unchanged and PENDING.

Separate signed evidence and reviewer decisions bind the exact receipt and proposal. Tests refuse identity, route, digest and signature substitutions, expired envelopes, reused operations and stale evidence proposals. SIGKILL before commit rolls back; after commit the same durable result is recovered. Concurrent duplicate review yields one result and event. Two persisted signed reviewer archives and three signed registration archives are retained; persisted signatures and hashes are independently verified by the harness.

The resulting disposition is **AUDIT_REVIEWED_OPERATION_HELD**. Original receipts remain INTENT and require operational reconciliation. Control remains DENY: no command replay, fabricated ACK, Source activation, restored permission or inferred business completion.

## Scope and remaining work

Authority and reviewer keys and principals are separate synthetic fixture identities. Private signing keys were never mounted into the candidate or published. Technical role separation does not establish human independence, reviewer appointment or organizational certification. External evidence is authority-signed attestation, not independent native Source/plant reobservation. This audit decision does not retire the underlying business operation or replace the existing operating-service reconciliation checks.

Production authority/reviewer appointment, live evidence exporters, complete operational reconciliation, host-loss/time/rollback guarantees and admission remain separate work. The candidate is a hosted local content-addressed build, not a published/deployed image. Prior failed attempts remain in `chirpstack-governance-attempts.json`.

[Machine-readable evidence](chirpstack-governed-reconciliation-review.json) records the executed source hashes, pinned Machines commit, candidate identity, checks and signed public archives. [Integration contract](../../../../integrations/chirpstack-secure/GOVERNANCE.md) describes configuration and trust boundaries.

**All work remains V0.0.4. Mosquitto findings remain OPEN; V0.0.3 remains CLOSED. No domain admission is granted.**
