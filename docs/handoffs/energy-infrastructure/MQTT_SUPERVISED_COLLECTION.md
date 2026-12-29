# Supervised MQTT collection — V0.0.4

The opt-in foreground collector now joins real MQTT5/mTLS subscriptions to durable
native shared-PE Source delivery and committed RE observations. The isolated fresh
run passes **145 cases (29 per voter), 30 unanimous numerical measures and 22 broker
checks**, with all task children stopped. Review is pending. V0.0.3 remains closed;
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

The five native artifacts were reused after the normal source/artifact provenance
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
