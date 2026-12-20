Current V0.0.4 disposition: [Mosquitto Dockerfile DS-0002 resolved for the new non-root candidate](MOSQUITTO_DS0002_CLOSEOUT.md). Default UID/GID1883, live TLS broker UID1001, scanner negative controls and fresh MQTT28/ChirpStack17 passed; repository Dockerfile scanning is now green. Other Mosquitto findings remain OPEN; historical evidence is unchanged and V0.0.3 remains closed. Earlier open-DS-0002 statements below are historical.

Current V0.0.4 blocker disposition: [ChirpStack DS-0002 and historical MQTT provenance resolved](DS0002_MQTT_PROVENANCE_CLOSEOUT.md). Default/effective non-root identity, targeted scanner negative control, preserved historical sources, fresh MQTT tests and the shared script gate passed. Mosquitto findings remain OPEN; V0.0.3 remains closed. Earlier blocker statements below are historical.

Current V0.0.4 result: [native operational publication passed 66 checks across all four nominal origins](NATIVE_OPERATIONAL_PUBLICATION_QUALIFICATION.md). Native commit/readback and Redis delivery are qualified within that bounded path. Original HTTP completion remains unknown; no ACK/replay/authority restoration occurs. Production binding remains disabled; Mosquitto findings remain OPEN and V0.0.3 closed. Earlier stage limitations below retain their historical scope.

Current V0.0.4 status: [governed operation binding and accountable audit reconciliation passed 57 checks](GOVERNED_AUDIT_RECONCILIATION_QUALIFICATION.md). Audit review records a HOLD; underlying operations remain blocked. Mosquitto findings remain OPEN; V0.0.3 remains closed. Earlier stage descriptions below retain their historical scope.

Latest V0.0.4 result: [durable audit outbox and receipt qualification passed 44 checks](CHIRPSTACK_AUDIT_OUTBOX_QUALIFICATION.md), including crash-before-enqueue and automatic Redis-outage recovery. This closes that window for the required outbox profile within the tested process-crash scope; business-operation atomicity and host-loss recovery remain unqualified. Mosquitto findings remain OPEN; V0.0.3 remains closed. The earlier scope statements below are historical or apply to the legacy isolated fixture.

Latest V0.0.4 storage result: [Redis audit, all 31 migrations and confirmed-record crash recovery passed](CHIRPSTACK_AUDIT_MIGRATION_DURABILITY.md). Asynchronous audit-before-enqueue/outage and broader deployment durability remain unqualified. Mosquitto findings remain OPEN; V0.0.3 remains closed.

# Latest: native ChirpStack secure transport

The [native API and PostgreSQL connector candidate](CHIRPSTACK_SECURE_RUNTIME_QUALIFICATION.md) passed 34 bounded component checks. Full-service, Redis/audit, migrations and durability remain unqualified. Mosquitto findings remain open; V0.0.3 remains closed.

---

# Latest: PostgreSQL secure runtime

[Strict PostgreSQL component qualification](CHIRPSTACK_SECURE_RUNTIME_QUALIFICATION.md) now has 13 actual passing checks. Stock ChirpStack, Redis and application compatibility remain unqualified. Mosquitto findings remain open; V0.0.3 stays closed.

---

# Patched Mosquitto candidate review — V0.0.4

[Hosted run 50625155360](https://github.com/jateeter/RealityEngine_CI/actions/runs/50625155360) built and scanned image ID `sha256:e3d09a6d1b0216d0f60062616eda20dd72bf80deaaa1078095662912a5354b19`, then passed all 27 MQTT TLS checks and 16 synthetic ChirpStack application-event MQTT checks against that exact image. These are component checks, not the domain's 43 integrated acceptance cases or live ChirpStack/radio qualification.

Findings fell from 56 to 16: 7 HIGH, 6 MEDIUM, 3 LOW. BusyBox-family packages need `1.37.0-r35` and SQLite needs `3.54.1-r1` for all reported entries; the configured Alpine v3.24 ARM64 main index currently offers `1.37.0-r32` and `3.54.1-r0`. No cross-release mixing, suppression or risk acceptance was performed. The candidate is not security-cleared or promoted. Package scanning does not qualify the manually compiled Mosquitto binary.

[Persistent inventory and exact results](mosquitto-patched-review.json) retain scanner provenance, findings and all test outcomes. Hosted artifacts retain build logs and metadata for 30 days; this repository record persists. The recipe consumes a live package repository, so rebuilding creates a new candidate requiring rescan and retest. No local image installation or candidate registry publication occurred.

Next: resolve the remaining package findings before promotion. ChirpStack/PostgreSQL secure runtime qualification and EI04–EI24 remain open separately. V0.0.3 stays closed; all this work belongs to V0.0.4.

---

# Current hosted scan disposition

The [exact ARM64 scan](https://github.com/jateeter/RealityEngine_CI/actions/runs/50623764377) completed on commit `0a2ad954ae19ae0429d34a5aefab4d85b18da79d`. Findings are retained in [the scan disposition](mosquitto-hosted-scan-findings.json): 56 package findings (HIGH: 17, MEDIUM: 25, LOW: 14), representing 32 unique identifiers. These are scanner-reported findings, not independently reproduced exploits.

The image is not security-cleared. Review an updated or rebuilt digest with package fixes, rescan, and rerun the MQTT component tests before release use. No image substitution or risk acceptance has been made. The scan covers Alpine package inventory; the manually compiled Mosquitto application requires separate coverage. Runtime/TLS qualification remains incomplete. Local runtime starts remain paused below the disk floor. V0.0.3 stays closed.

---

# V0.0.4 genuine-runtime preparation and held qualification

[CI #1092](https://github.com/jateeter/RealityEngine_CI/issues/1092) received explicit owner approval. The exact ARM64 ChirpStack, PostgreSQL 17 and Trivy images were pulled; observed versions are 4.20.2, 17.12 and 0.77.0. No additional image, Docker login, host package, global trust setting or shared service was changed. [Stage findings](chirpstack-runtime-stage-findings.json) record approval, image sizes/digests, exact source references, failed attempts and truthful qualification flags.

[CI #1091](https://github.com/jateeter/RealityEngine_CI/pull/1091) is merged as `325918d2be4a5ea0041d461fb9a83fc803871c00` after exact-head [run 50509394556](https://github.com/jateeter/RealityEngine_CI/actions/runs/50509394556) completed successfully, including actual shared-core smoke, integration/e2e, multi-instance, contract and parity steps. Its task branch was removed. This does not promote component evidence to domain acceptance. V0.0.3 remains closed.

## Approved resource recovery and hosted continuation

The owner subsequently replied **yes** to the exact one-file deletion and 3 GiB RAM-only retry. [Recovery receipt](chirpstack-runtime-approved-recovery.json) records the hash-verified deletion and the local retry. It also hit the disk guard; that is a retained failure, not a completed scan or permission for further deletion. All local scan containers were removed. Host free space remains below the local floor, so local runtime starts remain held.

The same approved image/database pins and RAM limits now have an isolated `ubuntu-24.04-arm` GitHub-hosted scan workflow. It uploads reports/failure logs and verifies ownership before cleanup; it does not mount credentials or the Docker socket. Hosting changes the execution location, not the approved artifact or scan scope. The earlier proposal and initial failure records below remain historical snapshots. V0.0.3 remains closed.

## Actual failures and holds

- Trivy's first two attempts could not fit the public database download's temporary copies in the selected tmpfs. The third completed the download but hit the disk-margin guard during extraction. The archive header declares a **2,016,931,840-byte** database. Scanning is INCOMPLETE, and vulnerability finding count is unknown—not zero. No clean-image assertion is made.
- PostgreSQL first rejected the fixture's WAL size. The corrected WAL setup reached server readiness, but the profile-constrained client then failed with `no suitable key share`. An explicit `ssl_ecdh_curve='secp384r1'` correction is prepared against the profile fallback set and [PostgreSQL documentation](https://www.postgresql.org/docs/17/runtime-config-connection.html); it has not been rerun because disk free space is below the approved floor. No PostgreSQL functional TLS/transaction or ChirpStack/database compatibility pass is asserted.
- Exact installed-release source shows the stock ChirpStack API lacks native TLS configuration and its PostgreSQL connector uses `with_no_client_auth`. No secure full-server startup or new plaintext/non-mTLS exception is claimed. The stock API was not started. Redis integration remains unexecuted.

All five failed attempts remain failures. Their exact executed source versions are archived as `.py.txt` under `chirpstack-runtime-failed-sources/`, bound to retained source hashes; these are historical failed snapshots, **not executable deployment instructions**. Raw logs, SQL/bootstrap output, private test PKI and reports remain in protected task storage. Candidate scripts refuse nonempty directories and enforce disk preflight before writes or Docker calls; three offline guard tests pass. They are component fixtures, not a deployment controller or authority service.

## Minimal resource recovery proposal — not executed

The [complete proposal](chirpstack-runtime-resource-proposal.json) identifies exactly one partial generated cache file, with size and SHA256. Deleting it would recover about **1.16 GiB**. All three source image archives, every report/log/private key/source snapshot, approved images and foreign assets remain retained. No file has been deleted.

A proposed subsequent scanner run uses one **3 GiB** task-only memory limit, 2,304 MiB RAM-backed cache and 384 MiB temporary filesystem, with one CPU and no concurrent service starts. The Docker daemon has sufficient configured memory; no global setting change is proposed. The public database manifest is pinned. Database cache would not be written to host disk; the 4 GiB free-disk floor and ownership protections remain. This changes the previously approved 512 MiB cap and requires approval before execution. The candidate scanner defaults to the original cap. Its explicit `--ram-db-cache` mode has tested command construction for the proposed RAM limits and pinned public database manifest, but that larger container has not been executed or treated as approved.

## Transport integration decision still required

The strict profile remains unchanged. Two paths can be reviewed:

1. Add genuinely conforming native API and service-client TLS capabilities to a separately pinned source build; qualify it before replacing the approved stock image.
2. Prepare a bounded integration adapter in a private task-owned network namespace. Every externally reachable API and service link must use the full TLS1.3/mTLS profile with verified names/identities and scoped credentials. Any necessary stock-only private loopback hop without the full profile must be explicitly documented, compensated, reviewed and approved before execution; the existing Qdrant exception is not automatically extended to ChirpStack.

No blanket exception or production waiver is proposed. Source ingress/retirement, LoRaWAN server/gateway/region/keys, durable recovery, agent authorization/readback and independent certification remain their own V0.0.4 gates. EI04–EI24 and MQTT issues stay open.
