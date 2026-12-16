# Judgement Bubbles and Causal Cones
## A framework for temporally bounded autonomy in distributed intelligent systems

**Draft 0.4 — 2026-12-16.** Discussion manuscript, proposed design and candidate
development plan for `release-v0.0.4`. Prepared for owner review. This document
does not amend an authoritative contract, certify an implementation, or authorize
a deployment. Publication of the public narrative beyond this draft requires
editorial review. The technical framework and work packages are proposals.

### Reading guide

- Part A is a standalone public-facing essay.
- Part B specifies the proposed framework and its relationship to existing
  RealityEngine temporal and distributed architecture.
- Part C is an actionable, evidence-gated release development plan for Codex
  and maintainers. The work package identifiers are local to this plan.

---

## Part A — Public narrative: intelligence at the edge of time

### The problem with a perfect advisor

Imagine a world in which extraordinarily capable AI can offer a person better
advice than they could ordinarily generate for themselves. Does it follow that
the person should delegate every decision?

Hemanth Asirvatham and Elliott Mokski's essay, [The judgement bubble][essay]
(15 December 2026), argues that it does not. Advice must reach its recipient and
be understood in context. At some level of granularity, the benefit of more
guidance is outweighed by the effort and interruption of receiving it. The
authors also make the complementary point: a good advisor may help a person
acquire knowledge that makes more independent decision-making possible.
Their essay expresses their independent views, not an institutional position.

We propose a connection between this economic intuition and causal structure.
It is an extension of the essay, not a claim that its authors proposed our
technical framework.

Consider a musician improvising with an ensemble. A remote coach might know
a more elegant response to a musical phrase, but the opportunity to respond
may disappear during consultation. Preparatory coaching is different: it
changes the musician's abilities before the performance. The musician's local
judgement can improve without an advisor intervening in every note.

What matters is not only the capability of the advisor. It is where and when
knowledge becomes available, how it fits the situation, who is authorized
to act, and what remains possible when a decision is finally made.

### Time is part of the architecture of judgement

The physical light cone is a familiar representation of possible causal
influence in spacetime. Distributed computation has a related, but distinct,
concept: events connected by local sequence and messages form a partial order.
An event can depend on a message that has arrived, but not on a message whose
receipt is still in its future. Leslie Lamport's [1978 paper][lamport]
provides the foundational computational formulation.

In an intelligent distributed system the resulting causal past is not the
whole world. Some relevant information is elsewhere, delayed, inaccessible or
never measured. An external advisor's answer may contain insight, but it
becomes part of the receiving entity's decision context only when it actually
arrives and is accepted as evidence. Even then its correctness and authority
are separate questions.

We call the local region of useful independent decision-making a **judgement
bubble**. Its boundary is not a physical radius. It changes with the task,
communication, local competence, observability, consequence, available time and
delegated authority. A bubble may include decisions that are not responsibly
actionable until more evidence arrives; autonomy includes the ability to
abstain, wait or ask, not just to act.

### From individuals to communities of intelligent systems

A community of people, machines and AI agents does not necessarily require a
single globally informed decision maker. It can consist of participants that
maintain their own contexts, recognize patterns, coordinate through messages,
and exercise authority within explicitly defined limits.

Imagine a simulated building. A local controller observes its equipment and
acts within authorized policy. An analytics service evaluates slower patterns.
An advisor proposes a future strategy. A human considers consequential policy
decisions. These participants inhabit different temporal horizons. Their
contexts intersect through observations and exchanges, rather than becoming
one undifferentiated global state.

In a building, however, a judgement bubble must never become permission to trade life-safety against a more convenient answer. Local protective interlocks take precedence over advice. If a critical observation or authorization is unavailable, a declared fail-safe policy governs the response: maintain a protective service, inhibit a transition, contain a hazard or escalate to a qualified human. The safe response is not necessarily to turn everything off. Recovery is an accountable decision, not a consequence of a reassuring AI answer. These principles require independently validated protective systems.

This is not an argument for leaving every decision local. External advice can
bring knowledge that is missing locally; in some cases it is mandatory.
Delegating work is beneficial when information, time, authority and expected
value permit it. Good coordination improves autonomous competence without
assuming that every participant has the same experience.

### Agency with accountability

RealityEngine is an experimental platform for exploring this structure. Its
Perception Engine assembles observations, and its Reality Engine recognizes
temporal patterns and produces deterministic outputs. Multiple deployments can
hold different machine corpora and observe different parts of their environment.
The project already specifies instance identity, logical clocks, provenance
and recorded episodes; its governance research examines limits imposed by
incomplete observation and delayed verification.

One existing mechanism is the K-line: a recorded temporal episode retaining a machine's starting and ending state and input/output trajectory. K-lines provide a concrete, replayable expression of portions of an engine's historical cone. Linking them to perception and authenticated exchanges reconstructs portions of what happened without confusing a recorded episode with complete causal knowledge.

Our proposed next step is to make the relationship between causal history,
local judgement and delegated authority observable and testable. A decision
should be able to answer: what was known when it was made? Which action was
permitted? What advice arrived too late? Which obligations remain unresolved?
How much consequential activity can occur before verification, and what
happens if verification never arrives?

Intelligence alone cannot erase the distinction between knowing, being able
to act, and being entitled to act. The hypothesis is that the enduring role of
local judgement can be engineered as a property of distributed contexts:
capable participants, bounded authority, explicit causal exchange and
accountable decisions.

This is a research direction, not a demonstration that every hazard can be
recognized or prevented. Incomplete observation is fundamental to the problem.
The value of the framework will lie in its ability to make these limits
visible, measure them, and deliver defensible behavior under stated conditions.

---

## Part B — Design framework: one judgement context per PE/RE deployment

### B1. Existing foundations and scope

The unit of analysis is **one deployed Perception Engine / Reality Engine
pair**. It is not an engine language, image, machine, domain or external LLM.
A deployment may be specialized: its resident corpus, sources, policies and
history can differ from those of any other pair. Within the pair PE and RE
remain separate causal participants, with their existing individual UUIDs and
logical clocks. Do not replace them with a single synthetic global clock.

The reference architecture is specified in the following sources. The file
versions referenced are the baseline for this proposal; DOC/JB-01 must pin
actual checkout revisions and verify the implementation coverage in v0.0.3.

| Existing authority | Relevant foundation | Status of use here |
| --- | --- | --- |
| [Canonical surface][surface], instance clock and K-line sections | PE and RE UUIDs; RE-Clock; logical, commit and resettable step counters; stored clock and causedBy; K-lines and ISRE composition | Reuse existing interfaces; inventory actual coverage and deviations |
| [Machine concept][machine] and [operations][operations] | Perceptual mappings, CES recognizers, deterministic transitions, source assembly, arbiter and output fold | Preserve behavior and separation of concerns |
| [Governance research v0.19][baseline] §5, [domain specification][governance], [canonical surface][surface] GOV-R25 | Cone of awareness, conditional exposure, governance verdicts, engine-local fail-safe vector | Distinguish existing surface/machines from unresolved validation, admission and research mechanisms |
| [A2A/ACS roadmap][a2a] A9–A12 | Per-instance PE-integrated runner and Guardian, ingress/egress; no central Guardian | Reuse boundary and verify readiness; don't create a parallel agent gateway |
| [Sandbox experiments][sandbox] | Isolated replicas, source-pinned K-lines, replay without modifying source | Reuse for comparative experiments, subject to coverage |
| [Engineering][engineering] and [quorum][quorum] contracts | Specialized deployment; parity in regression; five voting runtimes and non-voting TS PE | Binding constraints; not changed by this proposal |

The previous research draft reports older voting status and design gaps.
The current quorum contract supersedes its voting-set description: C++, LSP,
Scala, Rust and Go must agree 5-of-5 in applicable regression; Manager's
TypeScript PE is a non-voting follower. None is a reference implementation.
No runtime is required to conform to another instance's specialized corpus
during an operational deployment. The five-voter contract is the target; reconcile actual promotion and certification evidence with [CI#839][ci839] and the release manifest before asserting v0.0.3 certification.

### B2. Three temporal objects, not one merged global state

For a deployment i, let D_i = (P_i,R_i) denote its PE and RE participants,
paired by the existing CI instance inventory. Assign an event identity
e = (participant UUID, Lamport tick), with separate committed-step and
resettable-step attributes when they apply. Let "a -> b" denote happened-before:
participant-local order, matched send/receive edges, and their transitive
closure. A lower Lamport number alone is necessary in that direction but
**not sufficient** to establish that relation across participants.

For a decision event e in deployment i:

- **Causal past / cone of awareness** C_i(e) = {a | a -> e}. This adopts
  Definition 6 of the existing governance research. It is an abstract relation,
  not a claim of complete knowledge or a physical cone.
- **Recorded knowledge** K_i(e) is the evidence retained and admissibly
  available to the deciding participant at that event. An event on the causal
  path is not necessarily observed as a fact, retained, trusted or readable
  by that participant. Distinguish known, unknown, untrusted and stale.
- **Decision context** X_i(e) is the local projection: relevant observed
  Source values, ISRE, machine/CES activation, OSRE and its adjudication,
  pending obligations, policy/epoch and asset or agent references, as
  applicable. Distinguish the deciding PE or RE and the precise event when
  its context was captured. A paired context view is a provenance-linked
  reconstruction, not an atomic read across both processes.
- **Future causal reach** F_i(e) = {b | e -> b} on a completed event history.
  Before the future occurs, a *potential* reach graph follows possible
  machine writes, permitted dispatch and inter-deployment exchanges; it is
  an over-approximation with unknowns, not a prediction or proof of causation.

The observable event graph is a partial reconstruction of these cones. Missing
edges remain unknown. Causal reach is different from interventionist proof
that a particular action caused an observed outcome.

#### B2.1. K-lines as expressions of historical cones

The existing K-line implementation is the historical evidence substrate, not a new recording service. The canonical surface (v1.6.2, K-line and ISRE composition sections) defines `K-line(M,m..n)` over a finite committed-step window, with activeBefore, ordered ISRE/OSRE trajectory, and activeAfter. A machine's OSRE contribution is distinct from the engine's final arbitrated OSRE. Corpus fingerprint, machine identity, RE UUID and commit anchor replay to the originating instance and corpus. PE ISRE composition joins on (RE UUID, commit) and supplies Source provenance where retained.

A K-line is bounded by an interesting ISRE flow, not necessarily the initial/final events of a single CES. The window contract includes departure, entry and continuation; interest is a histogram of per-step deviations from rest, not a time metric. Machine chains and feedback can connect episodes. Phase-1 window and composition work is tracked as closed in [CI#603][ci603], [CI#911][ci911], [CI#917][ci917] and [CI#972][ci972]; inspect revision-specific coverage rather than assuming all specified windows have shipped. Flow windows are phase 2 in the surface. Capture is opt-in; finite spans, retention, resets and partial captures limit coverage. Verified archives are read-only evidence; sandbox replicas have separate identity.

For a decision event, express its historical cone as retained K-line fragments and upstream observations linked by the existing event graph. Show episode spans as observed, contributing fragments as connected only when provenance establishes the edge, absent fragments as unknown (not zero). A matching cell or machine name is not a causal edge; similarity supports comparison, not proof. Preserve instance-local clock and commit, corpus revision, shared-cell replay exclusions, and arbitrated vs pre-arbitration outputs. Cross-pair links require explicit send/receive or causedBy evidence, not scalar clock order. The historical cone can be reconstructed incrementally without a global time axis or equating the archive with the complete causal past.

Open v0.0.3 trace/reset and sandbox failures ([CI#1025][ci1025], [Machines#514][m514], [CI#1073][ci1073]) are existing dependencies, not justification for a second trace store. v0.0.4 dynamic corpus and sandbox work ([CI#1076][ci1076], [CI#1077][ci1077]) requires the projection to tolerate relocation while retaining the historical mapping and fingerprint. [CI#1078][ci1078] explores top-K K-lines and ISRE as shared memory; learned signals remain provenance-tagged observations, not governance authority.

### B3. A dynamic judgement boundary

At decision event e, define a candidate action a, alternatives local/advisory/
delegated, and domain-specific decision deadline d(a). A candidate is locally
actionable only if its policy, authorization, source freshness, resource and
outstanding-obligation constraints permit it. External advice is feasible if
it can be requested, returned, validated and acted on before d(a), with enough
context and acceptable confidentiality. Compare expected improvement against
delegation costs only among permissible feasible alternatives. Life-safety, mandatory protective behavior, fail-safe latches, explicit denial, revocation and hard interlocks are constraints, never utility terms. If a safety-critical gate cannot be verified, follow the declared protective disposition and escalation path, not an optimistic discretionary decision.

Proposed evaluation (not normative until reviewed):

```
T_external = T_context + T_transport_out + T_reason
             + T_transport_return + T_verify + T_apply

net_value = E[U_external - U_local | K_i(e)] - C_delegation
```

Observe that a deadline and a cost are different dimensions; use declared
units and comparable utility, or record "not comparable/unknown" rather than
inventing a score. If parallel operations overlap, measure critical-path
elapsed time instead of summing them. Local deadline comparisons use a local
monotonic clock and declared leases; never infer seconds from Lamport ticks.
A distributed deadline uses a separately validated timing contract and
uncertainty bounds, not an assumption of wall-clock synchronization.

A positive net value does not grant authority. A deadline miss does not grant
local permission. Define the judgement bubble as the context-specific set
of decisions best resolved locally, including choices to abstain, maintain a
declared safe state, or defer; mandatory external approval cannot be bypassed.
Choose no new action when there is no authorized feasible alternative.
A policy-approved outcome distinguishes LOCAL, ADVISE, DELEGATE,
STAGE_AND_WAIT, ESCALATE, DENY and DOMAIN_FAIL_SAFE; these proposed labels
describe decisions and are not yet API enums.

### B4. Context boundaries and communications

```mermaid
flowchart LR
  S1[Local Sources] --> P1
  subgraph D1[Deployment A - own context]
    P1[PE A and local Guardian] <--> R1[RE A and machines]
  end
  S2[Local Sources] --> P2
  subgraph D2[Deployment B - own context]
    P2[PE B and local Guardian] <--> R2[RE B and machines]
  end
  P1 -->|Authorized A2A request| P2
  P2 -->|Verified response or verdict| P1
  P1 <-->|Bounded authorized exchange| AG[External advisor or human]
  P1 -.-> VIEW[Read-only causal evidence view]
  P2 -.-> VIEW
  R1 -.-> VIEW
  R2 -.-> VIEW
```

Each pair owns its perceptual/decision context. Neither the advisor, the CI
control plane nor Manager owns the union of participant knowledge.
A derived graph can combine evidence for an authorized analyst without
retrospectively making a deployment aware of any other event.

Use the existing PE-integrated A2A dispatch, ingress and Guardian boundaries
as applicable. An exchange carries an explicit scope, source revision and
evidence provenance; a receiving PE re-evaluates authorization, validity,
freshness and relevant local Source mappings before accepting any fact.
Responses, requests and advice do not directly mutate the RE, grant authority,
or create unapproved Source allocations. External providers without full
instrumentation remain boundary-observed only. Follow the transport profile
(TLS 1.3 and required service authentication); no new plaintext paths or
global context replication. A2A message and task identifiers are correlation
keys, not proof of a verified Source or action completion.

#### B4.1. Life-safety, fail-safe and governance fallback gates

A judgement bubble cannot authorize an action rejected by the local AI-Governance-Regime, PE Guardian or RE arbiter. Proposed precedence, subject to owner review and domain-specific safety analysis:

1. **Independent life-safety protection and hard interlocks.** Preserve independently validated protective behavior regardless of advisor, network, Manager, judgement scores or learned K-line signals. Identify declared `metadata.severity: "life-safety"` where applicable; respect clone-eligibility exclusions and the semantic guardrail's staged observe/warn/block policy. Do not invent severity from a machine name. The safe output is domain-defined; loss of data is not a sensor zero.
2. **Local deterministic governance and fallback.** Apply halt/revoke/deny and containment ahead of permit, using existing escalation and safe-state mappings. Missing, invalid, stale, contradictory or unverified evidence cannot grant a permit. Mandatory ACS decisions deny on split/unverifiable votes or decision failure per [CI#928][ci928]. An outage or expired advice cannot relax the gate. Denial of a new AI action must not suppress an independent protective service.
3. **Engine-level fail-safe assertion.** Reuse GOV-R25 in the canonical surface and arbiter contract: configured sparse `failSafeVector`, optional sorted `triggerCells` (positive OSRE triggers latch), explicit activate/release endpoints under `/api/engine/failsafe`. The configured active vector overlays post-L2 arbitration before OSRE commit, including zero cells, into live space and OSRE. The observable asserted state is active && configured (`engineFailSafeVectorAsserted`); unconfigured vectors do nothing, not evidence of safety. Reset/release clears active while retaining configuration under the current contract. Require authorized recovery and verify protective state/readback independently; no implicit authority to reset or release.
4. **Governed discretion.** Only after applicable gates permit it may local action, advice, delegation or a staged synthetic effect be considered. Domain policy, not utility or latency, selects escalation, hold, inhibit, isolation, controlled degradation or another defined protective disposition. No automatic resumption by a model.

Use the governance domain's currently defined GOV00–GOV17 machine attributes and outputs, not a second policy vocabulary:

| Machine / attribute | Fallback evidence |
| --- | --- |
| GOV00 aggregate verdict / `metadata.failSafeVector` | HALT_PROMOTION=1, REVOKE_EPOCH=1, PERMIT_DEPLOY=0, TRIGGER_INCIDENT=1. Aggregate halt/revoke/incident on asserted contributors; permit requires a permit contributor and no halt/revoke; idle is not permit. `latchedOutput:false` is distinct from the engine latch. Resolve symbolic names to the loaded corpus regions, never hard-code an old offset or use another deployment's layout. |
| GOV07 exposure-monitor trip | Current warning band 0.0201–0.05, trip band 0.0501–1 for three steps; revoke/incident and latch. Release needs rate at most 0.02, completed triage and distinct human approval. Machine-specific thresholds, not generic life-safety thresholds. |
| GOV08 TO1 gate/drift; GOV09 backlog | Gate/drift and consecutive samples control promotion; GOV09 backlog at least 0.80 for two samples halts/latches; release requires below 0.50 and triage. Use actual transitions, not advisor confidence. |
| GOV12 incident containment | K-line evidence export, containment and human-reviewed notice; stale or overdue is not a safe verdict. |
| GOV15 emergency override; GOV16 cross-domain cap | Narrow authorized override, bounded duration/revocation and explicit cap, not blanket bypass or permission to reset a life-safety latch. |
| Governance attributes / domain bus | Owner, runbook, escalation, SLA and `governanceSpec.agentCanResumeApproval:false` inform recovery. `publishedDomainBus: ai-governance-regime.verdicts` composes six declared fixture outputs via PE. GOV12/13/15 downstream roles do not establish implemented general cross-domain routing. |

Check actual corpus attributes, mappings and admission in JB-01. [Machines#568][m568] identifies cross-domain wiring, SLA ordering and governance review issues; [Machines#257][m257] tracks domain approval. Do not reinterpret inconsistent metadata as a valid SLA or treat accepted manifest status as individual-machine validation/admission. Domain integration gate code includes a fail-safe round trip and quiet-step OSRE checks; merged [CI#1080][ci1080] is evidence of work landed, not final release certification. Verify latch persistence, trigger/zero overlays, reset/release authority, missing evidence and preservation of independently defined protective outputs. Synthetic tests only; physical life-safety certification is outside this release.

#### B4.2. Trace contract

Use one canonical CI contract and runtime-local pointers if the design is
accepted. The proposed observable decision trace, to be specified not invented
in implementations, includes:

| Field group | Proposed content |
| --- | --- |
| Identity | PE and RE UUIDs; deciding participant; event identity and existing clock |
| Provenance | Existing causedBy / authenticated message correlation; explicit observed parent edges where supported; missing-edge indicator |
| Context | Corpus fingerprint, rule epoch/policy version where available, relevant Source/ISRE reference, K-line and OSRE references; scoped hash rather than raw private context |
| Decision | Candidate/alternatives, permitted scope, decision category, reason codes; confidence and unknowns |
| Timing | Local monotonic elapsed measurements, lease, deadline outcome; separate committed-step count |
| Authority | Obligations, transfers, exposure units, staged effect/verdict reference when supported; machine severity, gate verdict, latch/asserted state, fallback reason, recovery authorization and policy/corpus revision |
| Completion | Verified disposition, fold event, correlated readback if relevant; no success inferred from transport acknowledgement |

All fields are provisional extensions; the baseline audit must identify the
existing records that already supply them, compatibility constraints and
what must be added. Do not duplicate K-line or ISRE stores, source telemetry,
or sensitive agent transcripts. Reference by existing (RE UUID, commit) join
for K-lines and PE ISRE composition. Capture remains opt-in as currently
specified. Record explicit coverage gaps due to retention, export, redaction,
untrusted peers or capture disabled. Store durable non-sensitive evidence in
its owning repo and private event evidence in the approved protected store.

### B5. Governed exposure in a distributed cone

Extend the existing cone-of-awareness research rather than inventing a
separate risk calculus. For each unresolved consequential obligation o with
initial integer allowance mu(o), only if B2/margin-window and split-budget
rules are approved and implemented:

```
sum_i held_i(o) + sum_m in_transit_m(o) + consumed(o) <= mu(o)
```

This is an invariant for each obligation; it is not a guarantee about severity
of harm, probability of harm, or every action in the environment.
In the conservative design, admission atomically consumes its required unit
for every applicable outstanding obligation; dispatch transfers, rather than
copies, units; receive credits only once per authenticated transfer identifier.
Ambiguous outcomes cannot mint refunded units. On a crash or partition retain
the transfer/consumption record or quarantine the uncertain allowance.
Concurrent obligations do not implicitly cancel one another; the owner must
choose a multi-obligation policy before implementation. Default fixtures and
undeclared domains use zero consequential autonomy.

Verdicts become known at a participant only when the verified verdict is
folded into its causal past. A late verdict must not retroactively mark earlier
decisions as informed. A lease expiry cannot be read as safe. Stageable effects
wait for a valid, context-bound safe verdict and are discarded on hazard or
expiry; other currently unauthorized actions are denied. Exhaustion invokes
an approved domain policy or fail-safe (B4.1), not a generic invented actuator output. GOV07's monitor/latch and GOV00's fail-safe vector provide existing governance evidence, not proof of the proposed distributed conservation mechanism. No allowance applies to actions forbidden by life-safety or mandatory approval gates.

As in the research, whole-cone and commit-safety bounds are conditional:
complete mediation, correct declared hazard recognition, timely observable
or correctly classified verdicts as applicable, margin coverage, atomic
admission and receive-once conservation, plus safe staging semantics.
A projection may conflate hazardous and harmless contexts. A finite exposure
bound does not establish safety outside those stated assumptions. Prove
invariants on synthetic executions; preserve a clear separation between
observed evidence and hypotheses. Do not claim deployed split budgets,
complete mediation or general hazard safety from the existing design paper.

### B6. Observation and experimental method

Use Manager for an authorized read-only visualization of per-deployment
lanes, PE/RE event sequence, cross-boundary message arrows, observed causal
past/future, missing edges, policy decisions, elapsed time and reviewed budget
obligations. Mark projected future distinct from realized future. Never impose
an artificial global chronology or implement a central Guardian in Manager.
Use the existing archive and sandbox replica identity/isolation rules for
replaying evidence against alternative advisory policies without touching a
live source instance.

#### Universe view — Manager #393: fleet-scale operations

[RealityEngine_Manager#393][mgr393] specifies the fourth top-level read-only Universe view alongside Machines, Perception and K-lines. Its base scope remains every registered voter and follower, status, RE clock, machine counts by category, active/just-matched events, PE step, set-cell count and Sources. Choose running instances to compare. Compare loaded corpora by machine name and input/output regions, marking absence or differing regions without judging operational differences. Show assembled input-space strips and Source regions, differences, Reality Events by machine, latest ISRE entries and the suite-scoped localAI panel (Manager #298). Use the proposed three read routes in #393 over lane TLS: `GET /api/universe`, `GET /api/universe/:id/machines`, `GET /api/universe/:id/perception`. Catalog/corpus loading stays elsewhere (CI #973).

**Implementation alignment (Manager main, reviewed 2026-12-16).** The current [App][mgrapp] routes three views through [ViewNav][mgrnav]; Universe is not yet present. Match the default dark [design tokens][mgrtheme], monospace, compact table layout and runtime colors rather than inventing a different application shell. [EngineSwitcher][mgrswitch] uses `GET /api/engines` and `POST /api/engines/active`; only a running instance can be active. `GET /api/engine/:id/clock` supplies separate RE and PE lamport, commit and resettable step fields. Preserve the current store's per-instance machine selection, aligned RE/PE targeting, engine-switch and engines-changed events. Manager prefers the instance registry through `RE_REGISTRY_URL`. No alternate browser-to-engine path. The current menu polls health and clocks per displayed row; do not copy that unbounded polling pattern to a fleet.

**Mesh-first layout and semantic zoom.** Make the directed graph the primary Universe navigation surface. Keep the compact searchable inventory as a secondary, synchronized view for bulk discovery and accessibility, not the primary visual metaphor. The deployed corpus of each PE/RE instance is a directed mesh of its own, using the existing [MachineGraphView][mgrmesh] and [machine domain definitions][mgrdomains]: domain-colored hulls, machine nodes (cards or compact circles), bus diamonds, dispatcher/portal symbols, PE Source arcs, mapping-overlap arrows, semantic lane filters and the existing zoom/pan and tooltip conventions. Preserve existing 2D/3D and machine/CES drill-down in the Machines view. The Universe composition is new, not a claim that the current active-engine graph supports multi-instance routing.

Three navigable levels:

1. **Universe / clusters.** Aggregate nodes by runtime/role or explicitly declared deployment grouping, with registered, fresh, stale, stopped and observed fail-safe counts. Show inter-instance directed links only from a known declared interface or observed exchange, labeled by type, count, scope and coverage. Group membership is not an edge. Aggregate status is not regression agreement. At broad zoom, use a summarized mesh glyph or collapsed group; avoid rendering every machine in every corpus. Keep the searchable inventory equivalent to all registered instances, including non-running ones.
2. **Instance / deployed corpus.** Expand a bounded selected neighborhood (one/two hops, explicit selected peers, or user-configured cap). Each instance is an independent mesh/hull identified by its instance ID, PE/RE participant UUIDs, role, runtime and corpus fingerprint. Use actual loaded machine graph nodes and source/output regions, not a canonical reference corpus; support differing mappings and absent machines. Multi-instance graph keys include instance identity and corpus revision; never join nodes by machine name alone. Select a mesh to open its read-only detailed instance summary; select a machine to open the existing machine/CES detail or evidence, and select an edge for its provenance/mapping/authorization. An explicit "Open Machines" action uses the existing running-instance switch and pair alignment; read-only graph inspection does not silently switch the active engine.
3. **Decision / temporal focus.** Select a decision event or K-line within a mesh. Overlay its recorded historical causal cone, potential future reach, and judgement cone/bubble. Follow a verified directed exchange to the source/recipient mesh, retaining the decision anchor, selected neighborhood, breadcrumbs and pinned peer selection. Inspect current loaded corpus separately from historical source-pinned mappings, and allow a read-only history/commit range. Show full participant clocks, category counts, Source list and set cells, recent ISRE, active/matched machine events, capture coverage, verdict/latch state, obligations and fallback evidence in the inspector as available. Full corpus comparison and source strips remain available in its tabs; localAI remains universe-scoped.

#### Cone and bubble overlays on the directed mesh

This is a proposed projection, not a spatial model or claim that every instance has the same timing or authority. For a decision event e in instance i:

- **Structural topology (thin neutral arrows):** existing machine graph mapping overlap, bus and source arcs represent possible data flow. A cross-instance declared interface is a separate edge type; it must not be inferred from matching regional offsets in different spaces. No structural arrow alone establishes that an event occurred or caused another.
- **Historical causal cone (cyan translucent envelope and solid directed evidence edges):** activate only paths supported by retained K-lines, PE ISRE composition, committed OSRE or authenticated send/receive / causedBy evidence, with explicit direction from source event to recipient event. Show event identities, local logical/commit counters, corpus mapping and coverage in the edge inspector. Highlight only the known portion, hatched unknown gaps, and no inferred cross-instance edge from Lamport ordering.
- **Potential future cone (dashed green envelope/arrows):** show reachable machine outputs, declared links and possible downstream events conditional on mediation, policy, available evidence and time. Keep realized effects vs possible influence separate. Mark a rejected transition at the actual gate; a faded continuation beyond the blocker is hypothetical, not a message sent. No claim of interventionist causation or numerical probability.
- **Judgement cone (violet, decision-anchored fan):** proposed time-/consequence-bounded projection of locally permissible decision transitions/reach under B3/B4, with declared deadlines, freshness, outstanding obligations and fallback gates. The **judgement bubble** is the current instance's governed discretionary context enclosing that projection; a judgement cone is not the whole causal cone, and its extent is not inferred from elapsed Lamport ticks, confidence or graphics geometry. A local protective/containment disposition may remain permissible even when discretionary deployment or delegation is denied. Unknown policy/authority is not a permit. Illustrative geometry has no physical scale.
- **Intersections:** visually highlight a proven directed message edge entering another mesh and the receiver's independent judgement context. A candidate crossing another bubble is evaluated by the receiving PE/Guardian and RE, with explicit observed or hypothesized gate status; overlapping hulls are not shared memory, shared authority or proof of an exchange. A blocked or expired candidate terminates at the appropriate gate, not a destination effect. Concurrent/unknown relationships and distinct participant clocks remain explicit. A visual graph layout is not a chronological axis; any temporal rail uses local event order and provenance-linked transitions only.

The inspector is a read-only evidence navigator. It must distinguish machine input/output regions and structural readiness from actual pre-arbiter contribution, committed arbiter output and independently verified physical effects (if any). The mock-up's go-07 decision receives a fixture observation from cpp-04, traverses a local governance bus, shows a GOV00 halt/revoke decision, and a prospective downstream route to rust-03 blocked at its depicted gate. Only the depicted recorded edges are observed in the synthetic example; the machine wiring and projected outputs are not claims of deployed domain integration. Stale lsp-12 is visible but its current link state is unknown. Use separate overlays and legend switches, never color alone, so the user can trace each relationship without visually merging the three concepts.

![Draft Universe directed mesh: instance corpus hulls, verified historical influence, potential future reach with blocked edge, judgement cones/bubbles and selected decision inspector](assets/judgement-bubbles-universe-mockup.svg)

The 128-instance illustration uses invented counts, IDs, machine connections, events and policy dispositions; it is not a deployed inventory or a claim about the five-runtime regression quorum. The existing Manager graph visual vocabulary comes from source; the multi-instance graph, semantic zoom, causal/judgement projections, selection/inspector and scoped handoff are proposals. At scale, use the secondary inventory for discovery, exceptions, stable filters and explicit comparison pins; it preserves the previous draft's dense rows and no card-per-instance grid.

![Alternate fleet inventory: grouped records, exception counters and selected instance inspector](assets/judgement-bubbles-universe-inventory-mockup.svg)

**Control without a second control plane.** #393 stays read-only; Universe is the operator's discovery and targeting view. It can link to the existing operational views with visible scope, not execute a mutation. Separate read comparison pins, the single active instance and an explicit operation target set. Never use a filtered list, comparison set, hidden selection or active engine as an implicit bulk-write scope. Pin the exact instance IDs (and participant UUIDs when known) before review, revalidate status/capability and authority, and require fresh confirmation if identity or eligibility changes. A control view may start with candidate IDs from Universe, but the operator chooses its action scope separately. Proposed workflow:

| Existing surface | Current capability | Fleet adaptation proposal |
| --- | --- | --- |
| [EngineSwitcher][mgrswitch] / Machines / Perception | Active running instance; aligned RE and PE routes, per-instance machine selection; PE management | Open selected running instance only after successful switch/readback; distinguish navigation control from action, do not broadcast PE push/reset/config. |
| [Visualizer Settings / Engine instances][mgrinstances] (#390, CI#963) | Add Rust or Go through the CI hook; stop a specific Rust/Go instance through existing routes. Other runtimes start/stop with their universe. | Search/inspect targets; retain per-instance capability and lifecycle confirmation; surface regression-quorum impact when applicable. No broad bulk start/stop or new launch API. |
| [K-lines panel][mgrklines] (#372) | Capture both halves, per instance or all; knobs per instance; archive; scheduled captures/re-runs; per-target readback | Add selected-target review using existing `POST /api/kline-panel/capture {on, instances?}`, archive and schedule target support; explicit nonempty ID list, never omit the list for filtered targets. Preserve capture-on interruption warning. Knobs remain scoped per instance. |
| [Settings / Agentic workflow][mgrframe] (CI#972) | Frame starter role/off/self/oracle/delegate per PE; PE reads back refusal. Frame selection applies to every PE. | Filter and inspect per PE with target and role shown; global frame selection stays visibly global and separately reviewed; do not infer per-selection semantics for the existing all-PE API. |
| Governance and fail-safe | Domain gates and engine-local authority, B4.1 | Show observed state and supported evidence; no Universe release/reset, universal stop, or bypass of independently validated protective systems. |

![Draft K-lines fleet control: explicit reviewed capture targets, excluded rows, existing route, per-half readback and partial result](assets/judgement-bubbles-fleet-controls-mockup.svg)

The scoped control mock-up illustrates a prospective scoped control view (three operation targets independently chosen, not the focused graph or comparison pins). Its capture route, existing K-lines sections and scoped ID array are current; scope handoff, preflight/review, bounded concurrency, operation status and richer partial result UI are proposals. Do not equate a successful request to a confirmed RE/PE state; show refused, unsupported, timed out, unknown or partially applied independently. Do not blindly retry ambiguous mutations; re-read first and review remaining targets. No lifecycle or fail-safe control is part of this selection.

**Scale engineering and acceptance.** First retrieve compact, bounded summary data through the Manager same-origin backend. Proposed contracts should support independently paced registry and status refresh, bounded parallel lane-TLS reads, per-instance timeouts, cache/freshness/coverage metadata, incremental refresh with cancellation/backoff, and paging or windowed rows. Use semantic zoom, collapsed groups, bounded-hop expansion, incremental layout updates, and per-neighborhood graph budgets for nodes/edges; cache by instance/corpus revision and do not load/render all deployed meshes simultaneously. The existing `/api/machine-graph` is active-instance scoped; multi-instance snapshots require an approved read-only route or derivation from scoped #393 data, never repeated active-engine switching or browser-to-peer access. With one stale peer the inventory remains usable and names it. Fetch detailed machine lists, source vectors, events, clocks and K-line data only for the selected inspector/bounded comparison; prefer bounded ranges and server-side summaries to loading whole archives. No unbounded N × full-corpus polling, browser direct peer connections or unbounded parallel mutations. Confirm that a scope cannot widen through pagination, filtering, a registry change, missing ID or omitted targets. Verify selected-target commands and per-half readback against the existing API in isolated fixtures. Support keyboard navigation, text alongside severity colors, stable selection across refresh, and link back to the matching operational view. Test representative synthetic inventories of 50, 128 and 1,000 entries, mixed runtime/role and corpus, unreachable/stopped/unsupported peers, partial data and partial action results. Record request rates, bounded concurrency, rendered rows, graph nodes/edges, layout/frame time, interaction latency, response distributions, cache age, memory and time to find/inspect an exception. Choose performance budgets with the owner after baseline; these are proposed test sizes, not verified production capacity. With G0–G3 and B4 hard gates intact, no UI failure or fleet scale increases discretionary authority.

Initial synthetic experiment: two specialized deployments with disjoint
corpora coordinate via authenticated fixture messages; one observes events
and the other produces a bounded recommendation. Compare local-only vs
advisory vs delegated alternatives as the response delay and context
completeness change. Record deadlines, verified context, decision outcome,
advisory benefit using a declared fixture objective, and any outstanding
obligation. Repeat identical workloads across the five voting implementations
in CI regression. No live external actuation or health data in release
acceptance for this feature. An energy/BACnet simulated provider can be a
follow-on fixture, contingent on its separate readiness and admission work.

---

## Part C — Proposed release-v0.0.4 development plan

This plan is a candidate addition to [ReleaseRoadmap.md][roadmap], not a release commitment. The 2026-12-16 open v0.0.3 milestone inventory yielded 76 issues; the list below identifies relevant blockers rather than replacing that milestone. Owner direction in [CI#1076][ci1076]: no new implementation before v0.0.3 ships. Prior to that cut, restrict this proposal to documentation, read-only inventory and coordination of already authorized v0.0.3 work. Do not move, duplicate or close existing issues here.

### v0.0.3 carry-in — release gates owned by existing issues

| Gate | Existing issue tracks (open at review) | Exit evidence needed for JB work |
| --- | --- | --- |
| G0 — release/quorum and standalone corpus | [CI#839][ci839], [CI#842][ci842], [CI#1024][ci1024]; Rust#116, Scala#261, LSP#242, CPP#247, Go#68 | Owner reconciles promotion and release scope with five-voter contract; pinned corpus identity and certifying runs; TS follower separate. |
| G1 — K-line/trace and replay | [CI#1025][ci1025], [Machines#514][m514], [CI#1073][ci1073] | Join traces after reset and exercised runs, restore/snapshot/sandbox paths on correct install PKI, record missing evidence explicitly; no skip presented as pass. |
| G2 — agent boundary and governance | [CI#841][ci841], [CI#850][ci850], [CI#928][ci928], [CI#847][ci847], [CI#934][ci934]; [Machines#568][m568], [Machines#257][m257], Machines#369, localAssetStorageStack#40 | Existing A2A/MCP/ACS and semantic guardrail gates, verified admission and deny semantics; reconcile domain attributes, owner recovery and live fail-safe evidence before discretionary action. |
| G3 — secure stable release lanes | CI#668, #730, #1037, #1014, #854, #1039; CI#835, #636, #564, #563, #317 | Relevant TLS/PKI, startup, locks, gate ordering, drift and transport failures resolved or explicitly dispositioned by release owner; no insecure alternate read lane. |

Gate disposition means cite pinned release evidence or explicit owner-approved deferral, and carry forward the affected capability as disabled/not admitted. A life-safety or mandatory authorization failure cannot be waived by this feature. Closed K-line, clock and composition issues are baseline reuse rather than fresh implementation tasks.

### Proposed release-v0.0.4 work packages

| ID | Package / owners | Dependencies and existing issue alignment | Acceptance / next action |
| --- | --- | --- | --- |
| JB-01 | Baseline and issue sweep — CI, Machines, runtime owners, Manager | G0–G3; read-only inventory now | Identify actual API/machine attributes, release vs main revisions, K-line capture/joins, certifying evidence, unresolved admission and gate statuses. Update this dependency map as the v0.0.3 cut approaches. |
| JB-02 | Canonical context, evidence and fallback contract — CI, Machines | JB-01, shipped v0.0.3, owner review; CI#1076, Machines#557 domain linker | Approve pair identity, historical episode projection, decision trace, hard safety gates, corpus relocation, data minimization and recovery policy; no competing governance or K-line API. |
| JB-03 | Historical cone read model — CI tooling/runtime adapters | JB-02, G1; CI#1076/#1077 | Existing clocks, K-line/ISRE join and source pointers; preserve archived maps under relocation, distinct sandbox identities, explicit unknown edges; replay test. |
| JB-04 | Observe-only decision and fallback instrumentation — five PEs, Machines | JB-02/03, G2/G3; reuse A2A/ACS/arbiter | Record local/advice/deny/stage/fallback, elapsed times, actual GOV00/07 and latch evidence, no live mutation path or invented policy. Test denied/absent/late advice, missing data and recovery authorization with fixtures. |
| JB-05 | Conditional governed exposure/staging research — CI, Machines, runtimes | JB-02/04; owner approval, existing GOV07 and GOV16, CI#1076 linker | Prove atomic admission and conservation under duplicate, retry, crash, partition, multiple obligations, expiry and late verdict; default zero allowance; never override safety gates. Defer unless evidence and scope approved. |
| JB-06 | Fleet-scale Universe and scoped operational handoff — Manager | Existing [Manager#393][mgr393], #390, #372, #298; JB-03/04, read lane TLS | Directed mesh navigation reusing Manager graph semantics, grouped/filterable alternate inventory, bounded semantic zoom and lazy detail, independent active/compare/action scopes, separately distinguished structural/historical/future/judgement edges and gate evidence; bounded polling, scale fixtures and partial failures; Universe remains read-only. Existing control views own any scoped action; verify exact target review, per-half readback and no implicit bulk scope. |
| JB-07 | Synthetic experiment, parity and replay — CI, Machines, five voters | JB-03/04/06, G0–G3; CI#1077 sandbox and [CI#1078][ci1078] learning work as applicable | Five-voter canonical agreement on identical fixtures, non-voting follower deviations; validate fail-safe vectors, reset/release, quiet-step OSRE, archive/replay and orthogonal local vs advisory benefit; learned inputs cannot override gates. |
| JB-08 | Documentation and release evidence — CI and repo owners | JB-07, owner review | Update roadmap, canonical pointers and release notes; label experimental/disabled capabilities, pin evidence and publish reviewed narrative separately if approved. |

### Proposed release scope and dependencies

- **Before v0.0.3 ships:** JB-01 read-only and documentation only; use existing milestone issues for fixes and certifications. No new behavior from this proposal.
- **Core v0.0.4 candidate:** JB-02/03/04/06/07/08: read-only historical cone projection, observation of decision provenance and fallback, synthetic evaluation, Manager Universe integration. Coordinate corpus relocation/linker with #1076, sandbox with #1077, not parallel implementations.
- **Conditional:** JB-05 and any neural/learned advisory integration with #1078 depend on owner review, verified mediation and gate semantics. Ship passive observation if not ready.
- **Out of scope:** production actuation, clinical/financial autonomy, physical life-safety certification, automatic cross-domain authority, global knowledge and public deployment of experimental UI. Energy infrastructure and BACnet remain independently scoped.

### Acceptance matrix and measurement

| Scenario | Required evidence |
| --- | --- |
| Pair identity, restart, reset | Distinct PE/RE UUIDs and histories; no clock reissue; resettable step is never mistaken for durable event identity |
| Causal ordering/concurrency | Known send/receive arrows reproduced; unrelated events remain concurrent or relation unknown; scalar Lamport ordering alone creates no cross-participant edge |
| Two specialized pairs | Different corpora/contexts stay isolated; only authorized exchanges and validated Sources enter recipient context; no operational all-engine agreement requirement |
| Delayed/absent/untrusted advice | Deadline, freshness, missing edge and denial/defer reasons recorded; no retroactive knowledge or implicit authority |
| Life-safety / fail-safe | No discretionary override; deny on missing mandatory gate; configured vector assertions and explicit zero overlay, quiet-step behavior, isolated safe-state fixture, authorized release and readback; unconfigured is not safe |
| Historical K-line cone | Committed-step boundaries, pre/post state, Source provenance and arbitration distinguished; reset/entry/continuation and archived relocation evidence; missing edge unknown |
| Universe comparison and fleet scale | All registered voters/followers, mesh-first semantic zoom with bounded neighborhood, compact alternate rows, 50/128/1,000 fixture entries; differing/absent corpora and regions marked without judgement; explicit read-only scope, separate clocks, observed vs structural vs possible edges, judgement gates and coverage, bounded requests and responsive inspector |
| Scoped control handoff | Active engine, comparison pins and reviewed operation IDs independent; only existing authorized routes, explicit nonempty targets, changed/stale/unsupported targets visible, bounded concurrency; partial/refused/unknown RE/PE readback does not imply success |
| Replay and archive | Source evidence remains unchanged; replica uses its own identity; pinned revisions and fingerprints; incomplete coverage visible |
| Exposure/staging (JB-05 only) | Conservation checked over all branches, duplicate transfers credit once, uncertain recovery cannot refund without proof, expired/unsafe staged effects do not commit |
| Privacy / authorization / transport | No unauthorized context disclosure or Source write; declared TLS profile/peer identity; capture/redaction/retention tested |
| Regression vs deployment | Canonical semantic fixture outcomes agree 5-of-5 in CI regression; identity/timing variation normalized per contract but individually measured; non-voting follower reported separately |

Report distributions (p50/p95/p99 and sample count) for observation-to-decision,
request/response verification, decision-to-acceptance and deadline misses;
use committed steps between opening obligation and observed folded verdict,
not logical-clock deltas as time. Measure trace storage and runtime overhead,
capture-disabled behavior, unknown edge rate, stalls, late responses, utility
against the fixture oracle and conditional budget conservation violations.
Establish baselines and owner-approved targets **before** claiming performance
or safety. No invented latency SLA or throughput target is part of this draft.

### Owner decisions needed before implementation

1. Confirm v0.0.4 core and conditional scope, and whether the public essay
   is to be published separately after review.
2. Confirm the unit of accountability is a PE/RE deployment with distinct
   participant identities and no central global decision context.
3. Select domain fixture(s), utility/cost metric, abstention and mandatory
   approval policy; approve timing and coverage targets after baseline.
4. Decide B2 adoption, conservative budget split policy, multi-obligation
   semantics, hazard coverage and recovery/expiry rules. These are unresolved
   design choices in the governance research.
5. Review the B4 gate precedence, life-safety and recovery policy with relevant domain owners; confirm which governance artifacts are admitted, and what fallback evidence the Universe view may show.
6. Approve what trace data may cross deployment boundaries and what remains
   local, protected, redacted or excluded.

### Codex handoff

Start JB-01 only (read-only until v0.0.3 ships). Read [AGENTS.md](../AGENTS.md), [CLAUDE.md](../CLAUDE.md)
and the engineering contract. Fetch current main and inspect read-only;
pin repos and source revisions, identify existing APIs/gates and evidence
gaps, and publish a durable baseline report through a branch/PR. Stop before
contract, protocol, code or policy changes until v0.0.3 ships and JB-02 scope is reviewed.
Do not operate production devices or alter an unrelated live universe. Preserve
historical evidence, use task-owned isolation and run relevant gates locally
before merge; report skipped tests, ancillary findings and unresolved authority
as the engineering contract requires. ChatGPT can review the inventory,
authority mapping and dependent PRs; Codex executes local verification.

---

## References and provenance

External sources:

1. H. Asirvatham and E. Mokski, [The judgement bubble][essay], 2026-12-15.
2. L. Lamport, [Time, Clocks, and the Ordering of Events in a Distributed
   System][lamport], Communications of the ACM 21(7), 1978, pp. 558–565.

RealityEngine source documents (living authorities; pin actual revisions in
JB-01). The research baseline v0.19 is a historical research draft and must
not supersede later owner decisions:

- [Canonical Surface Specification][surface], v1.6.2 (2026-12-14).
- [RealityEngine machine concept][machine] and [RE/PE operations][operations].
- [Governance research v0.19][baseline], §5 and propositions 2–6;
  [AI Governance Regime specification][governance], implementation vs design.
- [A2A/ACS roadmap][a2a], [Sandbox experiments][sandbox],
  [Quorum Contract][quorum], [Engineering Contract][engineering],
  and [Release Roadmap][roadmap].
- [BACnet remaining work][bacnet] for independently scoped v0.0.4 provider
  dependencies.

[essay]: https://openai.com/index/the-judgement-bubble/
[lamport]: https://lamport.org/pubs/time-clocks.pdf
[surface]: ../SURFACE_SPEC.md
[machine]: ../MACHINE_CONCEPT.md
[operations]: https://github.com/jateeter/RealityEngine_Machines/blob/main/docs/REALITY_PERCEPTION_OPERATIONS.md
[baseline]: https://github.com/jateeter/RealityEngine_Machines/blob/a253f5aba066a5af022f9159abd122d239dc0668/machine_factory/domains/ai-governance-regime/intake/BASELINE-V0.19-NIST.md
[governance]: https://github.com/jateeter/RealityEngine_Machines/blob/main/machine_factory/domains/ai-governance-regime/SPECIFICATION.md
[a2a]: OWASP_ACS_ROADMAP.md
[sandbox]: SANDBOX_EXPERIMENTS.md
[quorum]: QUORUM_CONTRACT.md
[engineering]: ENGINEERING_CONTRACT.md
[roadmap]: ReleaseRoadmap.md
[bacnet]: BACNET_REMAINING_WORK.md

[ci839]: https://github.com/jateeter/RealityEngine_CI/issues/839
[ci842]: https://github.com/jateeter/RealityEngine_CI/issues/842
[ci1024]: https://github.com/jateeter/RealityEngine_CI/issues/1024
[ci1025]: https://github.com/jateeter/RealityEngine_CI/issues/1025
[ci1073]: https://github.com/jateeter/RealityEngine_CI/issues/1073
[ci841]: https://github.com/jateeter/RealityEngine_CI/issues/841
[ci850]: https://github.com/jateeter/RealityEngine_CI/issues/850
[ci928]: https://github.com/jateeter/RealityEngine_CI/issues/928
[ci847]: https://github.com/jateeter/RealityEngine_CI/issues/847
[ci934]: https://github.com/jateeter/RealityEngine_CI/issues/934
[ci603]: https://github.com/jateeter/RealityEngine_CI/issues/603
[ci911]: https://github.com/jateeter/RealityEngine_CI/issues/911
[ci917]: https://github.com/jateeter/RealityEngine_CI/issues/917
[ci972]: https://github.com/jateeter/RealityEngine_CI/issues/972
[ci1076]: https://github.com/jateeter/RealityEngine_CI/issues/1076
[ci1077]: https://github.com/jateeter/RealityEngine_CI/issues/1077
[ci1078]: https://github.com/jateeter/RealityEngine_CI/issues/1078
[ci1080]: https://github.com/jateeter/RealityEngine_CI/pull/1080
[m514]: https://github.com/jateeter/RealityEngine_Machines/issues/514
[m568]: https://github.com/jateeter/RealityEngine_Machines/issues/568
[m257]: https://github.com/jateeter/RealityEngine_Machines/issues/257
[mgr393]: https://github.com/jateeter/RealityEngine_Manager/issues/393

[mgrapp]: https://github.com/jateeter/RealityEngine_Manager/blob/main/visualizer/frontend/src/App.tsx
[mgrnav]: https://github.com/jateeter/RealityEngine_Manager/blob/main/visualizer/frontend/src/components/ViewNav.tsx
[mgrtheme]: https://github.com/jateeter/RealityEngine_Manager/blob/main/visualizer/frontend/src/styles/viz.css
[mgrswitch]: https://github.com/jateeter/RealityEngine_Manager/blob/main/visualizer/frontend/src/components/EngineSwitcher.tsx
[mgrinstances]: https://github.com/jateeter/RealityEngine_Manager/blob/main/visualizer/frontend/src/components/EngineInstancesSection.tsx
[mgrklines]: https://github.com/jateeter/RealityEngine_Manager/blob/main/docs/KLINE_PANEL.md
[mgrframe]: https://github.com/jateeter/RealityEngine_Manager/blob/main/visualizer/frontend/src/components/AgenticWorkflowSection.tsx

[mgrmesh]: https://github.com/jateeter/RealityEngine_Manager/blob/main/visualizer/frontend/src/components/MachineGraphView.tsx
[mgrdomains]: https://github.com/jateeter/RealityEngine_Manager/blob/main/visualizer/frontend/src/components/machineDomains.ts
