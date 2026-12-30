# Supervised MQTT collection — V0.0.4

The opt-in foreground collector now joins real MQTT5/mTLS subscriptions to durable
native shared-PE Source delivery and committed RE observations. The isolated fresh
run of corrected code `f9eeb98` passes **165 cases (33 per voter), 30 unanimous
numerical measures and 22 broker checks**, with all task children stopped. Code
review is approved by Claude; final evidence review is pending. V0.0.3 remains closed;
this does not grant production authority, physical-device qualification or domain
admission. The [portable packet](mqtt-supervised-qualification-20261229/evidence.json)
preserves exact source snapshots, pins, receipts and the earlier failed attempt.
All 601 previously indexed evidence files remain unchanged.

## Operator workflow

Use `scripts/energy-mqtt-collector.py run --config /absolute/private/config.json
--create` once to enroll a new scope. Reopen the same scope without `--create`.
The foreground process starts in HOLD. Use `status --state DIR --owner OWNER`,
`resume --state DIR --owner OWNER --producer-quiesced`, and
`stop --state DIR --owner OWNER` for explicit control. Resume requires accountable
producer quiescence and a drained native lease. It does not establish quiescence
by itself. No LaunchAgent, system service or shared universe is installed/adopted.

Configuration is exact-key, owner-private JSON. `load_config` in
`scripts/lib/energy_mqtt_supervisor.py` is the executable field contract. It binds
owner/session/collector epoch/principal, private state directory, designated
subscription-ownership registry directory, Machines repository and manifest,
protected local policy, MQTT and native TLS endpoints, certificates, keys and
server leaf pins. MQTT includes stable broker/client IDs, exact topics and a
bounded keepalive. Native uses HTTPS. Each side requires CA/CRL/certificate/key
paths. State must be outside Git ancestry. The local policy has kind
`MQTT_COLLECTOR_LOCAL_POLICY_V1`, accountable `authorizedBy`, `expiresAtMs` and
explicit binding hashes. It is a local protected allowlist, not a production
identity authority or organizational certificate. Policy/config/certificate drift
requires HOLD and a new reviewed process configuration; restoring a file never
regrants authority automatically.

## Ownership and recovery

Cooperating collectors sharing the designated subscription-ownership registry
reserve broker/client identity, exact subscriptions and native Source/cell scopes.
OS locks prevent concurrent owners; persistent reservations prevent a different
binding from adopting abandoned work after crash. Broker URL/leaf substitutions
and overlapping native cells are refused. The same original binding can restart
in HOLD. This is local cooperative ownership, not distributed broker fencing:
unmanaged clients, alternative ownership stores and broker aliases still require
production ACLs and identity governance.

A private AF_UNIX control endpoint checks owner, generation and nonce. Stale
metadata never grants readiness. Broker loss, bad/replayed payload, native error,
policy expiry/drift and worker failure close collection and enter HOLD. There is
no automatic reconnect, Source recreation, replay, retry or permission restoration.
An explicit quiesced resume reconciles scoped Source state after native TTL drain,
then requires successful CONNACK/SUBACK before collection. A native PE restart
with missing Sources remains blocked; it never recreates them silently.

Delivery checkpoints recheck authorization, including immediately before Source
POST. Readback and durable receipt precede PUBACK. An in-flight ambiguous result
stays PREPARED/HOLD; this is not atomic cross-system cancellation or durability
against power loss. Source TTL, local policy time and broker keepalive remain
separate clocks.

## Bounded protocol and evidence

The subscriber uses TLS 1.3, hostname/CA/CRL validation and pinned server leaf,
MQTT5 clean sessions, exact-topic QoS1, at most 64 topics of 192 bytes each and
64 KiB frames. Wildcards, QoS0/2 delivery, aliases and optional PUBLISH properties
are refused. Clean sessions make no offline backlog promise. The finite message
budget is explicit. This is observation delivery, not governed actuation.

The five native artifacts in both successful runs were reused after the normal source/artifact provenance
gate passed without override; they were not rebuilt. `build-reuse-provenance.json`
and source pins record that choice. Initial attempt `9c57bff` correctly held when
Docker changed the dynamically published broker port after restart. The qualifier
at `a61df7a` fixes the selected loopback port across restart; the failed evidence
is retained rather than relabeled. No collector logic was changed between runs.

Production principal-scoped Source authority, deployment wiring, monitoring,
rotation, distributed ownership, arbitrary reassignment, remote clocks,
disk-full/corrupt-state/restore/host-loss qualification, broader BACnet/ChirpStack
integration and independent acceptance remain open in
[Mosquitto remaining work](MOSQUITTO_REMAINING_V004.md).

## Reviewer corrections and current qualification boundary

The original 145-case run above qualifies the original executed code only. The
reviewer corrections pass 30 supervisor regressions (including blocked worker
stop/close, active-owner retirement refusal, receipt/deletion rollback and code
drift) and three publication regressions. The expanded live matrix passes all 165 cases after Docker recovery coordinated
by Claude. The earlier attempt that stopped before setup remains preserved in
`review-corrections/blocked-live-run/`; the successful run is separately recorded
in `corrected-live-run/`. Its 25 committed delivery receipts and five subscription
retirement receipts join the observed statuses and actual SQLite readback. No
binding reservations remain for those retired scopes. The verifier now reports
`correctedLiveQualified: true`. Seven negative/positive evidence guards reject
missing voters, duplicated cases, failed runs, substituted source identities and
unsupported retirement claims. Final non-author evidence review remains required.

A stop fences readiness and publishes HOLD through a separate status lock before
waiting for native I/O. If the worker misses the drain deadline, status remains
readable with `WORKER_DID_NOT_DRAIN`, and receiver/subscription locks remain held.
No false STOPPED state is published. The telemetry module's SHA-256 is part of
the enrollment binding and is checked at authorization checkpoints. The loader
executes those exact verified bytes, bypassing the global import cache. This
module currently has only Python standard-library dependencies; changing that
closure requires extending this binding contract. The Python installation itself
remains part of the trusted runtime. Existing enrollment/policies are not silently
migrated to the new code-bound identity.

### Explicit cooperative reservation retirement

After stopping the collector, quiescing its producer and completing scoped native
Source retirement/reconciliation, an accountable owner may run:

```sh
python3 scripts/energy-mqtt-collector.py retire-subscription \
  --ownership-store /absolute/private/subscription-store \
  --binding EXACT_ENROLLED_SHA256 --owner OWNER \
  --retirement-policy /absolute/private/retirement-policy.json
```

The policy must be an owner-private file with exactly `kind` equal to
`MQTT_SUBSCRIPTION_RETIREMENT_V1`, `owner`, `bindingSHA256`, named `authorizedBy`,
unexpired integer `expiresAtMs`, `producerQuiesced: true` and `sourcesRetired: true`.
These are accountable owner attestations, not independently measured native
retirement evidence. The receipt explicitly says `nativeSourceRetirementVerified:
false`; the operation issues no native Source writes. It is not production role
certification. A prior collection grant alone does not authorize retirement.

All reservation locks must be free, the entire stored binding must match, and
policy is rechecked before deletion. Receipt and exact-binding reservation deletion
commit together under FULL-synchronous SQLite. Failure rolls back both. Other
bindings are untouched. Retirement receipts/tombstones and broker identity records
remain; the retired binding cannot reopen, and broker endpoint identity cannot be
silently changed. Reuse needs a newly reviewed/authorized binding. This operation
releases local cooperative reservations only; it never grants control authority.
Host/power-loss and filesystem-failure durability remain unqualified.

### Publication provenance

`scripts/lib/energy_evidence_paths.py` publishes a new derivative directory using
workspace-relative paths and sanitized home prefixes. It never edits the raw input.
`path-normalization.json` records original/published file hashes and the original
index hash. Published derivatives are labeled as such; path-normalized bytes are
not described as exact raw execution bytes. Original raw evidence remains in the
protected task archive and original Git commits. The 601 previously indexed files
in other packets remain unchanged. Older public absolute-path evidence is an
explicit follow-up and is not rewritten here.
