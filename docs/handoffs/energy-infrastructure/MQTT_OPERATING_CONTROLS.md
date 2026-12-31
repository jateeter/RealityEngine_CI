Current owner disposition: [production MQTT blanket hold removed](MQTT_PRODUCTION_AUTHORIZATION.md). Historical HOLD records remain preserved; exact-run readiness and coordination still apply. V0.0.3 remains closed.

# MQTT production identity and operating controls — V0.0.4

Item #2 now has offline preparation tools and regression tests. It remains OPEN
for actual production appointments, approved identity material, deployment and
wire qualification. V0.0.3 is closed. No production service, CA, certificate,
credential, trust store, ACL or active collector is modified by these tools.
The scheduled run remains [permission-gated](MQTT_PRODUCTION_RUN_PLAN.md).

## Profile and preparation

Copy `config/energy-mqtt-operating-profile.template.json` to a task-owned private
location. Its UNASSIGNED values intentionally fail validation. Fill the exact
broker endpoint, deployment ID, CA/server/client DER SHA-256 pins, identity issuer,
security reviewer, operator, on-call principal and exact producer/collector Source
scopes. Names are bounded identity labels, not authenticated appointments. Distinct
reviewer names alone do not prove non-author status, competence or independence.
Use the existing non-author governance/review process used by the
ai-governance-regime and threat-dynamics domains; do not substitute an invented
issuer, fixture credential or LLM signing authority. Actual principal IDs, public
trust evidence and appointment records remain required before production.

```sh
python3 scripts/energy-mqtt-operations.py prepare \
  --profile /absolute/private/profile.json --output /absolute/private/new-bundle
```

The command creates only a new directory with an ACL and readiness checklist.
It refuses existing output. It does not write broker configuration or install a
service. Preparation always reports `runPermission: false`,
`productionQualified: false` and `operationalAuthorityIssued: false`.

The ACL uses `user <certificate-CN>` with exact telemetry topic `read` or `write`
rules. Producers only write; collectors and optional observers only read. Unlisted
names/topics are denied. Wildcards, injection, duplicate CNs/leaf pins and scope
mismatches are refused. Producer and collector scopes must join exactly; observers
cannot widen them. Command/control topics are not granted. Native PE Source/cell
authority remains separate work, not something a broker ACL can authorize.

Apply generated ACLs only through a reviewed deployment procedure using the
existing TLS profile, `allow_anonymous false`, `require_certificate true`,
`use_identity_as_username true`, configured CA/CRL and TLS 1.3. This tool neither
loads the file nor tests Mosquitto's effective configuration. The new production
run must verify actual allow/refuse behavior before any production claim.

## Certificate preflight

`certificates --profile PROFILE --material MATERIAL` performs offline OpenSSL
verification with the existing library/toolchain. MATERIAL contains absolute
paths `ca`, `crl`, `server`, `issuerInventory`, plus `clients`, a map from exact
principal IDs to their certificate files. No private key is read or required.
`issuerInventory` is the appointed issuer's complete OpenSSL CA index export;
managed issuers with another inventory format require a reviewed adapter.

Checks cover approved CA/server/client leaf pins, certificate validity at current
time, hostname, client/server purpose, exact client CN, maximum leaf lifetime,
renewal window, CRL validity/freshness, and exact active CN/serial entries in the
supplied issuance ledger. The returned ledger hash binds the preflight observation.
This validates the supplied ledger; its provenance and completeness still require
accountable issuer review. Missing, revoked, duplicate or mismatched entries fail.

The system PKI permits repeated subjects (`unique_subject = no`). Thus CN-based
broker authorization requires governed unique active role names, not a claim that
TLS itself enforces the declared client leaf pins. Preflight leaf-pin checks do
not create a broker fingerprint authenticator. Unique names, issuer custody,
revocation, effective ACL checks and non-author review remain necessary.

Offline verification is not wire revocation evidence. Existing TLS sessions may
survive certificate revocation. A deployed procedure must disconnect old sessions,
refresh broker/native TLS contexts, and prove refusal at fresh handshakes.

## Rotation, revocation and rollback

`rotation --old OLD_PROFILE --new NEW_PROFILE` emits a plan only. It executes zero
commands. It requires new unique CNs and new leaves, preserves exact Source scope,
and refuses trust-anchor/server migration or principal reassignment. The sequence
is accountable approval; producer quiescence; HOLD/stop and lease drain; appointed
issuer issuance; offline preflight; receipted old binding retirement; old-leaf
revocation and fresh CRL/ACL deployment; old-session disconnection and context
recreation; explicit denial checks; then newly authorized binding reconciliation,
readback and health. Rotation never silently regrants collector authority.

A CA/root or server-pin migration needs its own trust review. Restoring a revoked
identity is not rollback: remain HOLD, fence the scope and reconcile. Certificate
expiry/revocation, topic denial, native ambiguity or monitoring failure require an
accountable stop/review, with raw evidence and receipts retained.

## Monitoring and operating ownership

`health --profile PROFILE --sample SAMPLE [--prometheus]` assesses a bounded
observation. SAMPLE has `observedAtMs`, `statusUpdatedAtMs`, `controlResponded` and
`status`. The operator obtains status from the existing owner/generation-bound
collector control endpoint and the persisted status timestamp. Do not infer live
control availability from a stale JSON file. The assessor itself reads only the
provided observation; it does not authenticate a caller or prove that the sample
came from production. A trusted, scheduled sampler remains deployment work.

It alarms on stale/future observations, unavailable control, HOLD/stopped/dead
workers and collector errors. Prometheus text emits a bounded deployment-labelled
health gauge; it neither installs a scraper nor grants authority. The certificate
preflight reports remaining lifetime/renewal warnings and CRL age. The operator
must route health, expiry, CRL, broker/topic-denial and unresolved native-receipt
alarms to the appointed on-call person, define acknowledgment/escalation, and
retain receipts. The validated defaults are planning values, not measured SLOs.

Twenty offline tests include actual temporary fixture CA/client/server/CRL
verification, revocation, duplicate-CN ledger refusal, wrong purpose/hostname/pins,
ACL injection/default-deny generation, health alarms, scope-preserving rotation
and CLI refusal. Temporary fixture credentials are not production credentials.
No MQTT broker, native PE, Docker or shared universe is started by these tests.
