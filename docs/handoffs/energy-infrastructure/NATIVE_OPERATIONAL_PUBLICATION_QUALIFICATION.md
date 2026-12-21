Current V0.0.4 disposition: [Mosquitto Dockerfile DS-0002 resolved for the new non-root candidate](MOSQUITTO_DS0002_CLOSEOUT.md). Default UID/GID1883, live TLS broker UID1001, scanner negative controls and fresh MQTT28/ChirpStack17 passed; repository Dockerfile scanning is now green. Other Mosquitto findings remain OPEN; historical evidence is unchanged and V0.0.3 remains closed. Earlier open-DS-0002 statements below are historical.

Current V0.0.4 blocker disposition: [ChirpStack DS-0002 and historical MQTT provenance resolved](DS0002_MQTT_PROVENANCE_CLOSEOUT.md). Default/effective non-root identity, targeted scanner negative control, preserved historical sources, fresh MQTT tests and the shared script gate passed. Mosquitto findings remain OPEN; V0.0.3 remains closed. Earlier blocker statements below are historical.

# V0.0.4 native operational-retirement publication qualification

[Actual hosted ARM64 run](https://github.com/jateeter/RealityEngine_CI/actions/runs/50666646223) passed **66 checks**, including **47 publication-specific checks**, at `a488b10d7045a83e944d000bccd34b95a0ad531e`. The same candidate passed transport34, storage53, outbox44 and governance57 regressions. These suites overlap and are not additional domain acceptance cases. The [machine-readable evidence](native-publication-review.json) preserves every result, source/lock/binary hashes, signed public archive and final native receipts. [Failed attempts and the earlier narrower pass](native-publication-attempts.json) remain retained.

## What was implemented and exercised

The source-pinned operational CLI prepares a durable publication from the original retired service receipt, freezes an externally authority-signed envelope and delivers it over the authenticated audit integration. Native signature/policy verification joins the exact original audit receipt, operation, binding, nominal outcome and appointed reviewer witness. PostgreSQL commits the immutable publication and OPERATIONAL_RETIREMENT outbox event together. Independent native readback is required before a separate local transaction records NATIVE_COMMIT_CONFIRMED.

| Actual original service origin | Native published outcome |
| --- | --- |
| Pending intent, no local command commit | ABORTED_NO_LOCAL_COMMIT |
| Local completion, ACK absent | COMMITTED_ACK_MISSING_RETAINED |
| Existing intent ACK, service pending | COMMITTED_ACK_PRESERVED |
| Existing service acknowledgment | COMMITTED_ACK_PRESERVED |

Each origin used its actual existing original service/intent/plant/utility/authority stores and nominal evidence checks, its own audit namespace, a real authority signature and the real native API/PostgreSQL/Redis publication path. Each final receipt retained HTTP **INTENT**, completion **unknown**, native retirement published and Redis delivery confirmed. Only the bounded nominal operational-reconciliation flag became false. No RESPONSE_HEADERS, command ACK, replay, Source activation, permission restoration or new operating scope was fabricated. Original external stores stayed byte-identical.

Native precommit SIGKILL left neither publication nor event; postcommit SIGKILL retained both. Local confirmation crashes preserved pending status before commit and the same confirmed receipt after commit. Redis outage did not prevent the native PostgreSQL commit and was reported as pending delivery; restart/drain delivered the exact event. Concurrent duplicates returned the same result/event, and conflicting publication refused. Signature/binding/receipt/operation/expiry substitutions, false ACK/replay/authority/admission claims and an unappointed review account were refused.

The archived authority signature, original operational-receipt bytes/hash and native result hash were independently reverified after artifact download. Signing-private keys were never mounted in the candidate or published; only synthetic fixture public provenance is retained.

## Scope and remaining work

The old pending-publication gap is resolved for the **pinned nominal receipt publication path**. The original retirement receipt remains immutable, including its historical PENDING_EXPLICIT_EXPORT snapshot; a separate durable publication record describes current delivery. This is coordinated local SQLite/PostgreSQL transactions with readback, not distributed atomic transaction processing.

Prior GitHub approval responses and native Source histories remain explicit fixtures. Native audit trusts its pinned authority's attestation of original durable receipt readback; it does not independently reobserve native Source/plant state or contact GitHub. This does not establish distinct-human review, physical performance, generalized external recovery, production security certification or domain admission.

The owner-selected production non-author validator remains johnt-opencommons (370036696). Actual production endpoint/CA/server/client identity bindings and a fresh operation-specific retirement review remain required; the production template stays disabled. Native policy must explicitly appoint its operational reviewer. See the [maintained protocol and CLI contract](../../../../integrations/chirpstack-secure/PUBLICATION.md).

The broader PR retains scanner/provenance blockers (existing ChirpStack candidate Dockerfile DS-0002 and historical MQTT packet/current-runner SHA mismatch); this component pass does not waive them or authorize merging.

**Mosquitto findings remain OPEN. V0.0.3/CI #1087 remains CLOSED. All new work and remaining production integration belong to V0.0.4.**
