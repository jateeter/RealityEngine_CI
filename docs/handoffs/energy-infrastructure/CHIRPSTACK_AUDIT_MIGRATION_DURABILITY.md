Latest V0.0.4 result: [durable audit outbox and receipt qualification passed 44 checks](CHIRPSTACK_AUDIT_OUTBOX_QUALIFICATION.md), including crash-before-enqueue and automatic Redis-outage recovery. This closes that window for the required outbox profile within the tested process-crash scope; business-operation atomicity and host-loss recovery remain unqualified. Mosquitto findings remain OPEN; V0.0.3 remains closed. The earlier scope statements below are historical or apply to the legacy isolated fixture.

# V0.0.4 audit, migrations and durability qualification

Status: **PASS for the bounded confirmed-record scope**, in [run 50636563748](https://github.com/jateeter/RealityEngine_CI/actions/runs/50636563748) at commit `90191750c6533f51ef1e0b7c50d8e556fde9aff2`. All 53 application-suite checks passed, including 19 new application-storage checks and 34 reused transport/dependency/cleanup checks. The separate 34-check transport regression also passed; these totals must not be summed as unique acceptance cases.

All 31 real upstream migrations were applied and matched against the complete source inventory. The fixture explicitly provisioned `pg_trgm` 1.6, proved permission-denied migration errors propagate, and disabled the upstream seed admin. Actual API audit records were independently decoded by protobuf service/method fields, not substring matches. Confirmed stream entries retained their exact IDs and payloads after Redis SIGKILL/restart. PostgreSQL retained its committed marker, migration ledger and extension, while an independently observed uncommitted transaction rolled back. The candidate reentered migrations and appended fresh audit data after recovery; no audit-sink error occurred in this initialized fixture.

[Exact results, final non-secret audit payloads and provenance](chirpstack-audit-migration-durability-review.json) persist in the repository. The candidate image ID is `sha256:464f4b960fb45b78aab300f1c87ebe94faa33a84365731c883bdc5693edecc0b`; it is not a published deployment image. [The initial missing-extension failure](chirpstack-audit-migration-initial-failure.json) remains retained. The controls below describe the executed suite, with continuing limits unchanged.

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
