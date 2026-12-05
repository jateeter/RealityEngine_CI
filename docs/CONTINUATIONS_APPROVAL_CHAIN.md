# Continuations Through the Approval Chain

Version 1.2.0, 2026-12-03.
Status: **authoritative** for how a multi-step agentic process, the IFRS
approval chain first, runs as continuations carried in the assetID frame
(owner decision, 2026-11-06; localAssetStorageStack#8, plan revision 3), and,
from 1.2.0, for how a Perception Engine starts that process from a K-line
(owner decisions, 2026-12-03; "Frames started by a Perception Engine").

| This document governs | Specified elsewhere |
|---|---|
| The continuation and its rules | The clone, recycle and block-generation routes the engines serve: [`SURFACE_SPEC.md`](../SURFACE_SPEC.md), "Cloneable machines" |
| | The frame and its continuation log, held by the lifecycle service: localAssetStorageStack#13 |
| Which PE starts a frame, the frame key, and the K-line a frame follows | The step fields the PE reads them from, and the per-repository work: [`PE_CATALOG_RETIREMENT.md`](PE_CATALOG_RETIREMENT.md) |
| The deadline on a governed step and its escalation | The ACS dispositions that carry them: RealityEngine_Manager#388; the policy gate at frame establishment: localAssetStorageStack#40 |

Implemented for the approval chain: the lifecycle service holds frames and
continuations (localAssetStorageStack ROADMAP phases 4 to 10), and Manager's
instantiation component runs the steps (RealityEngine_Manager#323, #346).
Nothing here is reported as working until the regression in
RealityEngine_CI#715 passes. "Frames started by a Perception Engine" and
"Deadlines and escalation" are specified, not implemented (RealityEngine_CI#972).

## Context

- **Agentic dispatch is a procedure call.** The assetID is the stack frame: a
  structured set of the documents the agent acts on. Files appear as tagged
  URIs, along with permissions, authorities and identifications as needed.
  - A before hook, the **prologue**, builds the frame and dispatches.
  - An after hook, the **epilogue**, returns results through the same assetID.
- **Cloneable templates live in the active machine corpus.** Engines recognise
  them when they load the corpus. Cloning goes through
  `api/engine/{engineInstance}/clone/machine/{templateId}?asset={assetID}&envelope={envelopeId}`.
  - A clone always starts at the template's initial state.
  - It occupies one 64-cell block of the engine clone band, in the nest layout:
    input, output, fanout and bus quarters.
  - It is bound to one agentic action on one assetID. The dispatch envelope is
    its slot.
  - It is recycled when the action finishes: reset, its block freed, and the
    block's generation incremented.
- **The problem:** a clone is recycled as soon as its action finishes, but an
  IFRS approval can wait days for a human reviewer.

## The idea

The assetID frame carries a **continuation**: the rest of the process, stored
as data. Continuations are a member of the frame. Each clone runs one step. In
its epilogue, instead of returning to a caller, it does three things:

1. writes its results into the frame,
2. advances the continuation,
3. recycles itself.

The next step then clones a fresh template against the same assetID. **A human
wait holds no block.** The process waits as a parked continuation, not as a
running clone.

## The assetID frame

| Member | Holds |
|---|---|
| `documents` | the documents the agent acts on: tagged URIs with pinned revisions, permissions, authorities and identifications |
| `action`, `arguments` | the agentic action this step performs, built by the prologue |
| `return` | the step's results, written by the epilogue |
| `continuations` | the frame's continuation log, append-only, with `current` pointing at the live record |

The lifecycle service holds the frame: it is the store and gatekeeper, and the
single path for pod writes. Agents act on the frame's documents through it.

## The IFRS approval chain as a continuation

| Step | Template cloned | Resumed by | Continuation it leaves |
|---|---|---|---|
| Prepare | draft template | engine | k1: send to review |
| Request review | review template | engine | k2: *parked* until a reviewer acts |
| Review | none (human step) | reviewer principal | k3 approve, or back to k0 rework with findings |
| Approve | approve template | approver ≠ preparer | k4: record or publish |
| Record | publish template | engine | done, so the frame is closed |

A stale upstream works like an **escape continuation**. It supersedes whatever
is pending, marks the head STALE and re-enters at k0.

These steps line up with the existing `document_workflow` lifecycle: DRAFT →
IN_REVIEW → APPROVED, with STALE when an upstream changes (`draft`,
`request_review`, `approve`, `invalidate`).

## How a step runs

1. **Prologue**, run by RealityEngine_Manager's instantiation component:
   - it resumes the frame's `current` continuation, presenting the capability
     and the generation;
   - the lifecycle service checks them and the pinned hash, then returns
     `next`, or the `onStale` escape;
   - the component clones `next.templateId` on `next.engineId`;
   - it dispatches the agent with the assetID.
2. **The step:** the clone runs. The agent acts on the frame's documents.
3. **Epilogue:**
   - the agent writes `return`;
   - the component captures the next continuation, or parks it with a
     reviewer's capability;
   - the component recycles the clone, presenting the block generation the
     clone was made with.
4. **A human step** runs no clone. The reviewer acts in the lifecycle service,
   which resumes the parked continuation. The change reaches the engines as
   every lifecycle change does: Source → ISRE → recognition → OSRE → Manager →
   the next clone.
5. **A failed step** (RealityEngine_Manager#346): when the step's agent fails,
   - the component retries the turn within the step, with the same clone and
     capability: `INSTANTIATION_AGENT_RETRIES` times (default 2), after a
     backoff that doubles from `INSTANTIATION_AGENT_RETRY_BACKOFF_MS` (default
     5 s);
   - when the retries are spent, it recycles the clone and reports the step
     failed (`POST /frames/:id/continuations/:k/fail`, with the reason and the
     attempts);
   - the lifecycle service marks the continuation `failed` and parks a re-run
     of the same step for the case's author, under a `step-failed` receipt.
     The author approves to re-run it, or sends it back with rework.

   A failed step never leaves the frame open and silent, and never loops on its
   own. The escape path would: it re-enters at `onStale`, which the engine side
   resumes by itself.

The engines carry no continuation state. They run the clones. Continuations
are frame data, held by the lifecycle service.

**A clone's only ways out are a continuation or termination** (owner,
2026-11-06). Nothing a clone writes is composed into a shared region. It
reaches the rest of the universe only by advancing the frame's continuation in
its epilogue, or by terminating through the completion its template declares:
the agent's `agentBinding.writeBack`, or the close of a document workflow
(`SURFACE_SPEC.md`, "Cloneable machines"). Its 4 bus cells are intra-machine.

## Rules that make it safe

1. **Only templates in a continuation.** It names a template and an engine
   instance, never a clone id, because the clone is gone by the time the
   continuation is resumed.
2. **One-shot.** Each continuation carries a generation token and can be
   resumed exactly once.
   - Resuming it again, or resuming one that an invalidation superseded, is
     rejected.
   - The clone side has the same check: each block's generation increments at
     every recycle, and a recycle that presents a stale generation is refused
     (`SURFACE_SPEC.md`).
3. **Resumption needs a capability.** Each continuation names who may resume it.
   - Agents can never resume approve, record or publish. This enforces the rule
     that drafting agents cannot approve, post journals, publish or file.
   - The approve step also requires a different identity from the one recorded
     in the prepare frame.
   - Capabilities need real principals (lifecycle roadmap A2). A name string is
     not a capability.
4. **Pinned to a revision.** A continuation records the content hash it was
   captured against. If the hash has changed by the time it's resumed, it
   takes the escape path, not the approve path.
5. **Delimited.** The approval case is the boundary (the reset point), and each
   human wait is a capture point (the shift). Continuations never leak outside
   one assetID's approval process.
6. **The frame log is the evidence.** Every capture, resumption, supersession
   and abandonment is written into the frame's append-only log as a receipt.
   That trail of who resumed what, against which revision, is the approval
   evidence. Nobody has to assemble it afterward.
7. **A missing engine takes the escape path.** In deployment, engine instances
   commonly carry different corpora. A continuation's `next.engineId` may no
   longer carry its template, or may be gone. Resuming it then takes the
   escape path and records why; it never fails silently and never picks
   another engine on its own.

## The continuation record

```json
{
  "continuationId": "k2",
  "assetId": "<assetID>",
  "delimiter": "ifrs-approval-case",
  "next": { "engineId": "<engine instance>", "templateId": "<review-template>" },
  "resumableBy": { "role": "reviewer", "excludeIdentity": "<preparer identity>" },
  "pinned": { "revision": "<revision>", "sha256": "<hash>" },
  "generation": 3,
  "onStale": "k0",
  "status": "parked"
}
```

`status` is one of `captured`, `parked`, `resumed`, `superseded`, `abandoned`
or `closed`. The schema is defined with the frame (localAssetStorageStack#13).

A continuation of a frame a PE started also carries `deadline` (null, or the
time it expires, "Deadlines and escalation"), and its `resumableBy.role` may be
`starter`: only the PE that started the frame resumes it.

## Frames started by a Perception Engine

*Owner, 2026-12-03.* An approval case's frame is built by a registrar from
its documents. A frame can also be started by a Perception Engine, from what
its Reality Engine reported in a step. **The PE instigates, and the lifecycle
service governs the flow.** The RE reports facts and takes no part in the
agentic side: it resolves no agent, binding or dispatch
([`PE_CATALOG_RETIREMENT.md`](PE_CATALOG_RETIREMENT.md), option A).

The agent comes from the template, as for any step: localOpenClawStack's
`clone-agents.mjs` finds the template machine's own agent by its machine id.
Nothing about the agent travels in the frame.

### A selected K-line has a frame

**No K-line is framed by default** (owner, 2026-12-04). A dynamic
configuration decides, during operation, which K-lines are tracked with a
frame: each PE's `frameSelect` (SURFACE_SPEC "Frame starter"), a list of
machines, each optionally narrowed to one sequence, set at runtime from
Manager's Visualizer Settings. A K-line is framed when, at its open, its focal
machine (and sequence) is selected; it keeps its frame to its close whatever
the selection does after. The reason is volume: every corpus machine is
governed, the regression corpus alone opens about 600 K-lines per engine in
30 steps, and against real pods the lifecycle sustains a few frame
operations a second (regression run 20261205T010401Z). This replaces
"every K-line has a frame" (owner, 2026-12-03).

A started frame follows one K-line ([`SURFACE_SPEC.md`](../SURFACE_SPEC.md),
"K-lines and runtime snapshots"). Its `case.delimiter` is `kline`. It is built
when the K-line opens, and its continuations follow the K-line's boundaries:

| The K-line | Its frame |
|---|---|
| opens (`departure` or `entry`) | the frame is built with the K-line's observation document (below). `k0` is `parked`, resumable by `starter`, and names the focal machine as its template. It waits for a governed firing, not for Manager. |
| advances, or passes a milestone | nothing is captured. The K-line record holds the path. |
| fires: a final event asserts, and that step's merge operation carries `governance` and names this K-line | the starter resumes `k0`. This is the step's establishment, where localAssetStorageStack#40's policy gate applies. Manager then runs the step as any other: clone, dispatch, epilogue, successor. |
| sustains (its final event keeps matching) | nothing is captured. A sustain is one firing, so a frame never dispatches twice for one K-line. |
| closes `completed` | the observation document is closed. The frame closes when its last continuation does, or at once if no step was started. |
| closes `windowed`, and a `continuation` K-line opens | the successor K-line's frame is built with `continues` naming this frame. This frame's open continuation is superseded and captured again in the successor frame, as the K-line's held events are carried. |
| closes `fed-back`, and a `feedback` K-line opens | as for `windowed`. The successor frame roots a new chain. |
| joins a chain (`chain`, `fedBy`) | the frame records the chain's root frame and the frames that fed it. No continuation passes between them: a chain is evidence, not control. |
| closes `abandoned` or `subsumed` (a near-miss) | open continuations are superseded. The frame closes with the K-line's outcome and `difference` in its receipt. |
| closes `interrupted` (`reset`, `machine-removed`, `shutdown`) | the escape path: open continuations are superseded, and a re-run is parked for the case's author with the reason, as for a failed step. A frame never closes silently. |

**With K-line capture off there are no K-lines.** A governed firing then
starts a frame of its own on its edge: the machine asserted with `governance`
at step `k` and not at `k - 1`. That frame lives until its last continuation
closes.

**Sandboxed K-lines are not framed** (owner, 2026-12-03). A sandboxed replica,
one booted from near-miss K-lines with a UUID in the `sandbox` lane
([`SURFACE_SPEC.md`](../SURFACE_SPEC.md), "Sandboxed learning deployment"),
starts no lifecycle frame for any of its K-lines, near-misses included:
- its PE's starter is `off` and can't be switched on against the lifecycle;
- the lifecycle refuses a starter key or a frame request from a sandbox-lane
  UUID, as `registry_add` refuses a sandbox UUID in a production instance
  registry.

A sandbox may manage frames of its own for an experiment. Such frame management
is **not persistent and not authenticated**: it is held in memory, lost when
the replica stops, and marks every frame untrusted. It is never trustable for an
actionable interjection: nothing it holds resumes a continuation, dispatches an
agent or reaches a production frame.

### The observation document

A started frame's `documents` holds one observation document. The starter
registers it as an asset in the pod, and it is what the agent acts on in place
of a case's documents. It holds:
- the K-line's identity: its id, its shared key (below), its focal machine and
  sequence, its open step and reason, and its chain;
- each governed firing: the step number and the merge operation as the step
  carried it (`machineName`, `sequenceIds`, `values`, `provenance`,
  `governance`);
- the K-line's close: its outcome, reason and `difference`.

**It lives with the K-line it was spawned in** (owner, 2026-12-03). A revision
is written at each firing and at the close, each pinned as any frame document
is. It is closed when the K-line closes, and kept as long as the K-line record
is: in the instance's K-line store, then in the historical archive. With no
K-line, it lives with its frame.

**Every framed K-line's observation document is written to the pod** (owner,
2026-12-03, narrowed to the selected K-lines on 2026-12-04). The pod writes,
pins and receipts are kept for every frame, fired or not, for the validation
they give.

### Where frames live, and who prepares them *(owner, 2026-12-04)*

- **Every machine instance has its own pod.** It is created when the instance
  starts, and destroyed by organizational workflows, when the retention and
  replay requirements on it are met. Retention most often follows
  organizational policy and jurisdictional requirements (HIPAA, GDPR and the
  like). The observation documents of an instance's K-lines are written to its
  pod.
- **Pod deployment is incremental.** Pods come into being as instances start,
  not for the whole corpus at once, so frame volume follows the instances
  deployed rather than the corpus.
- **The preparer of a started frame** is the WebID associated with, or created
  at, the pod's creation. It is configured from the organization's defined
  roles. The fallback is the WebID of john.teeter@idaho.com.
- **A continuation's template id** is derived from the spawning machine's
  CES-defined templates: a `machine.ces.template` id. It must be
  non-forgeable, so a template id cannot be minted by a caller to name a
  template the machine does not define.

### Which PE starts a frame

Each PE has a starter role, `frameStarter`, set at boot and switched at
runtime. Manager's Visualizer Settings carries the switch for each PE.

| Role | Holds | Does |
|---|---|---|
| `self` | a **sole-use** lifecycle key, bound to its instance UUID | starts frames for its own K-lines. The lifecycle refuses any other principal that starts or resumes them. |
| `oracle` | the **shared** lifecycle key | starts one frame per shared key for the universe, from its own K-line. It attaches each delegate's request for that key to the frame as a concurrence, with the delegate's K-line id. A request that matches none of its own is recorded as a divergence, never as a frame. |
| `delegate` | no lifecycle key | computes the shared key and sends each frame request, with its own K-line id, to the oracle. It never reaches the lifecycle. |

**A machine's actions are scoped to the instance it operates in** (owner,
2026-12-03). The frame, its observation document, its continuations and the
clones that run its steps belong to the instance whose K-line the frame
follows, and each continuation's `next.engineId` is that instance. Every frame
carries two identifiers:
- **The K-line id**, `<instance>:<lamport>`, with the originating instance's
  UUID. It traces every lifecycle key to the instance that originated it. A
  concurrence carries the delegate's K-line id the same way.
- **The shared key**, computed the same way by every starter from what all
  the engines in a universe agree on: the corpus fingerprint, the focal machine
  and sequence, and the open step and reason. Frames and concurrences from
  different instances that carry one shared key are one K-line observed on
  each. That is what arbitration and verification compare across instances in
  a distributed deployment.

A `self` frame is identified by its shared key and its instance together; an
oracle's frame by its shared key.

- **A universe with a delegate has exactly one oracle.** A `self` PE may run
  beside them; its frames are its own.
- **Starting is off at boot**, as K-line capture is, and is switched on at
  runtime.

### Deadlines and escalation

A governed firing carries `governance.slaSeconds`, `escalationPolicy` and
`contact`. **The lifecycle holds the deadline**, because it governs the flow.
The PE never runs a timer.

The deadline and the escalation are the ACS DEFER and ASK dispositions
(RealityEngine_Manager#388):
- **Deadline.** The step's continuation is captured with a deadline, DEFER's
  `resolution_timeout_ms`: `slaSeconds × 1000`, capped by the session's
  exposure budget.
- **At the deadline the decision is deny.** The step's pending action is not
  taken. Its continuation is superseded under a `deadline-expired` receipt, and
  its clone is recycled.
- **Escalation is an ASK.** A continuation is parked for a distinct,
  authenticated approver (GOV07) drawn from `contact`, and notified on the
  channel `escalationPolicy` names. No agent ever holds that capability.

A firing without `slaSeconds` carries no deadline.

## What this buys

- **Blocks stay free during human waits,** so the bound on active clones
  (`clone.maxActive`) is set by how much runs at once, not by how long reviews
  take.
- **Rework loops and invalidation are just continuation choices.** No extra
  state machine is needed.
- **The sequence is data, so parity stays simple.** In regression the voting
  engines run the clones against identical corpora, and their steps are
  compared like any machine's. The continuation log is part of the run's
  evidence (RealityEngine_CI#715).

## Decisions

Owner, 2026-11-06 (localAssetStorageStack `ROADMAP.md`, D9–D11).

1. **Parked continuations live in the lifecycle service,** in its append-only
   event log, and the assetID's pod document holds a pointer. That keeps them
   under the store-and-gatekeeper role, behind the single pod-write path, and
   in the evidence log.
2. **No step chooses its successor beyond the PE's ISRE folding.** The chain is
   the template's. What varies it is what the fold presents to the ISRE, as a
   recognition the template's machine makes. A step never names its successor
   itself; the continuation records the outcome.
3. **Abandonment needs the case's abandon capability,** which no agent ever
   holds. Abandoning writes a receipt to the frame's log naming who, why and
   the continuation's generation, and closes the frame.
4. **Termination closes the head of the workflow.** For a document-workflow
   template, the completion its clone terminates through is the close of the
   canonical workflow head (entity, period and asset type). The frame closes
   with it.
5. **Reviewer decisions go through the authenticated lifecycle API.** dokieli is
   for authoring and annotation; an inbox notification is never an approval.
6. **The process is tracked in Grafana.** A provisioned dashboard follows each
   asset from frame to continuation to clone, through review, to head close
   (`config/dashboards/asset-workflow.json`, RealityEngine_CI#723).

Owner, 2026-12-03 (option A, [`PE_CATALOG_RETIREMENT.md`](PE_CATALOG_RETIREMENT.md)).

7. **A PE instigates, and the lifecycle governs the flow.** The RE reports
   facts and stays out of the agentic integration.
8. **A selected K-line has a frame**, and the frame's continuations follow the
   K-line's boundaries. None is framed by default; `frameSelect` chooses
   which, during operation (owner, 2026-12-04).
9. **The observation document lives with the K-line it was spawned in**, or
   with its frame when there is no K-line.
10. **The starter is configurable per PE: `delegate`, `oracle` or `self`.** The
    oracle and a `self` PE hold lifecycle keys, the oracle's shared and a
    `self` PE's sole use. A delegate holds none. Manager's settings panel
    switches it.
11. **A governed step's deadline and escalation are the ACS DEFER and ASK
    dispositions** (RealityEngine_Manager#388), held by the lifecycle.
12. **A machine's actions are scoped to the instance it operates in.** Every
    frame carries its K-line id and originating instance, which trace any
    lifecycle key to its instance, and the shared key, which arbitration and
    verification compare across instances.
13. **Every framed K-line's observation document is written to the pod**,
    for the validation it gives.
14. **Sandboxed K-lines are not framed.** Frame management in a sandbox is not
    persistent and not authenticated, and is never trusted for an actionable
    interjection.
15. **The dispatch ledger routes stay, and are supported.** Every current
    OpenAPI route is kept.
