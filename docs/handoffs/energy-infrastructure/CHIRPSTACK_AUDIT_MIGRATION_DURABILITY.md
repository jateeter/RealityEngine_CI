# V0.0.4 audit, migrations and durability qualification

Status: execution pending; see the current native workflow run and the retained initial migration failure. Do not treat this plan as a pass.

The maintained candidate now connects the existing upstream API-request stream writer through native verified TLS 1.3 with client credentials, hostname/CA/CRL verification and Redis ACL authentication. Credential bytes remain in private test files. Cluster and Sentinel configurations, plaintext URLs and insecure URL options are refused; there is no automatic connection retry. This first integration uses a direct multiplexed connection per operation rather than asserting qualification of a production pool.

## Execution boundary

- Compare the database migration ledger with every migration in the pinned upstream source. Explicitly provision required `pg_trgm` as the fixture administrator; run application migrations as the non-superuser database-owner role. A denied-schema migration must return an actual failure. Disable the upstream seed admin before exposing the fixture API.
- Execute the real API handlers and read back their actual protobuf request audit entries through a separate hostname-verifying Redis TLS/RESP client. The fixture ACL restricts keys to its random audit prefix. This is not a complete production least-privilege or role-authorization qualification.
- Use task-owned disk directories for PostgreSQL data/config and Redis append-only storage. Confirm committed data/audit records before SIGKILL. Verify Redis stream IDs and values unchanged after restart; observe an open PostgreSQL transaction before crashing it, then verify its uncommitted insert is absent while its committed marker, migration ledger and extension remain.
- Restart the candidate's storage/API mode, reenter the real migrations, then verify a new API request appends a new audit record. Radio, MQTT, full network-server orchestration and actuation remain held.

## Limits that must accompany the result

The upstream API logger is asynchronous and best effort. A successful API response is not a Redis commit receipt. Confirmed-entry crash recovery does not qualify crash-before-enqueue, audit outages or exactly-once audit delivery. A durable outbox/receipt design and explicit fault qualification would be needed for that stronger guarantee; no cross-database atomic transaction is inferred.

SIGKILL/container restart on one hosted filesystem does not establish power-loss, host-loss, replicated failover, backup/restore, long-term retention or deployment durability. Automatic AOF rewrite/background-save behavior is not qualified. Host sysctl settings are not changed. Redis server-side client-certificate revocation and certificate rotation require separate evidence; API/PostgreSQL CRL checks do not imply Redis equivalence.

No candidate vulnerability clearance, production certification, domain admission or general acceptance-case pass follows from these component tests. Mosquitto's 16 package findings (7 HIGH) remain OPEN. V0.0.3 remains closed; all work and remaining conditions are V0.0.4.
