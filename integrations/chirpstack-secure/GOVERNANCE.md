V0.0.4 extension: [native operational-retirement publication](PUBLICATION.md) adds separate signed publication, native outbox delivery and local readback confirmation. Earlier pending-publication/audit-HOLD-only statements below describe their original stage; the original HTTP INTENT is never relabeled as completion.

V0.0.4 follow-up: [production validator binding and original-service operational reconciliation](OPERATIONS.md). The new bridge has separate GitHub authorization and local service retirement; audit disposition remains unchanged until explicit publication.

# Governed operation IDs and accountable audit reconciliation — V0.0.4

Normal service startup requires `EI_CHIRPSTACK_GOVERNED_BINDING=required` as well as the durable outbox profile. Historical transport-only qualification can omit this profile; it is not a production authorization path. An explicit, pinned policy file appoints the registration authority and audit reviewer. No production principal/key is appointed automatically by this code.

Set `EI_CHIRPSTACK_GOVERNANCE_POLICY` to a read-only policy and `EI_CHIRPSTACK_GOVERNANCE_POLICY_SHA256` to its exact file hash. Policy version 1 binds the audit namespace and two role records (`principal`, `keySHA256`, `publicKeyFile`). Role principals and decoded public SPKI keys must differ. This is technical role/key separation, not proof of human independence or engineering competence. The test harness generates separate fixture keys; private keys stay outside every candidate/container mount.

## Original identity joins

The read-only exporter in `scripts/lib/energy_governed_audit.py` uses the existing Machines `CommandIntentStore` contract. It requires a PENDING original reservation and verifies the original command hash. It does not acknowledge, clear or rewrite that reservation.

| Binding | Existing source |
| --- | --- |
| `operationId` | Original `command.id` |
| `writerScopeSHA256` | Original intent store's writer scope |
| `commandSHA256` | Hash of the exact original encoded plant/command envelope |
| `commandEnvelopeCanonical` | Original bytes, preserving numeric formatting rather than rehashing a translated command |
| `actionId` | Operating-service action contract |
| `plantBindingSHA256`, `expectedStateSHA256` | Original command/plant/state join |
| `sourceId`, `authorityId`, `enrollmentId` | Explicit external governance identities attested by the registration authority |
| API route and client certificate | Exact service/method and assigned mTLS client fingerprint |

The authority signs an `EI_GOVERNED_AUDIT_BINDING` with `bindingPurpose=AUDIT_CORRELATION_ONLY` and `operationalAuthorizationIssued=false`. The native `energy-governance-import --file ...` command verifies the signature, pinned key/policy, namespace, identity, expiry and original command joins. It preserves the signed envelope and public verifier-key provenance. This registers audit correlation, not command execution authority; existing application authorization still applies.

A caller supplies `x-ei-governed-operation-id`. The server admits it only when the registered binding matches the assigned client, namespace, route and validity window. Receipt creation, operation reservation and the INTENT audit event commit in one PostgreSQL transaction. A consumed operation ID is never reset or reused, including after reconciliation. `GET /energy/audit/operations/{id}` lets the assigned client recover the receipt ID after a lost response. Arbitrary caller labels are not trusted registrations.

## Reconciliation protocol

1. The authority imports `EI_GOVERNED_RECONCILIATION_EVIDENCE` for the exact receipt, operation and registration hash. It attests ended ownership, revocation, source retirement and pinned source/authority/readback evidence digests. Evidence is appended to history; a newer attestation changes the current evidence hash and makes older proposals stale.
2. `POST /energy/audit/receipts/{id}/assessment` captures a bounded, expiring proposal for the exact unresolved INTENT and current evidence. It does not change the command, emit an ACK or authorize action.
3. A separately appointed reviewer signs `EI_AUDIT_RECONCILIATION_DECISION`, binding the exact proposal hash and receipt, with rationale, competence, conflicts, decision ID and validity window. Only `RECORD_HOLD_WITHOUT_REPLAY` is supported.
4. `POST /energy/audit/receipts/{id}/reconcile` verifies that decision and current evidence under a PostgreSQL transaction. The decision receipt and RECONCILIATION outbox event commit atomically. Exact duplicate approvals return the same committed receipt; conflicts refuse. A precommit crash writes neither; a postcommit lost response leaves both inspectable. Expired approvals do not authorize new mutation.

For audit-HOLD-only receipts the result is **AUDIT_REVIEWED_OPERATION_HELD**. The original receipt remains INTENT, and `requiresOperationalReconciliation` remains true until separate qualified nominal operational retirement publication. That publication preserves original HTTP completion unknown and never creates an ACK. The API reports that the audit review is recorded, while operation outcome remains unknown and control remains DENY. No command retry, ACK fabrication, permission restoration or Source activation occurs.

## Integration boundary and remaining qualification

Source/authority/readback evidence is an authority-signed external attestation. This native audit component does not independently reobserve plant/native Source state, replace the existing R06 original-owner/store checks, or retire an operating-service scope. Qualified fixture statements are synthetic and do not constitute an organizational reviewer decision, engineering approval or certification. Production evidence exporters and role/key appointments require their own accountable binding; existing V0.0.3 records are unchanged.

Verifier keys and original envelopes are archived with authority/reviewer records. Historical disposition lookup is not a live authorization check. Owner-controlled policy/database rollback, independent time certification, live underlying-operation reconciliation, full administrative authorization, host-loss recovery and production security certification remain outside this bounded qualification.

Mosquitto findings remain OPEN. V0.0.3 remains closed; all implementation, tests and remaining work belong to V0.0.4.
