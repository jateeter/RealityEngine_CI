# Exact MQTT bound-wire run packet — owner approval pending

This is the **first bound-wire component run** for the isolated, production-configured
MacBook simulation. It does not complete the native shared-PE production workflow.
The supervised/native-shared runners issue fixture PKI and do not consume the
bound operating profile, so running them unchanged would not qualify these identities.
Their existing evidence is retained and is not relabeled as this run.

[run-approval.json](production-mqtt-bindings-20261231/run-approval.json) freezes
exact commands, code hashes, image digest, canonical profile hash, policy, actions,
negative controls, evidence and cleanup. [Offline plan](production-mqtt-bindings-20261231/bound-wire-plan.json)
was generated with no Docker start or PKI mutation. The candidate broker image
was confirmed cached as ARM64 at its exact digest; Docker had no running containers.

## Proposed window and action

**December 31, 07:00–08:00 UTC, MacBook**, acknowledged by Claude; owner
approval and final corrected-head review remain required. The prior reservation was
preparation only; no runtime was started. If the start is missed or prerequisites
are incomplete, agree a new slot rather than execute outside it.

The packet's command runs `scripts/run-energy-mqtt-bound.py --execute` with the
private bound profile/material paths and approved canonical hash. Without
`--execute` the runner performs offline planning only. Set `RE_FREE_PORTS=true`;
this runner never kills a foreign process to free a port. Use the existing
`caffeinate -dims` wrapper during the authorized live command to prevent sleep.

It starts exactly one labelled, cached Mosquitto container (128MiB, 1CPU,
64PIDs, read-only root, dropped capabilities, no-new-privileges, bounded logs),
with one owned bridge and only host loopback port38883 published. The Docker
bridge is not claimed to firewall egress; no external endpoint is called. Broker
CA/CRL/server certificate, server key, exact ACL and config mounts are read-only;
CA and client private keys are never mounted into the broker. No additional
certificate, image, installation, trust or deployed service change is authorized.

The issued producer and collector connect through the existing TLS1.3/CA/CRL/
hostname/leaf-pin MQTT implementation. For each of49 exact topics, publish one
synthetic Source-labelled marker, verify the exact received object/topic and
non-retained flag, fsync its local receipt, then ACK. Test collector publish and
producer foreign-topic publish as explicit PUBACK135 denials. These are **marker
observations**, not simulated plantmeter values or native PE writes.

## Approval boundary and success

Approve only this component scope and the exact hashes/policies in the JSON,
after Claude reviews the current material and runner. An offline pass is not
production qualification. Three30-day leaves and the existing CRL are consumed;
there is no revocation/rotation test or issuer modification. Lifetime/monitoring
settings remain as listed in the bound profile and require exact-packet approval.

Success requires49 verified observations, actual TLS metadata and both specific
negative denials, plus verified owned-resource cleanup. No broker persistence,
restart, five-voter Source delivery, lease reconciliation, anonymous/expired/
revoked client test, physical actuation or BACnet readback is included. Those are
separate future qualification steps, not waived by approving this component run.

On any failure, record it, stop publishing, perform only label-checked cleanup,
and retain the private summary/ledger/logs. Never prune Docker, touch foreign
resources, auto-retry/regrant or mutate Sources. The owner is on-call, Codex is
operator, Claude is reviewer. Afterward, publish path-normalized evidence and
obtain independent observation review. No state is restored by inventing receipts.

V0.0.3 remains closed; all work is V0.0.4. Historical packets and failed attempts
are preserved. This packet has not been approved or executed.

## Review disposition and source identity

Claude approved `f2f0a55`, independently verified the issued public certificates
and key metadata, and acknowledged the proposed window. His six non-blocking
notes are resolved as follows: execution now verifies the exact five artifact
hashes before reading material or accessing Docker; CA and CRL paths require
owned regular single-link files; readiness requires a running container and an
exact startup line; provenance labels distinguish the earlier profile-binding
commit from the actual approved runner hashes. The verified artifact map is
retained in run evidence. The latest code requires fresh exact-head review.

Two limits are explicit continuing conditions: the broker does not configure the
lifecycle signature-algorithm list via OPENSSL_CONF (no complete transport-profile
conformance claim), and negative subscription-authorization controls are deferred.
The owner is asked to accept these only for this isolated bound-wire component;
publish denials do not prove subscription fencing. No certificate or runtime
change occurred while addressing this review. Keep the approved execution
checkout until the run, or repin the command and obtain approval again after cleanup.
