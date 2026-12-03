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
2026-12-03).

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

Under option A the fold needs one new fact. The dispatch fields are no longer
needed at all: the lifecycle runs the agentic step, and its agent comes from the
template machine by id (localOpenClawStack `scripts/clone-agents.mjs`).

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

**Rollout.** The REs add the fields first. The PEs read them when present and
fall back to their copy of the catalog when absent, for one window, as the PEs accepted both spellings during the
`initialEventIds` rename. The copy is removed when every RE in the lane sends them.

### The Perception Engine: removed

- The catalog copy: the per-push fetch (C++ `do_push`, Rust, Go), the 60 s
  refreshers (Scala, LSP) and the read-through caches behind each PE's
  `GET /api/machines`, which becomes a plain pass-through to its RE.
- The five envelope builders and binding resolvers, and the Scala fallback
  merge batch.
- `TRIGGER_DISPATCH_MODE`, and the envelope's GraphQL `endpoint` block.
- `machineCatalogCold`, `machineCatalogSize`, `machineCatalogRefreshedAt` and
  `droppedCatalogCold` from trigger status.
- **Proposed, for the owner to confirm in the SURFACE_SPEC change:** the
  dispatch ledger routes (`/api/dispatch/ledger`, `/api/dispatch/records/:id`,
  its PATCH and replay), which are settled 3-of-3 surfaces. Their job moves to
  the frame's continuation log, and the PE keeps a starter ledger (below).

Source bootstrap at boot still reads the RE's machine list once. It is not a
copy kept on the push path.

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
  It also lists the last starts, as the dispatch ledger did.

### The lifecycle service

localAssetStorageStack:
- **Starter principals.** A `starter` service role with the shared token, and
  per-instance sole-use tokens keyed by instance UUID. A frame records its
  starter. Only that principal, or the shared starter for a shared frame, may
  resume a `starter` continuation.
- **Frames keyed by K-line.**
  - `POST /frames` takes `case.delimiter: "kline"`, the frame key and the
    K-line's identity.
  - A second start with the same key answers the existing frame.
  - `continues`, `chain` and `fedBy` link frames.
  - `POST /frames/:id/concurrences` records a delegate's agreement or
    divergence.
- **The observation document**: registered by the starter as an asset. It is
  revised at a firing and at the close, and closed with its K-line. It is kept
  as long as the K-line record is.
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
| RealityEngine_CI | SURFACE_SPEC: the three RE facts, the PE starter surface, the removals. Regression: the new fields compared 3-of-3; the starter ledger compared; #715 extended to a started frame. `startUniverse.sh --assets` writes the starter keys. This plan, and the continuations document |
| RealityEngine_CPP, RealityEngine_LSP, RealityEngine_Scala | RE: the three facts. PE: read them; remove the copy, the envelope builders and the status fields; add the starter. Closes RealityEngine_CPP#234 (#235 and #236 stay, for the RE's own catalog route and the broadcasts) |
| RealityEngine_Rust, RealityEngine_GO | the same, held to what the voters agree on (followers, `QUORUM_CONTRACT.md`) |
| localAssetStorageStack | starter principals, K-line frames, the observation document, concurrences, deadlines, the K-line close reasons |
| RealityEngine_Manager | instantiation of started frames; `/api/frame-starter`; the settings section; ACS DEFER and ASK (#388); the TypeScript PE |
| localOpenClawStack | none: `clone-agents.mjs` already resolves a template's agent by machine id |

## Order

1. Measure how many K-lines the regression and full corpora open per step with
   capture on. A frame per K-line costs a pod write, a signed receipt and a log
   entry, so this sets whether the lifecycle needs batching before frames are
   switched on for the full corpus.
2. The three RE facts, on the voters, compared 3-of-3.
3. The PEs read them, with the catalog fallback.
4. Remove the copy and the envelope builders; this is where RealityEngine_CPP#234
   closes.
5. The followers.
6. Lifecycle starter principals, K-line frames and the observation document.
   Then the PE starter and Manager's route and switch.
7. Deadlines and escalation, with RealityEngine_Manager#388 and
   localAssetStorageStack#40.

Steps 2 to 5 stand alone: they remove the copy whether or not frames are ever
started.

## Open questions

- **Frame volume** (order, step 1). Every K-line has a frame by decision. If
  the measured rate is too high for the lifecycle, a frame could be built
  without its pod writes until it first fires. That would be an owner decision,
  not a default.
- **The dispatch ledger routes' retirement** needs the owner's confirmation in
  the SURFACE_SPEC change, because they are settled 3-of-3 surfaces.
- **A delegate whose oracle is unreachable** records the request as
  undelivered and starts nothing (fail-closed, as the ACS decisions of
  2026-11-29 require). Whether it should fall back to `self` is not decided;
  this plan says no.
