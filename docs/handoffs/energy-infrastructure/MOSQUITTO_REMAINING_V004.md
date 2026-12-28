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
Source/TTL/restart and shared-PE retirement also have bounded candidate evidence.
Each packet retains its own image/source pins, review state, exclusions and scope.

## Still open

1. **Integrate and accept the native shared-PE candidate.** Complete the six-PR
   review/merge sequence and truthful downstream parity execution. Candidate
   tests do not establish production principal-scoped Source/region authority,
   arbitrary mapping reassignment, remote-clock or deployed recovery coverage.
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

The old shared-core run also exposed observability startup warnings and skipped
nested-energy corpus coverage. Those remain open CI integration findings, rather
than newly discovered Mosquitto package vulnerabilities.

References: [broker recovery](MOSQUITTO_RECOVERY_QUALIFICATION.md),
[local publication/retirement successor](MOSQUITTO_LOCAL_RESUME.md),
[native shared-PE contract and limits](SHARED_PE_SOURCE_QUALIFICATION.md), and
[shared-core correction](SHARED_CORE_FIVE_VOTERS.md).
