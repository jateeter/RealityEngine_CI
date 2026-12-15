# Owned BACnet/MQTT producer cleanup

This is an additive, TEST_ONLY integration step after the scoped R06-C04 decision
in Machines PR #545. It does not reopen that nominal decision or qualify broader
recovery, R06-C05, complete AC01 acceptance, certification or domain admission.

## BACnet polling provider

`ProviderService.close()` stops ingress and sets the original producer stop event,
then joins every producer thread. The new `cleanup_bacnet_fleet()` refuses any
unjoined thread, mismatched PE certificate pin, incomplete Source enrollment,
PREPARED enrollment or changed Source configuration. It uses the existing fork's
`SourceEnrollment` and complete `SourceFleet`; name matching alone is not ownership.
The provider owns this shutdown lifecycle; no model supplies ownership or chooses
targets. Durable model, enrollment, intent and review state remain intact.

After complete preflight, each enrolled Source is invalidated, read back inactive,
deleted once and read back absent. An ACK alone is insufficient. Final readback
must contain no owned Sources and preserve unrelated Source configurations. Moving
values/TTL activity on unrelated Sources may change legitimately. Partial or
ambiguous results retain the original inventory and require inspection. The
provider never automatically repeats an attempted cleanup. Successful cleanup
writes a private `source-cleanup-receipt.json`; status exposes that verified result.
Failure exposes `OWNED_SOURCE_RETIREMENT_UNCONFIRMED`, not cleanup success.

This provider uses BACnet/SC RPM polling, not COV subscriptions. Quiescing its
joined collector closes that local producer lifetime; no remote COV unsubscribe
is claimed. Existing native-topology shutdown remains limited to the provider's
owned synthetic nodes. Shared SC providers, physical assets and retained evidence
are not cleanup targets.

## Dedicated MQTT bridge

`ExclusiveMqttCleanup` is an API for a trusted original owner of one dedicated C++
PE MQTT bridge. Construct it **before enable**, supplying the pinned `PEClient`,
owner ID and exact planned bridge identity/mapping definitions. The bridge must
initially be disabled with no MQTT Sources. After first delivery, `enroll()` binds
the exact created Source readbacks; baseline Sources cannot be adopted. A changed
bridge identity or configuration between capture and enrollment refuses.

`cleanup()` rechecks bridge client/broker identity, mapping definitions (excluding
only the C++ endpoint's documented moving counters), and the entire Source scope.
Any new/changed Source or mapping refuses the bridge-wide stop. Only this captured
exclusive instance can be disabled; readback must confirm disabled before any
Source deletion. Invalidation, absence and unrelated-configuration checks are the
same as BACnet. Calls are serialized; duplicates and ambiguous mutation outcomes
cannot disable or delete again. Broker shutdown, retained-topic deletion, remote
publisher shutdown and global provider changes are never requested.

The original owner must fence other privileged bridge/Source writers through this
lifecycle. The native API has no per-Source conditional-delete or scoped MQTT
unsubscribe primitive. This API deliberately refuses a shared bridge; it does not
claim to solve hostile privileged-writer races, restarted-owner adoption or durable
MQTT session recovery. No operator connector key or live endpoint is invented.
An MCP/A2A specialist can integrate the owner API; an LLM does not select targets,
assert exclusive ownership or receive an automatic actuation/restart capability.

## Verification and next qualification

The [published qualification](handoffs/energy-infrastructure/scoped-producer-cleanup-evidence.json)
records 44 local tests with zero skips and 46 actual isolated native-lane checks:
8 SC component, 21 native Source/readback, 9 managed recovery and 8 operator
lifecycle checks. Three real provider shutdowns each removed their five owned
Sources, confirmed absence and preserved baseline Sources. The build and native
binary hashes are explicit; stable existing binary bytes do not prove independent
source-build reproducibility or current-main multi-engine release qualification.
The first old-profile refusal and the subsequent profile-update rebuild are retained.

Run `python3 scripts/verify-energy-scoped-cleanup.py` for portable source/evidence
joins. It verifies recorded bytes and scope limits, not independent execution or
approval. Actual wire evidence covers BACnet/SC and one native C++ PE. MQTT wire
qualification remains pending an authenticated connector; its API tests do not
establish live broker behavior or shared unsubscribe capability.

Run `npm run test:energy-scoped-cleanup`. The standard-library component suite uses
a native API test double, actual owned-thread joins, ambiguous mutation faults,
replacement/extra Sources, stale identity/mappings and concurrent callers. It is
not BACnet/SC, MQTT broker or native-engine wire qualification.

Run `python3 scripts/test-scoped-bacnet-enrollment.py --bacnet-repo <fork>` for the
actual fork SourceFleet/SourceEnrollment/DurablePlant integration. It creates real
SQLite enrollment, checks unchanged storage bytes, invokes real ProviderService
close, persists a verified receipt and checks failed/duplicate-close behavior. Its
PE transport remains simulated. No installed package or trust-store change is
needed. Raw ephemeral fixture state stays outside source control.

Next: bind the MQTT owner API to an isolated authenticated producer lane and
qualify its actual disconnect/absence behavior. Capture original identity and
actual readback; exercise producer
failure, changed identities and lost replies. Shared subscriptions remain blocked
until a genuinely scoped unsubscribe contract exists. These are broader connector
qualifications, not additional blockers on the already accepted local R06-C04 scope.

The current C++ MQTT client does not implement a TLS connection. CI's existing
Yuma regression uses the owner-disclosed plaintext broker exception recorded in
`docs/TRANSPORT_SECURITY.md`; that is not an authenticated connector qualification
for this energy workflow. A dedicated trusted MQTT specialist/connector endpoint
and identity are requested for the next live binding. No shared bridge is adopted
or disabled while that information is unresolved.
