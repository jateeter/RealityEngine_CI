[V0.0.4 image/provenance blockers resolved with non-root runtime and preserved history](../../docs/handoffs/energy-infrastructure/DS0002_MQTT_PROVENANCE_CLOSEOUT.md). Mosquitto findings remain open; production binding stays disabled and V0.0.3 closed.

[Qualified V0.0.4 native publication: 66 checks, four nominal origins](../../docs/handoffs/energy-infrastructure/NATIVE_OPERATIONAL_PUBLICATION_QUALIFICATION.md). Production binding remains disabled; Mosquitto findings remain open and V0.0.3 closed.

V0.0.4 extension: [native operational-retirement publication](PUBLICATION.md) adds separate signed publication, native outbox delivery and local readback confirmation. Earlier pending-publication/audit-HOLD-only statements below describe their original stage; the original HTTP INTENT is never relabeled as completion.

[V0.0.4 operational bridge and owner-selected non-author validator](OPERATIONS.md); deployment template remains disabled pending exact runtime bindings and fresh approval.

V0.0.4: [governed audit trust and API contract](GOVERNANCE.md); [57-check qualification and limits](../../docs/handoffs/energy-infrastructure/GOVERNED_AUDIT_RECONCILIATION_QUALIFICATION.md). Underlying operations remain held; Mosquitto findings remain open and V0.0.3 closed.

Current V0.0.4 audit integration: [durable outbox/receipt contract](OUTBOX.md), [44-check qualification evidence](../../docs/handoffs/energy-infrastructure/CHIRPSTACK_AUDIT_OUTBOX_QUALIFICATION.md). Normal API startup requires the outbox profile; the older transport-only and asynchronous audit scopes below remain historical/isolated qualification modes.

# Native ChirpStack secure transport candidate — V0.0.4

This integration patches upstream commit `fbdd5bf76b67807670a0240b11bffc7034ac09d5` (annotated tag v4.20.2) rather than inserting plaintext proxy hops. `apply.py` refuses drift in the API and PostgreSQL connector source. The upstream license and workspace dependencies are retained. It adds one direct dependency on the already locked tokio-rustls 0.26.6; `cargo --locked` must accept the resulting dependency graph. It is a project-maintained integration candidate, not an upstream-supported build.

The normal API entry point and the qualification entry point use the same native TLS listener and real API service handlers. The PostgreSQL qualification uses the patched production `pg_establish_connection`, connection pool and Diesel query path. The qualification command deliberately excludes unrelated application initialization: it does not run migrations, Redis, MQTT, gateway/radio backends or application orchestration. No web UI is built or delivered by this candidate.

## Native controls

- API and PostgreSQL: rustls TLS 1.3 only, allowed AEAD suites and X25519/secp384r1 profile fallback groups. This is established-library integration, not a new cryptographic implementation. Hybrid key exchange and exact full signature-list parity are not claimed by this candidate.
- API: mandatory CA, certificate/key, CRL, assigned client-certificate SHA256, and a non-default secret of at least 32 characters. A valid but unassigned CA-issued client is refused before reaching handlers. Existing application bearer authorization remains in force; mTLS is not an application permission grant. Certificate-pin changes require configuration update and process restart.
- PostgreSQL: mandatory CA, client certificate/key and server-certificate CRL; hostname verification remains enabled. Only `sslmode=require` is admitted by the patched connector, with rustls providing verification. `disable` and `prefer` are rejected rather than allowed to downgrade.
- All trust and identities in qualification are task-owned. No installation CA or signing authority is changed. Never place credential bytes in repository configuration or artifacts.

## Credential-path contract

| Environment variable | Meaning |
| --- | --- |
| `EI_CHIRPSTACK_API_CA` | Client issuer trust bundle |
| `EI_CHIRPSTACK_API_CERT` / `EI_CHIRPSTACK_API_KEY` | API server certificate chain and private key |
| `EI_CHIRPSTACK_API_CRL` | Trusted issuer's current client-certificate revocation list |
| `EI_CHIRPSTACK_API_CLIENT_SHA256` | Exact assigned client leaf DER SHA256, 64 hexadecimal characters |
| `EI_CHIRPSTACK_PG_CERT` / `EI_CHIRPSTACK_PG_KEY` | PostgreSQL client certificate chain and key |
| `EI_CHIRPSTACK_PG_CRL` | Trusted issuer's current database server-certificate revocation list |

The existing `postgresql.ca_cert` must name the trusted database issuer bundle. The existing `postgresql.dsn` must use the expected server hostname and `sslmode=require`. Hostname checks are not disabled. Secret values must be generated and managed outside source. Qualification generates its own short-lived test identities; it does not bind production endpoints or assign human/specialist organizational roles.

## Qualification and release boundaries

`.github/workflows/energy-chirpstack-native.yml` records the pinned upstream source, Rust 1.94.1 toolchain, lockfile, binary hash, candidate image ID, compile log and exact runtime outcomes. The candidate uses a pinned Python runtime image to host the native binary, not a shared service installation. Runtime containers have no published ports, use the fixture's internal Docker network, bounded memory/CPU and read-only filesystems. Only ownership-labeled task resources are removed. Reports exclude private keys, CA state and the configuration containing the test API secret.

A build is not qualification. A passing narrow transport run is not complete application compatibility, production security certification or domain admission. Before promotion, separately qualify application migrations/extensions, durable data/recovery, API administrative authorization, certificate rotation/reload, concurrent-handshake availability, Redis, the MQTT connector, complete event flow, signature-profile coverage and candidate vulnerability inventory. A later build is a new candidate and must be requalified by exact identity.

Mosquitto's remaining package findings remain OPEN. V0.0.3 remains closed; all changes and remaining work belong to V0.0.4.

## Storage/audit qualification extension

The `energy-transport-check --application` mode runs the actual `storage::setup` path (PostgreSQL migrations plus Redis initialization) before starting the existing secure API handlers. Combining `--application --database` runs migrations and Redis startup checks followed by the connector probe, without starting the API. The migration runner now propagates its worker's migration errors rather than discarding the inner result. Required database extensions remain explicit operator prerequisites, not a reason to run the application as a superuser.

Native Redis uses the same strict rustls profile as the PostgreSQL client. Configure exactly one `rediss://HOST:PORT/0` endpoint; cluster/Sentinel, query/fragment options and embedded credentials are refused. Provide `EI_CHIRPSTACK_REDIS_CA`, `_CERT`, `_KEY`, `_CRL`, and `_PASSWORD_FILE` (full prefix on every variable). Username `app` and the private credential file authenticate the bounded integration. The fixture uses a random prefix-specific ACL. No password is passed in command arguments or retained artifacts.

[Audit/migration/durability scope](../../docs/handoffs/energy-infrastructure/CHIRPSTACK_AUDIT_MIGRATION_DURABILITY.md) records what the new suite measures and what remains unqualified. The original transport-only command still omits Redis; its historical audit-sink errors are not erased or treated as production readiness.
