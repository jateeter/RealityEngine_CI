# Proposed MQTT production-run window — blanket hold removed

Status: **Blanket production MQTT hold removed by owner; exact target/run packet
and coordinated window remain to be finalized.** See the current
[owner disposition](MQTT_PRODUCTION_AUTHORIZATION.md). Historical prerequisites
below are retained; they do not reinstate the blanket owner hold. V0.0.4 only; V0.0.3 remains closed. A coordination-only hourly follow-up
is scheduled on this device; it cannot execute the production run. No confirmed
calendar start is claimed. The proposed window is the next mutually agreed slot
after Claude posts DONE for `v004-live-20261230g2` and its runtime is free.

Proposed reservation: **60 minutes**, subject to Claude and owner agreement:
20 minutes preflight, 25 minutes scoped integration/identity tests, 15 minutes
cleanup, independent evidence review and restoration. No runtime takeover is
implied by this proposal. Claude has been asked for availability through the
existing coordination board. The owner is being asked whether the target is an
isolated production-configured simulation or an existing deployment; the label
“production run” does not by itself authorize either target.

Before permission, produce a concrete packet identifying exact repository heads,
image digest and provenance, endpoints, appointed principals and public identity
pins, issuer/CRL inventory, topic ACL, native Source/cell scope, monitoring/on-call
owner, rollback/HOLD procedure, observation-only versus actuation scope and
retained-evidence destinations. The [operating controls](MQTT_OPERATING_CONTROLS.md)
prepare this packet without deployment. Production values must not be guessed.

Execution requires BOTH explicit owner approval of that exact packet/window and
Claude's acknowledgment that the runtime is available. The scheduler may report
readiness and ask for permission, but cannot start/stop services, issue/revoke
certificates, change ACLs or rotate credentials. An elapsed time, code review,
fixture pass, previous approval or scheduling acknowledgment is not run permission.

The run checklist, after permission, includes actual production identity/ACL
allow/refuse checks, anonymous/wrong-principal/topic refusals, expired/revoked leaf
and old-session fencing, approved rotation with explicit new binding authorization,
health/CRL/expiry alarms, and native Source/readback evidence in only the agreed
scope. No physical actuation or shared-Source mutation is assumed. If any binding,
permission, runtime ownership or identity prerequisite differs, stay HOLD and
reconcile the packet before execution.

Baseline evidence is merged CI #1254: 165 cases on `f9eeb98`, 30 unanimous measures,
25 committed delivery receipts, 22 broker checks and five persisted retirement
receipts. It is bounded synthetic integration evidence, not proof of production
identity, physical performance, wire qualification of the new controls or domain
admission. Keep that evidence, failed attempts and new run results separate.

At closeout, stop only the run's approved resources, verify restoration and
retirement, archive public path-normalized evidence and protected raw artifacts,
and obtain Claude's independent exact-head review. Keep remaining Mosquitto and
broader recovery work open unless specific acceptance evidence closes it.

## Current coordination proposal after blanket-hold removal

Propose a 60-minute **MacBook** window, after both corrected-head reviews and
hosted checks pass, subject to Claude explicitly releasing/acknowledging that
runtime slot. Do not take the Mac Studio while the owner's #916 live proof runs.
No calendar start or Claude acknowledgment is yet recorded for this proposal.

Use the preflight/test/restoration allocation above. Before choosing executable
commands, bind an approved production profile path and digest, broker endpoint,
server/client/issuer pins, exact Source/PE scopes and named operator/on-call.
The committed template remains UNASSIGNED and is not a production appointment.
Ask Claude to identify an existing approved profile or report which fields remain
unavailable. Production-configured simulation and existing deployment remain
separate target choices; do not silently select either. Certificate issuance,
rotation, revocation and physical actuation are outside this scheduling proposal.
The owner has removed the blanket hold; do not request that removal again.
