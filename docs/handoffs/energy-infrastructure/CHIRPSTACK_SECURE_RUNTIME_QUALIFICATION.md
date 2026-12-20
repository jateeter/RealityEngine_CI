Current V0.0.4 blocker disposition: [ChirpStack DS-0002 and historical MQTT provenance resolved](DS0002_MQTT_PROVENANCE_CLOSEOUT.md). Default/effective non-root identity, targeted scanner negative control, preserved historical sources, fresh MQTT tests and the shared script gate passed. Mosquitto findings remain OPEN; V0.0.3 remains closed. Earlier blocker statements below are historical.

Current V0.0.4 result: [native operational publication passed 66 checks across all four nominal origins](NATIVE_OPERATIONAL_PUBLICATION_QUALIFICATION.md). Native commit/readback and Redis delivery are qualified within that bounded path. Original HTTP completion remains unknown; no ACK/replay/authority restoration occurs. Production binding remains disabled; Mosquitto findings remain OPEN and V0.0.3 closed. Earlier stage limitations below retain their historical scope.

Current V0.0.4 status: [governed operation binding and accountable audit reconciliation passed 57 checks](GOVERNED_AUDIT_RECONCILIATION_QUALIFICATION.md). Audit review records a HOLD; underlying operations remain blocked. Mosquitto findings remain OPEN; V0.0.3 remains closed. Earlier stage descriptions below retain their historical scope.

Latest V0.0.4 result: [durable audit outbox and receipt qualification passed 44 checks](CHIRPSTACK_AUDIT_OUTBOX_QUALIFICATION.md), including crash-before-enqueue and automatic Redis-outage recovery. This closes that window for the required outbox profile within the tested process-crash scope; business-operation atomicity and host-loss recovery remain unqualified. Mosquitto findings remain OPEN; V0.0.3 remains closed. The earlier scope statements below are historical or apply to the legacy isolated fixture.

Latest V0.0.4 storage result: [Redis audit, all 31 migrations and confirmed-record crash recovery passed](CHIRPSTACK_AUDIT_MIGRATION_DURABILITY.md). Asynchronous audit-before-enqueue/outage and broader deployment durability remain unqualified. Mosquitto findings remain OPEN; V0.0.3 remains closed.

# Native integration qualification update — V0.0.4

The [native candidate implementation](../../../integrations/chirpstack-secure/README.md) is now built and narrowly qualified. [Run 50631372318](https://github.com/jateeter/RealityEngine_CI/actions/runs/50631372318), at CI commit `7449df21ccc509958eeefeb628afc8cb1be699c3`, passed all **34 component checks**: 21 native API/connector checks and 13 PostgreSQL dependency/cleanup checks. These are not general integrated domain acceptance cases.

The candidate image ID is `sha256:50e8a95577795d6b7fe51519684db5f9a952fce5feb46e61eb08d90836333ebd`; native binary SHA256 is `fb7585658a96b952d47fc33875f3b6d7317c37a4ea71c3bfaf828d68638c862f`. This is a local hosted candidate identity, not a published registry digest or deployment. [Persistent exact results and provenance](chirpstack-native-secure-review.json) retain the lockfile/source hashes, responses, refusals and cleanup observations. [Earlier attempts](chirpstack-native-build-attempts.json) remain recorded without being relabeled as passes.

Native API evidence includes a real Settings RPC over mutually authenticated TLS 1.3/AES-256-GCM, protected Profile refusal without authorization, invalid bearer-token refusal, certificate/identity/hostname refusals, TLS 1.2/plaintext refusal, missing-key fail-closed startup and continued availability after refusal cases. Both the normal API entry point and API-only qualification use the same patched transport listener and actual upstream handlers.

Native database evidence uses the actual patched PostgreSQL connector, connection pool and Diesel query path. It confirms TLS 1.3 client identity, commit/rollback/readback, and refusal of wrong/revoked/untrusted client credentials, hostname mismatch, missing key and disable/prefer downgrade modes. No unapproved plaintext integration hop was introduced.

## Remaining qualification

The initial stock-source gap assessment below remains valid for the **unmodified upstream image**. Its original transport implementation tasks are addressed for this maintained native candidate, within the bounded evidence above. They do not establish full application compatibility or a production release.

1. Qualify Redis TLS/authentication and the request-audit path. The API-only run intentionally has no Redis service; the upstream logger reports its unavailable audit sink. That error is retained and durable audit is not qualified.
2. Qualify real application migrations/extensions, least-privilege database roles, full-service startup and durable restart/recovery. The connector probe uses temporary test data, not the production schema.
3. Qualify positive administrative bearer permissions and organizational role assignments, certificate rotation/reload, concurrent-handshake availability, exact signature-profile coverage and the native candidate vulnerability inventory.
4. Resolve or accountably disposition the still-open Mosquitto package findings (16, including 7 HIGH) before release use, and qualify the actual ChirpStack MQTT/Redis integrations and end-to-end event path. No radio, join, actuation or domain-admission claim follows from these transport cases.

V0.0.3 remains closed. All implementation, evidence and remaining work belong to V0.0.4.

---

## Historical stock-source and PostgreSQL dependency baseline

# ChirpStack/PostgreSQL secure runtime qualification — V0.0.4

## Verified boundary

[Hosted ARM64 run 50625788482](https://github.com/jateeter/RealityEngine_CI/actions/runs/50625788482), at CI commit `58f5b81beefde3625ee3bd1baeba18fec6e6d483`, passed all 13 checks. The pinned PostgreSQL 17.12 runtime negotiated TLS 1.3 with the expected client certificate identity, preserved committed data and rolled back the separate uncommitted transaction. It rejected wrong client CN, wrong server hostname, revoked certificate, untrusted CA, missing client certificate, plaintext and TLS 1.2. Ownership-checked cleanup verified no fixture containers or network remained.

[Exact results and provenance](postgres-secure-runtime-review.json) persist independently of the hosted artifact's 30-day retention. The [initial failed hosted result](postgres-runtime-initial-hosted-failure.json) is retained: the server correctly rejected an untrusted CA, but the assertion expected a different diagnostic. The full fixture was rerun after correcting that oracle.

This is an isolated ephemeral database component test, not ChirpStack application compatibility, production readiness, persistence/recovery, schema migrations, extension support, vulnerability clearance or domain acceptance. No Mosquitto, Redis or ChirpStack runtime was started by this fixture. Its private CA and certificates never alter installation trust.

## Confirmed ChirpStack boundary

The annotated release tag `v4.20.2`, object `872f9e7a02c37f2fe0a30e50d9b9015e4f0382bf`, resolves to commit `fbdd5bf76b67807670a0240b11bffc7034ac09d5`. Earlier source links used the tag object as a commit; the corrected immutable links below retrieve byte-identical source, matching the earlier recorded hashes.

- [API source](https://github.com/chirpstack/chirpstack/blob/fbdd5bf76b67807670a0240b11bffc7034ac09d5/chirpstack/src/api/mod.rs): `grpc.serve(bind)` with no native TLS setup; SHA256 `252a5442f4d6ea4a7f7e721a1957c192db53cc8becea3b95d0fc869b7e41ae0e`.
- [API configuration](https://github.com/chirpstack/chirpstack/blob/fbdd5bf76b67807670a0240b11bffc7034ac09d5/chirpstack/src/config.rs): Api contains bind and secret, without TLS identity fields; SHA256 `b99defa1850d631b79d83d7b6376eba36005d574e4f66955d2601d211f25f3ce`.
- [PostgreSQL connector](https://github.com/chirpstack/chirpstack/blob/fbdd5bf76b67807670a0240b11bffc7034ac09d5/chirpstack/src/storage/postgres.rs): rustls uses root certificates followed by `with_no_client_auth()`; SHA256 `f403dca318ca1703a42486af3809b67b3c70474f59072728c7544b2c5c72778a`.

Consequently, PostgreSQL component success does not qualify the stock application connector. No plaintext/private-hop exception or non-mTLS exception is inferred. The stock server remains held.

## Remaining engineering steps

1. Provide a conforming native transport build or a reviewed bounded integration architecture. For native work, add API server identity, trusted-client CA and enforced TLS profile; add PostgreSQL client identity/key loading and server-name validation. Secrets must remain outside source/config artifacts, with fail-closed startup on missing or invalid credentials. Do not launch insecure upstream defaults.
2. Run API positive and negative identity/authorization cases against the exact candidate image. Cover missing/wrong/revoked credentials, hostname, protocol floor, unauthorized operations and independently checked responses. TLS identity is distinct from application authorization.
3. Run the actual application PostgreSQL connector against this strict database fixture. Prove server verification and client identity, migrations and required extensions, bounded database privileges, transaction/readback, failed connections and no downgrade/retry to plaintext.
4. Qualify Redis transport and application authentication separately, plus ChirpStack's MQTT client configuration against an acceptable broker candidate. Keep the 16 Mosquitto package findings (7 HIGH) open; the previous MQTT component pass does not clear them.
5. Integrate the application event path with the existing synthetic-source parser; preserve device/gateway identity, timing, epochs and duplicate rejection. Do not infer LoRaWAN radio/join qualification or agentic actuation authority.
6. Add persistent storage and restart/recovery evidence separately before claiming durability. Re-run affected V0.0.4 cases and update EI04–EI24 coverage only with actual evidence.

V0.0.3 remains closed. These results grant no new general acceptance-case pass, organizational certification or domain admission. All remaining work is V0.0.4.
