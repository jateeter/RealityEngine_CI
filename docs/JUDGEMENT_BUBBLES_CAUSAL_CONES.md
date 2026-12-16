# Judgement Bubbles and Causal Cones
## A framework for temporally bounded autonomy in distributed intelligent systems

**Draft 0.1 — 2026-12-16.** Discussion manuscript, proposed design and candidate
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
| [Governance research v0.19][baseline] §5, [domain specification][governance] | Cone of awareness, consequence margin, outstanding obligations, conditional exposure bounds, split budgets and stageable actions | Research/design source; do not claim all mechanisms are implemented |
| [A2A/ACS roadmap][a2a] A9–A12 | Per-instance PE-integrated runner and Guardian, ingress/egress; no central Guardian | Reuse boundary and verify readiness; don't create a parallel agent gateway |
| [Sandbox experiments][sandbox] | Isolated replicas, source-pinned K-lines, replay without modifying source | Reuse for comparative experiments, subject to coverage |
| [Engineering][engineering] and [quorum][quorum] contracts | Specialized deployment; parity in regression; five voting runtimes and non-voting TS PE | Binding constraints; not changed by this proposal |

The previous research draft reports older voting status and design gaps.
The current quorum contract supersedes its voting-set description: C++, LSP,
Scala, Rust and Go must agree 5-of-5 in applicable regression; Manager's
TypeScript PE is a non-voting follower. None is a reference implementation.
No runtime is required to conform to another instance's specialized corpus
during an operational deployment.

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

### B3. A dynamic judgement boundary

At decision event e, define a candidate action a, alternatives local/advisory/
delegated, and domain-specific decision deadline d(a). A candidate is locally
actionable only if its policy, authorization, source freshness, resource and
outstanding-obligation constraints permit it. External advice is feasible if
it can be requested, returned, validated and acted on before d(a), with enough
context and acceptable confidentiality. Compare expected improvement against
delegation costs only among permissible feasible alternatives.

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
| Authority | Obligation and transfer identifiers, available/consumed exposure units, staged effect/verdict reference when supported |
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
an approved domain policy or fail-safe, not a generic invented actuator output.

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

This plan is a candidate addition to [ReleaseRoadmap.md][roadmap], not a
statement of committed release contents. Protect v0.0.3 certification and
existing v0.0.4 obligations. The planned cut is evidence-driven, not a date.
Every task below is OPEN; convert to issues under the v0.0.4 milestone after
owner scope approval. Record task ID, issue, PR, pinned revisions, test/run
identity, status and outstanding limits in the roadmap/owning repo.

| ID | Work package and responsible repositories | Dependencies | Definition of done |
| --- | --- | --- | --- |
| JB-01 | Baseline inventory — CI + Machines + all five runtimes + Manager | None | Pin v0.0.3 source/release state; inventory clocks, Sources, message correlation, K-lines, A2A/ACS, guardrails, evidence retention, governance mechanisms and deviations; publish traceable implementation/design matrix. No edits to behavior. |
| JB-02 | Contract and terminology — CI, Machines | JB-01; owner review | Approve deployment-pair identity, event edge and coverage rules, context/trace schema, decision alternatives, timing units and rules, capability/freshness semantics, data minimization. Single authority; owner decides open questions. |
| JB-03 | Read-only temporal reconstruction — CI tools, runtime adapters if required | JB-02 | Reconstruct partial per-pair and cross-pair event graph from existing clocks, dispatch/completion and K-line/ISRE evidence; exact provenance; no fabricated edges; deterministic fixture and replay tests. |
| JB-04 | Decision instrumentation and advisory policy — each voting PE, Machines; localLangChainStack/localAIStack as applicable | JB-02, JB-03 | Native boundary hooks reuse approved A2A/ACS framework; observe local/advice/defer/deny decisions, deadlines and reason codes; fixture policy runs with synthetic actions; external advice cannot override local authority. No unreviewed live-write path. |
| JB-05 | Conditional exposure and staging prototype — CI, Machines, each voting PE; asset stack if relevant | JB-02, JB-04, explicit owner approval of B2 | Prove invariant under split, consume, transfer, duplicate, crash, partition, retry, multiple obligations and late verdicts; zero-budget and invalid-authority fixtures deny; demonstrate lease expiry discards staged fixture. No claim beyond mediation and declared hazard assumptions. |
| JB-06 | Read-only causal/decision views — Manager | JB-03, JB-04 | Show per-deployment lanes, PE/RE participants and causal edges, context coverage, decision reasons, timing and available obligation evidence. Access control and redaction checked. No new central enforcement endpoint. |
| JB-07 | Experiment, parity and regression — CI, Machines, runtime owners | JB-03–JB-06 as in scope | Isolated synthetic scenarios, replay and fault injection; five-voter agreement on canonical observable decisions after identity normalization; TS PE follower deviations separately reported; measure timing/value and liveness. No regression against unrelated universe. |
| JB-08 | Documentation and release disposition — CI with peer owners | JB-07, owner review | Publish reviewed narrative, authoritative design pointers, reproducible non-sensitive results, limitations, approved dispositions and release manifest/notes if shipped. Local verification and acceptance; keep experimental/non-admitted capabilities labeled. |

### Proposed release scope and dependencies

- **Core candidate v0.0.4 deliverable:** JB-01–04, JB-06 and JB-07/08 for
  read-only causal reconstruction, per-instance decision provenance,
  synthetic advisory experiments and visualization. Reuse existing surface,
  A2A/ACS and K-line work rather than reimplementing it.
- **Conditional v0.0.4 research increment:** JB-05 is explicitly conditional
  on the owner approving the margin/split policy, proving its mechanism and
  identifying a mediated synthetic fixture. If not ready, ship only the
  observation scope and record the deferred capability; do not claim
  exposure enforcement.
- **Not in this draft's release commitment:** production actuation,
  autonomous clinical/financial decisions, general safety certification,
  omniscient world models, automatic cross-domain authority, or public
  deployment of a research UI. Energy Infrastructure and BACnet provider
  admission retain their independent milestones, acceptance and owner decisions.

### Acceptance matrix and measurement

| Scenario | Required evidence |
| --- | --- |
| Pair identity, restart, reset | Distinct PE/RE UUIDs and histories; no clock reissue; resettable step is never mistaken for durable event identity |
| Causal ordering/concurrency | Known send/receive arrows reproduced; unrelated events remain concurrent or relation unknown; scalar Lamport ordering alone creates no cross-participant edge |
| Two specialized pairs | Different corpora/contexts stay isolated; only authorized exchanges and validated Sources enter recipient context; no operational all-engine agreement requirement |
| Delayed/absent/untrusted advice | Deadline, freshness, missing edge and denial/defer reasons recorded; no retroactive knowledge or implicit authority |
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
5. Approve what trace data may cross deployment boundaries and what remains
   local, protected, redacted or excluded.

### Codex handoff

Start JB-01 only. Read [AGENTS.md](../AGENTS.md), [CLAUDE.md](../CLAUDE.md)
and the engineering contract. Fetch current main and inspect read-only;
pin repos and source revisions, identify existing APIs/gates and evidence
gaps, and publish a durable baseline report through a branch/PR. Stop before
contract, protocol, code or policy changes until JB-02 scope is reviewed.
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
