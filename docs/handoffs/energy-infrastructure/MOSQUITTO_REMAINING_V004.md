Current owner disposition: [production MQTT blanket hold removed](MQTT_PRODUCTION_AUTHORIZATION.md). Historical HOLD records remain preserved; exact-run readiness and coordination still apply. V0.0.3 remains closed.

Current items 5/6 successor: [Mac Studio scoped inventory tooling and BACnet/MQTT/ChirpStack joins](MQTT_FLEET_BACNET_LORAWAN.md). The owner selected Mac Studio for off-host inventory; actual canonical/nightly and observed-container configuration inventories are clear in their recorded scopes, with no replacement required. Bounded integration evidence does not close full LoRaWAN/deployment qualification. V0.0.3 CLOSED; production MQTT HOLD.

# Remaining Mosquitto work (V0.0.4)

This inventory summarizes the open integration/operating scope in
[CI #1066](https://github.com/jateeter/RealityEngine_CI/issues/1066) and
[CI #1092](https://github.com/jateeter/RealityEngine_CI/issues/1092), including
their later qualification comments. Their original proposal bodies are not a
current completion checklist. V0.0.3/CI #1087 remains closed.

## Existing bounded evidence

The pinned broker is published to GHCR, with SBOM/provenance and bounded pull/run
and local retirement evidence. Historical package-finding dispositions, the
non-root Dockerfile correction, BusyBox and SQLite remediations remain recorded;
this inventory does not reopen verified dispositions or claim a new scan.
MQTT/TLS, synthetic ChirpStack, 59-check broker process-crash recovery and durable
receiver/Source-fixture recovery have published evidence. Native all-five
Source/TTL/restart and shared-PE retirement are merged and have fresh exact-merge
qualification: [PR #1241](https://github.com/jateeter/RealityEngine_CI/pull/1241)
records 166 PASS checks, 25 unanimous numeric measures and 55 expected refusals.
The five engine implementations and Machines #605 are merged. This closes the
review/merge prerequisite, not production ownership or complete domain acceptance.
Each packet retains its own image/source pins, review state, exclusions and scope.

## Still open

1. **Operationalize the secure MQTT/native Source path.** The
   [bounded wire join](SECURE_MQTT_NATIVE_SHARED.md) now passes 166 native checks,
   20 per-voter wire guards and 22 broker checks, with 25 unanimous measures.
   This closes the named broker-to-native fixture gap. The [supervised collector](MQTT_SUPERVISED_COLLECTION.md) additionally passes 165 checks across all five voters, including subscription ownership and explicit restart reconciliation, within isolated fixture scope (reviewed and merged in #1254). A supervised production
   collector/subscriber, production principal-scoped Source/region authority,
   arbitrary mapping reassignment, remote-clock and deployed recovery coverage
   remain OPEN. Compiled legacy MQTT clients were not retrofitted or used.
2. **Production identity and operating configuration.** Provision accountable
   broker/client identities, reviewed TLS/mTLS and topic ACLs, revocation and
   rotation, supervisor/subscription ownership, health/monitoring and operating
   procedures. Fixture identities and lifecycles do not grant production roles.
3. **Durability beyond process-crash fixtures.** Review the production checkpoint,
   autosave and durable-operation receipt policy; PUBACK alone is not durability
   evidence. Qualify disk-full, corrupt-state, migration/restore and host/VM/power
   loss. Broader deployed Source/receiver reconciliation and authority recovery
   remain separate from the tested same-host boundaries.
4. **Compiled-broker security and maintenance.** Complete advisory/provenance
   coverage for the manually compiled broker and its actual linked dependencies,
   plus ongoing exact-image scanning/update policy. A historical clean APK scan
   does not inspect an unregistered custom binary or close unrelated findings.
5. **Off-host retirement inventory.** Obtain deployment/configuration inventories
   for remote and unregistered fleets, replace obsolete instances and verify
   their retirement. Existing enumerated local retirement evidence remains valid
   only for its observed Docker/host scope.
6. **Broader BACnet and LoRaWAN integration.** Resolve and qualify the BACnet
   telemetry-wrapper architecture and complete the selected ChirpStack path,
   including simulated gateway/device protocol behavior and deployment bindings.
   Preserve units, time/quality/TTL and owner/session provenance. Governed
   actuation and independent readback remain distinct from MQTT delivery ACKs;
   no physical-radio performance is inferred from synthetic inputs.
7. **Final evidence and acceptance.** Reconcile coverage and operating limits,
   obtain the applicable independent reviews/certification and domain admission
   decisions. Bounded component results do not close every energy acceptance
   case, production qualification or the full V0.0.4 backlog.

The earlier observability startup warnings and skipped nested-energy addressing
were corrected and verified in merged [PR #1185](https://github.com/jateeter/RealityEngine_CI/pull/1185).
They are resolved within that run's readiness/addressing scope and are not open
Mosquitto vulnerabilities. Later hosted PR runtime parity runs only on demand;
a planned skip is not new parity execution or a regression of that evidence.

References: [broker recovery](MOSQUITTO_RECOVERY_QUALIFICATION.md),
[local publication/retirement successor](MOSQUITTO_LOCAL_RESUME.md),
[native shared-PE contract and limits](SHARED_PE_SOURCE_QUALIFICATION.md), and
[shared-core correction](SHARED_CORE_FIVE_VOTERS.md).


Reviewer-correction boundary for #1254: explicit protected-policy cooperative
reservation retirement is implemented, including active-lock refusal, receipted
transactional deletion and a retired-binding tombstone. It does not verify native
Source retirement or grant production authority. The new stop/code-integrity
corrections and path-normalized publication were approved by Claude and merged in #1254.
After Claude coordinated Docker recovery, the corrected `f9eeb98` code passed
all 165 live cases, 30 unanimous numerical measures and 22 broker checks, with
25 committed delivery receipts and five persisted retirement receipts. The
original 145-case result and blocked attempt remain separate historical evidence
for their own revisions. Final evidence and code review are approved; #1254 is merged. Older published absolute-path evidence remains a separate
follow-up, with original bytes preserved. None of these corrections closes the
production or broader recovery items above.

Item #2 preparation now has [offline operating controls](MQTT_OPERATING_CONTROLS.md) and a [permission-gated run plan](MQTT_PRODUCTION_RUN_PLAN.md). Actual appointments, production material, deployed monitoring and wire qualification remain OPEN. No fixture policy or preparation result grants production authority.
