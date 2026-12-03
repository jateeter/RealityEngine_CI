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
validates the mutation, who stages it on each engine, and who writes its
notice to the ISRE bus. Wherever it is accepted, the rules below hold. The PE
relies only on what they give it: the notice in the ISRE it composes, and the
step's fact.

These rules follow:
- **It happens in a single step transition.** The point of acceptance stages
  the mutation on each engine it concerns. The RE applies it at the boundary
  into the step whose ISRE carries its notice (below): step `k` runs entirely
  under the old form, step `k + 1` entirely under the new. It never applies
  mid-step.
- **The announcement flows through the ISRE of step `k + 1`** (owner,
  2026-12-03). It travels on an **ISRE bus**, not on a separate event channel.
  The point of acceptance writes the notice as a PE source, the way the
  lifecycle writes a frame's lanes. The PE composes it into ISRE(k+1), and the
  RE reads it there. The writer never waits: the notice rides the next step
  the PE composes.
- **The step reports what was applied.** The first step under the new form
  carries `redeployed: [{"machine": "<name>", "from": "<hex>", "to": "<hex>"}]`.
  Each entry is the machine's declared-form digest before and after the edit,
  and the list is ordered by name. It is `[]` on any other step. The
  re-deployed form is the machine's declared form, so the step's corpus
  fingerprint moves with it.

#### The ISRE bus, at two levels

**The engine mutation bus** notifies engines. It is a band reserved in the
universal vector with exclusive ownership, beside `engine-clone-space` and
`localaistack-integration` in `RealityEngine_Machines`
`domains/region-allocation.json`. No corpus machine reads or writes it.
- **Proposed placement:** `engine-mutation-bus`, `[20416:20479]`. These are the
  64 cells below the clone band and above the corpus footprint, which ends at
  16944.
- **Layout:** 16 slots of 4 cells, one slot per notice:
  `{generation, kind, digest-hi, digest-lo}`.
  - `generation` is the instance's count of accepted mutations.
  - `kind` is CES inserted, CES mutated, CES removed, machine added, machine
    removed, or output merge.
  - The digest halves are the first 48 bits of the staged mutation's SHA-256,
    as two 24-bit integers, so every runtime holds them exactly, whatever its
    float width.
  - More than 16 notices between two steps queue into the following steps: one
    transition each, never blocking.
- **One-shot:** a notice is present in exactly one composed ISRE, and the PE
  writes zeros to the slot after it. A PE keeps a removed source's last values,
  so the band must be cleared explicitly.
- **The RE applies the staged mutation whose digest the slot names.** A notice
  whose mutation was never staged on that engine is reported as a divergence,
  not applied. A staged mutation whose notice never arrives stays staged and is
  reported.

**Machine buses are granular, and the machines define them** (owner,
2026-12-03). A machine declares its own mutation bus the way it declares its
published domain buses today: an edge in `metadata.interconnections`, with a
new type `mutation-bus`. The edge names:
- the cells it reads, in its own input region;
- the machines whose re-deployment it is told of: itself, or the machines it
  consumes from or supervises.

When one of those machines is re-deployed, the notice is also written to the
cells the edge declares, in the same ISRE(k+1). The machine's own CESs can
then recognise the re-deployment as an input, like any other observation.

These cells belong to the machine's declared input region. That makes them
part of its K-line projection, so a K-line shows the notice where it happened.

**What the bus gives:**
- **One step for every voter.** Every engine given the same ISRE applies its
  staged mutation at the same step number, so re-deployment needs no separate
  coordination for parity.
- **K-lines record it.** A corpus-scope K-line's pair for step `k + 1` holds
  the engine bus, and a machine's projected pairs hold its own bus. Replay
  presents the notice at the step it happened.
- **The PE sees it without a race.** The PE composes ISRE(k+1) itself, so it
  knows a re-deployment lands in that step before it pushes. The PE's
  ISRE-composition record records the notice as its own source kind. That is a
  taxonomy change, so it needs a new version, `re-source-kinds/3`.

**The PE's on-demand cache is a required recipient** (owner, 2026-12-03).
- When the PE composes a notice into ISRE(k+1), it marks the cache.
- Before using the cache for that step's merge operations, it drops the
  entries named in the step's `redeployed` list.
- No late announcement can serve a stale binding, because the notice and the
  step are the same step.

Other parts of the system that hold state about the machine read the same
notice, and their behaviour is for the SURFACE_SPEC change to settle:
- **K-line capture.** This plan proposes that a re-deployed machine's open
  K-lines close `interrupted` with `reason: "machine-redeployed"` at step `k`,
  so that no K-line spans two forms of a machine and replay stays
  self-verifying.
- **Lifecycle frames**, whose continuations name the machine as a template
  (continuation rule 7).
- **Manager's views.**

**The point of acceptance now has a concrete consequence.** Whichever of the
three accepts the mutation must be able to write the bus notice through each
affected engine's PE:
- Manager's UI and an API request that Manager or a PE serves reach a PE
  directly;
- an API request at the RE, or a direct call inside an engine, needs a path
  from the RE to its PE that does not exist today.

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
- **Invalidation:** an entry is dropped when its machine is re-deployed: the
  PE composes the notice into the step's ISRE, and drops the entries the
  step's `redeployed` list names ("Runtime edits are re-deployments").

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

| Repository | Work |
|---|---|
| RealityEngine_CI | SURFACE_SPEC: the three RE facts, re-deployment at a step boundary with its step fact, the engine mutation bus and the `mutation-bus` edge, the PE starter surface, the cache's status fields restated. Regression: the new fields compared 3-of-3; the dispatch ledger compared as today; the starter ledger compared; #715 extended to a started frame; a sandbox replica refused as a starter; a re-deployment applied at the same step on every voter from one bus notice, with the cache cleared and the machine's own bus written. `startUniverse.sh --assets` writes the starter keys, and `--sandbox-from` writes none. This plan, and the continuations document |
| RealityEngine_CPP, RealityEngine_LSP, RealityEngine_Scala | RE: the three facts; staged mutations applied on their bus notice, and the `redeployed` step fact. PE: read them; compose the engine and machine bus notices one-shot, and clear the cache from them; remove the copy; feed the envelope builders from the on-demand cache; add the starter. Closes RealityEngine_CPP#234 (#235 and #236 stay, for the RE's own catalog route and the broadcasts) |
| RealityEngine_Rust, RealityEngine_GO | the same, held to what the voters agree on (followers, `QUORUM_CONTRACT.md`) |
| RealityEngine_Machines | the `engine-mutation-bus` band in `domains/region-allocation.json`; the `mutation-bus` interconnection type in the machine schema; `re-source-kinds/3` with the notice's source kind |
| localAssetStorageStack | starter principals, refusing sandbox-lane UUIDs, K-line frames with their K-line id and instance, the observation document, concurrences, deadlines, the K-line close reasons |
| RealityEngine_Manager | instantiation of started frames, recorded on the dispatch record through its PATCH; `/api/frame-starter`; the settings section; ACS DEFER and ASK (#388); the TypeScript PE |
| localOpenClawStack | none: `clone-agents.mjs` already resolves a template's agent by machine id |

## Order

1. Measure how many K-lines the regression and full corpora open per step with
   capture on. Every K-line's frame writes its observation document to the pod
   in the initial deployment, so this sizes the lifecycle and pod load that
   frames must be provisioned for.
2. The three RE facts and re-deployment (staging, the engine mutation bus, machine buses, `redeployed`), on the voters, compared 3-of-3.
3. The PEs read them, with the catalog fallback.
4. Remove the copy, and feed the envelope builders from the on-demand cache,
   which needs re-deployment's bus notice and step fact from step 2.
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
- **The point of acceptance of a machine mutation**: Manager's UI, an API
  request, or a direct call inside each engine. It decides who validates the
  mutation, who stages it on each engine, and who writes its bus notice. The
  notice is written through a PE, so an RE or in-engine acceptance needs an
  RE-to-PE path that does not exist yet. The PE only reads the notice, so the
  PE work does not wait on this decision.
- **How each voter applies an edit today.** Re-deployment at a step boundary
  is the rule now (owner, 2026-12-03). Step 2 has to find where each RE applies
  `PUT` and `PATCH /api/machines/:id` and CES edits today, and move any that
  applies mid-step to the boundary.
- **A delegate whose oracle is unreachable** records the request as
  undelivered and starts nothing (fail-closed, as the ACS decisions of
  2026-11-29 require). Whether it should fall back to `self` is not decided;
  this plan says no.
