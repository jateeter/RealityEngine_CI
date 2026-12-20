Current V0.0.4 result: [native operational publication passed 66 checks across all four nominal origins](NATIVE_OPERATIONAL_PUBLICATION_QUALIFICATION.md). Native commit/readback and Redis delivery are qualified within that bounded path. Original HTTP completion remains unknown; no ACK/replay/authority restoration occurs. Production binding remains disabled; Mosquitto findings remain OPEN and V0.0.3 closed. Earlier stage limitations below retain their historical scope.

Current V0.0.4 status: [governed operation binding and accountable audit reconciliation passed 57 checks](GOVERNED_AUDIT_RECONCILIATION_QUALIFICATION.md). Audit review records a HOLD; underlying operations remain blocked. Mosquitto findings remain OPEN; V0.0.3 remains closed. Earlier stage descriptions below retain their historical scope.

# Durable audit outbox and receipt qualification — V0.0.4

[Run 50639585465](https://github.com/jateeter/RealityEngine_CI/actions/runs/50639585465), at CI commit `9f8975256b55d047bb1f833e866373c2d0552edc`, passed all **44 outbox-suite checks** (37 outbox-specific checks plus 7 setup/cleanup checks). The 34 transport and 53 storage/migration regression suites also passed, including all 31 upstream migrations. These are overlapping component suites, not new general domain acceptance passes.

The [native implementation contract](../../../integrations/chirpstack-secure/OUTBOX.md) defines the project-owned PostgreSQL outbox, receipt endpoint and deterministic Redis delivery. Normal service startup requires durable audit mode. Qualification-only fault switches are refused by normal startup. No plaintext proxy hop or live specialist/signing authority is introduced.

## Observed fault results

| Boundary | Observed result |
| --- | --- |
| Before intent commit | SIGKILL rolls back receipt and outbox event; no response receipt or orphan event |
| Intent committed, handler not invoked | Intent survives; response absent; recovery never invokes the handler |
| Handler returned, response evidence not committed | Intent remains unresolved; no fabricated outcome or successful receipt |
| Response-header evidence committed, response not released | Durable response evidence survives; client receives no fabricated acknowledgment |
| Redis unavailable | API returns a durable PostgreSQL receipt reporting PENDING; receipt lookup works without Redis |
| API restart during Redis outage | Pending evidence survives; no operation replay |
| Redis write acknowledged, PostgreSQL delivery mark absent | Redis event survives; recovery verifies the existing exact event before marking delivery |
| Concurrent dispatchers | Pending records drain without duplicate IDs or API replay |
| Normal worker, Redis outage and API restart | Delivery resumes automatically when Redis returns; no manual drain or API replay |
| Independent final join | All 12 Redis entries match committed PostgreSQL sequence IDs, receipt/phase identities, payload bytes, hashes and delivery marks |

The [persistent exact review](chirpstack-audit-outbox-review.json) includes all check dispositions, receipt observations, final non-secret protobuf payloads, source/lockfile/binary hashes and candidate identity. Candidate image ID: `sha256:ef1886ec001cabbf2d4cd9296940bc550e9f8b7e4b1227ee6269e807491cab3c`. This is an isolated hosted candidate, not a published or deployed production image. All owned fixture containers and network were removed.

Earlier passing stages remain available: [35-check initial outbox run](https://github.com/jateeter/RealityEngine_CI/actions/runs/50638482850) and [strengthened crash/byte-join run](https://github.com/jateeter/RealityEngine_CI/actions/runs/50639149193). The final run above includes the automatic-outage extension.

## Receipt meaning and remaining work

The receipt means that PostgreSQL committed response-header evidence. It is not an assertion that a business mutation succeeded or that a response stream completed. Redis delivery is a separate historical confirmation; lookup does not promise current Redis availability. INTENT-only records require accountable reconciliation and do not authorize retry or permission restoration.

The crash-before-enqueue and Redis-outage gap is addressed for the **required outbox profile** in this tested process-crash scope. Historical transport-only/legacy fixtures retain their original asynchronous logger; their results are not relabeled. The native dispatcher replays audit metadata only, never API operations.

Next, bind these receipt IDs to governed operation IDs and the accountable reconciliation workflow. Business mutation/outbox transaction coupling, client operation idempotency, replicated/host/power-loss recovery, retention/backpressure at production load, positive administrative authorization and full MQTT/radio integration remain separate. No distributed atomic transaction or organizational certification is implied.

Mosquitto findings remain OPEN. V0.0.3 remains closed; all implementation, qualification and remaining work stay V0.0.4.
