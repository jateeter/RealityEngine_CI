# BACnet remaining work for V0.0.4

## Current owner scope — 8 December 2026

**BACnet is the working surrogate for FSGIM coverage.** Formal FSGIM specification access is not a prerequisite for current implementation or qualification. The fork's source-pinned `integration/realityengine/fsgim-surrogate-policy.json` defines actual BACnet object/property identifiers and explicit asset families. Qualify their models, attributes and Source/actuation/readback behavior; do not claim full family coverage from generic scalar objects or formal FSGIM equivalence without evidence. Retain applicable OPC UA DI and BEDES/BuildingSync mappings.

The earlier live-specialist hold text below is historical. Later owner direction authorizes specialist capability integration through MCP/A2A; live endpoint/identity, scoped roles, independent authority and certification remain qualification gates. Scripted BACnet callers do not themselves qualify live specialists. BACnet-only recovery remains explicitly authorized; unrelated durability is not expanded.

This reconciles the fork's BNS01–BNS12 backlog with the verified operational
loop. It is a delivery workplan, not a standards-compliance or admission claim.
The authoritative backlog and formal BSAC dispositions remain in
`localBACnetSstack/integration/realityengine/roadmap.json`.

## Implemented component

- An isolated native SC hub/device/observer with explicit TLS and certificate
  rejection checks, no silent BACnet/IP fallback, and remote property-write denial.
- A reduced-order load/PV/storage plant exposing three Analog Inputs.
- Actual native RPM values, units and quality mapped into an isolated C++ PE
  through explicit TEST_ONLY Source allocation and [0,1] normalization.
- Separately signed scripted dispatch, independent simulator checks, the existing
  intent store, fresh correlated BACnet readback and acknowledgement.
- Fault qualification for invalid signatures/revisions, expired commands,
  envelope/protection refusal, wrong intents, unreachable-device readback,
  mismatched/old observations, consumed-slot/terminal replay, Source expiry and
  owned retirement. See [the workflow](BACNET_WORKFLOW.md) and retained run reports.

The loop covers a scripted test caller, not live specialist integration. Its
existing C++ binary is hashed, not freshly built by this runner. It does not push
perception into an RE or activate an accepted domain. General hosted native
parity does not establish BACnet-specific parity across the required engines.

## Current implementation and next step

The feature branch adds an explicit two-device/five-point manifest, mixed units,
all-member Source qualification and retirement, canonical TLS/CRL checks, owned
native lifecycle, and private SQLite model/receipt durability. The managed-service
fixture kills its owning process after committed storage actuation, reopens the
same owner and recorded Source enrollment, obtains a new BACnet observation and
acknowledges the original intent without repeating the effect. These are component
fixtures with the existing isolated C++ PE, not universe-service or all-engine
qualification. Failed setup/watchdog attempts are retained with passing reruns.

**Next: complete native-universe cold-start, broader fault coverage and asset models using the BACnet surrogate.**
The branch now provides explicit managed operator run/status/stop and universe lifecycle hooks,
with owner/session-bound stop and confirmed Source retirement. Direct helper tests use an
isolated configured PE; full native-universe cold-start and PE-to-RE/all-engine qualification
remain separate. Signed owner resolution of unapplied reservations and abrupt model
commit/ACK boundary tests are implemented; remaining multi-store/corruption/partial-start
fault combinations require further qualification.
All sixteen declared nominal asset models and their explicit templates are now implemented and independently checked. The all-assets native lane qualifies 49 observations and scripted model effects; remaining wider functions, operating modes, per-asset MCP adapters and a signature-preserving existing-gateway task mapping now have bounded native evidence. Full A2A/live-specialist integration, wider operating modes and current-source engine proof remain open.

## Remaining deliverables

| Work | BNS | Completion evidence |
| --- | --- | --- |
| Complete two-device manifest/provisioning | 03/04 | Schema rejection cases, stable device/object identities, owned resources, no overlapping or foreign Source adoption, independent live readback |
| Complete observation semantics | 05/06/08 | Per-property units/sign/scale/precision, quality/out-of-service behavior, device time versus receipt time, freshness/skew/epoch/reply integrity, deterministic counter and fault traces; decide polling/event/COV profiles explicitly |
| Qualify wider asset fidelity/functions | 05/12 | The sixteen-kind nominal template, independent oracles and 49-point native lane are implemented. Remaining applicable standards-defined functions and wider operating modes need actual model/representation qualification: metering/PCC, loads, PV/DER/inverters, electrical and thermal storage, HVAC, EV/EVSE, transformers, switching/protection, controllers and schedules; independent per-asset and coupled numerical/state oracles |
| Qualify operating modes | 05/08/12 | Connected, island, restoration, scheduling and demand-response workflows with explicit protection and feasibility limits; failure/readback evidence for each supported operation |
| Integrate managed universe lifecycle | 07/09 | Start/readiness/stop contracts for owned plant and collector, explicit service endpoints and integration config, no stopping external providers or deleting their state, bounded partial-start teardown; explicit `--bacnet-managed-config` now starts the owned isolated provider, while full cold-started universe/PE-to-RE qualification remains pending |
| Verify actual runtime effects | 07/11 | Reviewed domain Source allocation and operating-service/native authority integration; actual PE-to-RE perception push and machine effects; fresh source-bound builds and BACnet-specific C++/LSP/Scala agreement plus required Rust/Go follower evidence, under CI policy |
| Finish security and provenance | 01/02/04/08 | Pinned source/dependencies, per-file rights/SBOM/advisory dispositions, reproducible macOS/headless builds, full canonical transport profile, negative peer/CA/identity tests, revocation/rotation, hub failure/failover and source isolation; TLS 1.3 component checks alone do not close this work |
| Package and accept V0.0.4 | 09/10 | Reproducible operations package, externally held secrets, operator procedures, source-pinned receipts, independent tested-head review and disposition of every BSAC01–BSAC14 case against its actual requirements |

FSGIM remains the energy-function umbrella; retain the applicable OPC UA DI and
BEDES/BuildingSync identity/attribute mappings. A generic scalar object is not a
standards-class implementation. Energy-accounting/carbon-intensity inputs must be
traceable through the reviewed semantic mappings and independently checked
numerical models. This workplan does not assert blanket equivalence among standards.

## Explicit holds and dependencies

- **Live specialist qualification remains incomplete.** Define organizational roles/responsibilities,
  decision rights and separation of duties before binding specialists. MCP/A2A specialist integration is the owner-selected delivery path; exact
  runtime bindings and bidirectional completion contracts still need evidence.
  Existing scripted MCP tests do not qualify a live specialist.
- **BACnet recovery is authorized.** The owner lifted that hold specifically for
  this integration. Persist committed simulated effects and trusted readback
  context, require fresh observations after restart, and never automatically
  resubmit an uncertain actuation. Unrelated durability remains on hold.
- The complete runtime/operating-service path and release acceptance depend on
  the approved authority/agent/recovery decisions. Observation/model/provisioning
  work can continue independently within the simulated scope.

All required hardware remains simulated. Full FSGIM coverage, formal BACnet BSAC
acceptance and energy-infrastructure admission remain open. Component test counts
are not dispositions of BSAC or the domain's 43 integrated energy cases. The
legacy UCEF/HLA reference runtime is not a prerequisite for this workplan.
