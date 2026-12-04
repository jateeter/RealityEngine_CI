# Retiring the PE's machine catalog: the option-A surface change

Status: **plan, not applied** (owner choice of option A, 2026-12-03; RealityEngine_CI#972). It changes
the step every Reality Engine reports and what every Perception Engine does with
it, so it is written to be argued with before any engine is touched. The frame
rules it serves are authoritative in
[`CONTINUATIONS_APPROVAL_CHAIN.md`](CONTINUATIONS_APPROVAL_CHAIN.md), version
1.2.0.

## The claim

Every PE keeps a copy of the RE's whole machine catalog (`GET /api/machines`)
and refreshes it: C++, Rust and Go on every push, Scala and LSP every 60 s. It
reads three things from it:
- each writing machine's `outputMergeTransformation`, for the Source-vs-OSRE
  fold (`ARBITER_CONTRACT.md` §4.4b);
- the agent binding and `triggerConfig` fields, to build trigger-dispatch
  envelopes;
- the machine's name, which the merge operation already carries.

The RE already holds all of it when it builds the step. The copy is the most
expensive thing a push does, it crashed a Reality Engine, and the envelopes it
feeds are never sent. **Option A**: the RE reports the one missing fact on each
merge operation, plus the K-line facts it already keeps. The PE stops copying
the catalog. The agentic side moves to the lifecycle service, which a PE starts
and the lifecycle governs.

The RE reports facts only. It resolves no agent, binding or dispatch (owner,
2026-12-03). The dispatch ledger stays and is supported, and every current
OpenAPI route is kept (owner, 2026-12-03).

## Evidence, 2026-12-03

Measured on the native lane, `RE_TLS=on`.

| Finding | Measure |
|---|---|
| C++ push latency, full corpus (1,555 machines) | 1.19 s per push. The catalog fetch is 71 % of it (23.4 MB, which the RE serves in 0.67 s). Without the fetch, 0.35 s; without the broadcasts as well, 0.215 s (Scala ≈ 0.25 s). RealityEngine_CPP#234, #235, #236 |
| Scala RE, full corpus | crashed at 17:45:21 UTC with `OutOfMemoryError: Java heap space` while printing a `GET /api/machines` response. The 60 s catalog fetch went 0.22 s → 2.7 s → 4.9 s → 16.6 s in the four minutes before. Akka exits the JVM on a fatal error, and nothing restarts it. The PE then answered `GET /api/machines` with 500 while its own `/api/health` stayed 200 |
| Merge operations already carry | `machineId`, `machineName`, `sequenceIds`, `values`, `provenance` and the resolved `governance` contract: 695 of 695 on cpp-1, 37 of 37 on lsp-1, read from each PE's last step. Scala, Rust and Go fill the same fields (code read, not run) |
| Dispatch envelopes | cpp-1 built 33,020 and dropped 27,782 firings with no binding; lsp-1 built 759 and dropped 6,608. All in `TRIGGER_DISPATCH_MODE=dry-run`: the native PEs keep the last 256 records in memory and deliver none |

## What the PE reads from the catalog today

| Use | Field | Where |
|---|---|---|
| OSRE fold | `outputMergeTransformation`, `name` | C++ `osre_fold_cells`; LSP `perception-service.lisp:2510`; Scala `MachineCorpus.foldOperator`; Rust `pe/push.rs:102`; Go `pe/push.go:169` |
| Dispatch binding | `metadata.agentBinding` (`agent`, `trigger`, `mode`, `allowedActions`, `writeBack`), or the older `dispatchableAgent`, `aiTrigger`, `agentActions` | C++ `dispatch_binding_from_metadata`; LSP 1154; Scala `TriggerDispatcher.binding`; Rust `pe/dispatch.rs:237`; Go `pe/dispatch.go:186` |
| Dispatch envelope | `metadata.triggerConfig.processId`, `.processName`, `.endpoint`, `.dispatch.mutation`, `.dispatch.schemaRef`; `metadata.machineCode` | the same five envelope builders |
| Fallback merge batch | `initialEventIds`, `triggerConfig.rules` | Scala `VectorAggregator.mergeBatch`, taken only when the RE sends no `mergeBatch`; no current RE does |
| Status | `machineCatalogCold`, `machineCatalogSize`, `machineCatalogRefreshedAt`, `droppedCatalogCold` | every PE |

Under option A the fold needs one new fact. The agentic step moves to the
lifecycle, and its agent comes from the template machine by id
(localOpenClawStack `scripts/clone-agents.mjs`). The dispatch ledger stays, so
its records keep their binding and `triggerConfig` fields. The PE reads those for
a governed machine only, when it first needs them ("Kept, and fed on demand"),
never the whole catalog.

## The surface change

### The Reality Engine: three facts

1. **`outputMergeTransformation` on each merge operation.** The folding
   machine's declared transformation, as the RE applied it at that step. It
   goes after `machineName`. Key order is part of the compared surface.
2. **`klines` on each merge operation**: the ids of the K-lines whose final
   events asserted this output, ascending. `[]` when K-line capture is off.
3. **`klines` on the step**, the step's K-line delta, or `null` with capture
   off:

   ```
   "klines": { "opened": [ { "id", "focal": {machine, sequence},
                             "open": {step, reason}, "chain", "continues", "fedBy" } ],
               "closed": [ { "id", "outcome", "reason", "close": {step},
                             "difference", "subsumedBy" } ],
               "sustainEnded": [ "<kline id>" ] }
   ```

   Each list is ordered as the K-line store orders records. These are the
   bookkeeping the RE already does at each committed step ("Managing K-lines
   during operation"); the step reports it rather than leaving the PE to poll
   `/api/klines/open`.

The step also carries `corpus: {algorithm, fingerprint}` (the K-line store's
fingerprint) whatever capture says, so a starter can compute the shared key.

### Runtime edits are re-deployments

*Owner, 2026-12-03.* **A runtime edit of a resident machine is a
re-deployment of that machine.** That includes:
- inserting, mutating or removing a CES in it;
- any `PUT` or `PATCH /api/machines/:id`;
- a change to its output merge.

**The PE does not see how a mutation comes about** (owner, 2026-12-03). A
mutation made between steps originates in one of three places:
1. an action started in Manager's UI;
2. an API request;
3. a direct call inside each engine.

**Which workflow carries it is decided by its point of acceptance**, the place
where the new mutation is accepted. That decision is open: it sets who
validates the mutation and who hands it to each machine's Source (below).
Wherever it is accepted, the rules below hold. The PE carries the mutation
without interpreting it, and relies only on the notice in the ISRE it composes
and on the step's fact.

These rules follow:
- **It happens in a single step transition, as a pointer swap.** The
  machine's live form is replaced by its new form in one atomic pointer swap,
  during the Source's injection and before ISRE(k+1) is presented (below).
  Step `k` runs entirely under the old form, and step `k + 1` entirely under
  the new. Nothing is rebuilt at the boundary, and nothing applies mid-step.
- **The announcement flows through the ISRE of step `k + 1`** (owner,
  2026-12-03). It travels on an **ISRE bus**, not on a separate event channel.
  The point of acceptance hands the mutation to the machine's Source (below).
  The PE composes the notice into ISRE(k+1), and the RE reads it there. The
  writer never waits: the notice rides the next step the PE composes.
- **The step reports what was swapped in.** The first step under the new form
  carries `redeployed: [{"machine": "<name>", "from": "<hex>", "to": "<hex>"}]`.
  Each entry is the machine's declared-form digest before and after the edit,
  and the list is ordered by name. It is `[]` on any other step. The
  re-deployed form is the machine's declared form, so the step's corpus
  fingerprint moves with it.

#### The ISRE bus: one element per machine

*Owner, 2026-12-03.* **Each machine reserves one element of the ISRE, its
notification cell `a`, and carries one CES that clears it**:

```
R = a -> !a
```

- **The mutation process writes `a`** through the machine's Source (below):
  1.0 on the machine's cell, presented once, after which the Source stops
  writing. It never writes 0.0.
- **The machine clears it.** The CES's single event is initial and final. It
  matches `a` (element value 1, threshold 0.5) and presents 0.0 on the same
  cell of the OSRE. The PE folds that OSRE term into the cell, so ISRE(k+2)
  holds 0.0. The PE never zeroes anything.
- **The ISRE bus is the set of those cells**, one per machine. The 16-slot
  engine band with digests, proposed earlier, is withdrawn: the cell names the
  machine, and the RE swaps in every mutation the machine's Source presented
  with it, in the order they were accepted.
- **Machines define their granular buses as well.** A machine may declare
  further notification cells through its own `mutation-bus` edge in
  `metadata.interconnections`, beside its published domain buses. Each such
  cell names another machine it consumes from or supervises, and is cleared by
  the same CES pattern. Its other CESs can recognise any of these cells like
  any other input.

#### Every machine has one Source

*Owner, 2026-12-03.* **Every machine logically has one Source, which the
mutation process uses to start the announcement.** The Source is lightweight,
and it may also carry the mutation itself into the machine.
- **What it is.** A PE source of its own kind, `mutation`, one per machine,
  over that machine's notification cell.
  - It is logical: the PE materializes it the first time a mutation for the
    machine arrives, so an untouched machine costs the PE nothing.
  - Its id is derived from the machine's name, so every voter's PE names it
    the same way.
- **What it does.**
  - It presents 1.0 on the notification cell in the next ISRE the PE composes,
    and then stops writing. This is the measured writer rule ("write once,
    withdraw") built into the source kind.
  - It never presents 0.0. The machine's clearer does that.
- **The data the Source receives is the mutation** (owner, 2026-12-03): the
  machine's new declared form, or the CES edit, with its digest.
- **Injection is the commit: receipt, swap, then presentation** (owner,
  2026-12-03).
  1. **Receipt.** The Source receives the mutation. The new form is prepared
     beside the live one, off the step path: parsed, interned and checked (CESs
     disjoint, regions valid). It is held under its digest. Nothing waits on
     this, and nothing changes in the live machine. A mutation that fails
     preparation is refused at receipt and never announced.
  2. **The swap.** It happens during the Source's injection into ISRE(k+1),
     while the PE is still folding, after step `k` has committed:
     - **Synchronize with the current internment.** The mutation arrives as a
       complete form, but its activity must be the live machine's. Each CES of
       the prepared form takes the `active` attribute of its events from the
       pre-mutation machine's active condition, matched by CES and event id.
       - An event the old form held active stays active.
       - A CES or event the old form did not have starts at rest: only its
         initial events are active.
       - A CES the mutation removed takes its activity with it.
     - **Swap the pointer.** The RE swaps the machine's pointer from the live
       form to the synchronized prepared form with that digest, atomically.
       Readers see either the old form or the new, never a mixture. The old
       form is released once step `k + 1` commits.
  3. **Presentation.** ISRE(k+1) is presented only when all of the PE's
     folding has completed, with the Source's `a` = 1.0 in the machine's
     notification cell. So the ISRE that carries the notice is always
     evaluated by the new form.

  The step pays for one synchronization and one pointer swap, never for
  building a machine.
  - A swap naming a digest with no prepared form, or a prepared form that is
    never swapped in, is reported as a divergence. Nothing is swapped.
- **Surface.**
  - The PE's Source takes the mutation at `POST /api/machines/:id/mutation`,
    its body opaque to the PE. The PE hands it to its RE for preparation and
    answers once the prepared form is held. That acknowledgement is the only
    thing the writer waits for.
  - The swap is requested by the Source's injection while the PE folds:
    `POST /api/machines/:id/swap {"digest"}` on the RE, answered once the
    synchronized form is live. The PE presents ISRE(k+1) after every swap of
    the step has answered and its fold is complete.
- **Parity.** Each voter's PE receives the mutation through its own Source for
  that machine, so every voter swaps at the same step.
- **Taxonomy.** The Source's kind is recorded in the PE's ISRE-composition
  record. That is a taxonomy change, so it needs a new version,
  `re-source-kinds/3`.

**The machine** (`MutationNotifyClearer`, used for the measurement below; its
notification cell is 100):

```json
{
  "version": "1.0.0",
  "machine": {
    "name": "Mutation Notify Clearer",
    "arbiterRule": "PASSTHROUGH",
    "outputMergeTransformation": "and",
    "perceptualMapping": { "input": { "offset": 100, "length": 1 },
                           "output": { "offset": 100, "length": 1 }, "bitsPerElement": 1 },
    "sequences": [ { "id": "mutation-notify-clear", "name": "R = a -> !a",
      "events": [ { "id": "mutation-notify-a", "isInitial": true,
        "elements": [ { "value": 1, "threshold": 0.5 } ],
        "outputEvents": [ { "id": "mutation-notify-not-a", "vector": [0] } ] } ] } ]
  }
}
```

**Measured, 2026-12-03**, on a throwaway C++ RE and PE (plain HTTP, free ports,
this machine alone, vector width 256), reading `isre-history` and
`osre-history` at cell 100:

| Writer | ISRE[100] by step | Result |
|---|---|---|
| writes 1.0 once, then deletes its source | 1, then 0 at every later step | **one notification**: the machine's 0.0 ended it |
| keeps its source at 1.0 | 1, 0, 1, 0, … | the held source wins the fold on each step the machine did not assert, so the notification recurs every other step |
| control: cell 101, no machine; writes 1.0, then deletes its source | 1, 1, 1, 1 | the PE keeps a removed source's last value, as the lifecycle measured on 2026-11-09. Without the machine, nothing clears the cell |
| writes 1.0 again after a clear | 1, then 0 | a second notification behaves the same as the first |

So the writer's rule is measured, not assumed: one write of 1.0, then withdraw
the source.

**What the bus gives:**
- **One step for every voter.** Every engine given the same ISRE applies its
  mutation at the same step number, so re-deployment needs no separate
  coordination for parity.
- **K-lines record it.** The clearer is a CES of the machine, so the
  notification and its clearing are in the machine's own K-lines and its
  projected pairs. Replay presents them at the step they happened. Because the
  machine's output overlaps its input on this cell, it is self-feed, which K-lines
  record compressed, not as feedback ("K-lines span machines: chains").
- **The PE sees it without a race, and without a mirror.** The machine's
  Source fires inside the PE, so when the PE composes ISRE(k+1) it knows which
  machines it announced. It drops their cache entries before that step's merge
  operations use the cache. It needs no table of cells.

**The cost** is one ISRE element and one CES per machine: 1,555 elements for
the full corpus.
- The elements are allocated as a band reserved with exclusive ownership in
  `domains/region-allocation.json`, one element per machine.
- A machine added at runtime takes the next free element.

**What engines must support.** A machine's notification cell lies outside its
contiguous input and output regions, but its clearer must read and write that
cell. So a CES must be able to bind to the regions its `mutation-bus` edge
declares, `busInputRegion` and `busOutputRegion` as published domain buses
already name them. This is the one format extension the bus needs. The
measurement used the machine's main regions, to test the behaviour before the
extension exists.

**The PE's on-demand cache is a required recipient** (owner, 2026-12-03). Its
entries are dropped when the machine's Source fires, as above. The step's
`redeployed` list remains the record of what was applied.

Other parts of the system that hold state about the machine read the same
notice, and their behaviour is for the SURFACE_SPEC change to settle:
- **K-line capture.** Synchronization carries a path in flight across the
  swap, so a K-line can continue across the swap. This plan proposes:
  - an open K-line on an unchanged CES continues;
  - one on a CES the mutation changed or removed closes `interrupted`, with
    `reason: "machine-redeployed"`, at step `k`;
  - where synchronization keeps such a CES's events active, an `entry` K-line
    opens on them at `k + 1`, as for any path capture finds already in flight.

  This way no K-line spans two forms of one CES, and replay stays
  self-verifying.
- **Lifecycle frames**, whose continuations name the machine as a template
  (continuation rule 7).
- **Manager's views.**

**The point of acceptance now has one destination.** Whichever of the three
accepts the mutation hands it to the machine's Source on each affected
engine's PE:
- Manager's UI, and an API request that Manager or a PE serves, reach the
  Source directly.
- An API request at the RE, or a direct call inside an engine, still needs a
  path from the RE to its PE's Source. That path doesn't exist today. With the
  Source as the only way in, it is a single route
  (`POST /api/machines/:id/mutation` on the PE), not a staging protocol.

**Rollout.** The REs add the fields first. The PEs read them when present and
fall back to their copy of the catalog when absent, for one window, as the PEs accepted both spellings during the
`initialEventIds` rename. The copy is removed when every RE in the lane sends them.

### The Perception Engine: removed

- The catalog copy: the per-push fetch (C++ `do_push`, Rust, Go), the 60 s
  refreshers (Scala, LSP) and the read-through caches behind each PE's
  `GET /api/machines`. The route stays, as a plain pass-through to its RE.
- The Scala fallback merge batch, which no current RE leaves it to build.

Nothing else. **Every current OpenAPI route stays and is supported** (owner,
2026-12-03): the dispatch ledger (`/api/dispatch/ledger`,
`/api/dispatch/records/:id`, its PATCH and replay), trigger status with its
fields, `TRIGGER_DISPATCH_MODE`, and the PE's `GET /api/machines`.

Source bootstrap at boot still reads the RE's machine list once. It is not a
copy kept on the push path.

### The Perception Engine: kept, and fed on demand

The envelope builders keep building the same records for the same governed
merge operations, so the ledger's shape and parity don't change. Their machine
fields come from a **cache filled on demand**:
- **Entries:** one per machine that has appeared in a governed merge
  operation. It is filled by `GET /api/machines/:id` the first time that
  machine needs one.
- **Invalidation:** each entry records its machine's notification cell. When
  the PE composes an ISRE in which that cell holds 1.0, it drops the entry
  before the step's merge operations use the cache ("The ISRE bus: one element
  per machine").

  A removed machine's entry goes the same way. Only the named machines' entries
  are dropped, so an edited binding is never served stale.
- **Status:**
  - `machineCatalogSize` reports its entries;
  - `machineCatalogRefreshedAt` reports its last fill;
  - `machineCatalogCold` is true until the first fill;
  - `droppedCatalogCold` counts governed operations whose fill failed.

  The SURFACE_SPEC change restates their meaning; the names stay.

It holds only machines that fire with governance, never the corpus. A
machine's entry costs one request per re-deployment of that machine, not one
per push.

**Ledger and frame are joined through the existing PATCH.** When a step runs
in the lifecycle, instantiation records it on the firing's dispatch record
with `PATCH /api/dispatch/records/:id`:
- `provider: "lifecycle"`, `adapter: "instantiation"`;
- `externalRunId: "<frameId>/<continuationId>"`;
- its status and attempts.

The ledger therefore shows where each firing went.

### The Perception Engine: added

**The starter** (`CONTINUATIONS_APPROVAL_CHAIN.md`, "Which PE starts a frame"):
- `frameStarter`: `off` (the boot default), `self`, `oracle` or `delegate`.
  `frameOracle` names the oracle's instance id for a delegate. Set at boot with
  `PE_FRAME_STARTER` and `PE_FRAME_ORACLE`, and at runtime with
  `PATCH /api/config {"frameStarter", "frameOracle"}`.
- **Keys**, from the secrets home (`$RE_SECRETS_DIR/RealityEngine_CI/`, 0600),
  written by `startUniverse.sh --assets`:
  - `lifecycle-starter-shared.token` for the oracle;
  - `lifecycle-starter-<instance uuid>.token` for a `self` PE.

  A delegate is given neither.
- **The shared key**: lower-case hex SHA-256 of these UTF-8 lines, each
  followed by `\n`:
  - `re-frame-key/1`
  - the corpus fingerprint
  - the focal machine name
  - the focal sequence id
  - the open step, in decimal
  - the open reason

  For a firing with no K-line (capture off), the lines are instead:
  - `re-frame-key/1`
  - the corpus fingerprint
  - `machineName`
  - `sequenceIds`, sorted and joined by `,`
  - the edge step
  - `firing`

  The shared key is what arbitration and verification compare across
  instances.
- **The K-line id**, `<instance>:<lamport>`, and the originating instance UUID
  travel with every frame request and concurrence. A machine's actions are
  scoped to the instance it operates in, so these trace any lifecycle key to
  the instance that originated it. A firing with no K-line carries the instance
  UUID and its edge step.
- **Sandboxed replicas start nothing.** A PE whose instance UUID is in the
  `sandbox` lane accepts only `frameStarter: "off"`, and
  `startUniverse.sh --sandbox-from` writes no starter keys. A sandbox's own
  frame management, if an experiment keeps one, is in memory, unauthenticated
  and marked untrusted. It never reaches the lifecycle.

- **What a starter does at each step**, from the step's `klines` delta and its
  merge operations:
  - opens a frame for each opened K-line;
  - resumes `k0` on a governed firing;
  - closes the frame at a close;
  - opens a continuation frame where a K-line continues.

  The full table is in the continuations document.
- **Delegate to oracle**: `POST <oracle PE>/api/frames/requests`, resolved
  through the instance registry, on lane mTLS, carrying the shared key and the
  step's facts. The oracle records each as a concurrence or a divergence.
- **`GET /api/frames/started`**: the role, the oracle, and counts of frames
  started, firings resumed, concurrences, divergences and undelivered requests.
  It also lists the last starts. This is a new route beside the dispatch
  ledger, not a replacement for it.

### The lifecycle service

localAssetStorageStack:
- **Starter principals.** A `starter` service role with the shared token, and
  per-instance sole-use tokens keyed by instance UUID. A frame records its
  starter. Only that principal, or the shared starter for a shared frame, may
  resume a `starter` continuation.
- **Refusing the sandbox.** A starter key or frame request from a
  sandbox-lane instance UUID is refused, as `registry_add` refuses a sandbox
  UUID in a production instance registry.
- **Frames keyed by K-line.**
  - `POST /frames` takes `case.delimiter: "kline"`, the shared key, the K-line
    id and the originating instance UUID.
  - A second start answers the existing frame. A `self` frame is matched by its
    shared key and instance together; an oracle's by its shared key.
  - `continues`, `chain` and `fedBy` link frames.
  - `POST /frames/:id/concurrences` records a delegate's agreement or
    divergence, with the delegate's K-line id and instance.
- **The observation document**: registered by the starter as an asset. It is
  revised at a firing and at the close, and closed with its K-line. It is kept
  as long as the K-line record is. In the initial deployment it is written to
  the pod for every K-line, fired or not (owner, 2026-12-03).
- **Continuation `deadline`**, the deny on expiry, and the ASK escalation
  (RealityEngine_Manager#388). The policy gate at establishment is
  localAssetStorageStack#40.
- **Close reasons for K-line outcomes.** `interrupted` takes the escape path to
  the case's author.

### Manager

RealityEngine_Manager:
- **Instantiation** runs a started frame's step exactly as an approval step:
  - the template is the focal machine;
  - the agent is the template machine's own agent;
  - the frame's observation document is what the agent reads.
- **`GET` and `PUT /api/frame-starter`.** Through the instance registry, these
  read and set every PE's `frameStarter`. `PUT` refuses:
  - a delegate without exactly one oracle;
  - a second oracle.
- **Visualizer Settings: an "Agentic workflow" section.** For each PE, a switch
  between `off`, `self`, `oracle` and `delegate`, applied through that route.
  The modal holds only client preferences today, so this is its first section
  backed by the universe.
- **The TypeScript PE** (a follower) takes the same PE changes.

## Work by repository

The order, owners and exit gates are in [`PE_CATALOG_RETIREMENT_ROADMAP.md`](PE_CATALOG_RETIREMENT_ROADMAP.md).

| Repository | Work |
|---|---|
| RealityEngine_CI | SURFACE_SPEC: the three RE facts, re-deployment at a step boundary with its step fact, the per-machine notification cell and its clearer CES, CES binding to `mutation-bus` regions, the PE starter surface, the cache's status fields restated. Regression: the new fields compared 3-of-3; the dispatch ledger compared as today; the starter ledger compared; #715 extended to a started frame; a sandbox replica refused as a starter; a re-deployment swapped in at the same step on every voter from one notification cell, with no rebuild inside the step, cleared by the machine at the next step, with the cache cleared. `startUniverse.sh --assets` writes the starter keys, and `--sandbox-from` writes none. This plan, and the continuations document |
| RealityEngine_CPP, RealityEngine_LSP, RealityEngine_Scala | RE: the three facts; a CES bound to its machine's `mutation-bus` regions; preparation of a received mutation off the step path, held by digest; `POST /api/machines/:id/swap`, which sets the prepared form's CES activity from the live machine and swaps the pointer atomically, between steps; the `redeployed` step fact. PE: read them; one logical `mutation` Source per machine (`POST /api/machines/:id/mutation`), handing the mutation to its RE for preparation, requesting the swap during its injection, and presenting 1.0 once, after the fold; clear the cache when it fires; remove the copy; feed the envelope builders from the on-demand cache; add the starter. Closes RealityEngine_CPP#234 (#235 and #236 stay, for the RE's own catalog route and the broadcasts) |
| RealityEngine_Rust, RealityEngine_GO | the same, held to what the voters agree on (followers, `QUORUM_CONTRACT.md`) |
| RealityEngine_Machines | the notification band in `domains/region-allocation.json`, one element per machine; the clearer CES `R = a -> !a` in every machine; the `mutation-bus` interconnection type, with `busInputRegion` and `busOutputRegion`; `re-source-kinds/3` with the notice's source kind |
| localAssetStorageStack | starter principals, refusing sandbox-lane UUIDs, K-line frames with their K-line id and instance, the observation document, concurrences, deadlines, the K-line close reasons |
| RealityEngine_Manager | instantiation of started frames, recorded on the dispatch record through its PATCH; `/api/frame-starter`; the settings section; ACS DEFER and ASK (#388); the TypeScript PE |
| localOpenClawStack | none: `clone-agents.mjs` already resolves a template's agent by machine id |

## Order

1. Measure how many K-lines the regression and full corpora open per step with
   capture on. Every K-line's frame writes its observation document to the pod
   in the initial deployment, so this sizes the lifecycle and pod load that
   frames must be provisioned for.
2. The three RE facts and re-deployment (staging, the per-machine notification cell and its clearer, `mutation-bus` region binding, `redeployed`), on the voters, compared 3-of-3.
3. The PEs read them, with the catalog fallback.
4. Remove the copy, and feed the envelope builders from the on-demand cache,
   which needs the notification cells from step 2.
   The dispatch ledger compares as before. This is where RealityEngine_CPP#234
   closes.
5. The followers.
6. Lifecycle starter principals, K-line frames and the observation document.
   Then the PE starter and Manager's route and switch.
7. Deadlines and escalation, with RealityEngine_Manager#388 and
   localAssetStorageStack#40.

Steps 2 to 5 stand alone: they remove the copy whether or not frames are ever
started.

## Open questions

- **Frame volume** (order, step 1). Every K-line has a frame and its pod
  writes in the initial deployment, by decision. The measurement sizes the
  lifecycle for that; it does not reopen the decision.

  **Measured, 2026-12-03** (phase 0): a C++ RE with capture on, driven by the
  corpus's own interned sources, 120 steps from boot.

  | Corpus | Machines | K-lines opened per step | Store per step |
  |---|---|---|---|
  | regression | 28 | mean 19.5, p95 28, max 30 | 53 KB |
  | full | 1,552 | mean 836, p50 818, p95 1,321, max 1,548 | 3.4 MB |

  On the regression corpus a frame per K-line is about 20 frame starts and
  20 closes a step, each with an observation-document write. On the full
  corpus it is about 840 starts and as many closes a step, with an
  observation document each: on the order of 1,700 pod writes a step per
  starter, at the C++ full-corpus push rate of about 0.65 steps a second,
  around 1,100 writes a second. That is the load C2's exit is gated on
  (roadmap), and it is an owner question whether the initial deployment frames
  the full corpus at that rate or only a subset.
- **The point of acceptance of a machine mutation**: Manager's UI, an API
  request, or a direct call inside each engine. It decides who validates the
  mutation, and who hands it to each machine's Source. The
  mutation enters through the machine's Source on a PE, so an RE or in-engine
  acceptance needs a route from the RE to that Source, which does not exist
  yet. The PE hosts the Source and carries the mutation without interpreting
  it, so the PE work does not wait on this decision.
- **How each voter applies an edit today** (phase 0, 2026-12-03). None
  applies one inside a step (owner), and none re-deploys. The paths are in
  SURFACE_SPEC "Re-deployment", "Today's edit paths": C++ and LSP land an edit
  whole between two steps, while Scala can run a step between the remove and
  the add of one `PUT` or `PATCH`; and the voters differ on what an edit does
  to activity and K-lines. B2 replaces all three with prepare and swap.
- **A delegate whose oracle is unreachable** records the request as
  undelivered and starts nothing (fail-closed, as the ACS decisions of
  2026-11-29 require). Whether it should fall back to `self` is not decided;
  this plan says no.
