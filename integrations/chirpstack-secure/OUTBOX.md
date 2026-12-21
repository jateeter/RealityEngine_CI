V0.0.4 extension: [native operational-retirement publication](PUBLICATION.md) adds separate signed publication, native outbox delivery and local readback confirmation. Earlier pending-publication/audit-HOLD-only statements below describe their original stage; the original HTTP INTENT is never relabeled as completion.

# Durable API audit outbox and receipts — V0.0.4

The maintained candidate's normal API startup requires `EI_CHIRPSTACK_AUDIT_OUTBOX=required`. Transport-only isolated qualification can omit it; that mode is not production admission. The outbox schema is project-owned and separate from the 31 upstream migrations. It currently uses the configured verified PostgreSQL connection identity; deployment least-privilege/schema provisioning remains a separate review.

For each admitted RPC:

1. PostgreSQL commits an immutable INTENT event and an identity/namespace-bound receipt before the handler is invoked.
2. After the handler returns response headers, PostgreSQL commits a RESPONSE_HEADERS event and receipt transition before headers are released to the client.
3. The response carries `x-ei-audit-receipt` and `x-ei-audit-state: RESPONSE_HEADERS_DURABLE`. That is a durable audit-header receipt, not a claim that a business mutation succeeded, a stream completed or Redis is currently available.
4. `GET /energy/audit/receipts/{id}` on the same mTLS API returns a consistent PostgreSQL snapshot. Lookup is restricted to the configured namespace and assigned client certificate identity. Unknown/unavailable receipts are refused without inventing delivery or outcome data. Lookup is read-only and does not recursively admit another operation.

Redis outages leave durable PostgreSQL events PENDING. The dispatcher delivers only audit payloads; it never invokes API handlers. PostgreSQL advisory locks serialize event creation and dispatch within a namespace. Redis IDs are deterministic PostgreSQL sequence IDs (`sequence-0`), not event timestamps. Receipt creation time is the database transaction clock; it does not substitute for device or physical-event timing.

Delivery uses one Redis write per event. If a stream ID exists, a Lua script checks exact payload bytes, receipt/phase identity and SHA256 before accepting it as the same publication. Redis acknowledgment precedes the PostgreSQL delivered mark. A crash between these steps causes the same audit event to be checked and marked after restart, not appended under another ID. Divergent data fails closed. No auto-trimming or automatic migration of legacy timestamp-ID streams is performed; a fresh namespace or reviewed stream migration is required.

An INTENT with no response evidence remains unresolved, including a possible crash after a handler effect. Delivery of that INTENT is not completion of the operation. Reconciliation remains accountable, and no operation retry/regrant is authorized by receipt recovery. Business-transaction/outbox atomicity and client retry/idempotency are not inferred from this protocol.

The implementation bounds payloads, admits at most 10,000 receipts with unresolved/pending work per namespace, and drains at most 64 audit events per pass. Delivered-history retention/archival, production throughput, long outages/backpressure, datastore host/power loss, replication, Redis data loss after an earlier delivered mark, and full administrative authorization need separate qualification. Delivery lookup reports the committed historical marker, not a live Redis availability probe. TLS, CA/CRL, hostname and client credentials use the existing native secure transports; no plaintext hop is added.

## Qualification-only fault control

`EI_CHIRPSTACK_QUALIFICATION=isolated` permits manual dispatch and fault barriers in the API-only qualification command. Normal service startup refuses manual dispatch or configured faults. Barriers pause before intent commit, after intent commit, after handler return, after response-header commit, or after Redis publication. The test harness observes the barrier then sends SIGKILL; it does not fabricate queue contents or acknowledgments.

`energy-audit-drain` runs the same bounded dispatcher explicitly. The normal API runs it in a background loop. Repeated delivery attempts concern audit data only and never replay operational requests. No owner signing authority or live specialist binding is changed.

Mosquitto findings remain OPEN. V0.0.3 remains closed; this implementation and qualification belong only to V0.0.4.
