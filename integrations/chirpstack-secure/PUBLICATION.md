[Qualified V0.0.4 native publication: 66 checks, four nominal origins](../../docs/handoffs/energy-infrastructure/NATIVE_OPERATIONAL_PUBLICATION_QUALIFICATION.md). Production binding remains disabled; Mosquitto findings remain open and V0.0.3 closed.

# Native operational-retirement publication — V0.0.4

This extension publishes the **existing original operational retirement receipt**, not a rewritten completion claim. The operational service, original intent, plant, utility and authority state are not mutated during publication. No command retry, ACK fabrication, Source activation, authority restoration, certification or domain admission is authorized.

## Trust and deployment

The native governance policy retains its pinned authority/reviewer public keys and adds an explicit operational-review identity:

```json
{"operationalReviewer":{"provider":"github","login":"johnt-opencommons","accountId":370036696}}
```

The owner selected that non-author validator from ai-governance-regime and threat-dynamics. Update the owner-controlled policy file and its `EI_CHIRPSTACK_GOVERNANCE_POLICY_SHA256` pin together for the selected deployment. Existing policy without this explicit account refuses operational publication. No signing identity is derived from a GitHub account. The production endpoint/PKI/exact deployment identity template remains disabled until its actual bindings are supplied.

The **existing native authority** signs a fresh `EI_OPERATIONAL_RETIREMENT_PUBLICATION`, attesting readback of the original durable service/outbox receipt. Signing remains external to the publisher and agents. The publisher only verifies a pinned public key. Native policy signature verification is still required even for the assigned mTLS client. The reviewer witness belongs to the already committed original retirement; publication does not invent a new reviewer decision or reuse prior domain approvals as approval of this operation.

The native trust boundary is an authority attestation of that original readback. Native audit does not independently inspect the external SQLite database, reobserve Sources or contact GitHub. It verifies exact receipt bytes/hash, operation and original binding, nominal profile/outcome, non-author review account/head/proposal witness and all no-mutation/no-authority flags. The original receipt and witness are archived with the authority envelope and public-key provenance.

## Durable publication protocol

1. `prepare-publication` uses the source-pinned original operational backend, validates its service/history/receipt/outbox readback and durably freezes the unsigned publication body in the original service SQLite database. The publication ID is deterministic from the original receipt digest. Preparation is idempotent; it never regenerates a different attempt or renews an expired authorization silently.
2. The authority signs the **canonical JSON body bytes** with SHA-384 using its existing signing process. The JSON envelope has exactly `body` and `signatureBase64`. The CLI output file has a trailing newline; parse and canonicalize the body before signing, rather than signing that newline. Canonicalization uses UTF-8, sorted keys, compact separators, `ensure_ascii=False`, and rejects nonfinite numbers. Do not replace the original `operationalReceiptCanonical` string or rehash a translated receipt.
3. `publish` verifies the pinned public key/signature, checks the exact durable preparation and freezes the signed envelope. It first retrieves the native audit receipt over pinned TLS 1.3 mTLS. This recovers a prior committed publication without resending it, including a response lost before local confirmation.
4. If absent, it posts the signed envelope to `POST /energy/audit/receipts/{id}/operational-publication`. Native PostgreSQL atomically commits `ei_operational_publications` plus the `OPERATIONAL_RETIREMENT` outbox event. The original HTTP receipt remains **INTENT**, with completion explicitly unknown. A matching nominal retirement sets `requiresOperationalReconciliation=false` for that bounded scope; it does not manufacture RESPONSE_HEADERS or an action ACK.
5. The publisher independently retrieves `GET /energy/audit/receipts/{id}` and verifies publication ID, original operation/binding, original receipt hash, authority key, outcome, proposal and no-authority flags. Only then does a separate local SQLite transaction record **NATIVE_COMMIT_CONFIRMED**.
6. Existing native outbox dispatch delivers the event to Redis with deterministic event identity and payload-conflict checks. Local native-commit confirmation does not claim current Redis liveness. The native readback reports `PENDING` or confirmed `DELIVERED` separately.

These are coordinated local transactions, **not a cross-database atomic transaction**. Before native commit, neither native publication nor its event survives a process crash. After native commit, both survive even if the response is lost. Before local confirmation commit, local status stays pending and a later explicit invocation recovers through native readback. Duplicate matching publication returns the original result and creates no new event; conflicting publication/body/receipt refuses.

## CLI entry points

The maintained `scripts/energy-operational-reconciliation.py` retains `source-lock`, `prepare`, `apply`, and `inspect`, and adds:

- `prepare-publication --signer-principal <native authority principal>`: output the original durably frozen body.
- `publish --signed-envelope <file> --authority-public-key <PEM> --authority-public-key-sha256 <SHA256>`: explicit delivery and independent readback confirmation.
- `inspect-publication`: read the local durable publication state.

Each uses the same explicit Machines path, pinned backend source lock, pinned enabled deployment policy, original request/checkpoint, exact original binding and fresh output-file arguments as the operational CLI. Private signing keys are not CLI inputs. TLS client keys remain owner-private in the existing secrets home; no trust store is changed. A pending request, outage, mismatch or expired first delivery leaves the attempt intact and blocked; it does not create a new operation or grant.

## Qualification scope

The dedicated native fixture starts the actual maintained candidate, PostgreSQL and Redis over isolated authenticated channels, creates and retires an original nominal operating service through existing store/process/revocation checks, signs its actual receipt with a separate fixture authority and publishes it through the real native API. It checks refusal cases, native pre/postcommit SIGKILL, local confirmation crashes, Redis outage/recovery, concurrent duplicate delivery, immutable external stores and independently verified archived signatures/hashes.

Prior GitHub approval responses and native Source histories are explicit synthetic fixtures. Authority keys are task-owned fixture keys; they are not production role appointments. The protocol qualifies publication of the pinned nominal simulation receipt, not independent human review, live deployment, physical assets, generalized external recovery, host-loss/rollback immunity or full ChirpStack/LoRaWAN operation.

Actual run evidence and any failed attempts are retained in the tracked energy handoff. Mosquitto findings remain **OPEN**. V0.0.3 remains **CLOSED**. All implementation, qualification and remaining production bindings belong to V0.0.4.
