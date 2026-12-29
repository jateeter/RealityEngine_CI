# RealityEngine Canonical Surface Specification

**Version:** 1.7.0  
**Date:** 2026-12-26  
**Scope:** All five voting runtimes (`CPP`, `LSP`, `Scala`, `Rust`, `Go`) and the TypeScript PE conformance follower

**This file is the single master.** It lives here, in `RealityEngine_CI`, and
nowhere else. Each runtime repository holds a `SURFACE_SPEC.md` that points
back to this one; those pointers are not copies and must never be forked into
copies. `scripts/check-surface-specs.sh` enforces that.

This document is the authoritative HTTP API contract for the RealityEngine platform. Every route listed here must be implemented by every runtime. The Manager frontend is built against this surface and performs no runtime-specific branching.

Runtimes: `CPP` = RealityEngine_CPP · `LSP` = RealityEngine_LSP · `Scala` = RealityEngine_Scala · `Rust` = RealityEngine_Rust · `Go` = RealityEngine_GO (the five voters, `docs/QUORUM_CONTRACT.md`)

The **TypeScript Perception Engine** in `RealityEngine_Manager`
(`perception-engine/backend/`) implements the PE half of this surface alongside
the five voting runtimes. Early revisions (prior to Rust and Go joining the
voting set) omitted it from the contract, which let it drift unnoticed — it
carried the same `POST /api/reset` defect as the native engines and was found
only when the contract was written down (RealityEngine_CI#163, #166). Where
this document says "every runtime", the TypeScript PE is included for PE routes.

The TypeScript PE is a **conformance follower** (owner, 2026-11-06;
`docs/QUORUM_CONTRACT.md`), the only one since Rust and Go became voters
(2026-12-09): it implements this surface and is measured against what the five
voters agree on, but it never votes. Being included in "every runtime" means it must implement the route, not
that it counts toward a quorum.

Consumers/tooling: `Manager` = RealityEngine_Manager · `CI` = RealityEngine_CI

---

## The observable boundary

**This document specifies the externally observable interface.** Everything
below — every route, every payload shape, every ordering rule — is a statement
about what a runtime presents to something outside itself.

**The PE→RE→PE path is internal to an engine pair.** Each instance's Perception
Engine talks to its own Reality Engine and back. That hop is not the observable
interface; it is how one pair does its work.

Three consequences, and none of them was written down before:

**1. Internal augmentation is permitted, and is not divergence.** A runtime may
carry more on its internal hop than another does — a packed representation, a
debug projection, a cached resolution, a field one implementation finds useful
and another has no need for. Two pairs doing the same work by different
internal means are not in disagreement.

**2. The boundary filters; it does not replicate.** When internal augmentation
reaches the observable interface, the correct handling is to filter it out
there — not to require every other runtime to implement it. Byte equivalence is
a property of the observable interface. Forcing internal parity in order to
achieve it inverts the requirement, and can cost real work: `valuesPacked`
(#208) was very nearly "fixed" by implementing base64 bit-packing in a third
runtime, byte-for-byte across three languages, to satisfy a field **no consumer
reads**.

**3. The scope of "every runtime must emit it" is this document.** The rule
under "Sensor source payload" — *a field only some runtimes emit is a defect in
the payload contract, not a feature of those runtimes* — is true **of the
observable interface**. It is not a claim about internal hops. Read as
universal it turns every internal difference into a defect, which is the
ambiguity that produced #208.

### What is observable

Everything reachable by a consumer that is not the pair itself: the Manager,
the CI regression stages, the MCP surface, an operator with `curl`. In practice
that is every route in this document.

What is **not** observable, and therefore not governed here: the request the PE
makes of its own RE and the response it gets back, except insofar as the PE
then presents that content on a route listed here. A PE that asks its RE for
more than it reports is doing its job.

### Already-settled instances

Two cases were resolved this way before the rule was stated, and both were
discovered rather than declared — which is the cost this section is meant to
end:

- **`valuesPacked`** on `mergeBatch` entries. Emitted by LSP and C++ under
  `compact`, absent on Scala, consumed by nothing.
  `scripts/lib/parity_identity.py` already treats it correctly — reported under
  `shape_only_keys`, never compared — and cites this section for why.
- **`perceptualSpaceIsDebugProjection`**. `step.perceptualSpace` is a debug
  rendering rather than an authoritative surface. A runtime is not obliged to
  make it byte-comparable, and comparing it produced a retracted 13-cell
  "divergence" that was a rendering difference.

`mergeBatch` itself is observable and governed: `docs/FOLD_PLACEMENT.md` §1
enumerates the `MergeOperation` shape, and §5a of that document records that a
runtime carrying an additional *internal* field is not violating that
enumeration.

- **`reset` clears the semantic audit buffer and PE ledgers only when asked.**
  Settled by the owner 2026-09-12, extended across all five voting PEs by
  `RealityEngine_CI#1025`. `POST /api/engine/reset` (RE) and `POST /api/reset`
  (PE) accept an optional boolean `clearAudit` (default `false`) and return
  `{"success": true, "auditCleared": <bool>}`. Absent or false, the RE
  `re:SequenceObservation` ring buffer and the PE audit/dispatch/localAI
  ledgers **survive the reset** — so the default changes nothing. True clears
  the trace-exported trail on that layer (RE `GET /api/audit/semantics`; PE
  `GET /api/dispatch/ledger`, `GET /api/integrations/localai/ledger`, and PE
  `GET /api/audit/semantics` where served).

  Accepted both as a query parameter (`?clearAudit=true` or `?clearAudit=1`)
  and as a JSON body field (`{"clearAudit": true}`), because the resets are
  called both ways across the harness and a caller should not have to know
  which. A malformed or absent body leaves `clearAudit` at `false` rather than
  refusing the reset.

  Why opt-in rather than always: the audit trail is evidence, and a rewind of run
  state is not a reason to discard it — `SEMANTIC_AUDIT_CONTRACT.md` invariant 1
  is satisfied by a chain that spans resets. Why it must be *possible*: the
  buffer is cumulative across every drive a process serves, which made
  `verify-audit-chain.sh` report a process's whole history as one drive's result
  (fixed in `c5107fc` by snapshotting, but a caller wanting a clean floor should
  not have to subtract). Dynamic loading and unloading makes that sharper still —
  a buffer holding observations of machines no longer resident describes a corpus
  that is no longer there.

- **Source activity is evaluated wherever activity is computed, including at
  registration.** Settled by the owner 2026-09-12, resolving
  RealityEngine_CI#358. The activity rules in the #163 contract — sensor active
  iff it holds a value inside its TTL, test active iff its interned sequence is
  non-empty, simulated always — are *the* rules, not reset-only rules. A `test`
  source's rule is evaluable the moment the source is declared, because the
  interned sequence is known then, so it is evaluated then.

  Point 2(a)'s "registration declares the source set immediately, completely,
  and **inactive**" is scoped to integration sources, matching 2(b)'s "ingress
  is the only way a source **from an integration** becomes active". It does not
  override point 3's table for `test` sources.

  Observed before this was settled: at registration cpp-1 and scala-1 declared
  1336 of 1351 active and lsp-1 declared 0, while all three agreed at 1336 after
  a reset. Membership was identical throughout. cpp and scala are conformant;
  LSP evaluates at registration as of `RealityEngine_LSP` (#358).

  A booted universe therefore assembles without waiting for a reset, which is
  what `PE_SOURCE_ACTIVATE_ON_LOAD` exists to force and no longer needs to.

- **RE reset returns every Reality Event to its loaded state, `wasJustMatched`
  included.** Settled by the owner 2026-10-01, resolving the reset half of
  RealityEngine_CI#464. `POST /api/engine/reset` sets each event's `isActive`
  from `isInitial`, as it already did on every runtime, and clears
  `wasJustMatched`. A reset engine therefore exports what a freshly loaded one
  exports: `GET /api/machines/:id/export` immediately after a reset is
  identical on every runtime, whatever each was driven with before.

  Observed before this was settled, on cpp-1 + lsp-1 + scala-1 with the
  regression corpus: after a full RE+PE reset, 20 of 21 machines exported
  differently, every difference a `wasJustMatched` that C++ and Scala kept
  from the last step and LSP cleared. LSP (`reset-reality-event`) is
  conformant; C++ and Scala `CriticalEventSequence::reset` change.

  `wasJustMatched` is per-step run state: every runtime clears it at the start
  of each transition and sets it on a match. A reset that keeps it leaves the
  engine reporting a match from a step its own histories no longer contain.

- **`/api/perceptual-simulation` has one behaviour on every runtime.** Settled
  by the owner 2026-10-01, resolving RealityEngine_CI#489. These were the four
  remaining 2-1 splits after RealityEngine_LSP#141 conformed LSP's
  configured-sequence walk:

  | | Settled |
  |---|---|
  | `POST /configure/chunk` | The input sequence's Reality Events are read from `events`. `config.inputRegion`, `config.stepDelayMs` and `config.maxSteps` (or the same fields at top level) are buffered with them, and the response reports `bufferedEvents`. |
  | `POST /configure/commit` | **400** when no `inputRegion` has been buffered: there is nowhere to write the sequence. Otherwise the buffer becomes the configured sequence, `maxSteps` included, and the runtime resets. |
  | `POST /step` | Writes the Reality Event at `sequence[currentStep]` to the region and runs the phases. Past the end of the sequence or at `maxSteps` it answers `{done: true, success: true}` and stops the run. |
  | `POST /start` | **Auto-play.** Steps the committed sequence immediately and then every `stepDelayMs` while `isRunning`, until the walk is done, `stop` is called, or a reset or commit happens. |
  | `start` / `step`, nothing committed | **400**, `{error: ...}`. It's a caller precondition, not a server fault. |

  Before this was settled, only Scala auto-played; C++ and LSP set `isRunning`
  and nothing stepped. The Manager MCP tool `perceptual_sim_start` ("Start
  automatic stepping") and `e2e/tests/multi-step-output-workflow.spec.ts`
  therefore worked only against Scala. C++ ignored `maxSteps`. An unconfigured
  `start` answered 500 on C++ and LSP and 400 on Scala; an unconfigured `step`
  answered 500 everywhere. An empty commit was refused only by Scala.

  The `stepDelayMs` a caller may send in the `start` body is ignored by all
  three, which use the committed delay. They agree, so that is recorded rather
  than changed.

  **The chunk carries Reality Events, so its field is `events`** (owner,
  2026-10-01). C++ and Scala read `vectors`, the OpenAPI schema declared
  `vectors`, and the rename section below exempted this payload as "numeric
  vectors". LSP and the e2e specs already used `events`. A Reality Event's
  representation as numbers is an implementation detail and does not name the
  field. Only `events` is accepted, as with every other key the rename moved,
  and the response's `bufferedVectors` is `bufferedEvents` for the same reason.

---

## Reality Engine (RE) Surface

Served by `reality_engine_server` (CPP), `reality-service` (LSP), `Routes` (Scala).  
Default ports: Scala 5001 · CPP 5301 · LSP 5601

### Info & Health

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/` | ✓ | ✓ | ✓ |
| GET | `/api` | ✓ | ✓ | ✓ |
| GET | `/api/health` | ✓ | ✓ | ✓ |
| GET | `/api/metrics` | ✓ | ✓ | ✓ |

#### CES coverage: `ces_unfired_sequences` and `ces_unfired_vectors`

**A sequence is unfired when it has never emitted output, counted cumulatively
for the life of the process. Engine reset does not clear it.** `ces_unfired_vectors`
is the same predicate over Reality Events rather than sequences.

Reset clears what a *run* accumulates — the step count, the histories, the
perceptual space, per-vector activation. Coverage is a record of what the corpus
has been shown to do, and a reset does not un-show it. This is the one place the
two diverge, and it is the whole substance of the definition.

The counters are written at the transition touch point in the step path, so the
value reflects what actually fired rather than what a separate pass believed
would fire.

Stated here because the same metric name meant three different things
(`RealityEngine_CI#218`). On one corpus at one instant — 372 machines, 1661
sequences — the runtimes reported 33, 1661 and 0:

| runtime | reported | what it computed |
|---|---|---|
| cpp | 33 | never emitted output, cumulative — correct |
| lsp | 1661 | right predicate, but coverage was cleared on every engine reset, so under a reset-per-iteration loop it climbed toward the sequence total |
| scala | 0 | sequences with no currently-active vectors — structurally always zero, since `CriticalEventSequence` guarantees at least one initial Reality Event is always active |

Fixed in `RealityEngine_Scala#76` (read the coverage registry rather than the
active set) and `RealityEngine_LSP#77` (stop replacing the `cov-*` tables in
`reset-reality-state`). C++ never cleared coverage and needed no change.

What makes it a usable signal: the machine test sequences are driven on every
input cycle, so each machine should fire each of its CESs at least once. A
healthy corpus therefore trends toward zero unfired. **A count pinned at exactly
0 or at exactly the sequence total is a broken metric, not a corpus finding** —
that is the shape both defects took, and it is the thing to check first if this
number ever looks too clean.

`UnfiredCoverageSpec` pins the Scala half to behaviour: drive a corpus machine
with its own interned `inputSequences` and the unfired count must strictly
decrease. It was verified to fail against the old predicate.

### Configuration

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/config` | ✓ | ✓ | ✓ |
| PUT | `/api/config/dimension` | ✓ | ✓ | ✓ |
| PUT | `/api/config/threshold` | ✓ | ✓ | ✓ |
| GET | `/api/engine/config` | ✓ | ✓ | ✓ |
| GET | `/api/engine/config/:control` | ✓ | ✓ | ✓ |
| PUT | `/api/engine/config/:control` | ✓ | ✓ | ✓ |
| DELETE | `/api/engine/config/:control` | ✓ | ✓ | ✓ |

#### `/api/engine/config` — one pathway for every runtime control

**Specified before it was implemented, and specified once.** Controls were
spread across `/api/runtime/options`, `/api/config` and per-request body flags,
with one — `transitionsInhibited` — having no surface at all. Nothing could
enumerate them, so nothing could compare them across runtimes, and a control
that cannot be read cannot be gated (RealityEngine_CI#271).

Phase 1 carried `transitionsInhibited`; Phase 2 below brings the observational
filters onto the pathway and converges their defaults. `historyLimit` was
**256 on C++, 250 on LSP and 1000 on Scala** — three defaults for one control,
because nothing read them together.

Every control's name, scope and **default** is declared here rather than chosen
per runtime. A runtime that disagrees with a declared default is wrong rather
than different.

##### Shape

A control is described by five fields, and `scope` is the one that decides the
rest:

| field | |
|---|---|
| `name` | the control, as declared here |
| `scope` | `engine` — one value for the runtime; `machine` — one value per machine |
| `value` | current value. For `scope: machine`, an object keyed by machine id |
| `default` | the declared default, from this document |
| `mutable` | whether `PUT` is accepted; a derived reading is reported, not set |

```
GET    /api/engine/config              every control, with its scope and default
GET    /api/engine/config/:control     one control
PUT    /api/engine/config/:control     set it — {"value": X}, or
                                       {"machine": "<id>", "value": X} when scope is machine
DELETE /api/engine/config/:control     restore the declared default
```

`DELETE` is "reset to the value this document declares", not "remove the
control". Controls are fixed by the specification and cannot be created or
destroyed over the API — which is why the C of CRUD has no verb here, and saying
so is clearer than leaving a reader to infer it from a 405.

##### A machine transition reports both the fold and the arbiter's pick

A machine that completes several Reality Events in one transition holds a
*collection* of asserted outputs. Two different things can be said about that
collection, and the step surface already says both, under distinct names in
`machineResults[id]`:

| field | what it is |
|---|---|
| `outputVector` | the arbiter's representative member — evidence that sequences fired |
| `mergedOutputVector` | the collection folded by the machine's declared `outputMergeTransformation` — **what the machine presents**, and what is written to the perceptual space |

They differ whenever more than one sequence asserts. For
`localai/session_rag_context` — PASSTHROUGH, three sequences asserting
`[1,0,0,0]`, `[0,1,0,0]` and `[0,0,1,0]`, default `or` — the step reports
`outputVector [0,0,1,0]` and `mergedOutputVector [1,1,1,0]`, and writes the
latter.

**The single-machine transition routes must report both.**
`POST /api/machines/:id/process`, `/process-universal`, `/whatif` and
`/whatif-universal` carried only `machineOutput`, the pick — so a caller of
those routes could not obtain what the machine actually presents, on a surface
where no step result is available to consult instead. The transition response
therefore carries `mergedOutput` alongside `machineOutput`, the same pair the
step already reports.

**Which member is the representative is canonical** (owner ruling,
2026-12-02, RealityEngine_CI#678). `machineOutput` (on the step,
`outputVector`) is the **first asserting member** when the machine's sequences
are walked **by sequence id** and, within each sequence, its events **by event
id**. Ids compare as strings, code point by code point. Every runtime collects
the asserted outputs in that order, so the pick is the same member everywhere.
Before the ruling LSP walked sequences by name and Scala walked events in hash
order, and the pick split 2-1 on six corpus machines while `mergedOutput`
agreed on every step.

**`machineOutput` carries the full asserted set alongside the pick** (owner
ruling, 2026-12-20, `RealityEngine_Machines#164`, Reading 2). Whenever a machine
fires, `machineOutput` carries `assertedOutputs`: an array of
`{ "outputVectorId", "vector", "provenance" }` objects, one per asserting member
in the canonical fold order above (identical order and length to
`metadata.sources`). `vector` and `provenance` remain the first asserting member
for backwards compatibility, and `metadata` remains exactly
`{ "arbiter", "combinedFrom", "sources" }` (owner ruling, 2026-12-03,
`RealityEngine_Scala#248`). Consumers reading a `PASSTHROUGH` machine whose
sequences fire simultaneously (such as `localai/session_rag_context`) therefore
receive every asserted vector without loss instead of only `outputs.head`.

**`machineOutput` is compared across runtimes, field by field.** The comparison
leaves out what each runtime mints or measures for itself: ids, timestamps,
clocks (`instance`, `lamport`, `commit`; `step` is compared) and the other
engine-local keys of "The observable boundary" (`scripts/lib/parity_identity.py`,
`strip_engine_identity`). Everything else is compared, `vector` and `metadata`
included, and `mergedOutput` beside it. The regression stage
`machine-output-parity` drives each corpus machine's declared input sequences
through `POST /api/machines/:id/process` and holds it N-of-N over the voters
(QUORUM_CONTRACT.md section 1).

`machineOutput.metadata` keeps `combinedFrom` and `sources`, which name the
outputs that went *into* the fold. Beside a pick alone they read as a claim the
value does not support — `combinedFrom: 3` over a value taken from one member —
and that is what made this look like a fold that had been implemented wrongly
rather than a fold that was absent (#418).

**A refusing fold reports `mergedOutput: null` and keeps `machineOutput`.** The
Łukasiewicz pair without a declared chain top refuses rather than guessing, the
machine presents nothing, and nothing is written — but the sequences did
complete, and the arbiter's pick still reports that they did. This mirrors the
step exactly, where a refusal drops the merge operation and leaves
`outputVector` in place, and it is the reason the fix here is an added field
rather than a redefined one: making `machineOutput` the fold would have deleted
the only evidence that a refusing machine fired at all.

##### GET /api/config

```json
{ "eventDimension": 16944, "matchThreshold": 0.5,
  "qdrantUrl": "http://localhost:4333", "collectionName": "reality-events" }
```

| key | holds |
|---|---|
| `eventDimension` | the width of the perceptual space **as the engine holds it now**, never the launch seed (#422; "The perceptual space width is per-engine") |
| `matchThreshold` | the value last written by `PUT /api/config/threshold`, else `0.5` |
| `qdrantUrl` | `QDRANT_URL`, else `http://localhost:4333` |
| `collectionName` | `COLLECTION_NAME`, else `reality-events` |

Exactly these four keys, on every runtime.

##### PUT /api/config/dimension is read-only downward

The perceptual space grows during machine loading to fit every resident
machine's declared regions. A write to this route **must never take it below
what the resident corpus requires.**

The floor is `max(requiredDimension, current width)`:

| request | behaviour |
|---|---|
| below the corpus requirement | **refused**, `400`, naming the requirement |
| below the width already held | **refused**, `400`, naming that width |
| at or above both | applied; the space grows if the value exceeds the current width |

Nothing is mutated on a refusal.

`requiredDimension` is `max(offset + length)` over the input **and** output
regions of every machine the engine is currently holding — the same figure
`/api/runtime/vector-space` reports. It is derived from the corpus in hand, not
configured, so it moves as machines are added.

**Both bounds refuse, and the error names which one applied.** They are
different facts — "the corpus needs more than that" and "this engine already
holds more than that" — and a caller can only act on the one that is true for
them. A request below the current width but above the requirement is still a
downward request, and answering it `200` because nothing was violated would
report success for a write that did not take effect.

**Refused, never clamped.** Silently accepting a lowering request and applying
the requirement instead would make the response disagree with the request while
reporting success, which is how a caller ends up believing it holds a narrower
space than it does — the failure #364 already cost us once, one endpoint over.

The response reports the width the engine actually has after the call, never the
value the caller asked for.

This was violated three different ways, all answering `success: true`:

| runtime | what the write did |
|---|---|
| scala | bound the parameter and echoed it — nothing assigned at all |
| cpp | assigned a server-side seed member that nothing reads for the space |
| lsp | `(setf (reality-state-dimension state) dim)` — unconditional, and would **shrink** below the requirement |

A write that reports success and changes nothing is not harmless: it is
indistinguishable from one that worked, so a caller cannot tell that the control
it is using has no effect (#425).

##### PUT /api/config/threshold: the write takes effect and is reported

**Owner ruling, 2026-10-30 (#674): the route stays, specified as C++
implements it.** `PUT /api/config/threshold?threshold=<number>`:

| request | behaviour |
|---|---|
| `threshold` is a finite number | stored; `200 {"success": true, "threshold": <the stored value>}` |
| `threshold` absent or empty | nothing changes; `200 {"success": true, "threshold": <the current value>}` |
| `threshold` present but not a whole finite number (`high`, `0.7abc`, `nan`) | `400 {"error": ...}`; nothing changes |

`GET /api/config` then reports the stored value as `matchThreshold`. A write
that reports success must be one a reader can observe. Before this was
specified, LSP stored the value but its `GET` always answered `0.5`, Scala stored
nothing, and C++ answered a non-number with a 500. That is the same defect
#425 removed from the dimension route.

**`matchThreshold` governs nothing yet.** No engine reads it when matching: a
comparator's `t` is the element's own `threshold` or the comparator's default
(§ "Comparators"). It is held and reported so that it can become a
**learning knob**, a declared control a learning cycle may tune, once there is
a decision about what it governs (#675).

##### POST /api/perceive takes an optional `only` selector

A step response carries the whole universe. At the full corpus that is **1637 KB
per push**, and the cost is not a slow response — it is transient allocation
during serialization outrunning GC, which killed two runtimes mid-sweep: LSP with
`Heap exhausted, game over` inside `WRITE-JSON`, Scala with
`java.lang.OutOfMemoryError` followed by `akka.jvm-exit-on-fatal-error` taking
the JVM with it (#367).

Measured on cpp, full corpus, one push:

| field | size | entries |
|---|---:|---:|
| `machineResults` | 1422.4 KB | 1328 |
| `activeRegions` | 171.9 KB | 1467 |
| `mergeBatch` | 133.6 KB | 139 |
| `perceptualSpace` | 49.6 KB | 16944 |

`includePerceptualSpace: false` and `includeActiveRegions: false` already exist
and remove two of those. Neither touches `machineResults`, which is the
dominant cost and scales with the resident corpus — a caller reading one
machine receives an entry for all 1328.

**The selector:**

```json
{ "vector": [ ... ],
  "only": { "sequenceIds": ["dcx-012-24h-projection"],
            "machineNames": ["Data Center DCX-012 Projection"] } }
```

- `sequenceIds` — restrict `mergeBatch`, `eventBus`, `machineResults` and
  `activeRegions` to entries attributable to these sequences.
- `machineNames` — the same, by machine **name**. Name rather than id, because
  ids are minted per runtime and are not comparable across the quorum
  (#146, #397).
- Both may be given; an entry is kept if it matches **either**.

**Attribution is by sequence id, never by region.** A region can be shared by
more than one writer; a sequence id cannot. That is what makes the selection
well defined for exactly the contended cells the arbiter exists for.

**Omitting `only` is byte-identical to today**, on every runtime. Several
regression stages compare this wire exactly, so the default must not move.

**An unknown sequence id selects nothing** — not an error, and not the
unfiltered universe. Silently returning everything would make the filter
unfalsifiable: a caller could not tell a selector that matched nothing from one
that was ignored, which is the same defect class as a check that cannot fail.

**The selector is activated by its presence, not by its contents.** `only: {}`
is a selector that names nothing, and it therefore selects nothing. The
runtimes disagreed here — C++ activated on presence, LSP treated an empty
selector as absent and returned the universe — and presence wins for the reason
above: a caller building `sequenceIds` from a list that happened to be empty
would otherwise be handed everything and have no way to tell. An `only` that is
absent, `null`, or not an object is not a selector at all.

**A Perception Engine applies the selector to its reply, never to the request
it makes of the Reality Engine.** The RE filters `machineResults` like every
other field, and every PE merges that field into the next InputSpaceVector — so
a forwarded selector makes what the caller asked to be *shown* decide what the
engine *computes*. Measured on the live universe at 1338 machines resident: 408
machine results fed the aggregator with no selector and **0** fed it with one.

That leaves the RE→PE hop proportional to the resident corpus, and that is the
decided shape rather than a gap (#367). The rule it follows is the one the
`compact` flag already established after the same failure: *response verbosity
must not change what the engine computes.*

**The filter runs before serialization.** Building the full structure and then
removing entries leaves the allocation cost in place, and the allocation *is*
the defect. A runtime that filters afterwards satisfies the shape of this
contract and none of its purpose.

##### POST /api/machines always ingests; a name conflict is versioned and reallocated

`POST /api/machines` **MUST ingest the requested machine.** It does not reject a
name that is already resident, and it does not replace the machine holding that
name.

**"Already resident" is runtime state, not corpus state.** A name is resident
when a machine carrying it has been previously ingested and is still held in
*this engine's* machine corpus. It is not a question of what the corpus on disk
declares, and it is not shared between engines — an engine that never ingested
a machine has no conflict for its name.

Two consequences follow, and both are contract:

- **`DELETE` frees the name.** Remove the machine holding it and the next `POST`
  of that name is not a conflict: no version suffix, and the **declared mapping
  is honoured**. Versioning is a response to a collision that exists at the
  moment of ingestion, not a permanent mark on a name.
- **ingest → delete → ingest returns the same machine in its initial
  condition.** Not merely a machine with the same name: the same declared name,
  the same declared regions, and the state a freshly-loaded machine has — every
  sequence at its initial Reality Events, no accumulated activation, no matched
  history. The cycle is idempotent, and repeating it any number of times lands
  in the same place.

  This follows from the machine being rebuilt from the request body on every
  ingestion rather than revived from anything retained, and it is stated because
  it is the property that makes `DELETE` safe to rely on. A cycle that returned
  a machine mid-flight — or one carrying a version suffix from a collision that
  no longer exists — would make re-ingestion a different operation from
  ingestion, and a caller reloading a machine would have no way to reach a known
  state.

  **The minted id and the load timestamps are not state and do differ.** A
  re-ingested machine gets a fresh id, and its `outputEvents[].timestamp` records
  when *this* ingestion happened. Both are records of the act of loading, not of
  what the machine has done, and a comparison asserting this property must drop
  them — as every cross-runtime comparison already drops ids
  (`scripts/lib/parity_identity.py`). Verified across three cycles on all three
  runtimes: with ids and load timestamps excluded, every cycle lands on the
  identical initial condition; with them included, the timestamps are the only
  difference.
- **A machine with no `perceptualMapping` still occupies its name.** It is
  ingested and resident even though it never enters the perceptual space, so a
  second machine of that name is versioned — and, having no region to reallocate,
  is ingested under the versioned name with nothing allocated.
- **`GET /api/machines` lists every resident machine**, mapped or not, and
  `GET /api/machines/:id` answers for each (owner decision, 2026-10-05,
  RealityEngine_CPP#163). The list is how a caller finds a machine to delete; a
  resident machine it omitted could be neither found nor removed. C++ listed
  only the machines in its perceptual space and omitted mapping-less ones while
  LSP and Scala listed them, a 2-1 split.

When the requested `name` is already held by a resident machine:

1. **The ingested machine's name carries a version suffix.** The engine takes
   the requested name's **base** — the name with a trailing ` v<n>` removed, if
   it has one — and assigns `base v<m>` for the lowest `m ≥ 2` not already
   resident. The suffix is applied to the *requested* name's base, never to the
   resident one: the machine already in the engine is not touched, renamed, or
   moved.

   So the sequence continues rather than nesting:

   | requested | already resident | ingested as |
   |---|---|---|
   | `Foo` | `Foo` | `Foo v2` |
   | `Foo` | `Foo`, `Foo v2` | `Foo v3` |
   | `Foo v2` | `Foo`, `Foo v2` | `Foo v3` |
   | `Foo v2` | `Foo`, `Foo v2`, `Foo v3` | `Foo v4` |
   | `Foo v3` | `Foo`, `Foo v2` | `Foo v3` — no conflict, taken as requested |

   **The base is recovered, not stacked.** Appending to the requested name
   verbatim would give `Foo v2 v2` and then `Foo v2 v2 v2`, and a caller
   re-posting what it received would drift further from the base on every
   attempt. Recovering the base keeps one version sequence per machine name
   however the caller addresses it.

   A name that ends in ` v<n>` and is *not* resident is ingested exactly as
   requested — the base is consulted only to number a conflict, never to rewrite
   a name that has none.
2. **Its perceptual mapping is newly allocated.** The regions the request
   declares are **not** used. The engine allocates a fresh input region and a
   fresh output region that do not overlap or intersect any resident machine's
   regions, growing the perceptual space to fit.
3. The response reports the machine as ingested — versioned name, minted id and
   allocated regions — so a caller learns what it actually received.

A `POST` whose name is **not** resident is unchanged: the declared name and the
declared regions are honoured exactly.

`PUT /api/machines/:id` and `PATCH /api/machines/:id` are unchanged. They address
an existing machine **by id**, and neither versions a name nor reallocates a
region — a caller that means "make this id be this machine" already has that
route, and this rule must not turn it into a second way to create machines.

###### Why ingest rather than reject or replace

Rejecting makes a re-import fail on the first machine a caller was wrong about.
Replacing silently discards a machine that may have advanced — sequences
mid-flight, activation state — and gives the caller no way to tell a replacement
from a first registration.

Ingesting keeps both machines, keeps both observable, and keeps the caller's
request satisfied. The disambiguation is visible in the response rather than
inferred from a count.

###### The allocation must be deterministic, or the runtimes diverge

Regions are **not** engine-scoped the way ids are: `mergeBatch` carries
`region.offset`, `activeRegions` is ordered on it, and the merge batch is
ordered by `(machineName, region.offset)`. An allocator that produced different
offsets per runtime would put every conflicted machine's output in a different
place on each engine, and every comparison over those fields would report a
divergence that is really an allocation difference.

So the allocation rule is fixed: **append at the end of the current perceptual
space — the input region first, then the output region, contiguously, in that
order.** Given the same resident corpus and the same sequence of ingestions,
three runtimes allocate identically, and a conflicted machine stays comparable.

###### What this costs, stated plainly

The declared mapping of a conflicted machine is **discarded**. A caller that
posts a machine expecting it to read cells 100–104 gets one reading somewhere
past the end of the space instead, and the only way to know is to read the
response. That is the price of guaranteeing ingestion, and it is why the
response must carry the allocated regions rather than echo the request.

It also means a conflicted machine observes a region **no PE source writes**, so
it will not fire until something targets its new input region. It is ingested,
resident and inert — which is a different state from ingested and wrong, and the
response is what distinguishes them.

##### POST /api/machines keeps a declared id

A machine whose body declares an `id` is ingested **under that id when no
resident machine holds it**. Otherwise — the id is held, or none is declared —
the engine mints one (`machine-<uuid>`). Decided by the owner on 2026-10-18 for
`POST` only: loading at boot is unchanged, and every runtime still derives
`machine-<file stem>` there.

Both halves were violated, in opposite directions, and only machines loaded at
runtime reach them, which the regression corpus never does (none of its machines
declares an id; 10 of 1,328 corpus machines do):

- **C++ and Scala minted for every POST**, so a runtime-loaded machine had a
  different id on each engine and `GET /api/machine-graph` differed in bytes
  across the quorum (found by the release install, ReleaseRoadmap C6).
- **LSP reused a held id.** Its machine table is keyed by id, so re-posting a
  file that declares one replaced the resident machine with the versioned copy —
  the replacement *POST /api/machines always ingests* forbids.

A minted id still marks itself by shape, so the byte comparisons normalise it
as before (`minted:<kind>`); a kept declared id is corpus identity and is
compared byte for byte.

##### POST /api/machines takes either the Machine object or the corpus envelope

Two accepted request bodies, disambiguated by an **object-valued `machine`
key**:

```
{"version": "1.0.0", "machine": {…}}    the corpus file envelope
{"name": …, "perceptualMapping": …}     the bare Machine object
```

If the body has a `machine` key whose value is an object, the body is the
envelope and the machine is that value. Otherwise the body **is** the machine.
`PUT /api/machines/:id` takes the same two.

**The disambiguation is total for this corpus.** All 1328 files carry the
envelope, and none has an inner machine with its own object-valued `machine`
key, so there is no machine for which the two readings differ. A machine object
that did carry a nested `machine` object would be ambiguous, and the corpus
schema should keep it that way — do not add such a field.

`version` belongs to the envelope. It is **required and validated** there on its
major component, because every corpus file carries one and loosening it would
let a file of the wrong major version load silently. The bare `Machine` schema
does not declare `version`, so it is optional in that shape — and still
validated when a caller supplies one, rather than ignored because of which shape
it arrived in.

A body that cannot be parsed into a machine answers **400**, never 500 and never
200. This is stated because it was violated in both available directions: cpp
answered 200 for a bare object, returned a machine named `unnamed` with no
sequences, and registered nothing — a caller was told a machine was created and
had none — while Scala answered 400 `Missing machine.name` for a body that
*had* a name, because it looked for `body.machine.name` in a body that was
itself the machine (#419). An error must name the field the caller has to add in
the shape they actually sent.

LSP implemented this correctly throughout and is where the rule comes from
(`src/loader.lisp:248`). The generated documents declare both shapes as a
`oneOf`, so a caller holding a corpus file can post it without unwrapping.

##### The perceptual space width is per-engine and is never compared across runtimes

`eventDimension` is a **runtime fact about one engine**, not a shared constant.
Each engine may, during normal operation, hold a different corpus and therefore a
different width — engines are loaded independently, a corpus may be added to at
runtime, and two engines holding different machine sets *should* report different
widths. A difference is not evidence of anything on its own.

The launch value is a **seed**. Every runtime grows its Reality Event length
during machine loading to fit each resident machine's declared regions, so the
width an engine ends at is a property of what it loaded, not of how it was
started.

**The criterion is internal consistency, per engine:** the width an engine
reports must cover `max(offset + length)` over the input *and* output regions of
every machine that engine is holding. That is checkable on a single runtime,
needs no quorum, and is the assertion the conformance checks make.

Recorded because the inverse reading cost three issues. A default launch read
`cpp=7680, scala=7680, lsp=16944`, and the 2-1 split was investigated as an
engine disagreement about a specific machine mapped at `[14364:14384]` — a
machine that was resident and live on all three throughout. The split was real
and was a defect (#364: two runtimes reported the seed rather than the space
they had grown to), but **the split alone never established that**, and reasoning
from it directly led to a harness change that would have entrenched the
misreading. Comparing widths between engines without first equalising their
corpora compares two different questions.

Writing the width is governed separately: a set below the live corpus
requirement must be refused, not clamped (#425).

##### Byte equivalence applies

`GET /api/engine/config` is a compared surface. Two runtimes that hold the same
configuration must serialise it identically — same control set, same names, same
order, same defaults. That is the whole point: the pathway exists so
configuration can be compared, and a comparison over a shape that differs per
runtime compares nothing.

**Except the keys of a `scope: machine` value**, which cannot be compared and
must not be. That `value` is an object keyed by machine id, and machine ids are
minted per runtime — the same corpus machine is
`machine-1789677668723-235803635` on C++, `machine-1U4PASL-6KJA1USAFM6O` on LSP
and `machine-1789677670509-164e9eac` on Scala. Requiring the serialisations to
match would require an equality that id generation forbids, so the clause as
first written could never have passed and would eventually have been read as
the pathway being broken.

What is compared for a machine-scoped control is everything else: the control
set, field names, field order, `scope`, `default`, `mutable`, the number of
entries in `value`, and the distribution of values across them. Measured
against the live universe, all of those agree on all three runtimes at 1338
machines each, and only the keys differ. This is the scoping rule of
RealityEngine_CI#397 reaching configuration: an id is meaningful only inside the
engine that minted it, so a comparison across engines cannot be keyed on one.

Controls are emitted **sorted by `name`**, for the reason the active-region
ordering exists: a set walked in each runtime's own iteration order reports the
same content three ways and no two runtimes ever agree (#197).

##### Phase 1 — `transitionsInhibited`

The first control on the pathway, chosen because it is **machine-scoped**. A
pathway proven only against engine-wide scalars would look finished and fail on
the first per-entity control, which is most of them.

Its behaviour is defined under `POST /api/engine/process`, and it is unchanged
by this route: `false` accepts the Universal Reality Event and flows it through;
`true` accepts it and does not pass it forward. It is declared in the universal
table below, with the Phase 2 controls.

##### Phase 2 — the observational filters

Four engine-scoped controls join `transitionsInhibited` from Phase 1.

##### The universal control set

Every runtime implements every row, with these names and these defaults. **A
comparison requires this set to match exactly**; a runtime holding a different
default is wrong rather than different.

| control | scope | default | mutable | |
|---|---|---|---|---|
| `arbitrationRetention` | `engine` | `false` | `true` | arbitration records retained per step; `false` is the legacy escape (#296) |
| `arbitrationWindow` | `engine` | `1` | `true` | steps of arbitration records retained, ending at the latest; `[0, 1024]` (#296) |
| `clone.maxActive` | `engine` | `8` | `true` | live clones allowed per template on this engine instance; a whole number in `[0, 1024]` ("Cloneable machines") |
| `historyLimit` | `engine` | `250` | `true` | entries retained in the simulation-step history |
| `includeActiveRegions` | `engine` | `true` | `true` | the active-region list in a step response |
| `includeMachineResults` | `engine` | `true` | `true` | per-machine results in a step response |
| `includePerceptualSpace` | `engine` | `true` | `true` | the perceptual-space vector in a step response |
| `klineCapture` | `engine` | `false` | `true` | K-line capture at each committed step ("Managing K-lines during operation"); `false`: capture is off at boot unless configured, and switched at runtime (owner, 2026-11-27) |
| `klineFeedbackHops` | `engine` | `3` | `true` | contributor hops a closing K-line follows; a whole number in `[0, 16]` |
| `klineFlowCapture` | `engine` | `false` | `true` | phase 2: whether new flow K-lines open ("Flow windows"); turning it off lets open ones run to their close |
| `klineMaxSpan` | `engine` | `256` | `true` | the span limit, in steps: a window that reaches it closes `windowed` and a continuation carries on ("Windows"); a whole number in `[1, 65536]`, applied to K-lines that open after it changes |
| `klineQuietSteps` | `engine` | `3` | `true` | phase 2: the consecutive quiet steps that close a flow K-line `quiescent`; a whole number in `[1, 1024]`, applied at open |
| `klineStoreMaxBytes` | `engine` | `2147483648` | `true` | the K-line store's sealed-segment budget, in bytes; a whole number in `[0, 9007199254740991]` |
| `machineJsonSummary` | `engine` | `false` | `true` | `GET /api/machines/json/:name` answers the machine's list form instead of its full form (below; #886) |
| `phaseDetail` | `engine` | `false` | `true` | step phase timing: when on, `/api/metrics` reports the five declared step phases (below) |
| `transitionsInhibited` | `machine` | `false` | `true` | whether a machine passes its Reality Event forward |

This table is the declaration, and `regression-engine-config-parity.py` **parses
it** rather than restating it. A gate carrying its own copy of the contract is a
second contract: it passes when the runtimes agree with the copy, which is not
the same as agreeing with the specification, and the two drift in exactly the
way this pathway exists to catch.

**`historyLimit` converges on 250**, and this is a contract decision rather than
a measurement. The declared defaults in source are **256 on C++, 250 on LSP and
1000 on Scala**; 250 is chosen because C++ and LSP already sit within six of
each other and Scala's 1000 is the outlier, not the target, for a buffer holding
a full step record per entry across 1338 machines.

A live engine reporting some other number is not evidence of a fourth default.
`/api/runtime/options` reports a **value with no default beside it**, so a
runtime someone has written to is indistinguishable there from a runtime shipped
that way — and that is not hypothetical: `RealityEngine_Manager/scripts/smoke-test.sh`
PATCHes `historyLimit` to 100 and does not restore it, so any engine a smoke run
touched reports 100 forever after. This document said so, having read the live
value as a default.

That is the argument for the pathway, arriving as evidence against the person
making it. `GET /api/engine/config` reports `default` beside `value` for exactly
this reason: the two questions "what does this runtime hold" and "what is this
runtime supposed to hold" have different answers, and a surface that answers only
the first cannot be used to detect drift in the second.

It bounds the **simulation-step** history only. The ISRE and OSRE trajectory
histories have their own limit and are not governed by this control — worth
stating because the parity stages read the trajectories, and a reader who
assumes otherwise would think lowering this control narrows what a comparison
can see.

##### Not every control is universal, and the difference must be sayable

`phaseDetail` was the example. It existed on C++ alone and gated clock reads
inside `merge_build`, whose sub-phases LSP and Scala do not have. Requiring all
three to carry it as it stood would have produced, on two runtimes, a control
that accepts `true`, reports `true`, and changes nothing. That is the precise
failure this pathway exists to remove, rebuilt deliberately and called
conformance. **A control that reports a value it does not act on is worse than
an absent one**, because an absent control is visible and a lying one is not.

It became universal by giving every runtime something real to measure, not by
adding the flag (owner decision, 2026-10-05). The step phases every runtime
shares under "Step completion" are what it now times; see "`phaseDetail`: step
phase timing" below. C++'s `merge_build` sub-phases remain, as C++
instrumentation metrics behind the same gate.

So the pathway distinguishes two kinds:

| | |
|---|---|
| **universal** | every runtime implements it, same name, same declared default. The set must match exactly across runtimes; a difference is drift. |
| **instrumentation** | a runtime exposes it because it has the machinery behind it. Declared here with the runtimes that carry it. A difference is a capability difference, not drift. |

| instrumentation control | `scope` | `default` | runtimes |
|---|---|---|---|
| *(none declared today)* | | | |

Both kinds use the same five-field shape, so nothing about the response changes
and a reader cannot tell them apart from the wire — which is correct. **Which
controls are universal is declared here, not inferred from what the runtimes
happen to agree on.** Inferring it would make the comparison circular: three
runtimes that all omit a control would define it out of the contract, and the
`historyLimit` split is exactly what happens when the runtimes get to decide.

##### `phaseDetail`: step phase timing

When `phaseDetail` is `true`, every runtime measures each step in **five phases**,
each the span between two boundaries every runtime already has ("Step
completion"):

| boundary | |
|---|---|
| B0 | the step starts |
| B1 | ISRE(n) is captured |
| B2 | every composer has joined |
| B3 | OSRE(n) is resolved |
| B4 | the (ISRE(n), OSRE(n)) pair is committed, arbitration retained with it |
| B5 | the completion point is published |

| phase | span |
|---|---|
| `step.isre_capture` | B0 → B1 |
| `step.compose` | B1 → B2 |
| `step.resolve` | B2 → B3 |
| `step.commit` | B3 → B4 |
| `step.publish` | B4 → B5 |

The phases tile the step: they sum to B0 → B5 with nothing unattributed. Whether
a step is measured is decided at B0, so turning the control on or off mid-step
never splits one step's phases.

`GET /api/metrics` reports them while the control is on:

```
re_step_phase_seconds_total{runtime="<rt>",phase="step.<name>"}   one line per phase, seconds summed over measured steps
re_step_phase_detail_steps_total{runtime="<rt>"}                  steps measured
```

While it is off those lines are **absent, not zero**: zero would read as "this
costs nothing", which is a claim, where absence says "not measured".
`re_step_phase_detail{runtime="<rt>"}` (0 or 1) is always present. The totals
are counters since boot: a reset does not clear them, and turning the control
off and on resumes them.

Timings differ on every run of every engine by construction, so they live in
`/api/metrics`, which is never compared byte for byte, and **never on the step
response**, which is. What is held N-of-N is that the control exists with this
declared default (checks 1–3 of `regression-engine-config-parity.py`) and that
it acts: on, one pushed step adds one measured step and time to the phases;
off, the phase lines go away (check 4).

C++ also reports its finer phases (`machine_join`, `merge_build`, … always) and
the `merge_build.*` sub-phases (behind this gate) under the same metric name.
These are C++ instrumentation and are not part of the contract.

**The per-request flags remain.** A caller declining `machineResults` on one
push is not configuration; folding it in would make response shape depend on
hidden state. The config value is the **default a request overrides** — which is
already how C++'s `includeMachineResultsDefault` behaves, and this makes that
relationship declared rather than incidental.

`compact` is **not** a control. It is a request-body field that sets
`includeMachineResults` false for that one call when the field is omitted, so it
has no stored value to read or write — and giving it one would imply an engine
could be left in a compact mode, which nothing implements and nothing should.

##### `projectionControls` is removed from `/api/runtime/options`

It was an object of prose strings describing request-body fields, emitted by C++
and Scala and absent from LSP. Nothing reads it — no consumer exists in any
repository — and the two that emit it already disagree: C++ carries four keys
and Scala five, with Scala documenting `includeActiveRegions` and C++ not.

Documentation of a request field belongs in this document, where there is one
copy. Carried in a response body it is three copies that drift, and it makes
`/api/runtime/options` a surface that cannot be compared byte-for-byte while one
runtime omits it. The relationship it described is stated above: the config
value is the default, the request field overrides it for one call.

##### `/api/runtime/options` and `/api/engine/config` are one state

They are two views of the same values, not two stores. A write through either is
visible through the other immediately, and a runtime holding two copies that can
disagree does not conform.

`/api/runtime/options` is retained rather than removed: it is the flat shape
existing callers use, and it carries no scope or default. `/api/engine/config`
is the enumerable one — it is what a comparison reads, because it reports every
control with its declared default beside its current value, which is what makes
the drift this issue exists to prevent visible on the first run.

### Runtime Introspection

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/runtime/metrics` | ✓ | ✓ | ✓ |
| GET | `/api/runtime/vector-space` | ✓ | ✓ | ✓ |
| GET | `/api/runtime/storage-footprint` | ✓ | ✓ | ✓ |
| GET | `/api/runtime/options` | ✓ | ✓ | ✓ |
| PATCH | `/api/runtime/options` | ✓ | ✓ | ✓ |

### Vectors

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| POST | `/api/vectors/search` | ✓ | ✓ | ✓ |
| POST | `/api/vectors` | ✓ | ✓ | ✓ |
| GET | `/api/vectors/:id` | ✓ | ✓ | ✓ |
| DELETE | `/api/vectors/:id` | ✓ | ✓ | ✓ |

### Sequences

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/sequences` | ✓ | ✓ | ✓ |
| POST | `/api/sequences` | ✓ | ✓ | ✓ |
| GET | `/api/sequences/:id` | ✓ | ✓ | ✓ |
| DELETE | `/api/sequences/:id` | ✓ | ✓ | ✓ |
| POST | `/api/sequences/:id/reset` | ✓ | ✓ | ✓ |
| POST | `/api/sequences/:id/vectors` | ✓ | ✓ | ✓ |
| POST | `/api/sequences/persist` | ✓ | ✓ | ✓ |

### Engine

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/engine/stats` | ✓ | ✓ | ✓ |
| GET | `/api/engine/active` | ✓ | ✓ | ✓ |
| GET | `/api/engine/history` | ✓ | ✓ | ✓ |
| GET | `/api/engine/osre-history` | ✓ | ✓ | ✓ |
| GET | `/api/engine/isre-history` | ✓ | ✓ | ✓ |
| GET | `/api/engine/steps/:n/pair` | ✓ | ✓ | ✓ |
| GET | `/api/engine/clock` | ✓ | ✓ | ✓ |
| GET | `/api/arbitration` | ✓ | ✓ | ✓ |
| GET | `/api/klines` | ✓ | ✓ | ✓ |
| GET | `/api/klines/open` | ✓ | ✓ | ✓ |
| GET | `/api/klines/stats` | ✓ | ✓ | ✓ |
| GET | `/api/klines/:id` | ✓ | ✓ | ✓ |
| POST | `/api/klines/export` | ✓ | ✓ | ✓ |
| POST | `/api/runtime/snapshot` | ✓ | ✓ | ✓ |
| GET | `/api/runtime/snapshots` | ✓ | ✓ | ✓ |
| GET | `/api/runtime/snapshot/:id` | ✓ | ✓ | ✓ |
| POST | `/api/runtime/snapshots/nearest` | ✓ | ✓ | ✓ |
| DELETE | `/api/runtime/snapshot/:id` | ✓ | ✓ | ✓ |
| POST | `/api/runtime/restore` | ✓ | ✓ | ✓ |
| POST | `/api/engine/process` | ✓ | ✓ | ✓ |
| POST | `/api/engine/reset` | ✓ | ✓ | ✓ |
| GET | `/api/engine/failsafe` | ✓ | ✓ | ✓ |
| PUT | `/api/engine/failsafe` | ✓ | ✓ | ✓ |
| POST | `/api/engine/failsafe/activate` | ✓ | ✓ | ✓ |
| POST | `/api/engine/failsafe/release` | ✓ | ✓ | ✓ |

#### `GET|PUT /api/engine/failsafe`, `POST /api/engine/failsafe/activate|release` — domain fail-safe vector ($\mathbf{s}_{\mathrm{safe}}$, GOV-R25)

Every voting Reality Engine supports a domain-declared fail-safe vector
`failSafeVector` (sparse map of non-negative integer cell index string → finite
float value, e.g. `{"14090": 1.0, "14091": 0.0}`) and optional sorted
`triggerCells` (OSRE cell indices such as `GOV12`'s `REVOKE_EPOCH` that
auto-activate containment when asserted `> 0.0`).

- **`GET /api/engine/failsafe`** returns:
  `{"configured": bool, "active": bool, "reason": string|null, "triggerCells": [int], "failSafeVector": {"<cell>": number}, "activatedAtStep": int|null, "engineFailSafeVectorAsserted": bool}`.
  `engineFailSafeVectorAsserted` is `active && configured`.
- **`PUT /api/engine/failsafe`** accepts `{"failSafeVector": {...}, "triggerCells": [...]}` (non-negative integer cell indices, finite numeric values; `400` on invalid input). An empty `failSafeVector` clears the configuration and deactivates containment. The perceptual space grows if needed to cover every configured cell.
- **`POST /api/engine/failsafe/activate`** (optional `{"reason": "..."}`, default `"manual"`) activates fail-safe containment immediately (`409` if `!configured`), applies `failSafeVector` to the current space, and returns the `GET` shape.
- **`POST /api/engine/failsafe/release`** clears `active`, `reason` and `activatedAtStep` while preserving `failSafeVector` and `triggerCells`.
- **Step phase 4 (post-arbitration OSRE commit):** after L2 arbitration resolves machine outputs into the step's OSRE and before `OSRE(n)` is recorded:
  1. If `configured && !active`, check `triggerCells` in ascending order; on the first cell `c` with OSRE value `> 0.0`, set `active = true`, `reason = "trigger-cell:<c>"`, `activatedAtStep = stepNumber`.
  2. If `active && configured`, overwrite every `(cell, value)` in `failSafeVector` (ascending cell order) into both the live space and `OSRE(n)` (removing `cell` from sparse `OSRE(n)` when `value == 0.0`).
- **`POST /api/engine/reset`** clears `active`, `reason` and `activatedAtStep` while preserving `failSafeVector` and `triggerCells`. When unconfigured (default at boot), step output is byte-identical to prior behavior.

#### `POST /api/engine/process` — map across machines, in parallel

**The unit of iteration is the machine, never the sequence.** For each
registered machine, drive the input through that machine's currently active
Reality Events and take the machine's own output. A machine that produces no
output contributes nothing.

```
snapshot = atomically collect the active Reality Event space across all machines
results  = in parallel, for each machine: machine.process_input(vector)
outputs  = [ { **r.machineOutput, "mergedOutput": r.mergedOutput } for r in results if r.machineOutput ]

{ "result": { "inputEvent": [...], "timestamp": <ms>, "outputs": [...] } }
```

`outputs` is **one arbitrated output per machine that fired**, not one per
sequence that asserted. Each entry carries the firing machine's `machineOutput`
fields (`id`, `vector`, `metadata`, `timestamp`, `provenance`, `assertedOutputs`)
together with `mergedOutput` (the machine's declared fold, matching
`POST /api/machines/:id/process`, `RealityEngine_Machines#164`). Passing through
the machine is what applies its arbiter rule, its output-merge transformation
and its perceptual mapping. A walk over sequences skips all three and reports
raw assertions no consumer can resolve back to a machine's actual output.

Three properties, and the iteration model exists to make them possible:

1. **Atomic collection.** The active Reality Event space is sampled once,
   universe-wide, as a single consistent snapshot. A machine registered or reset
   partway through a call must not appear in some outputs and not others.
2. **Machine-level parallelism.** Machines are independent at this boundary and
   are processed concurrently. Iterating sequences forecloses this — sequences
   share machine state, so a sequence-level walk has no safe unit to parallelise
   over.
3. **Atomic join.** The parallel invocations complete into one result set before
   any output is emitted. A partial fan-in is not a shorter answer, it is a
   wrong one.

Implementations should reach for their language's async primitives rather than a
serial loop — futures, actor fan-out, task groups.

**All three runtimes implement all three properties** (RealityEngine_CI#254,
verified in the hosted lane):

| | iteration | parallelism | atomic collection | atomic join |
|---|---|---|---|---|
| C++ | machines | pool + futures | sampled into `jobs` | placement by index |
| LSP | machines | `lparallel pmap` | `machine-snapshot` | snapshot order |
| Scala | machines | actor asks | `getAllMachines` | `Future.sequence` |

The change that matters is not that the gaps closed — it is that **atomicity
stopped being free**. C++ and LSP had it trivially before, because a serial loop
cannot interleave. Both now fan out, so both had to earn it: C++ places results
by index rather than appending on completion, and LSP's `pmap` returns in
snapshot order over a list sorted by machine id.

**What is joined internally is observable at the step's completion point.**
This table is the `/api/engine/process` route. The step itself — a perceive or a
simulation step — composes its machines the same way on every runtime: in
parallel, joined before OSRE(n) resolves, with the committed (ISRE, OSRE) pair
published through a synchronisation primitive and served by
`GET /api/engine/steps/:n/pair` (see "Step completion" under "Trajectory
histories", RealityEngine_CI#375). Until #375 the LSP and Scala steps composed
machine after machine, and harnesses substituted elapsed time (`--settle-ms`)
for a completion point nothing exposed; a wall-clock settle is a guess that is
silently wrong under load, and a reader that catches a half-written step reports
it as engine divergence.

##### The input may be universal or machine-space, and length says which

The route's purpose is to process the currently active Reality Events across the
universe, so it MUST accept a **Universal Reality Event** — and until
RealityEngine_CI#267 it could not. All three runtimes passed `body["vector"]`
straight to every machine, so a machine whose input region is four cells wide was
compared against a 16,944-cell vector, matched nothing, and reported having
matched nothing. No error, no warning, a well-formed empty result.

**The shape is decided by length**, against the runtime's declared vector
dimension:

| `vector.length` | read as | applied |
|---|---|---|
| `== dimension` | a Universal Reality Event | **decomposed** — each machine receives the slice at its own `perceptualMapping.input` |
| otherwise | machine-space | passed to every machine unchanged |

Length rather than a flag because the two are already distinguishable and a flag
would let a caller assert a shape the payload contradicts. The machine-space
form is retained rather than removed: it is what every existing caller sends,
including the smoke tests, and it remains the direct way to drive every machine
with one input.

**Decomposition is the same operation as the OSRE merge, reflected.** A machine's
input is a slice of the universal space at its declared mapping, exactly as its
output is written back to a slice at another:

```
extract_machine_input (mapping.input)    universal -> machine   decompose
merge_machine_output  (mapping.output)   machine   -> universal compose
```

Both are per machine, both bounded by a declared region, both independent across
machines — so the decomposition parallelises over the same partition the fan-out
already uses, and the atomic collection that makes the fan-out consistent makes
the decomposition consistent too.

A machine whose declared input region falls outside the presented vector
contributes nothing and is not an error: the universe is larger than any one
deployment's space, and refusing would make a partial space unusable rather than
partial.

Stated here because it was not stated anywhere: the route appeared in the table
above with three ticks and no semantics, and three runtimes read the blank
differently. A tick means the path answers, not that it agrees.

##### `transitionsInhibited` — accept the event, decide whether it flows

A machine carries `transitionsInhibited`, and it governs what happens to a
Universal Reality Event presented to that machine:

| value | behaviour |
|---|---|
| `false` (**default**) | accept the Universal Reality Event and **flow it through** to the Reality Engine — the machine perceives it, its sequences may transition, and it may present an output |
| `true` | **accept** the Universal Reality Event and **do not pass it forward** — the machine perceives nothing, no sequence transitions, and it presents no output |

Both values *accept* the event. The flag decides whether it is carried forward,
not whether it is admitted, and an inhibited machine is not an error: it returns
the shape of a machine that matched nothing, with no state change. Refusing
loudly would surface a condition the caller cannot act on, at a seam where the
correct behaviour is a no-op.

**All runtimes must implement it, and the defaults must agree.** The default is
`false` — a machine flows events through unless something inhibits it — and that
default is part of the contract rather than each runtime's own choice.

Agreement on the default matters as much as agreement on the behaviour, because
the flag is not on the wire. A runtime that defaults to `true` where the others
default to `false` answers the same request with zero outputs instead of many,
reports no error, and looks from outside exactly like a universe in which
nothing fired. Nothing in the response distinguishes "inhibited by default" from
"nothing matched", so a divergence in the default is a silent divergence in
every result the route produces.

The same applies to *when* a runtime sets the flag. C++ sets it on registry
copies at `add_machine`; a runtime that sets it at a different point, or on a
different collection, has agreed on the default and still disagrees on the
answer. The contract is the pair: default `false`, and inhibited only for
machines held outside the stepping path.

Today only C++ has the flag at all (`Machine::transitionsInhibited`), and it was
undocumented — which is how `POST /api/engine/process` came to iterate C++'s
registry copies, every one of them inhibited, and return zero outputs where LSP
and Scala returned 167 (RealityEngine_CI#254).

**What it is for.** C++ holds two machine collections — the declared registry
and the `PerceptualSpaceRuntime` — and only the runtime's copies are stepped by
the PE→RE→PE path. Inhibiting the registry's copies stops an endpoint advancing
a machine nothing else observes, which would fork the two. The flag is that
guarantee made explicit rather than left to which collection a route happened to
reach for.

**Consequence for parity.** Zero outputs is a *correct* answer when every
machine reached is inhibited, and a *defect* when it is not — the two are
indistinguishable in the response, which carries no error either way. So a
cross-runtime comparison of this route must read the flag rather than infer from
the count. Two things are gated, not one:

- **the defaults agree** — every runtime reports the same inhibited state for the
  same machine set, checked directly rather than deduced from output counts;
- **agreement on zero is parity only if they also agree they were inhibited** —
  otherwise it is three runtimes independently returning nothing, which is the
  vacuous pass a parity stage exists to prevent.

`regression-engine-process-parity.py` gates both.

#### `POST /api/engine/process` with `acsVote` — an ACS Guardian vote *(1.7.0; owner, 2026-12-26; RealityEngine_CI#1175)*

When Manager's ACS Guardian runs as the 5-of-5 vote orchestrator
(`RE_ACS_VOTE_ORCHESTRATOR=on`), it asks each voter for a signed verdict on one
hook. It asks through this route, because the route **commits nothing**: a vote
must not change the state it guards. A body with `acsVote` is a vote. It may
not also carry `vector`, `sparseVector` or `domainVectors`. A vote:

- takes no step, ticks no clock (neither `lamport` nor `step`), records no
  coverage and writes no K-line, ISRE or `/api/engine/history` record;
- decides the hook by the instance's **per-call policy**, a K7 decision table
  (`docs/A2A_FRAMEWORK_SPEC.md` § 7.1) read once at boot from
  `RE_ACS_POLICY_PATH`. In regression and the release it is
  `config/acs-mcp-policy.json`, the same document Manager's Guardian decides by
  when the orchestrator is off;
- signs its verdict with the instance's own ACS key (CI#929), read once at boot
  from `INSTANCE_ACS_KEY_FILE`: 32 bytes as 64 lowercase hex characters.

**Request:**

```json
{ "acsVote": {
    "voteId": "vote-17",
    "hook": "protocols/MCP/tools/call",
    "request":  { "name": "re.read_state", "arguments": {} },
    "metadata": { "session_id": "mcp-http", "agent_id": "mcp-client" },
    "caller":   { "agentId": "mcp-client", "sessionId": "mcp-http" } } }
```

`request`, `metadata` and `caller` are the three roots a policy rule's `field`
may address. Each defaults to `{}` when absent; any other key in `acsVote` is
ignored.

**Decision:** § 7.1 exactly. The first rule whose `hook` equals `acsVote.hook`
and whose `when` holds decides, else `default`. The dispositions the table may
name here are `allow`, `deny` and `ask`. A vote reports one of the two verdicts
the quorum counts: `allow` when the decision is `allow`, `deny` otherwise
(`ask` is a deny to the quorum, and Manager raises the ask itself).

Manager verifies the verdict signature and checks that `chainHash` binds the
returned `disposition` and `ruleId` to this vote and hook. Only five verified
`ask` decisions may raise an ASK through the Guardian's distinct-approver
workflow. A mismatch or an ASK/DENY split stays denied; the binary verdict
alone never authorizes raising an ASK.

**The signed verdict** is CI#929's, over the JCS bytes of exactly these six
members:

| Member | Value |
|---|---|
| `voteId` | `acsVote.voteId`, echoed |
| `instanceUuid` | the instance's `INSTANCE_UUID` |
| `corpusDigest` | the policy's digest: lowercase hex SHA-256 of its JCS bytes. The vote's "corpus" is the table it decided by |
| `contextDigest` | lowercase hex SHA-256 of `JCS({"hook", "request", "metadata", "caller"})`, as the engine received them after defaulting |
| `verdict` | `"allow"` or `"deny"` |
| `chainHash` | lowercase hex SHA-256 of `JCS({"voteId", "hook", "disposition", "ruleId"})`, where `disposition` is the table's (`allow`, `deny` or `ask`) and `ruleId` is the deciding rule's `id`, or `""` when `default` decided |

`signature` is `hmac_sha256(key, JCS(those six))` as lowercase hex.

**Response** (200):

```json
{ "result": { "acsVerdict": {
    "voteId": "vote-17", "instanceUuid": "…", "corpusDigest": "…", "contextDigest": "…",
    "verdict": "allow", "chainHash": "…", "signature": "…",
    "disposition": "allow", "ruleId": "mcp-read-tools", "reason": "read-only tool" } } }
```

**Failures** never produce a verdict:

- 400 `{"error": …}`: `acsVote` is not an object, `voteId` or `hook` is not a
  non-empty string, or the body also carries a vector.
- 503 `{"error": …}`: the instance has no policy or no key (`RE_ACS_POLICY_PATH`
  or `INSTANCE_ACS_KEY_FILE` unset, unreadable or invalid). An instance that
  cannot vote says so instead of voting.

A missing or 503 vote is a missing instance to the quorum, which denies
(`instance_unverified`).

**Manager verifies** each verdict before counting it:

- the signature, with that instance's key, which Manager reads from
  `RE_ACS_INSTANCE_KEYS_FILE`: a JSON object mapping `instance_uuid` to the hex key;
- `voteId` and `contextDigest`, against its own;
- `corpusDigest`, against the digest of the policy it loaded.

Any mismatch is `instance_unverified`; two verified verdicts that differ are
`engine_disagreement`.

**Keys** belong to an instance, like its UUID, and are kept with it. CI
allocates them and writes, for each instance:

- `INSTANCE_ACS_KEY_FILE` for that instance alone;
- the `RE_ACS_INSTANCE_KEYS_FILE` map for Manager.

The release install generates them in re-init beside the instance UUIDs.

#### `GET /api/engine/history` — the `/api/engine/process` audit trail

One record per `POST /api/engine/process` call, newest first, capped at 256:
`{"type": "engine-process", "result": …}`. `?limit=n` returns the n most recent.

This path meant three different things. C++ served the audit trail; LSP pushed
step records onto the same list and served both from it, so the endpoint
returned steps here and audit envelopes there; Scala served the CES transition
history. An observer asking one question of three engines got three kinds of
answer — the observability contract broken on a public surface, not a
behavioural difference (RealityEngine_CI#148).

Step records live at `GET /api/perceptual-simulation/history` and only there.
Scala's CES transition history remains available in-process and is still
counted by `ces_history_size` in `/api/metrics`; it is not a surface.

#### Trajectory histories

The two histories the cross-engine trajectory proof reads. What an engine is
actually presented with at step n is the seed mutated by arbitration feedback
from step n-1:

```
ISRE(1) = ISRESeed(1)
ISRE(n) = mergeBatch( ISRESeed(n), arbiter(OSRE(n-1)) )

ISRE-History = {ISRE(1) … ISRE(n)}
OSRE-History = {OSRE(1) … OSRE(n-1)}
```

**`ISRESeed(n)` is composed, not supplied.** It is the merge of the `n`-th
vector of every active test source, each written into its own machine's input
region — so one push advances every machine's sequence together, and the seed
queue is as long as the longest interned sequence. Those sources come from
machine ingestion (see "Machine ingestion" under Sources & Sensors); the seed
is the corpus's own stimulus.

This is not optional detail. A probe that registers its own source and pushes
values through it is measuring a **synthetic** stimulus: it exercises whatever
region it chose rather than the corpus, and three engines can agree on it while
disagreeing on everything the corpus would have driven. Any parity gate must
compose the seed from the interned test sources, and
`scripts/regression-trajectory-parity.py` is the definition of that comparison.

Every engine given the same corpus must produce the same two histories. That is
the claim the multi-engine deployment rests on, and neither history is
observable from a single-step response — two engines can agree at every step
examined in isolation and still be on different trajectories.

**OSRE(n)** — the output reality event vector: the resolved output-cell writes
committed by the corpus at step n. Observed at the commit, which is the only
instant the corpus's output for the step exists as a single-valued vector.

**ISRE(n)** — the input space reality event vector: the perceptual space as
presented to the corpus at step n. Observed immediately before the machines'
input snapshots are extracted from it.

The two are composed from different contributor sets, and the boundary between
them is where they meet:

- **OSRE composition admits machine contributions only.** External providers —
  ACP, MCP, MQTT, HealthKit, localAI, sensors — take no part in it.
- **Providers act on ISRE composition**, asynchronously, through PE assembly.
- **The whole OSRE build finalises before it is offered to ISRE composition.**
  There is no streaming of a partial OSRE into the next input space.

`ARBITER_CONTRACT.md` §1.1 carries the same statement with the registry
consequences, and §7.2 the fold rules either side of the boundary: a machine
folds its own output events under its declared `outputMergeTransformation`, while
an OSRE cell folds contestants from several machines under the registry rule and
can never inherit a contributor's.

#### The OSRE value is the equality indicator across runtimes

**Machines are compared by what they produce, not by what they are called.**

Machine identity does not survive the boundary between runtimes. The corpus
declares an `id` for **10 of its 1328 machines**; for the other 1318 every
runtime mints one, and they mint differently — C++ from the file stem, LSP from
the same stem lowercased, Scala from a timestamp and a UUID. An identity is
therefore a statement about which engine answered, not about which machine
acted, and a check that reaches for one reports divergence unconditionally
(#146).

The OSRE — the resolved output-cell writes — is what does survive. It is
computed from the corpus, resolved by a declared rule, and carries no engine-local
term. Two runtimes producing the same OSRE for the same input have agreed about
reality; two runtimes producing the same machine ids have agreed about nothing.

So, for every cross-runtime comparison:

- **Compare values.** OSRE cell values, output vectors, merge contributions.
- **Match by corpus `name`** where a comparison needs to pair machines up.
  `name` is corpus-declared and unique — 1328 of 1328, and unique within its
  domain by contract (`name_uniqueness_test.py`). It is a handle, not the
  evidence.
- **Do not compare identity.** Ids, minted output ids, timestamps.
  `scripts/lib/parity_identity.py` strips them once so the rule is applied at
  every probe point rather than restated per stage.

##### Order is not part of the evidence unless a field declares one

The OSRE value is the indicator; the **sequence it arrives in is not**. A
response's ordering is whatever the emitting runtime's container or sort
yielded, and a receiver that needs an order sorts on arrival. Requiring three
engines to agree on one would promote an implementation detail — which
container, which id scheme — into a contract, for no information gained
(#270).

Two fields are the exception, and they are exceptions because **this document
declares their order**, which makes the order itself contractual content:

- `activeRegions` — offset, length, machineId, type, ascending. See "Active
  regions"; enforced by `active_region_order_violations`.
- `mergeBatch` — canonically sorted, per `ARBITER_CONTRACT.md` §6.

Everything else is compared as a **multiset**: sorted in the harness before
comparison, with duplicates kept. Two machines presenting the same vector is a
different result from one machine presenting it, and a set would lose that
distinction.

The merge is not performed by the Reality Engine and is not observed here. The
Perception Engine assembles `ISRE(n)` from its sources — which the previous
step's output regions feed — and delivers it by push; the engine records what
it was presented with. So `ISRE-History` is the sequence of inputs the corpus
actually saw, whatever produced them, which is the only reading under which two
engines agreeing on it means anything.

Both observations are **atomic**: each is captured at its own point inside the
step and the pair is appended in one action, so the recorded entry and the
state the corpus saw cannot differ, and no observer can read a step whose
trajectories are half-written. Nothing needs to reconstruct a history after the
fact.

Arbiter *internals* are deliberately not covered. `mergeBatch` is a private
algorithm expected to change under training; its **effect** is fully captured
as the gap between `ISRESeed(n)` and `ISRE(n)`, without inspecting it.

Entry shape, both endpoints:

| Key | Notes |
|-----|-------|
| `stepNumber` | The step this entry records |
| `length` | Cells in the full input space — the dense width |
| `nonZero` | `[{index, value}]`, **ascending index**. A cell absent from this list is zero. |

Sparse because the dense vector is 16k+ cells of which a handful are ever
non-zero; lossless because `length` and the pairs reconstruct the dense vector
exactly, which is what makes a first-divergent-index comparison possible.

Ordering is **ascending `stepNumber`, oldest first** — the opposite of the step
history, which is newest-first because it is read as "what just happened".
These are read as sequences compared element by element, and the index of the
first disagreement is the answer they exist to give.

`?from=n` selects the first `stepNumber` to include; `?limit=n` caps the entries
returned from there. Both default to the whole history, which is capped at 1024
entries and cleared by `POST /api/reset`.

These two histories are the pair list of the corpus-scope K-line over the
retained span: each route reads one half of every pair. See "K-lines and runtime
snapshots", whose definition governs every history.

Regions are not compared. They are an abstraction laid across the input space
Reality Event: it is the vector that must be equivalent, and region
equivalence follows from it.

#### Step completion

An observer reads a step at its **completion point**, never after an elapsed
time (RealityEngine_CI#375). No runtime is a reference implementation: each
conforms to this section, and the route below is held to N-of-N byte
equivalence like every other.

**Composition is parallel, and OSRE waits for all of it.** Every runtime reaches
both observation points through the parallelism and synchronisation primitives
of its implementing language:

1. **ISRE(n)** is captured at its atomic point, before any machine reads its
   input.
2. Every mapped machine **composes** its Reality Event from ISRE(n), in
   parallel. The composition is joined by a synchronisation primitive — a
   future's `get`, a parallel map's return, `Future.sequence` awaited — and
   nothing that resolves OSRE begins until **every composer has completed**.
3. The results are folded in canonical order and **OSRE(n) is resolved
   atomically**, then committed together with ISRE(n) in one action.
4. The committed **(ISRE(n), OSRE(n)) pair** is published through a
   synchronisation primitive (a condition variable, a monitor), waking every
   observer waiting for step n.

Steps are numbered from 0 on every runtime.

**`GET /api/engine/steps/:n/pair?timeoutMs=W`** returns step n's pair, waiting
up to W ms on the primitive in (4) — not polling — for it to be committed. The
wait releases the step's lock, so the step being waited for can run.

| Status | Body | When |
|--------|------|------|
| 200 | `{"stepNumber": n, "isre": <entry>, "osre": <entry>}` | step n's pair is committed — at once if it already was |
| 408 | `{"error": "step n not resolved within W ms"}` | step n did not resolve within the window |
| 410 | `{"error": "step n is no longer retained"}` | step n resolved and has left the history (capacity 1024, or a reset) |
| 400 | `{"error": "step must be a non-negative integer"}` or `{"error": "timeoutMs must be an integer in [0, 60000]"}` | malformed request |

`<entry>` is the trajectory entry shape above (`stepNumber`, `length`,
`nonZero`). `timeoutMs` defaults to 5000 and may not exceed 60000. A reset
restarts step numbering, so a waiter for step n waits for the new step n.

The two history routes read under the same lock the step commits under, so
neither can return half of a step.

**Observing.** A push names the step it produced in `step.stepNumber`; the
observer waits for that step's pair and keeps the pairs keyed by step number.
A step number it did not cause between two of its own is another app instance
stepping the engine, and is reported as an exclusivity violation by number
(docs/OBSERVATION_EXCLUSIVITY.md) — never as an engine divergence.
`scripts/lib/step_observer.py` implements this for the parity stages, which no
longer take `--settle-ms`.

#### Arbitration retention and the instance clock

`GET /api/arbitration` reports the arbitration records of a step
(docs/ARBITER_CONTRACT.md §6). It used to report only the latest step, so a
reader that was not synchronous with the step loop read whatever step came last —
an interloping push, or a step it never caused — and three investigations blamed
three runtimes for a record that had simply been overwritten (#283). Records are
now retained **keyed by step**, under an instance clock, behind a legacy escape
(RealityEngine_CI#296). No runtime is a reference: this section and N-of-N
conformance govern.

##### The instance clock

A UUID identifies an **instance** — `cpp-1`, `lsp-2` — never an engine type or
an image, and **no two instances of any engine type may share one.** The
instance registry allocates it (`INSTANCE_UUID`, recorded as `instance_uuid`;
`scripts/lib/instance_uuids.py`); an instance launched without one mints a
version-7 UUID at boot, never at image-save time. An id names an instance within
one universe: while a live instance holds the UUID recorded for `<lane>/<id>`,
an instance of the same id in a universe running alongside it is a different
instance and is allocated its own UUID, recorded as `<lane>/<id>#<n>`
(RealityEngine_CI#637).

The clock is `{instance, lamport, commit, step}` (owner, 2026-10-24;
RealityEngine_CI#600): a count of committed steps **and** a full Lamport clock
with the receive rule, carried across the local integration boundaries.

| field | | ticks on | resets |
|---|---|---|---|
| `instance` | the participant's UUID | — | never |
| `lamport` | the **full Lamport clock** | every committed step, every send and every receive | never |
| `commit` | **committed steps**: what `lamport` counted before #600 | a committed step only | never |
| `step` | the step count | a committed step | on reset (`-1` before the first step since boot or reset) |

- `(instance, lamport)` names one event uniquely, and `(instance, commit)`
  names one committed step uniquely. `lamport >= commit` always holds, and both
  only ever increase. Both are `0` before the participant's first event.
- **A committed step** ticks `commit` and `lamport` together. The step's clock
  is the participant's clock at that event: `GET /api/engine/clock`, every
  retained arbitration step, every K-line boundary and the step response's
  `clock` all report it.
- **Every inbound request is a receive**, applied **before** the request is
  handled: `lamport = max(local, received) + 1` with an `RE-Clock` header, or
  `lamport = local + 1` without one (a local event, so legacy and external
  callers keep working).
- **Every response is a send:** the participant ticks, then stamps the response
  with its clock. A request therefore moves a participant's `lamport` by at
  least 2.
- **Every outbound call is a send** (tick, then stamp), and its response is a
  receive.

**The header**, on every request and response that crosses a boundary:

```
RE-Clock: instance=<uuid>; lamport=<n>
```

- `<uuid>` is a UUID in canonical lower-case hex (`8-4-4-4-12`). `<n>` is a
  decimal integer in `[0, 2^53 - 1]`, with no sign and no leading zeros.
  The two parameters appear once each, in that order, separated by `;` with
  optional spaces.
- **Malformed is refused with 400** `{"error": "malformed RE-Clock header"}`
  before the request is handled. That covers a missing parameter, an extra one,
  a bad UUID or number, a value out of range, or more than one `RE-Clock`
  header. A refused request is still a receive of a local event: the
  participant's clock moves, and the 400 carries `RE-Clock`.
- **Absent** is accepted, as a local event.
- A response's header is the responder's clock, and the caller applies the
  receive rule to it.

**Body fields**, wherever a message is **stored or forwarded**, because a
header does not survive either: `clock` (the participant's clock when it
stored or forwarded the message) and, where one event caused another,
`causedBy` (the causing event's `{instance, lamport}`). Dispatch records and
completion envelopes carry `clock`, and a completion carries the dispatch's
clock as `causedBy`.

- **Storing is an event.** A record's `clock` is a tick of the storing
  participant, so no two stored messages share `(instance, lamport)`.
- **Dispatch records:** `clock` on every record, a replay included
  ("Dispatch surface shapes").
- **`POST /api/integrations/completions`:** the response's `completion` object
  and the `agent.completion.received` broadcast carry `clock` and `causedBy`.
  `causedBy` is the clock of the record named by the body's `dispatchId` while
  that record is still in the ledger (the PE's own record wins); otherwise the
  sender's echo, a body `causedBy` that is a canonical lower-case UUID and a
  `lamport` in `[0, 2^53 - 1]`; otherwise `null`. A malformed echo is ignored,
  never refused: the completion still commits.

**Header counts.** `GET /api/engine/clock` and the PE's `GET /api/clock` also
report `headers: {received, missing, rejected}`: the inbound requests since
boot that presented a well-formed `RE-Clock`, none, or one refused with 400.
They describe one participant's traffic and are left out of comparison.

**The participants.** A Lamport clock belongs to a process.
- **Each engine RE** has its clock under `INSTANCE_UUID` (`instance_uuid` in the
  instance registry). `GET /api/engine/clock` returns it, with all four fields.
- **Each engine PE** is a participant of its own: `PE_INSTANCE_UUID`, recorded
  as `pe_uuid` next to `instance_uuid` and allocated by CI under `<lane>/<id>/pe`.
  It keeps `lamport` and `commit` like an RE, where `commit` counts the pushes
  it completed and `step` its `globalStep`. `GET /api/clock` on the PE returns
  `{instance, lamport, commit, step}`.
- localAI, the OpenClaw adapter or ACP runner, and the HealthKit bridge are
  participants under RealityEngine_CI#600's plan. Manager's backend and the
  MCP gateway only **relay**: they pass `RE-Clock` through unchanged and do not
  tick.

**Persistence: no tick is handed out twice.** `INSTANCE_CLOCK_DIR` (default
`~/.reality-engine/clock/`) holds, per participant UUID, two high-water marks,
`<uuid>.lamport` and `<uuid>.commit`. Each is reserved 1024 ticks ahead:
- a boot resumes each counter from its mark and reserves the next block before
  issuing any tick;
- a tick past a persisted mark is always preceded by the write of the next block
  (temp file, then rename), never followed by it;
- **a receive that jumps past the reserved mark** writes the new mark
  (`received + 1 + 1024`) **before** the value is used, because one jump can
  exceed the reservation, and adopting it before it is durable could reissue
  the same tick after a crash.

A clock directory written before #600 holds only `<uuid>.lamport`, whose value
counted committed steps. At its first boot under this rule it seeds **both**
marks from that value: `commit` keeps counting from it, and `lamport` starts
there, which keeps `lamport >= commit`.

Each participant holds an exclusive `fcntl` lock on `<uuid>.lock` for its whole
life, so a second live process presenting the same UUID refuses to boot. That
covers any engine type and an RE and PE alike. A clock that cannot be read or
written refuses the boot too: either way ticks could be issued twice.

**Comparison.** `instance`, `lamport` and `commit` are participant facts and are
**left out of cross-runtime byte comparison**, as are `RE-Clock` headers; `step`
is compared. Received values differ from one engine to the next, and that is
correct. Wall-clock time orders nothing.

**Order of rollout.** The step response's `clock`, the four-field
`GET /api/engine/clock` and the new routes join the conformance stages and
route tables in the change that lands them on all three voters, not before
(see "K-lines and runtime snapshots"). That change has landed: the PE's
`GET /api/clock` is in the PE route table, `clock` in the step's declared
keys, and the dispatch record's key set includes `clock`. The conformance
followers implement it too: Rust and Go agree with the voters on every
follower-lane stage (RealityEngine_Rust#82, RealityEngine_GO#38), and the
TypeScript PE (RealityEngine_Manager#367) runs a minted, unpersisted clock,
because CI allocates it no participant UUID and Node takes no POSIX record
lock. The owner accepted that deviation on 2026-11-25: each boot mints a
new `instance` and starts `lamport` and `commit` at zero, and the comparison
excludes all three.

##### The controls and the two worlds

| `arbitrationRetention` | `arbitrationWindow` | `GET /api/arbitration` returns |
|---|---|---|
| `false` (default) | *ignored* | the legacy object, unchanged — **not** a list — and nothing is retained per step |
| `true` | `0` | `[]` |
| `true` | `1` (default) | `[<step n>]` |
| `true` | `2` | `[<step n-1>, <step n>]` |
| `true` | `k` | `[<step n-k+1>, … , <step n>]`, oldest first; fewer when fewer were retained — no padding, no error |

Both are set through `/api/engine/config` at runtime, in either direction, with
no restart; the next read follows. Turning retention off drops everything
retained, so the escape restores the memory profile as well as the shape.
Turning it on retains from the next committed step. Narrowing the window evicts
at once. A reset drops every retained step and the latest-step records the legacy
object reports; the clock keeps its `lamport`.

Each retained step is committed **before** the step's completion point
("Step completion") is published, so an observer woken for step n finds n's
records already there.

Retention is a table keyed by step with a configurable span, not a ring of the
latest n, so the window's anchor can later move. Retained records attach to a
K-line's pairs by step number ("K-lines and runtime snapshots").

##### Retained step shape

```
{ "clock": {"instance", "lamport", "commit", "step"},
  "registryEntries", "registrySource", "shards", "count",
  "records": [ ArbitrationRecord … ] }
```

The legacy object's fields under the clock. In this world the records are
**canonical**, because this is the world held to N-of-N byte equivalence:

- records ascending by `cell`;
- `contributors` and `suppressed` ascending by `(provider, originId, cesId,
  outputVectorId)` — §4's MEAN order, led by provider;
- a machine contribution's `outputVectorId` is the string `"0"`.

`shards` (arbiter parallelism) and `registrySource` (a path) are deployment facts
and are left out of byte comparison with `instance`, `lamport` and `commit`.

The legacy object keeps each runtime's own order and fields — the escape
preserves what a consumer was written against. Its bytes are unchanged except
where they were wrong: C++ served the **oldest** retained step rather than the
latest (fixed in RealityEngine_CPP#157), and LSP and Scala kept the previous
step's records across a reset.

##### `GET /api/arbitration?step=N`

| Status | Body | When |
|--------|------|------|
| 200 | the retained step | step N is retained |
| 404 | `{"error": "step N has not resolved"}` | N is beyond the newest committed step |
| 410 | `{"error": "step N is no longer retained"}` | N resolved and is outside the window, was evicted, ran before retention was on, or was cleared by a reset |
| 409 | `{"error": "arbitration retention is off; …"}` | `arbitrationRetention` is `false` |
| 400 | `{"error": "step must be a non-negative integer"}` | malformed |

There is no wait: a reader waits for step N's completion point
(`GET /api/engine/steps/:n/pair`) and then reads N's records, which were retained
before that point was published. `regression-arbiter.py` reads its fixture's own
step this way. `regression-arbitration-retention.py` is the acceptance stage.

### Machines

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/machines` | ✓ | ✓ | ✓ |
| POST | `/api/machines` | ✓ | ✓ | ✓ |
| GET | `/api/machines/:id` | ✓ | ✓ | ✓ |
| PUT | `/api/machines/:id` | ✓ | ✓ | ✓ |
| PATCH | `/api/machines/:id` | ✓ | ✓ | ✓ |
| DELETE | `/api/machines/:id` | ✓ | ✓ | ✓ |
| POST | `/api/machines/:id/process` | ✓ | ✓ | ✓ |
| POST | `/api/machines/:id/process-universal` | ✓ | ✓ | ✓ |
| POST | `/api/machines/:id/whatif` | ✓ | ✓ | ✓ |
| POST | `/api/machines/:id/whatif-universal` | ✓ | ✓ | ✓ |
| POST | `/api/machines/process-universal/all` | ✓ | ✓ | ✓ |
| GET | `/api/machines/json/list` | ✓ | ✓ | ✓ |
| GET | `/api/machines/json/:name` | ✓ | ✓ | ✓ |
| POST | `/api/machines/json/import` | ✓ | ✓ | ✓ |
| GET | `/api/machines/:id/export` | ✓ | ✓ | ✓ |
| GET | `/api/machines/:id/checkpoints` | ✓ | ✓ | ✓ |
| POST | `/api/machines/:id/checkpoints` | ✓ | ✓ | ✓ |
| POST | `/api/machines/:machineId/checkpoints/:cpId/restore` | ✓ | ✓ | ✓ |
| DELETE | `/api/machines/:machineId/checkpoints/:cpId` | ✓ | ✓ | ✓ |
| GET | `/api/buses/semantic` | ✓ | ✓ | ✓ |
| GET | `/api/buses/semantic/:id` | ✓ | ✓ | ✓ |

#### The corpus file catalog: `GET /api/machines/json/list`

It lists the machine files of the corpus on disk, recursively, `domains/`
included. It is a catalog of **files** and never opens one (owner ruling,
2026-12-02, RealityEngine_CI#677, option C):

```json
{ "machines": [
  { "filename": "AGX001_aquaculture-water-quality-stability.json",
    "relFile": "domains/agriculture/AGX001_aquaculture-water-quality-stability.json",
    "semanticsIri": "…", "semanticsHash": "…" } ] }
```

| key | value |
|---|---|
| `filename` | the file's base name |
| `relFile` | its path under the machines directory, `/`-separated (the corpus-addressing contract) |
| `semanticsIri`, `semanticsHash` | the corpus semantics manifest entry's `iri` and `sha256`, present only when the manifest has the file |

**The manifest lookup is by path:** `relFile` without `.json`, with a leading
`domains/` removed, and prefixed `core/` when it has none
(`domains/agriculture/X.json` → `agriculture/X`, `X.json` → `core/X`). Never
by machine name, which would need the file opened.

**There are no other keys.** `name`, `description`, `version`, `metadata` and
`sequenceCount` were removed from every runtime. C++ and LSP filled them with
placeholders (the stem, `""`, `"1.0.0"`, `{}`, `0`), and Scala read the file, so
the engines split 2-1 on all five. A machine's own fields come from
`GET /api/machines` (loaded) or `GET /api/machines/json/:name` (on disk).

### Cloneable machines

Owner design, 2026-11-06 (localAssetStorageStack#8, RealityEngine_CI#713). A
cloneable machine is an ordinary corpus machine that an engine can clone, one
clone per agentic action, and recycle when the action completes. Templates
are therefore in the active corpus, and a clone is made from memory, with no
access to persistent storage.

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/machines/cloneable` | ✓ | ✓ | ✓ |
| POST | `/api/engine/clone/machine/:machineId` | ✓ | ✓ | ✓ |
| POST | `/api/engine/recycle/machine/:cloneId` | ✓ | ✓ | ✓ |
| GET | `/api/engine/clones` | ✓ | ✓ | ✓ |

Clone takes the query parameters `asset` and `envelope`, and recycle takes
`generation`, as each route's section below specifies.

The three voting engines implement these routes (RealityEngine_CPP#197,
RealityEngine_LSP#189, RealityEngine_Scala#213, 2026-11-09), and
`RealityEngine_Machines/tests/integration/clone-recycle-quorum.spec.ts` compares
them N-of-N in regression (RealityEngine_Machines#248). `RealityEngine_Rust`
adopted them as a follower (RealityEngine_Rust#71), and Rust and Go are held to
them as voters since 2026-12-09. The one follower, the TypeScript PE in
`RealityEngine_Manager`, has no RE, so these routes do not apply to it; its part
is the PE side: folding a clone's output into its fanout quarter, and writing a
terminating completion into its input quarter (RealityEngine_Manager#324).

#### Recognition happens at load

**Nothing in a machine file marks it cloneable.** The engine decides, when it
loads the corpus, by the rule below, so a corpus change that adds or alters a
machine is assessed without editing anything, and no content fingerprint moves
(corpus contract, cesgen shards, OpenClaw `INDEX.json`).

The loader makes a second pass once every corpus machine is registered,
because rule 3 depends on other machines' edges. A machine registered later
(`POST /api/machines`, `PUT`, `DELETE`) causes the engine to reassess every
registered machine against the set as it then stands. Reassessment affects
only clones made afterwards; a live clone keeps running.

A machine is **cloneable** when all of these hold. The reason code is the first
rule it fails:

| # | Rule | Reason code when it fails |
|---|------|---------------------------|
| 1 | It dispatches an agentic action: `metadata.agentBinding` is present, or some `metadata.interconnections[]` entry of type `document-workflow-handoff` has `sourceMachine` equal to this machine's file stem. A document handoff carries the assetID. | `no-agentic-action` |
| 2 | It has fanout: at least one `published-domain-bus-producer` edge, or one outgoing document handoff as in rule 1. | `no-fanout` |
| 3 | It is not a bus target: no registered machine has a `published-domain-bus-producer` edge whose `targetMachineFile` is this machine's file name. A clone of a shared aggregator would split the bus. | `bus-target` |
| 4 | It is not `metadata.severity: "life-safety"`. | `life-safety` |
| 5 | No entry of `metadata.tags` contains `fixture`. | `fixture` |
| 6 | It does not declare `metadata.cloneable: false`, the only way a machine opts out. There is no opt-in. | `opted-out` |
| 7 | `perceptualMapping.input.length` ≤ 16 (the input quarter of a block). | `input-too-long` |
| 8 | `perceptualMapping.output.length` ≤ 16 (the output quarter). | `output-too-long` |
| 9 | The cells its fanout folds into ≤ 16 (the fanout quarter): the number of `targetInputElements` summed over its `published-domain-bus-producer` edges. Document handoffs fold no cells. Its **4 ISRE bus cells**, for inter- and intra-machine interconnection, always fit the bus quarter. | `fanout-too-wide` |

`GET /api/machines/cloneable` lists every registered machine with its verdict,
sorted by machine id:

```json
{"machines": [
  {"id": "machine-AGX001_aquaculture-water-quality-stability", "cloneable": true, "reason": null, "n": 7},
  {"id": "machine-AgricultureAgx031040Interconnect", "cloneable": false, "reason": "no-agentic-action", "n": null},
  {"id": "machine-HomeTransportationBarrierMonitor", "cloneable": true, "reason": null, "n": 20}
]}
```

`n` is the folded fanout cells plus the 4 bus cells. It is reported, not
limited: rule 9 limits the folded cells alone.

`n` is present whenever rule 9 was evaluated, and `null` otherwise. Clones are
not listed: a clone is never itself cloneable. This listing is a compared
surface: in regression the voting engines must return it byte-identical.

How the rules read a machine (RealityEngine_CI#713, settled while implementing
RealityEngine_CPP#191):
- A machine's **file name** is the base name of the corpus file it was loaded
  from (`AGX001_aquaculture-water-quality-stability.json`), and its **file
  stem** is that name without `.json`. Both are the file's own spelling, not the
  normalised machine id. A machine loaded by name
  (`GET /api/machines/json/:name`) has its file's name; a `PUT` keeps the name of
  the machine it replaces.
- A machine registered from a request body (`POST /api/machines`,
  `POST /api/machines/json/import`) has **no file**. No handoff can name it as
  its source (rule 1's handoff clause cannot hold) and no edge can target it
  (rule 3 cannot fail).
- Rule 5 reads string entries of `metadata.tags` only.
- A machine with no `perceptualMapping` has no region to move into a block and
  fails rule 7 (`input-too-long`).
- Each `targetInputElements` array counts its entries; an edge without one
  folds no cells.

#### The clone space

These constants are fixed by this specification. The corpus records the same
values in `RealityEngine_Machines/domains/clone-space.json`, and its reserved
range `engine-clone-space` keeps every corpus machine out of the band. A change
to either is a change to this section.

| Constant | Value |
|----------|-------|
| Block | 64 cells in the **nest layout**: four uniform 16-cell quarters, input, output, fanout, bus (below) |
| Band | `{offset: 20480, length: 65536}`, written `[20480:86015]`: 1,024 blocks per engine instance |
| Bus cells | 4, in the bus quarter (counted in n) |
| Bound on active clones | `clone.maxActive` in `/api/engine/config`, default 8, per template per engine instance |

`clone.maxActive` is a universal control, so it is managed at run time like any
other. Lowering it below the live count refuses new clones of that template
until the count falls below the bound; it never recycles a live clone.

**Blocks are allocated lowest-free-first.** Block k occupies
`{offset: 20480 + 64k, length: 64}`. A clone made on an engine with no live
clones gets block 0, and a recycled block is reused before a higher one. So
engines with identical corpora, driven identically, place identical clones in
identical blocks, which is what makes a clone's cells comparable in regression.

**Every block has a generation** (owner, 2026-11-06; the one-shot check in
[`docs/CONTINUATIONS_APPROVAL_CHAIN.md`](docs/CONTINUATIONS_APPROVAL_CHAIN.md)).
- It is an integer, 0 for every block when the engine starts.
- It increments each time a clone in that block is recycled.
- A clone carries the generation its block had when the clone was made, so the
  pair (block index, generation) names one tenancy of one block, never two.
- The recycle route must present that generation. A recycle presenting any
  other one is refused, so a delayed or replayed recycle can never free a block
  that a later clone now holds.
- A restart loses every clone. A recycle sent from before it finds no clone
  (`404`), however its generation compares.

**The block is allocated at instantiation and held for the workflow** (owner,
2026-11-06). Every allocation into a clone's block is made when the clone is
made, by `POST /api/engine/clone/machine/:machineId`, and returned in its
`201`. The block and its allocation then stay unchanged for that dynamic
workflow, through every step of the agentic action, until the clone is
recycled. Nothing re-allocates, moves or resizes a live clone's block, and
`GET /api/engine/clones` reports the same allocation the `201` did.

**The nest layout** (owner, 2026-11-06, RealityEngine_CI#717). Every block has
the same four 16-cell quarters, so any block can hold any cloneable machine:

| Quarter | Block cells | Holds |
|---------|-------------|-------|
| input | 0–15 | the clone's own input region (ISRE): its first `input.length` cells |
| output | 16–31 | the clone's own output region (OSRE): its first `output.length` cells |
| fanout | 32–47 | the cells the clone's output folds into: its first f cells, f = the folded count (rule 9) |
| bus | 48–63 | the clone's 4 bus cells: its first 4 cells; the other 12 are reserved |

Each role keeps cells of its own; nothing overlays another. Unused cells in a
quarter belong to the block and are never allocated to anything else.

**Fanout order** is the template's: its `published-domain-bus-producer` edges in
declared order, and within each edge its `targetInputElements` in declared
order. Cell i of the fanout quarter is the clone's private copy of the i-th
target input element its template's output would fold into, so a clone never
writes a shared bus. It is filled by the PE from the clone's own committed output under the machine-authored
`fanoutNormalization` rules on that edge (owner decision, Manager#324).

Each producer edge carries `fanoutNormalization`, an array with exactly one
rule per `targetInputElements` entry, in the same order. Each rule names
`outputElement`, a zero-based index relative to the clone's own output region,
and `op`: `copy`, `eq`, `ne`, `lt`, `lte`, `gt` or `gte`. Predicates require a
finite numeric `value` and emit 1.0 when true, 0.0 otherwise; `copy` preserves
the selected finite output value. The canonical schema is Machines'
`schemas/fanout-normalization.schema.json`. An index outside the clone's output
width, a missing/unknown rule or a count mismatch refuses composition before
the RE is stepped. No implementation infers rules from `normalizedElements`
prose or silently uses positional copying. Existing templates without authored
rules need those rules before their clones can be driven through a PE.

The PE writes only the allocated fanout cells, never the template's published
bus or another clone's cells. It updates its next-input persistent vector
from the committed OSRE; the RE's step response remains the RE's own result.

A PE push carries `cloneGenerations`, an object mapping every live clone id to
its nonnegative integer block generation. The RE validates this complete
allocation snapshot under the same lock/actor that serializes clone recycling
and stepping, before committing the step. A malformed snapshot is 400; a
changed allocation is 409 with no step. Omitting the field retains the existing
manual-perception surface. The PE discards completion sources for allocations
no longer live and clears retained private-block values on generation changes,
including after block reuse. A clone's id and generation together identify its
tenancy; an allocation lookup followed by an unchecked step is insufficient.

**The bus cells are intra-machine** (owner, 2026-11-06, RealityEngine_CI#721).
The 4 bus cells carry interconnection within the clone, never between machines.
No other machine, clone or template reads or writes them.

**A clone's outbound interconnections are restricted to two** (owner,
2026-11-06, RealityEngine_CI#721). The PE composes nothing from the clone band
into any shared region: no fold of a clone's output or fanout quarter ever
reaches another machine's input or a published bus. A clone reaches the rest
of the universe only by:

1. **A continuation.** The epilogue writes the step's results into the assetID
   frame, advances the frame's continuation, and recycles the clone. The next
   step is a fresh clone against the same assetID
   ([`docs/CONTINUATIONS_APPROVAL_CHAIN.md`](docs/CONTINUATIONS_APPROVAL_CHAIN.md)).
2. **Termination, through the completion declared by the template** it was
   cloned from:
   - For a template with an `agentBinding`, the completion is its
     `agentBinding.writeBack`: the agent's completion, ingested by the PE
     (`/api/integrations/completions`) and written into the clone's own input
     quarter. Such a completion supplies `cloneId` and `generation` together.
     The PE resolves the input region from its paired RE's live clone allocation,
     overrides the template source-mapping destination, and uses a source scoped
     to that clone tenancy. Missing/malformed identity or non-finite/wrong-width
     values are 400, no live clone is 404, and a stale generation or conflicting
     explicit region/envelopeId is 409. Refusal creates no signal source. An
     ordinary completion without either identity field retains its current
     mapping behavior. The corpus already requires a write-back region to equal the
     machine's input region, so the clone's input region is that region moved
     into its block.
   - For a document-workflow template (`metadata.documentAssetWorkflow`), the
     completion is the end of its document workflow: the frame's approval case
     closes.

The fanout quarter is the clone's outbound result. The epilogue reads it to
capture the continuation, or to recognise termination. It is never composed
onward.

#### `POST /api/engine/clone/machine/:machineId`

Clones a cloneable machine for one agentic action.

- `asset` (required) is the assetID: the stack frame, held by the lifecycle
  service, that the dispatched agent acts on and returns through.
- `envelope` (required) is the `envelopeId` of the `ces.terminal.event` dispatch
  envelope that called for the action. **The dispatch envelope is the clone's
  slot**: one envelope, at most one clone.

The clone:
- is a new registered machine whose definition is the template's, with its
  `perceptualMapping` regions moved into its block;
- starts in the template's **initial state**: every Reality Event's `isActive`
  is taken from `isInitial` and `wasJustMatched` is clear, exactly as
  `POST /api/engine/reset` leaves a machine. Nothing of the template's current
  activation, history or checkpoints is copied;
- is processed on every step like any other machine, and appears in
  `GET /api/machines` with `cloneOf` (the template's id), `assetId` and
  `envelopeId`. Only clones carry those three fields;
- keeps the template's `name`, `description`, `metadata` and every other
  declared field unchanged. Only its id and its two regions differ;
- grows the perceptual space as any registered machine does, to cover its input
  and output regions. Recycling never shrinks it.

`asset` and `envelope` are percent-decoded before use.

Its id is `<machineId>.<engineInstance>.<envelopeId>`. `engineInstance` is the
id the engine was launched as (`INSTANCE_ID`, set by `startUniverse.sh` and the
release's `re-init`, for example `cpp-1`).

`201`:

```json
{
  "cloneId": "machine-AGX001_aquaculture-water-quality-stability.cpp-1.env-7f3a",
  "machineId": "machine-AGX001_aquaculture-water-quality-stability",
  "engineInstance": "cpp-1",
  "envelopeId": "env-7f3a",
  "assetId": "asset-42",
  "block": {"index": 0, "offset": 20480, "length": 64},
  "input": {"offset": 20480, "length": 4},
  "output": {"offset": 20496, "length": 4},
  "fanout": {"offset": 20512, "length": 3},
  "bus": {"offset": 20528, "length": 4},
  "generation": 0
}
```

| Status | When |
|--------|------|
| `200` | The same envelope already holds a clone of the same machine; the existing clone is returned, so a retried dispatch is idempotent. |
| `400 {"error": ..., "reason": <code>}` | The machine is not cloneable; `reason` is the rule-table code. |
| `400` | Exactly one of `asset` and `envelope` is given. With neither, the request is a replica clone (below). |
| `404` | No such machine. |
| `409` | The envelope holds a clone of a different machine; the template is at `clone.maxActive`; the band has no free block; or the engine was launched without an `INSTANCE_ID`. |

A machine id naming a clone is refused `400` with `reason: "clone"`.

The checks run in this order, and the first that fails decides the answer, so
the voting engines refuse a request alike:
1. exactly one of `asset` and `envelope` given: `400`. Neither is a replica
   clone (below), which takes only step 2;
2. no such machine: `404`;
3. the machine is a clone (`reason: "clone"`) or not cloneable (its rule code): `400`;
4. no `INSTANCE_ID`: `409`;
5. the envelope already holds a clone: `200` if of this machine, otherwise `409`;
6. the template is at `clone.maxActive`: `409`;
7. no free block: `409`.

A clone changes only through recycle. `PUT`, `PATCH` and `DELETE` on
`/api/machines/:id` naming a clone are refused `409`, because each would leave
its block held by a machine that no longer exists.

#### Replica clone: no asset, no envelope *(owner, 2026-11-30; #935)*

The clone route also serves a sandbox replica ("Sandboxed learning
deployment"). The dispatch drivers are optional: with **neither `asset` nor
`envelope`**, `POST /api/engine/clone/machine/:machineId` is a replica clone.
A dispatch clone needs them because it acts on a frame: the stack frame,
built by localAssetStorageStack's lifecycle service, that holds the asset the
agent works on. A replica acts on no frame, so a sandbox has no such
prerequisite.
It clones the machine for another instance, not for this one:
- **Nothing happens on the source.** Nothing is registered, no block is
  allocated, no envelope slot is taken, and `clone.maxActive` does not count
  it. The source's resident corpus, and so its fingerprint, is unchanged.
- **No cloneable gate.** Rules 1–4 decide whether a machine may carry an
  agentic action in the clone space. A replica needs whichever machines its
  K-lines touched, of any kind. `INSTANCE_ID` is not needed either.
- **Verbatim.** The answer is the machine's **declared** form, the one the
  corpus fingerprint hashes ("Corpus fingerprint"), regions unchanged. It is
  a valid `POST /api/machines` body and a valid corpus file, so the replica
  interns it as it stands, and its own declared form is the same object. A
  clone already in the clone space answers its declared form as resident.

`200`:

```json
{
  "replica": true,
  "machineId": "machine-AGX001_aquaculture-water-quality-stability",
  "engineInstance": "cpp-1",
  "name": "AGX001_aquaculture-water-quality-stability",
  "sha256": "<hex>",
  "declared": { "…": "the machine as declared" }
}
```

`sha256` is the machine's line hash in `sha256/resident-declared-v1`. The only
refusal is `404` for no such machine.

A machine that **holds an asset**, a clone in the clone space made for a
frame, adds `"asset": {"assetId": "…", "envelopeId": "…", "cloneOf": "…",
"cloneId": "…", "generation": n}`, so the sandbox can take a simulacrum of the
asset too ("Assets in a sandbox"). Every other machine omits `asset`.

#### `POST /api/engine/recycle/machine/:cloneId?generation=:generation`

Recycles a clone when its agentic action completes. The clone is unregistered,
its block is freed for reuse, its envelope and asset are released, and the
block's generation increments. A template is never recycled; only clones are.

| Status | When |
|--------|------|
| `200` | Recycled. Returns `{"cloneId", "block": {"index", "offset", "length"}, "generation": <the block's new generation>}`. |
| `400` | `generation` is missing or not an integer. |
| `404` | No live clone has that id. |
| `409 {"error": ..., "generation": <current>}` | `generation` is not the clone's. The clone is left running. |

The checks run in the order of this table: `400`, then `404`, then `409`.

#### `GET /api/engine/clones`

Every live clone, sorted by block index, each with the same fields as the
`201` above: `{"clones": [ ... ]}`.

#### What regression compares

In regression, the parity proving ground, the voting engines run identical
corpora (`docs/ENGINEERING_CONTRACT.md`) and must agree on:
- `GET /api/machines/cloneable`, byte-identical;
- each clone response, except `engineInstance` and the instance segment of
  `cloneId`;
- the steps of a clone, compared like any other machine's.

In deployment, engine instances commonly carry different corpora, so two
engines may disagree about what is cloneable, and that is not a fault.

### Re-deployment *(owner, 2026-12-03; #972)*

**A runtime edit of a resident machine is a re-deployment of that machine**:
inserting, mutating or removing a CES, any `PUT` or `PATCH /api/machines/:id`,
or a change to its output merge. It is applied in one step transition, as an
atomic pointer swap, and announced through the ISRE of the next step. The
design and its reasoning are in `docs/PE_CATALOG_RETIREMENT.md`, "Runtime edits
are re-deployments"; this section is the contract.

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| POST | `/api/machines/:id/prepare` | ✓ | ✓ | ✓ |
| POST | `/api/machines/:id/swap` | ✓ | ✓ | ✓ |
| GET | `/api/machines/:id/prepared` | ✓ | ✓ | ✓ |

Implemented by the voters (roadmap phases B2 and B3, #972). In each, `:id` is the machine's id or its corpus `name`, so a caller addresses the same machine on every voter without the per-runtime id. See `POST /api/machines/:id/mutation` under the PE surface for the PE entry point.

#### Today's edit paths *(phase 0 survey, 2026-12-03)*

No voter applies a machine edit inside a step today (owner, 2026-12-03), and
none re-deploys. The existing paths are the hooks the swap replaces:

| Runtime | `PUT` / `PATCH /api/machines/:id` | Against the step |
|---|---|---|
| CPP | both remove the machine and add the edited one (`remove_machine`, `add_machine`): its activity restarts at rest and its open K-lines close `machine-removed` | holds `registryMutex` and `spaceRuntimeMutex`, the lock every step runs under, so the edit lands between two steps, whole |
| Scala | both `removeMachine` and `addMachineToSystem` | the remove takes `stepLock` only to close K-lines; the registry change runs under `machinesLock`. A step can run between the remove and the add, and sees the machine absent |
| LSP | `PUT` replaces the machine in place with a newly built one (`put-machine`), at rest, without closing K-lines; `PATCH` edits name, description and metadata in place and keeps activity | the engine actor serializes it with steps, so it lands between two steps, whole |

So the voters disagree today on activity and K-lines after an edit, and Scala
can split one edit across a step. B2 replaces all three with prepare and swap.
`PUT /api/machines/:id/output-merge` is an edit too, and moves with them.

#### The notification cell and its clearer

- **Each machine reserves one ISRE element, its notification cell `a`**, in
  the `mutation-notification` band (`[17408:19455]`, reserved with exclusive
  ownership in `domains/domain-registry.json`), one element per machine.
- **The engine adds the cell's edge and its clearer when it loads the
  machine** (owner, 2026-12-04). Nothing is written into a machine file, so
  declared forms and the corpus fingerprint do not move.
  - The cell is the machine's entry, by name, in
    `domains/mutation-bus-allocation.json` beside the machines directory
    (`<MACHINES_DIR>/../domains/`), which the corpus keeps append-only.
  - A machine the allocation does not name (one added at runtime) takes the
    lowest cell of the band that neither the allocation nor an earlier runtime
    addition holds.
  - A machine whose file declares its own `notification` edge keeps it, and
    nothing is added. A clone gets nothing.
  - Without the allocation file, nothing is added, and a mutation to the
    machine is refused (`409`, below).
  - The added edge and clearer are served in the machine's views like declared
    ones, each marked `"synthesized": true` (the clearer in its `metadata`).
    They are not in its declared form, so a re-deployment's digests and the
    corpus fingerprint never include them, and a prepared form gets the same
    cell as the live one.
- **The edge**, as the engine adds it (or as a file declares its own):

  ```json
  { "id": "mutation/<machine name>", "type": "mutation-bus", "role": "notification",
    "busInputRegion":  { "offset": a, "length": 1 },
    "busOutputRegion": { "offset": a, "length": 1 } }
  ```

- **It carries one CES that clears it**, `R = a -> !a`: a single event,
  initial and final, matching element value 1 at threshold 0.5 on the cell and
  presenting `[0]` on the same cell of the OSRE. The PE folds that term into
  the cell, so the ISRE after the notice's holds 0.0. **Nothing else ever
  writes 0.0 on the cell**; the PE never zeroes it.
- **A CES binds to bus regions** with `"bus": "<interconnection id>"` on the
  sequence: its events' elements index the edge's `busInputRegion`, and its
  output vectors write the edge's `busOutputRegion`, instead of the machine's
  `perceptualMapping`. This is the one format extension re-deployment needs.
  A bound CES is outside the machine's arbiter and fold: its outputs are a
  merge entry of their own on the bus's output region, folded under `or` (a
  single output is itself, whatever the machine's transformation), present
  whether or not the machine's own CESs output anything. An unknown bus id is
  refused at load.
  A runtime that cannot bind one refuses the machine at load, so the corpus
  adds clearers only after every voter binds them (roadmap B1 after B2).
- **Granular buses.** A machine may declare further `mutation-bus` edges, with
  roles other than `notification`, for machines it consumes from or
  supervises. Each is cleared by the same pattern, and its other CESs read the
  cells like any input.
- **Measured** on a C++ pair (2026-12-03), with the clearer on its main
  regions: one write of 1.0 then a withdrawn source gives `1, 0, 0, …`; a held
  source gives `1, 0, 1, 0, …`; a cell with no clearer keeps 1.0 forever.

#### The `mutation` Source

**Every machine logically has one Source, of kind `mutation`**, over its
notification cell. A PE materializes it the first time a mutation for the
machine arrives. Its id is `mutation-` followed by the first 16 hex digits of
the SHA-256 of the machine's name as UTF-8, so every voter's PE names it the
same. It is not created by `POST /api/sources`, and `DELETE` of it is refused
with `409`.

**`POST /api/machines/:id/mutation`** (PE). The body is the mutation, and the
PE does not interpret it:

```json
{ "form": { <the machine's new declared form, as a machine file> } }
```

A CES insertion, change or removal is expressed as the whole new form; the
point of acceptance composes it. The PE passes the body to its RE's
`prepare`, and answers once the RE holds the prepared form, which is the only
thing a writer waits for:
- `202 {"success": true, "machine": "<name>", "digest": "<hex>", "source": "<source id>"}`;
- the RE's refusal (`400`, `404`, `409`, `422`) relayed unchanged, and nothing
  announced;
- `409 {"error": "machine declares no notification cell"}` when it has no
  `notification` edge, before the RE is asked.

The Source queues the digest. It writes nothing until its injection (below).
In `GET /api/sources` it appears only while it presents: a sensor-shaped
source with its id, `origin: "mutation"`, its cell as `region`, and
`lastValue: [1]`. Its composition kind is `sensor` with provider `mutation`
under `re-source-kinds/2`, and `mutation` from `re-source-kinds/3`.

**`POST /api/machines/:id/prepare`** (RE). The new form is prepared beside the
live one, off the step path: parsed, interned and checked as a load checks a
machine (CESs disjoint, regions valid, the name unchanged). It is held under its
digest, the machine's line hash in `sha256/resident-declared-v1`.
- `200 {"success": true, "machine": "<name>", "from": "<live digest>", "digest": "<hex>"}`.
- `400` unparseable, `404` unknown machine, `409` a clone (clones are not
  re-deployed), `422` not disjoint, each changing nothing.
- A form identical to the live one is `200` with `digest` equal to `from`, and
  its swap is a no-op that is still reported.
- Prepared forms are held until swapped or until a reset; preparing a digest
  already held answers the same `200` and holds it once.
  `GET /api/machines/:id/prepared` lists
  them: `{"machine", "id", "notificationCell": <cell> | null, "live":
  "<digest>", "prepared": ["<digest>", …]}` in arrival order. It has no side
  effects, so a PE asks it for the machine and its notification cell before
  a mutation is prepared.

**Injection: swap, then presentation.** A PE's push cycle for step `k` ends
with the fold into ISRE(k+1). During that fold, after step `k` has committed:
1. **Swap.** For each `mutation` Source with queued digests, in the order the
   mutations were accepted, the PE calls `POST /api/machines/:id/swap
   {"digest": "<hex>"}`. The RE:
   - **synchronizes** the prepared form with the live machine: each event of
     each CES takes its `active` attribute from the live machine, matched by
     sequence id and event id. An event the live form held active stays
     active; a CES or event the live form did not have starts at rest (only
     its initial events active); a CES the form removed takes its activity
     with it;
   - **swaps** the machine's pointer to the synchronized form, atomically
     against steps and reads, so a reader sees the old form or the new, never
     a mixture;
   - answers `200 {"success": true, "machine", "from", "to"}` once the new form
     is live.

   A digest with no prepared form is `409 {"error": "no prepared form
   <digest>"}` and nothing is swapped; the PE counts it in the Source's
   `swapsRefused` and does not announce that mutation.
2. **Presentation.** Only when every swap of the fold has answered and the fold
   is complete does the PE present ISRE(k+1), with 1.0 on each swapped
   machine's notification cell. The Source then withdraws, writing nothing
   until its next mutation.

**The step reports what was swapped in.** Step `k + 1`, the first under the new
form, carries `redeployed`: one `{"machine", "from", "to"}` per swap, ordered by
machine name and then by acceptance. `[]` on every other step. The corpus
fingerprint moves with the form, so `corpus` on step `k + 1` differs from step
`k`'s.

**K-lines across a swap.** For each CES, comparing the live and new forms'
sequence JSON in RFC 8785 canonical form:
- unchanged: its open K-lines continue across the swap;
- changed or removed: its open K-lines close at step `k` with `interrupted`,
  `reason: "machine-redeployed"`. Where synchronization kept one of its
  events active, an `entry` K-line opens on it at `k + 1`, as for any path
  capture finds already in flight.

No K-line spans two forms of one CES, so replay stays self-verifying.

**Parity.** Each voter's PE receives the mutation through its own Source, and
every voter swaps at the boundary after the same step. Regression stage
`redeploy` (roadmap B2) compares the swap step, `redeployed`, the clearer's
1 → 0, the synchronized activity and the K-line closes, 3-of-3.

**The PE's on-demand binding cache** ("Trigger status") drops a machine's
entry when its Source presents, before that step's merge operations use the
cache.

**The point of acceptance** of a mutation (Manager's UI, an API request, or a
call inside an engine) is not decided. Each ends at
`POST /api/machines/:id/mutation` on every affected PE.

### Machine Graph

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/machine-graph` | ✓ | ✓ | ✓ |

### Perceptual Simulation

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| POST | `/api/perceptual-simulation/configure/chunk` | ✓ | ✓ | ✓ |
| POST | `/api/perceptual-simulation/configure/commit` | ✓ | ✓ | ✓ |
| POST | `/api/perceptual-simulation/start` | ✓ | ✓ | ✓ |
| POST | `/api/perceptual-simulation/stop` | ✓ | ✓ | ✓ |
| POST | `/api/perceptual-simulation/step` | ✓ | ✓ | ✓ |
| POST | `/api/perceptual-simulation/reset` | ✓ | ✓ | ✓ |
| GET | `/api/perceptual-simulation/state` | ✓ | ✓ | ✓ |
| GET | `/api/perceptual-simulation/history` | ✓ | ✓ | ✓ |

#### Active events

`GET /api/engine/active` returns `activeEvents`, and **it carries no order.**
Compare it as a **multiset**, never as a sequence. A consumer that diffs it
positionally is asserting a guarantee this surface does not make.

**Identity for the comparison is `(machineName, sequenceId, vector.id)`** — all
corpus-declared. The entry itself carries `machineId`, which is minted per
runtime: the same corpus machine is `machine-1789768975960-558592386` on C++,
`machine-1U4R98V-DASCTPWKLDG4` on LSP and `machine-1789768976007-a02a7fee` on
Scala (#146, #397). A consumer comparing across runtimes must resolve it through
`GET /api/machines` and must never compare it directly.

**Why no order is declared**, when `activeRegions` below declares one:

**The runtimes do not agree on order, and an ordered comparison of this field
reports a false divergence today.** Measured on the live universe, 5768 active
events, identical corpora:

```
cpp vs scala    same ORDER = true    same MULTISET = true
cpp vs lsp      same ORDER = FALSE   same MULTISET = true   (diverges at index 3 of 5768)
```

LSP emits its `localai/agent_activity_classifier` entries where C++ and Scala
emit `localai/session_rag_context`. Every entry is present on all three; only
the sequence differs. Each runtime emits in its own machine-collection order —
C++ walks a `std::map` keyed by the minted id — and nothing obliges those
collections to coincide.

They did coincide when this was first measured: at boot, after stepping, after
adding a machine at runtime, and at 5141 active events after twelve steps, all
three orders were identical. That agreement was **incidental**, it has since
lapsed, and nothing reported it — which is the whole argument for saying so here
rather than leaving the field undeclared.

The obvious repair is to declare a sort on the corpus-declared triple. **That
was proposed and rejected (#416, #432), because the triple is total only while
the corpus cooperates:**

| assumption | what actually holds |
|---|---|
| machine names are globally unique | declared unique **per domain** — `RealityEngine_Machines/tests/contracts/name_uniqueness_test.py` (b). This corpus happens to be globally unique, and is separately checked for it, but only because `GET /api/machines/json/:name` accepts a bare basename. Two domains holding the same machine name is permitted, and ties the key. |
| the triple is unique | measured total today — 5768 entries, 5768 distinct triples, 0 ties, on all three runtimes. A measurement, not a guarantee. |
| ascending is one order | **unspecified across runtimes.** C++ `std::string` compares UTF-8 bytes, Lisp `string<` compares code points, Scala `String.compareTo` compares UTF-16 code units. These disagree above U+FFFF and between supplementary characters and U+E000–U+FFFF. They coincide here only because all three key parts are pure ASCII today: 0 non-ASCII across 1338 machine names, 5108 sequence ids and 5765 vector ids. |

So a declared sort would hold for the same reason the unsorted field held until
it stopped — because the corpus happens to cooperate — while *reading* as a
guarantee. Tied or non-ASCII entries would fall back to each runtime's own
collection order, silently, on exactly the subset nobody tested. **Declaring an
order that is total only by luck is worse than declaring none.**

Nothing byte-compares this field today, which is consistent with the rule above:
`api.spec.ts` asserts only that it is an array, and Manager's `types.ts` types
`activeEvents` as a **number** — a count from a different endpoint, not this
list. `scripts/lib/parity_identity.py` already compares by corpus-declared
identity rather than by position, which is the pattern this section makes
explicit.

A canonical order becomes available when the corpus carries an identity that is
total **by construction** — the UUID direction `name_uniqueness_test.py` names
as intended — at which point the collation must be declared alongside it.

#### Active regions

`activeRegions` is emitted on every simulation step and **is ordered**. The
canonical order is `offset`, then `length`, then `machineId`, then `type`, all
ascending. Every runtime sorts before serializing; a consumer may rely on it,
and a byte comparison of the field is meaningful.

`machineId` is part of the key so the order is total. `offset`+`length`+`type`
alone is not — two machines may target the same region, which is precisely the
contended case the arbiter exists for, and leaving those two entries in
map-iteration order would reintroduce the defect below on exactly the cells
that matter most.

This is a fixed order rather than a declared-unordered field. Byte equivalence
is the acceptance test for these contracts, so a field that carries no order but
is compared as though it does cannot be checked at all — and that was the state
this replaces. All three runtimes built the list by walking their own machine
collection, each in its own iteration order, and reported the **same fifteen
regions in three different orders** (#197):

```
cpp-1 vs lsp-1:    order differs | set SAME
cpp-1 vs scala-1:  order differs | set SAME
lsp-1 vs scala-1:  order differs | set SAME
```

Because no two runtimes agreed byte-for-byte, the clustering in the
universal-vectors stage returned three singleton clusters on **every** event,
regardless of what the engines had actually done. An unactionable verdict on
every run, which masked the real content of #162 for as long as that issue was
open.

Implemented in `reality.cpp` (`std::sort` after the machineResults walk),
`PerceptualSpaceRuntime.scala` (`sortBy`), and `reality-service.lisp`
(`sort-active-regions`, replacing an `nreverse` that only undid push order and
carried no meaning).

#### Merge batch

`mergeBatch` is emitted on every simulation step and **is ordered**. The
canonical order is `machineName`, then `region.offset`, both ascending. Every
runtime sorts before serialising; a consumer may rely on it, and a byte
comparison of the field is meaningful.

Each entry carries **`machineName`** for this reason. `machineId` is also on the
entry and is deliberately not the sort key.

##### Why not `machineId`

All three runtimes sorted on `machineId`, and each recorded that it was
canonical. It is not, because **`machineId` is minted per runtime for any
machine the corpus does not declare an id for**. The same logical machine:

```
cpp    machine-1789751080357-823522090
lsp    machine-1U4QVFS-OARN5RKBOPS6
scala  machine-1789751110045-120498f1
```

Three keys, three orders, identical content. Four of the five reproduced
disagreements in `domain:digital-logic` were this one defect
(RealityEngine_CI#374): region, `values`, `provenance` and `sequenceIds`
identical on all three, only the sequence differing, and the regions disjoint —
so the committed state agreed and only the wire did not.

The harness then hid the cause. `strip_engine_identity` removes `machineId`
before comparison, correctly, because it is not comparable across runtimes — so
the recorded clusters showed identical entries in three orders with no visible
reason and `machineId=None` in every entry.

This was predicted. RealityEngine_CI#270 rejected id-based ordering for
`POST /api/engine/process` in exactly these terms — *"a minted id is per-runtime
by construction"* — and resolved it by ordering on `machineName`, which is
corpus-declared and globally unique. `mergeBatch` was not covered by that change
and kept the key #270 had just rejected.

`region.offset` breaks ties for a machine writing more than one region, and is
corpus-declared too. Neither half of the key is minted.

This is the same rule as active regions above, for the same reason, and it is
the third field to need it after `activeRegions` (#197) and the engine-process
join (#270).

##### What each entry reports about its fold *(owner, 2026-12-03; #972)*

Each entry carries two facts the RE already holds when it builds the step, so
that no PE needs a copy of the machine catalog to fold or to dispatch
(`docs/PE_CATALOG_RETIREMENT.md`):

| key | value |
|---|---|
| `outputMergeTransformation` | the writing machine's output merge, as the RE applied it at this step, by its lower-case name (`or`, `and`, `xor`, `nor`, `nand`, `meet`, `join`, `strong-conjunction`, `strong-disjunction`, `discrete-median`), as `GET /api/machines/:id/output-merge` names it |
| `klines` | the ids of the K-lines whose final events asserted this output, ascending as UTF-8 bytes. `[]` when K-line capture is off |

Key order inside an entry is not part of the contract: the voters serialize
objects in different orders (C++ alphabetically), and the comparison is by key
set and value (`regression-pe-step-contract.py`).

- **The PE folds with the entry's `outputMergeTransformation`**
  (`ARBITER_CONTRACT.md` §4.4b). While a lane mixes REs that do and do not
  send it, a PE takes the entry's value when present and its catalog's when
  absent, and the catalog copy is removed only when every RE in the lane sends
  it (roadmap phase A4).
- **Compared:** `outputMergeTransformation` byte for byte. `klines` holds
  instance-scoped ids, so it is compared by count and by what it names
  (resolved to `(focal, open.step)`, as "Identity, clock and parity" resolves
  `continues`), never by id.
- The RE resolves no agent, binding or dispatch from these facts (owner,
  2026-12-03). They are facts, not decisions.

#### Lane range notation

The wire format carries `{offset, length}` and nothing else. Every range on
every surface — `perceptualMapping.input`/`.output`, `activeRegions`, reserved
ranges, arbitration cells — is that pair, and a consumer computes the half-open
span `[offset, offset + length)` from it. This section constrains only the
**prose and diagnostic** rendering of those pairs, which is where the two
conventions were being mixed.

Written as `[a:b]`, a lane range is **closed on both ends**: `a` is the first
cell and `b` is the last cell the region occupies. A two-cell region at
`{offset: 16920, length: 2}` is `[16920:16921]`, never `[16920:16922]`.

This matters because the corpus is read by people deciding where the next
machine's lanes go. Text of the form `[16920:16922]` — half-open values inside
closed brackets — reads as a three-cell claim on 16922, a cell the region does
not own. Where that cell belongs to another machine's region, the text asserts
a contention the arbiter never sees, and a reader routing around the phantom
overlap builds a feedback edge that has no basis in the data. 5,094 references
across 1,301 machine files carried the half-open form before this was fixed;
`RealityEngine_Machines/scripts/fix-lane-notation.py` performs the rewrite and
corroborates every candidate against a declared region before touching it.

Generators emitting range text render the last cell, not the exclusive bound.

### Sampler

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| POST | `/api/sampler/start` | ✓ | ✓ | ✓ |
| POST | `/api/sampler/stop` | ✓ | ✓ | ✓ |
| POST | `/api/sampler/sample` | ✓ | ✓ | ✓ |
| GET | `/api/sampler/stats` | ✓ | ✓ | ✓ |

### Perception

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| POST | `/api/perception/observe` | ✓ | ✓ | ✓ |
| POST | `/api/perception/diagnostic` | ✓ | ✓ | ✓ |
| POST | `/api/perceive` | ✓ | ✓ | ✓ |

### Governance

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/governance/route` | ✓ | ✓ | ✓ |

### Semantic Audit *(1.4.0)*

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/audit/semantics` | ✓ | ✓ | ✓ |

The `re:SequenceObservation` trail: record shapes, IRI construction, the
ring buffer and the default `limit` are `docs/SEMANTIC_AUDIT_CONTRACT.md`
(milestone M5), which is authoritative for them. An empty trail is `200` with
`{ "records": [], "count": 0 }`, never `404`. `POST /api/engine/reset` keeps
the trail unless `clearAudit` asks, and reports `auditCleared`.

C++, LSP and Scala served this route before 1.4.0 without it being listed
here, so the runtimes that vendor this file's route tables (Rust, Go) did not
know it existed: Go's router refuses a route the specification does not
define, and the first five-voter universe found it 404 on both
(RealityEngine_CI#839, RealityEngine_Rust#114, RealityEngine_GO#66).

### Demos

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/demo/multi-step` | ✓ | ✓ | ✓ |
| GET | `/api/demo/data-center` | ✓ | ✓ | ✓ |
| GET | `/api/demo/kleene-star` | ✓ | ✓ | ✓ |

### Streaming

| Protocol | Path | CPP | LSP | Scala |
|----------|------|-----|-----|-------|
| SSE | `/api/engine/stream` | ✓ | ✓ | ✓ |

---

## Manager (Visualizer) Surface

The external API. Everything in the RE and PE sections above is the **internal**
surface — reachable by addressing one engine's port directly, and answered by
whichever engine you reached.

This surface is served by `RealityEngine_Manager`'s visualizer backend, and it
is the one an outside caller is meant to use, because it makes the engine
explicit. A vector id and a sequence id are both scoped to the engine that
minted them (RealityEngine_CI#397), so a bare id is ambiguous in a multi-engine
universe and an engine-qualified one is not.

Plural names the set; singular names one engine's resources.

### Engines

| Method | Path | Manager |
|--------|------|---------|
| GET | `/api/engines` | ✓ |
| GET | `/api/engine/:id/health` | ✓ |
| GET | `/api/engine/:id/vectors/:vectorId` | ✓ |
| GET | `/api/engine/:id/sequences/:sequenceId` | ✓ |
| POST | `/api/engine/:id/clone/machine/:machineId` | target |
| POST | `/api/engine/:id/recycle/machine/:cloneId` | target |
| GET | `/api/engine/:id/clones` | target |

The clone routes forward to engine instance `:id`, resolved from the instance
registry, and return its answer unchanged; they are specified under the RE
surface's "Cloneable machines". Manager's instantiation component calls them
(RealityEngine_Manager#323). `target` means specified, not yet served.

### Configuration

| Method | Path | Manager |
|--------|------|---------|
| GET | `/api/engine/:id/config` | ✓ |
| GET | `/api/engine/:id/config/:control` | ✓ |
| PUT | `/api/engine/:id/config/:control` | ✓ |
| DELETE | `/api/engine/:id/config/:control` | ✓ |
| GET | `/api/frame-starter` | ✓ |
| PUT | `/api/frame-starter` | ✓ |

The external face of the `/api/engine/config` pathway specified in the RE
section above. Semantics are that section's, unchanged — including `DELETE`
meaning "restore the declared default" and controls being uncreatable over the
API. What this surface adds is the engine qualifier, for the reason the reads
carry one: a control value belongs to one runtime. `historyLimit` is 100 on
C++, 250 on LSP and 1000 on Scala today, so "the current value" is not a
question that can be asked without naming the engine.

The refusals match the qualified reads — an unregistered instance is refused
rather than substituted, a malformed control name is `400`, and a control the
named engine does not carry is that engine's `404`. A write is refused on the
same terms as a read: answering a `PUT` from a different engine than the caller
addressed would be invisible at the call site and would change the wrong
runtime.

`GET /api/engines` returns the engine collection:

```json
{
  "engines": [
    {"id": "cpp-1", "runtime": "cpp", "re_url": "…", "pe_url": "…",
     "status": "running", "active": true}
  ],
  "count": 1,
  "activeId": "cpp-1",
  "instances": [ "…" ]
}
```

`status` is the instance registry's word for the instance; this route does not
probe liveness. `/api/engine/:id/health` does that, per engine, and reports
`unreachable` when the engine does not answer.

The qualified reads answer from the named engine or 404 from it:

- found → `200 {"vector": "<document>"}` / `200 {"sequence": "<sequence>"}`
- the engine does not hold it → `404 {"error": "…", "engine": "<id>"}`
- the instance is not registered → `404 {"error": "Engine instance '<id>' is not registered", "available": ["…"]}`
- malformed id → `400`

An unregistered instance is refused, never substituted — the same rule the
`X-RE-Instance` request binding follows, and for the same reason: answering from
a different engine than the caller addressed is invisible at the call site.

---

## Perception Engine (PE) Surface

Served by `perception_engine_server` (CPP), `perception-service` (LSP), `PerceptionRoutes` (Scala).  
Default ports: Scala 5000 · CPP 5300 · LSP 5600

### Info & Health

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/` | ✓ | ✓ | ✓ |
| GET | `/api/health` | ✓ | ✓ | ✓ |
| GET | `/api/clock` | ✓ | ✓ | ✓ |
| GET | `/api/state` | ✓ | ✓ | ✓ |

#### `lastPush` is the last step, not when it happened

`GET /api/state` reports `lastPush` as **`null` before any push, and afterwards
the step object the last push produced** — the same shape `POST /api/push`
returns under `step`, carrying the same keys:

```
activeRegions  clock  corpus  eventBus  klines  machineResults  mergeBatch
perceptualSpace  perceptualSpaceIsDebugProjection  redeployed  stepNumber
timestamp
```

(`corpus`, `klines` and `redeployed` from SURFACE_SPEC 1.3.0, #972.)

**`timestamp` is part of that object and is required.** It is the field a
timestamp-only `lastPush` used to be, so nothing a caller could previously read
is lost: `lastPush.timestamp` answers "when", and the rest answers "what". A
client reconnecting can render the last result without replaying it, which a
bare timestamp cannot support and is the reason this shape is the contract.

This is declared because the runtimes disagreed and nothing had noticed
(RealityEngine_CI#407): LSP reported the step object, C++ and Scala reported a
bare integer timestamp. Two of three agreeing is not the same as two of three
being right — quorum here is N-of-N (`docs/QUORUM_CONTRACT.md`) — and the shape
that carries strictly more, while still containing the other, is the one that
can be adopted without loss.

It went unseen because **before any push all three report `null`**, and every
comparison that had looked at this route ran against a freshly started
universe. A contract stated only for the pre-push state cannot detect a
post-push divergence. Conformance is therefore checked **after at least one
push**; a green result from a PE that has never been pushed to is not evidence.

##### How `/api/state` is compared

Two rules, because this surface carries engine-scoped identity and a naive
comparison of it can never pass.

**1. The key sets must match exactly.** Every runtime reports the same fields at
every level — the eight above, the source fields, and the keys of each nested
object. A field one runtime carries and another does not is a divergence, and is
reported as such rather than tolerated.

**A combined machine output reports both where it came from and what it is.**

`transitionResult.machineOutput` is the arbiter's fold of a machine's completed
Reality Events. Two facts about it are contractual, and every runtime carries
both:

| field | holds | |
|---|---|---|
| `provenance` | the **input** event ids that caused the output | the chain, as `RealityEvent::provenance_chain` resolves it |
| `metadata.sources` | the **output** event ids that were folded | one per entry in the fold, in fold order |

They are different facts and neither substitutes for the other. The runtimes
each carried one: C++ and LSP emitted `provenance` and no `sources`, Scala
emitted `sources` and no `provenance`, so a consumer asking either question got
an answer from some runtimes and `null` from the rest
(RealityEngine_CI#410).

**`metadata.sources` names output events, not input events.** For
`AIHardwareResilience`, the fold of the `aihr-in-healthy` event's output reports
`sources: ["aihr-out-healthy"]` and `provenance: ["aihr-in-healthy"]`. Reporting
the input id as the output's identity is what made the two indistinguishable,
and is why the corpus now spells the input `aihr-in-healthy` rather than
`aihr-healthy` (RealityEngine_Machines#163).

**`metadata` is exactly `arbiter`, `combinedFrom` and `sources`.** No runtime
adds a key, voters and followers alike (owner ruling, 2026-12-03,
RealityEngine_Scala#248). `arbiter` is `true`, `combinedFrom` is the number of
outputs folded, and `sources` is as above.

Scala used to add `descriptions` (the folded outputs' own `description`s), and
its engine tagged the pick with `machineId`, `machineName`, `perceptionUsed`,
`universalSpaceDimension` and `outputMergedToPerceptualSpace`. No consumer read
any of them. The machine-output parity stage (RealityEngine_CI#955) compares the
pick's metadata field by field, so those keys held it at 13 of 79 sequences, and
every follower was `not-compared` there. The ruling is that Scala conforms to
C++ and LSP, rather than this spec naming those keys runtime-specific. Rust and
Go already emitted the three keys; as voters (2026-12-09) all five are held to it.

##### `POST /api/sources/bootstrap-from-machines` is skip-if-present

A machine that already has a test source is **skipped**, not rebuilt. The
counters mean:

| | |
|---|---|
| `machinesSeen` | machines examined |
| `created` | sources that **did not exist** and now do |
| `skipped` | machines left untouched, for any reason |

`created` counts additions. A runtime that rebuilds an existing source in place
has not created anything, and reporting that as `created` makes the number
describe work done rather than sources gained — which is what it meant on LSP,
where a second bootstrap reported `created: 1336` while the source count stayed
at 1351 with no new names and no duplicates (RealityEngine_CI#413).

Skip-if-present is chosen because **the harness depends on idempotence**. Every
cross-runtime comparison arms its stimulus with this call, and a bootstrap that
rebuilds on one runtime and skips on two has done different work on each before
the comparison starts — `scripts/CLAUDE.md` states the rule it breaks: *sources
must be equalised before anything is compared*.

The cost is real and worth naming: a machine redefined since its source was
built keeps a source describing the old definition. LSP's implementation
recorded that concern and defaulted to rebuilding because of it. The answer is
that a redefined corpus is reloaded, not merged — `POST /api/reset` plus a fresh
bootstrap, or a restart — and a runtime that wants the old behaviour can set
`PE_SOURCE_MERGE=false` to force the rebuild.

**A machine that produced no output reports `null`, never `[]`.**

Each `machineResults` entry describes the output *this step* produced.
`outputRegion`, `outputVector` and `mergedOutputVector` are therefore `null`
together when the machine completed no Reality Event — there is no vector, and
no region one was written to.

`[]` is not a neutral stand-in for absence. It is a positive claim that an
output vector exists and is empty, and a consumer asking "did this machine
produce output?" must not get *yes, an empty one* from one runtime and *no* from
another. This is the same error as a vector of zeros, which this document
already rejects for arbitration: zeros are a positive claim about every cell in
the region.

The machine's **declared** output region is a property of the machine and is
still reachable from `GET /api/machines/:id`. This field answers the narrower
question of where this step's output went.

LSP reported the declared region and `[]` here while reporting `null` for
`mergedOutputVector` beside them — one object, one condition, two encodings
(RealityEngine_CI#409). `inputRegion` and `inputEvent` are unaffected: a machine
always consumes input, so their absence would mean something different.

**2. Engine-specific ids are never compared.** `machineResults` is an object
**keyed by machine id**, and ids are minted per runtime: the same corpus machine
is `machine-1789687061048-341051310` on C++ and `machine-1U4PI1H-506GF8UC6O3K`
on LSP. Comparing those keys requires an equality that id generation forbids, so
what is compared is the **shape of the values and the number of entries**, never
the keys themselves. The same applies to `sequenceResults`, keyed by sequence
name, and to any future id-keyed map.

This is the rule already settled for reads (#397) and for machine-scoped
configuration controls ("Byte equivalence applies", above), reaching `/api/state`.
An id is meaningful only inside the engine that minted it, so a comparison
across engines cannot be keyed on one.

### Push Cycle

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| POST | `/api/push` | ✓ | ✓ | ✓ |
| GET | `/api/push/:id` | ✓ | ✓ | ✓ |
| POST | `/api/auto/start` | ✓ | ✓ | ✓ |
| POST | `/api/auto/stop` | ✓ | ✓ | ✓ |

#### `POST /api/push` response shape

The push response is how the Reality Engine's result travels back to the
Perception Engine, and it is a contract, not an implementation detail. Every
runtime emits the same `step` object with the same keys.

This was not previously specified, and all three runtimes diverged — for an
identical computation. LSP omitted `perceptualSpace` under `compact` and emitted an
`inputVector` the others did not, and Scala omitted `eventBus` and
`perceptualSpaceIsDebugProjection` entirely and ignored `compact`. Anything
walking the response saw three different pictures of the same reality, which is
what the cross-runtime parity stage was reporting as engine divergence.

`step` keys, every runtime:

| Key | compact | full | Notes |
|-----|---------|------|-------|
| `stepNumber` | ✓ | ✓ | |
| `timestamp` | ✓ | ✓ | |
| `perceptualSpace` | ✓ | ✓ | **Always present.** The Reality Event after the step — the reason the response exists. |
| `perceptualSpaceIsDebugProjection` | ✓ | ✓ | |
| `activeRegions` | ✓ | ✓ | |
| `mergeBatch` | ✓ | ✓ | |
| `eventBus` | ✓ | ✓ | |
| `machineResults` | — | ✓ | Per-machine detail; omitted when `compact` |
| `clock` | ✓ | ✓ | The committed step's `{instance, lamport, commit, step}` (RealityEngine_CI#600, "The instance clock"). `instance`, `lamport` and `commit` are participant facts, left out of byte comparison; `step` is compared |
| `corpus` | ✓ | ✓ | `{algorithm, fingerprint}`, the resident corpus fingerprint (`sha256/resident-declared-v1`) the step ran under, whatever K-line capture says. A frame starter's shared key is computed from it (#972) |
| `klines` | ✓ | ✓ | The step's K-line delta, or `null` with capture off. See "The step's K-line delta" (#972) |
| `redeployed` | ✓ | ✓ | `[{machine, from, to}]`, the re-deployments swapped in at the boundary before this step; `[]` otherwise. See "Re-deployment" (#972) |

`compact: true` omits exactly `machineResults` — the heavy per-machine payload —
and nothing else. A runtime that ignores `compact` does not satisfy the
contract: `compact` is what makes the response affordable at corpus scale.

`inputVector` is deliberately **not** in the contract. LSP emitted one; the
other two never did. The Perception Engine assembled that vector and sent it,
so echoing it back is redundant, and C++'s `SimulationStep` has no step-level
input vector to echo — only per-machine ones inside `machineResults`.

Verified live by `RealityEngine_CI/scripts/regression-pe-step-contract.py`,
which drives a push against every running PE and compares the emitted key sets
against this table. It runs as the `pe-step-contract` stage of the regression
lane, so the contract is observable rather than aspirational.

#### Requesting less than the full step

Two fields in the table are **observation surfaces**: nothing reads them to
produce the next result, and both scale with the corpus rather than with what
fired. On the push path this is the dominant cost of a step — the engine
computes one in 3.96 ms and the response can spend sixteen times that packaging
fields the caller discards (`RealityEngine_CI#256`, `#259`).

| Request field | Omits | Default | Class |
|---|---|---|---|
| `includeMachineResults: false` | `machineResults` | `true` | observation |
| `includeActiveRegions: false` | `activeRegions` | `true` | observation |
| `compact: true` | `machineResults` | `false` | — |

`perceptualSpace` and `mergeBatch` have no flag and never will. They are what a
caller consumes to produce a result — the first carries machine outputs into the
next push, the second is what trigger dispatch scans — and a response without
them is not a step.

Three rules, each of which has a failure behind it:

- **Omitted, not emptied.** A runtime that returns `activeRegions: []` when the
  field was not requested is stating that no regions were active, which is a
  different claim. The parity stage compares key sets, so an emptied field
  reports as agreement between a runtime that had nothing to say and one that
  was not asked.
- **`compact` is unchanged.** It still omits exactly `machineResults` and
  nothing else. Widening it would have been convenient and would have silently
  changed what several regression stages assert against a wire they already
  compare byte-for-byte.
- **Defaults stay full.** No existing caller changes shape, so the parity gates
  keep comparing identical key sets until a caller opts out, and an opt-out is
  visible in that caller's own request rather than in a server-side default
  someone has to go and look up.

### Configuration & Reset

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| PATCH | `/api/config` | ✓ | ✓ | ✓ |
| POST | `/api/reset` | ✓ | ✓ | ✓ |

`POST /api/reset` is presence plus a post-state, not presence alone. Per
`RealityEngine_CI#163` points 3 and 4:

- **Run state is cleared.** `globalStep` returns to 0, the persistent vector is
  zeroed, test cursors rewind to step 0, RandomWalk state is re-seeded, and the
  route clears `lastPush`.
- **Membership is untouched.** Reset never manufactures a source and never
  re-derives the set from boot configuration or the corpus. Doing so would drop
  every integration registered dynamically since boot.
- **Activity is validated, not assigned.** Each source's `active` is recomputed
  from the rules for its kind, against the run state just cleared — sensor:
  active iff holding a value inside its TTL; test: active iff its interned
  sequence is non-empty; simulated: active. The prior flag is not consulted, so
  an operator-deactivated source is re-armed if it validates active: a pause is
  run state, and reset clears run state. `lastValue` and `lastUpdated` survive.

#### Reset is layer-local: the PE does not reset the RE

**`POST {pe}/api/reset` resets the Perception Engine and nothing else.** It does
not clear the Reality Engine's Critical Event Sequence state — the per-vector
active/inactive flags activation walks — and it does not clear ISRE/OSRE
histories or the RE step counter. Those persist until `POST {re}/api/engine/reset`.

This is the settled contract, not an accident: every runtime already implements
it (C++ `perception_engine_server.cpp`, LSP `perception-service.lisp`, the Scala
PE, and the TypeScript PE in `RealityEngine_Manager` all reset their own state
only). It is also the choice consistent with the rest of this section — a PE
that reached into the RE would make reset a cross-service side effect, in a
surface whose stated rule is that declaration is never a side effect of a read
and membership moves only on register/deregister. The PE does not own the RE.

The cost of that choice is that **a caller wanting a defined starting point must
reset both halves, and the obligation is the caller's.** Resetting one half
leaves the engine holding whatever earlier traffic armed:

```
POST {re}/api/engine/reset      # CES activation, ISRE/OSRE histories, step counter
POST {pe}/api/reset             # globalStep, persistent vector, test cursors, lastPush
```

Order is not load-bearing while nothing pushes between the two calls, but the
pair is: either alone is a partially-defined state that reads as a runtime
divergence. On 2026-08-29 a PE-only reset produced an apparent 6-event
divergence at step 0 across three runtimes — six of them `isInitial: false`,
which reads as two runtimes wrongly holding non-initial events active at rest.
After a full reset all three agreed exactly at 27 active events with zero
non-initial, which is the contract. The entire divergence was residue
(`RealityEngine_CI#211`).

A harness that resets through one half and then reads the other is comparing
accumulated history rather than a defined starting point, and two runs of the
same suite can differ by what ran before them. `scripts/lib/reset_contract.py`
is the one implementation of the pair; parity stages call it rather than
restating it.

#### Reset clearing matrix (`RealityEngine_CI#1025`)

Every reset route on the RE and PE surfaces clears only its declared scope.
When a caller (such as a live runtime trace export) needs a clean floor after
prior traffic, it sends `clearAudit=true` to both `POST {re}/api/engine/reset`
and `POST {pe}/api/reset` (via `reset_pair(..., clear_audit=True)`):

| Route | Layer | Perceptual space | Sequence / CES state | Semantic audit (`/api/audit/semantics`) | PE dispatch ledger (`/api/dispatch/ledger`) | PE localAI ledger (`/api/integrations/localai/ledger`) | K-lines / ISRE composition | PE sources & sensor values |
|-------|-------|------------------|----------------------|-----------------------------------------|---------------------------------------------|--------------------------------------------------------|----------------------------|----------------------------|
| `POST /api/engine/reset` (default) | RE | Cleared | Cleared (`isActive` from `isInitial`, `wasJustMatched=false`, step/ISRE/OSRE histories cleared, fail-safe `active` cleared) | Preserved (`auditCleared: false`) | Untouched (PE layer) | Untouched (PE layer) | Open K-lines closed (`reason: "reset"`); stored K-lines preserved | Untouched (PE layer) |
| `POST /api/engine/reset?clearAudit=true` | RE | Cleared | Cleared (as above) | **Cleared** (`auditCleared: true`) | Untouched (PE layer) | Untouched (PE layer) | Open K-lines closed (`reason: "reset"`); stored K-lines preserved | Untouched (PE layer) |
| `POST /api/reset` (default) | PE | Persistent vector zeroed (`globalStep=0`, `lastPush=null`, test cursors rewound, contention tracking reset) | Untouched (RE layer) | Preserved where served (`auditCleared: false`) | Preserved (`auditCleared: false`) | Preserved (`auditCleared: false`) | ISRE composition store preserved | Membership, `lastValue`, `lastUpdated` preserved; `active` re-validated from rules |
| `POST /api/reset?clearAudit=true` | PE | Persistent vector zeroed (as above) | Untouched (RE layer) | **Cleared** where served (`auditCleared: true`) | **Cleared** (`auditCleared: true`) | **Cleared** (`auditCleared: true`) | ISRE composition store preserved | Membership, `lastValue`, `lastUpdated` preserved; `active` re-validated from rules |
| `POST /api/perceptual-simulation/reset` | RE | Simulation space & history cleared | Simulation run state reset (loaded machines preserved) | Preserved | Untouched (PE layer) | Untouched (PE layer) | Stored K-lines preserved | Untouched (PE layer) |
| `POST /api/sequences/:id/reset` | RE | Untouched | Named sequence `:id` reset only | Preserved | Untouched (PE layer) | Untouched (PE layer) | Stored K-lines preserved | Untouched (PE layer) |

Both `POST /api/engine/reset` and `POST /api/reset` accept `clearAudit` as a
query parameter (`?clearAudit=true` or `?clearAudit=1`) or JSON body field
(`{"clearAudit": true}`) and report `{"success": true, "auditCleared": <bool>}`
on every voter. Participant clocks (`lamport`, `commit`) are monotonic and
never reset by any route.

### Sources & Sensors

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/sources` | ✓ | ✓ | ✓ |
| POST | `/api/sources` | ✓ | ✓ | ✓ |
| PATCH | `/api/sources/:id` | ✓ | ✓ | ✓ |
| DELETE | `/api/sources/:id` | ✓ | ✓ | ✓ |
| POST | `/api/sources/bootstrap-from-machines` | ✓ | ✓ | ✓ |
| GET | `/api/sources/contention` | ✓ | ✓ | ✓ |
| POST | `/api/sensors/:sensorId` | ✓ | ✓ | ✓ |

Sources are declared by integrations, and declaration is never a side effect of
a read. An integration registers either at boot from configuration or
dynamically at runtime; the event is the same either way, and it declares the
full source set immediately, completely and inactive, so `GET /api/sources`
reflects it before any traffic arrives. Membership changes only on
register/deregister — reads, pushes and resets do not move it.

#### `POST /api/sources`: the create body

The payload below ("Sensor source payload") is the source as **served**. A
create need not repeat it: an integration sends what it knows, and every
runtime fills the rest with the same defaults (#755).

- **Kind:** `type` names it (`test`, `simulated`, `sensor`). `kind` is accepted
  in its place, and `type` wins when both are present. With neither, the source
  is `simulated`.
- **Required:** `region` (`{offset, length}`), and `sensorId` for a sensor. A
  create without `region` is outside this contract: the runtimes do not refuse
  it alike.
- **Defaults, every kind:** `id` minted when absent; `name` `"source"`;
  `active` `true`. A sensor's stored `active` is still derived (`requested AND
  a value has arrived`), so a create cannot assert an unfed sensor into
  activity, and `active: false` is honoured.
- **Sensor:** `lastValue` `[]`, `lastUpdated` `null`, `ttlMs` `5000`, `origin`
  absent.
- **Test:** `machineId`, `machineName`, `sequenceName` `""`; `inputs` `[]`;
  `loop` `true`; `metadata` and `sequence` `{}`.
- **Simulated:** `pattern` `constant`, `frequency` `1`, `amplitude` `1`,
  `dcOffset` `0`.

The full serialized shape remains a valid create body. The parity check is
RealityEngine_Machines `tests/integration/pe-source-create-body.spec.ts`: a
sparse and a full sensor body on every PE in the instance registry, read back
alike.

#### Simulated source: the sample

An active simulated source with region `{offset, length}` writes, at global
step `n` (the step being composed, before the post-push increment), cell
`offset + i` for each `i` in `0 … length-1`:

```
t      = n + i * 0.1
period = frequency > 0 ? 1 / frequency : 1
phase  = fmod(t / period, 1)          # in [0, 1)
```

| `pattern` | value |
|---|---|
| `constant` | `dcOffset` |
| `sine` | `dcOffset + amplitude * sin(2π * phase)` |
| `sawtooth` | `dcOffset + amplitude * (2 * phase - 1)` |
| `square` | `dcOffset + amplitude` while `phase < 0.5`, else `dcOffset - amplitude` |
| `linear-ramp` | `dcOffset + amplitude * phase` |
| `binary` | `1` while `phase < 0.5`, else `0` (`amplitude` and `dcOffset` are ignored) |
| `random-walk` | the walk's current value, starting at `dcOffset` |
| `gaussian-noise` | `dcOffset + amplitude * noise` |

The first six are deterministic in `n`: every runtime must serve the same
value for the same step, and a parity run may drive machines with them. The
last two are random, may differ per runtime (C++ and Go draw `noise`
uniformly in [-1, 1], Scala by Box-Muller), and are not parity terms. Tests
that compare runtimes use only the deterministic patterns.

Implementations: C++ `reality.cpp` `source_values`; Scala
`PerceptionEngine.computeSample`; LSP `perception.lisp` `simulated-sample`
(RealityEngine_LSP#200: before it, LSP served `dcOffset` for every pattern);
Manager TypeScript PE `PerceptionEngine.computeSample`; Rust `pe/sources.rs`;
Go `internal/pe/sources.go`.

#### Sensor source payload

A sensor source serializes `sensorId`, `lastValue`, `lastUpdated`, `ttlMs` and,
when set, `origin` — alongside the fields common to every source kind. **It
does not carry derived freshness.** `ageMs` and `stale` are not part of the
shape, and a runtime must not add them.

They were emitted by LSP and by the Manager TypeScript PE, and not by C++ or
Scala, so `GET /api/sources` could not be byte-compared across runtimes at all;
`regression-reset-contract.py` had to skip the comparison and document why
rather than fake a pass (#176).

Removed rather than canonicalized, on two grounds. Nothing consumed them — the
visualizer declared both optional in `types.ts` and read neither. And `active`
already answers the question `stale` was introduced for: since `active` reports
`stored AND validated` at every read, a sensor past its TTL reports inactive
without the caller doing TTL arithmetic. A consumer that wants the arithmetic
anyway has `lastUpdated` and `ttlMs`, both of which stay on the payload.

The general rule this is an instance of: **a field that only one or two
runtimes emit is a defect in the payload contract, not a feature of those
runtimes.** Either every runtime emits it and this document says so, or none
does. Derived values that a caller can compute from fields already present
should be the ones that go.

That rule is scoped to the **observable interface** — see "The observable
boundary" above. It is not a claim about the PE→RE→PE hop, where a runtime may
carry more than another without that being divergence. Read as universal it
makes every internal difference a defect, which is how `valuesPacked` came to
be filed as one (#208).

### Machine ingestion

**Interning a machine's test source is part of ingesting the machine, not an
optional extra, and it happens by default on every runtime.**

When a machine is ingested, the runtime interns its `metadata.inputSequences`
as a **test source over that machine's own input region**. One machine, one test
source, declared inactive like any other source. This is the same path on C++,
LSP and Scala, and it runs unless explicitly suppressed.

That source set is not incidental — **it is the material the ISRE seed queue is
composed from**. See "Trajectory histories" above: `ISRESeed(n)` is the merge of
every active test source's `n`-th vector, each written into its own machine's
region. A runtime holding a corpus but no test sources has nothing to be
presented with, and a parity comparison against it measures a synthetic
stimulus rather than the corpus's own.

`PE_SOURCE_BOOTSTRAP` governs the boot-time intern, mirroring
`startUniverse.sh --pe-source-bootstrap`:

| value | behaviour |
|---|---|
| unset | **intern at boot** — the default |
| `auto`, `on`, `1`, `true`, `yes` | intern at boot |
| `off`, `0`, `false`, `no` | do not intern at boot |

`off` exists for a harness that registers sources itself and does not want the
boot set pre-empting it — `scripts/test-corpus-parity-loop.sh` passes it for
exactly that reason, because it drives its own `bootstrap-from-machines` after
each incremental load. `POST /api/sources/bootstrap-from-machines` is the
dynamic path and is unaffected by the flag in either direction.

Machine-derived test sources are the one source kind that does **not** wait for
an external integration to register: they arrive with the machines. Every other
kind — MQTT, ACP, MCP, HealthKit, localAI — is external and registers on its
own terms, per the paragraph above.

**Live inputs win over the seed on a shared lane.** A machine's interned test
source writes its machine's input region, and when that region is a service lane
(HealthKit, CareKit, a completion lane…) a live source writes it too. The seed is
`ISRESeed(n)`, the base every live input folds over, which is the same direction
as the OSRE→ISRE fold, so the live input wins, always. It does not matter how the
names sort, what values each holds, or which registered first (owner decision,
2026-10-02; RealityEngine_CPP#146). Assembly therefore composes in two tiers,
**seed (test sources) first, then live sources**, so that the live value lands.
Listing endpoints keep plain `(name, id)` order.

**Within a tier, the incumbent writer keeps the cell** (`ARBITER_CONTRACT.md`
§4.4b, the single transition time rule). Two sources on one cell in one
transition is an STT violation. The source that has held the cell longest wins,
measured by its *activation instant*: the `globalStep` at which it last became
active. Sources activated in the same transition, such as every seed interned at
boot, fall back to canonical `(name, id)` order, and the first in that order
keeps the cell. C++, LSP and Scala get this from write order: each tier is
written newest first, then descending `(name, id)`, so the incumbent is the last
writer. The TypeScript PE resolves each contended cell by the same rule and
drops the other writers before arbitration. Until 2026-10-02 the winner within a
tier was the *last* source in `(name, id)` order (the 2026-08-19 parity rule):
deterministic, but it let a newcomer displace a writer silently. AGX032 and
AGX054, which both map `[228:232]`, change winner under the new rule, in every
runtime alike.

**Contention is recorded, not absorbed.** `GET /api/sources/contention` serves
the STT records from the most recent push assembly and cumulative per-source
counters:

```json
{ "transition": 12,
  "cells": [ { "cell": 4210, "resolution": "incumbent",
               "winner":     { "id": "…", "name": "…", "kind": "test", "activatedAt": 0 },
               "suppressed": [ { "id": "…", "name": "…", "kind": "test", "activatedAt": 7 } ] } ],
  "folds": [ { "cell": 16940, "resolution": "declared-rule", "rule": "PRECEDENCE",
               "osre":   { "machine": "Arbitration Provider Peer", "provider": "machine", "value": 1 },
               "source": { "id": "…", "name": "…", "kind": "sensor", "provider": "acp", "value": 0.5 },
               "resolved": 1, "kept": "osre" } ],
  "counters": [ { "id": "…", "name": "…", "contended": 3, "suppressed": 1 } ] }
```

`cells` is in ascending cell order. `resolution` is `live-over-seed` where the
tier decided and `incumbent` where activation (or the canonical tie-break) did.
`counters` lists, in `(name, id)` order, every registered source that has been
in a contended cell since boot or the last `POST /api/reset`; deleting a source
drops its counters. Only the push assembly
records or counts; `GET /api/state`, which assembles a vector for display, does
neither. `POST /api/reset` empties both and re-stamps active sources to instant
0. Contention never fails a request or a gate.

**A source on an OSRE cell is folded, not substituted.** Where the last push's
`mergeBatch` wrote a machine output to a cell that a source also writes, the
assembled value is the writing machine's `outputMergeTransformation` applied
over `[0..1]` to the source value and the OSRE value — `max` for the default
`or` (`ARBITER_CONTRACT.md` §4.4b gives the table). The same operator folds that
machine's outputs into the OSRE, so a source and the machine's output combine
the way the machine's own outputs do. Until 2026-10-02 the source simply
overwrote the OSRE value.

**Except where the cell's rule is declared** (owner decision, 2026-10-04,
RealityEngine_CI#525). A cell the arbitration registry declares folds by that
rule instead, **for a provider the declaration names**. An unnamed provider,
such as a seed or a sensor, keeps the operator and is flagged
`review: "provider-unranked"`. Under `PRECEDENCE` the higher-ranked provider's
value is taken
whole, so a machine's deterministic determination beats a `generated` source
(`acp`, `mcp`, `localai`) at any value, and §4.3a's criterion 5a holds at the
fold. A source's provider is the first segment of its `origin`, mapped through
`openclaw` → `acp`, `ollama` and `localaistack` → `localai`. An empty
`origin`, or `signal`, falls back to the kind. Every PE loads the registry the
RE loads. **Every fold is recorded** in `folds`: the cell, how it was resolved,
both sides with their values, the result, and which side was `kept`. A fold
counts toward its source's counters, and toward `suppressed` when `kept` is
`osre`. `ARBITER_CONTRACT.md` §4.4b has the full shape.

Before this rule the winner was decided by name. "HealthKit Vitals Monitor /
2 sequences" sorted after "HealthKit Blood Pressure" and replayed `[0,0,0,0]`
over a live reading on `[4320:4324]`, and a live integration stayed silently
ineffective for as long as the seed queue lasted.

Activity is earned, and only by ingress. A sensor source is active iff it holds
a value inside its TTL: registration declares it inactive whatever flag the
caller asks for, the first value makes it active, and the TTL lapsing —
observed at the next reset — makes it inactive again.

**A stale sensor writes zeros** (RealityEngine_CI#906, RealityEngine_LSP#219).
Between its TTL lapsing and the next reset, a sensor is still active but holds
no live value. Assembly then writes its whole region with zeros. It never leaves
the cells unwritten:
- **Assembly:** the region is written, with zeros, so the sensor is still a
  writer of every cell in it. C++ (`reality.cpp`'s sample path), LSP
  (`sample-source`) and Scala all do this.
- **The ISRE composition** (`re-isre-composition/1`) lists the stale sensor in
  `sources` for those cells, as it lists any writer.
- **The Source-vs-OSRE fold** treats those cells as written by the source, not
  as unwritten cells that feedback fills.

The values are the same either way, because an unwritten cell is also zero. The
difference is who wrote the cell, and that is compared. Before LSP#219, LSP left
the region unwritten, and `kline-boundaries` split 120 composition records
cpp–lsp at `.sources`, while trajectory parity passed.

#### CESs are disjoint

*Owner, 2026-11-29 (RealityEngine_CI#911). Specified, not yet enforced.*

**A machine is interned only if its CESs are disjoint.** A machine whose CESs
are not disjoint is invalid and does not exist in the operational environment.
Its K-lines would read one path in two expressions ("A K-line's path is a word
of its CES's regular expression").

**What is shared and what is not** (owner, 2026-11-29). A CES is a set of
Reality Events. A **Reality Event** (its elements, comparators and thresholds,
the pattern it matches) may be shared: the same event may appear in several of
a machine's CESs. What makes it a member of one CES is its **role** there, and
the role is unique to that CES:
- its next-active list (`nextEventIds`);
- its initial and final attributes;
- its outputs, when it is a final event.

A role is named by `(sequence, event id)`. The same event id in two CESs is two
roles, each with its own meta information, and neither reads the other's.

A machine's CESs are disjoint when:
- **every role belongs to exactly one CES:** within one of the machine's
  `sequences`, an event id appears once, so each role has one set of meta
  information;
- **every `nextEventIds` entry names a role of its own CES:** this is the
  closed-CES rule (owner, 2026-11-27). A next-active list that reaches into
  another CES would give one role meta information in two expressions.

A shared Reality Event is therefore no violation. An ISRE that matches it
advances each CES that holds a role for it, by that CES's own next-active list,
and each keeps its own K-line. Path entries, held events and the open table are
keyed by role, `(sequence, event id)`, never by event id alone.

**Enforcement.**
- **At boot:** a machine that fails the check is not loaded. The engine logs it
  with the reason and reports it among the load's refused machines. The rest of
  the corpus loads.
- **At runtime:** a POST that would intern it (`POST /api/machines`,
  `POST /api/machines/json/import`, and Manager's corpus load) answers 422
  `{"error": "CESs are not disjoint", "machine": "<name>", "events": ["<id>", …]}`.
  Nothing is interned, and no test source is registered.
- **In the corpus:** RealityEngine_Machines fails a corpus gate on any machine
  that violates it, so the check lands there first.

Measured 2026-11-29, over `RealityEngine_Machines/machines` and
`localAIStack/data/machines` (1,571 machines): no event id is shared between
two CESs of a machine, and no next-active reference crosses CESs. In 224
machines, two CESs share an element pattern, which is a shared Reality Event
and allowed (above). No machine repeats an event id within one CES.

#### A machine's alphabets: every CES is a regular expression over them *(1.5.0)*

*In force since the first work on this codebase (May 2026); written into this
spec 2026-12-10 (owner). The theory is `MACHINE_CONCEPT.md` §1: a machine is a
DFA whose alphabet is the set of perceptual vectors, its acceptance is per
element ANDed across elements, and each CES contributes a regular
sub-language.*

**All Critical Event Sequences within a machine MUST be expressible as a
regular expression over the same input alphabet and the same output alphabet.**
That is the only requirement this section states.

- **Critical event.** A Reality Event that is a member of a CES is a critical
  event of that CES. Its attributes (initial, final) are unique to it, so two
  critical events of one CES may have the same letter and remain distinct.
  `c*(a+b)*c` has four: an initial `c`, `a`, `b`, and a final `c`.
- **Input alphabet.** Each machine has one input alphabet. Every critical event
  of every one of its CESs is a letter of that alphabet, except that any of
  its cells may hold the don't-care symbol `-1` (below). The CES is a regular
  expression over the alphabet.
- **Output alphabet.** Each machine has one output alphabet. Every value a final
  critical event of any of its CESs presents to the OSRE is a letter of it.
- **Declared with the machine, and every machine already declares them.**
  - `perceptualMapping.input` (`offset`, `length`) names the input region.
    The letters of the machine's critical events (`elements`, one value per
    cell of that region) form its input alphabet.
  - `perceptualMapping.output` names the output region. The `outputEvents`
    vectors of its final critical events (one value per cell of that region)
    form its output alphabet.
    How a fold reads a contribution against it is declared by
    `perceptualMapping.outputCellRead`: `alphabet` (the default) or `binary`
    *(1.6.0; `docs/FOLD_PLACEMENT.md`, "How a contribution is read")*. Under
    `binary` a NaN contribution reads `-1`, the don't-care, and abstains from
    the fold *(1.6.1)*. `-1` is a reading, never a value: it is in no input or
    output alphabet, so it never appears in an ISRE, and a cell every
    contribution abstains from presents `0` to the ISRE, the value of a cell
    nothing asserts *(1.6.2)*. In the OSRE, `-1` appears in one case only: an
    unlatched output cell after the step that presented it ("Latched and
    single-shot outputs" below, 1.6.3). Every
    view of the machine's `perceptualMapping` reports `outputCellRead` only
    when the machine declares it, and then as declared, exactly as it reports
    `bitsPerElement` and `outputAlphabetTop`.

  `bitsPerElement` is the quantization depth of a cell, so it bounds the
  alphabet: an input alphabet may be binary (`1`, the corpus default), ternary
  or wider. Storage optimized for a narrow alphabet is not yet addressed: the
  ISRE is today one homogeneous array of values.
- **The ISRE is the composition of the input alphabets of all the corpus's
  machines.** At each step, every CES of a machine is presented with the value
  of its machine's input region, and the CES's Active critical events are
  matched against it. A CES is presented with a value to match; it does not
  read the region. The regions of different machines may overlap or not, and
  different machines may have different alphabets.

**Don't care.** A cell of a critical event may hold the don't-care symbol
instead of a letter. The symbol is not a member of the input alphabet. It tells
the matcher that the cell always matches whatever value it is presented with.

- **JSON form.** The symbol is the number `-1` as an element's `value`, with
  no other matching field:

  ```json
  "elements": [ { "value": 1, "threshold": 0.5 }, { "value": -1 } ]
  ```

  - `{"value": -1}` is the whole element. An element whose `value` is `-1`
    carries no `threshold` and no `comparatorType`; a machine that gives one is
    invalid. Other fields (`metadata`, and the like) are allowed and ignored by
    the match.
  - `-1` and `-1.0` are the same number and the same symbol.
  - `-1` is reserved. It is never a letter of any machine's input alphabet, and
    never a value of an `outputEvents` vector: a machine with `-1` in an
    output vector is invalid.
  - The symbol appears only in the `elements` of critical events.
- **Interning.** The engine that interns a machine MUST accept `{"value": -1}`
  in a critical event's elements, and MUST refuse a machine that breaks the
  rules above, the same way it refuses one whose CESs are not disjoint: at boot
  it is not loaded and is logged with the reason; a POST that would intern it
  (`POST /api/machines`, `POST /api/machines/json/import`) answers 422
  `{"error": "don't-care symbol misused", "machine": "<name>", "events": ["<id>", …]}`,
  the ids of the events that misuse it, sorted and unique. When a machine is
  also not disjoint, the disjointness refusal is the one reported.
- **Views.** The engine reports a don't-care element back as declared: every
  view of the event (`GET /api/machines/:id`, `GET /api/machines/json/:name`,
  the sequence and event routes) shows `{"value": -1}`, with no `threshold`
  and no `comparatorType` filled in from the machine's `matchAlgorithm`.
- **The match contract.** Don't cares are handled in the match step of the
  Reality Engine's machine step. For each cell of a critical event being
  matched against the presented input region:
  1. If the element is the don't-care symbol, the cell matches, whatever value
     is presented. This is decided before any comparator is chosen: the
     element's comparator, the machine's `matchAlgorithm` and a runtime
     match-algorithm override all do not apply to it.
  2. Otherwise the cell is matched by its comparator, as before.

  The event matches when every cell matches (per element ANDed,
  `MACHINE_CONCEPT.md` §1). An event whose every cell is `-1` matches every
  step. The graded match score stays outside the contract ("Comparators").
- **Disjointness is unchanged.** "CESs are disjoint" is about roles and
  next-active lists, not patterns, so a don't care never makes two CESs
  overlap in its sense.

The acceptance rules, the comparators and the machine's recognized language are
`MACHINE_CONCEPT.md` §1.

### Signals

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| POST | `/api/signals` | ✓ | ✓ | ✓ |

### Machines Proxy

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/machines` | ✓ | ✓ | ✓ |
| POST | `/api/machines/:id/mutation` | ✓ | ✓ | ✓ |

### Integrations

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/integrations/status` | ✓ | ✓ | ✓ |
| POST | `/api/integrations/completions` | ✓ | ✓ | ✓ |
| GET | `/api/integrations/ollama/status` | ✓ | ✓ | ✓ |
| POST | `/api/integrations/ollama/dispatch` | ✓ | ✓ | ✓ |
| GET | `/api/integrations/openai/status` | ✓ | ✓ | ✓ |
| POST | `/api/integrations/openai/dispatch` | ✓ | ✓ | ✓ |
| GET | `/api/integrations/acp/status` | ✓ | ✓ | ✓ |
| POST | `/api/integrations/acp/dispatch` | ✓ | ✓ | ✓ |
| GET | `/api/integrations/healthkit/status` | ✓ | ✓ | ✓ |
| POST | `/api/integrations/healthkit/ingest` | ✓ | ✓ | ✓ |
| GET | `/api/integrations/carekit/status` | ✓ | ✓ | ✓ |
| POST | `/api/integrations/carekit/ingest` | ✓ | ✓ | ✓ |
| GET | `/api/integrations/localai/status` | ✓ | ✓ | ✓ |
| GET | `/api/integrations/localai/catalog` | ✓ | ✓ | ✓ |
| POST | `/api/integrations/localai/bootstrap` | ✓ | ✓ | ✓ |
| POST | `/api/integrations/localai/invoke` | ✓ | ✓ | ✓ |
| GET | `/api/integrations/localai/ledger` | ✓ | ✓ | ✓ |
| GET | `/.well-known/agent-card.json` | 501 (K2) | 501 (K2) | 501 (K2) |
| POST | `/a2a` | 501 (K2) | 501 (K2) | 501 (K2) |
| GET | `/api/integrations/a2a/status` | 501 (K2) | 501 (K2) | 501 (K2) |
| GET | `/api/integrations/a2a/asks` | 501 (K2) | 501 (K2) | 501 (K2) |
| POST | `/api/integrations/a2a/asks/:id` | 501 (K2) | 501 (K2) | 501 (K2) |

*Note on K2 (`re-a2a-v0.1`):** until a PE implements Phase 3 (`K4–K11`), each of the five K2 routes answers `501` with `participation: "unsupported"` rather than a success-shaped stub (`docs/A2A_FRAMEWORK_SPEC.md` § 9).*

#### A2A Framework Surface (K2, `re-a2a-v0.1`)

Frozen per `docs/A2A_FRAMEWORK_SPEC.md` `re-a2a-v0.1` (`CI#841`, `#928` folded into K7/K8):

- **`GET /.well-known/agent-card.json`**: serves the engine instance's per-instance A2A v1.0.1 Agent Card (`name`, `url`, `version`, `defaultInputModes`, `defaultOutputModes`, `skills[]`, `capabilities.extensions[]` declaring `https://github.com/jateeter/RealityEngine_CI/blob/re-a2a-v0.1/docs/A2A_FRAMEWORK_SPEC.md` with `required: true`, and `metadata: { instanceUuid, reA2aVersion: "re-a2a-v0.1", a2aVersion: "1.0.1", acsVersion: "0.1.5" }`).
- **`POST /a2a`**: A2A v1.0.1 JSON-RPC 2.0 ingress endpoint (`A2A-Version: 1.0`, `A2A-Extensions` required under lane mTLS for suite entities / TLS + declared auth scheme for external parties). Runs `steps/userMessage` (reply) or `steps/agentTrigger` (unsolicited `a2a_inbound`), verifies extension/generation/pins/principal/echo, executes K7 commit gate (`steps/memoryStore`), and writes to PE ingress in-process.
- **`GET /api/integrations/a2a/status`** *(compared 5-of-5; owner ruling #1226, 2026-12-29)*: one JSON object, keys in lexicographic order at every level, no whitespace:
  - `a2aVersion`, `acsVersion`, `reA2aVersion`, `enabled`, `instanceUuid`, `openSessions`, `participation` (standard states: `active`, `not-active`, `not-configured`, `unsupported`, `unavailable`), `policyDigest` (with no policy loaded, the A2A_FRAMEWORK_SPEC § 7.2 default's digest `f01637e5…d348`);
  - `policyError`: present **only** when a configured policy failed to load, its reason as a string; never `null`;
  - `directory`: `{ agentCount, agents, path }`. `agents` and `agbom.directoryAgents` list the directory's agent ids in ascending order;
  - `agbom`: `{ a2aVersion, acsVersion, boundaryTlsProfile, directoryAgents, mcpWrapped, policyDigest, reA2aVersion, tlsProfile }`. `tlsProfile` is the negotiated protocol (`TLSv1.3`); `boundaryTlsProfile` is the transport profile id (`re-transport-2026.11`). Both are kept because Manager reads `tlsProfile`;
  - `telemetry`: `{ commitsAllowed, commitsDenied, decisionsAllow, decisionsAsk, decisionsDeny, dispatchesDelivered, dispatchesFailed, dispatchesParked, dispatchesTotal, ingressCommitted, ingressTotal, mcpCallsTotal }`, integers counting since boot. Each counter is defined independently of any engine's code paths:
    - `decisionsAllow` / `decisionsAsk` / `decisionsDeny`: one per policy evaluation at any hook (egress, ingress, commit gate, MCP), by its disposition. `defer` and `modify` count in none of the three.
    - `commitsAllowed` / `commitsDenied`: one per `steps/memoryStore` commit-gate evaluation on ingress, `allow` versus any other disposition. `ingressCommitted` counts the same event as `commitsAllowed`.
    - `ingressTotal`: one per `/a2a` `message/send` that passes request validation and reaches its ingress hook evaluation. A request refused earlier (participation, missing extension, frame or token checks) is not counted.
    - `dispatchesTotal`: one per call of the egress dispatch operation, a request refused at validation included. Each call also counts in exactly one of `dispatchesDelivered`, `dispatchesParked` or `dispatchesFailed`, by the `status` it returns: `delivered`; `parked` or `pending` (held by `ask`); anything else. So `dispatchesTotal = dispatchesDelivered + dispatchesParked + dispatchesFailed`.
    - `mcpCallsTotal`: one per MCP tool call the PE wraps.

  The field set is the union of what the voters emitted before the ruling: cpp and lsp had the commit and decision counters, and scala, rust and go had the dispatch and ingress ones. The parity rule (`e2e/lib/parity-surface.ts`) allows only `instanceUuid` to differ.
- **`GET /api/integrations/status`** *(byte-compared; owner ruling #1226)*: the summary of the loaded `INTEGRATIONS_CONFIG`, keys lexicographic:
  - `acp`, `carekit`, `healthkit`, `ollama`, `openai`: each integration's configuration summary, as C++ serves it, with no probe results. Members a runtime's own `/api/integrations/<kind>/status` adds (reachability, model lists, `contract`, `scope` and so on) stay on that route;
  - `completionEndpoint`, `error`, `loaded`, `path`;
  - `integrationCount`: the number of entries in `integrations`;
  - `integrations`: `[{ enabled, id, kind }]`, one per configured integration, in file order (`enabled` defaults to `false`);
  - `sourceMappingCount`: the number of entries in `sourceMappings`;
  - `sourceMappings`: `[{ id, region, sensorId, sensorIdTemplate, ttlMs }]`, ascending by `id`. `sensorId` and `sensorIdTemplate` default to `""`; `region` and `ttlMs` default to `null`.

  Before the ruling, cpp, rust and go served exactly this. lsp echoed the full integration and mapping objects. Scala listed mapping ids as `integrations`, and neither had `sourceMappingCount`.
- **`GET /api/integrations/a2a/asks`**: `{ asks: [{ askId, dispatchId, sessionId, hook, reason, requestHash, policyDigest, preparer, createdAt, status }] }` — lists dispatches currently held by K7 `ask` disposition (read by Manager K14 without hosting any ACS orchestrator/endpoint in Manager).
- **`POST /api/integrations/a2a/asks/:id`**: operator resolution body `{ "decision": "approve" | "deny", "approver": "<principal>", "reason"?: "<string>" }`. Enforces distinct authenticated approver (`approver != preparer`; self-approval refused `403`).
- **Incremental deprecation (`release-v0.0.3`, Q4):** `/api/integrations/acp/status`, `/api/integrations/acp/dispatch`, external `/api/integrations/completions`, and `ACP_*` / `OPENCLAW_GATEWAY_URL` stay served during the transition and are removed when `release-v0.0.3` is achieved in favor of `RE_A2A_*`.

#### The OpenAI route's provider is the local LLM *(owner ruling, 2026-11-01)*

`GET /api/integrations/openai/status` and `POST /api/integrations/openai/dispatch`
speak the OpenAI Responses API, to the engine's **local** LLM, never to OpenAI by
default. Each engine is attached to its own LLM in localAIStack. Today that is
the native Ollama every engine shares.

- **Default base URL `http://localhost:11434/v1`**: localAIStack's Ollama, which
  serves the OpenAI-compatible `/v1/responses` and `/v1/models`. **Default model:**
  the universe model, `nemotron-3-nano:4b-mlx`.
- **The overrides are unchanged:** `OPENAI_BASE_URL` and `OPENAI_MODEL`, and the
  `openai` integration's `baseUrl` and `model` in `INTEGRATIONS_CONFIG`.
  `config/integrations.example.json` names the same local endpoint.
- **The API key is optional.** With `OPENAI_API_KEY` set, it is sent as
  `Authorization: Bearer <key>`. Its absence is not an error: dispatch proceeds,
  and status asks `{baseUrl}/models` either way. The local LLM ignores the key.
- **No engine, test or gate sends a request to a cloud provider by default.** A
  deployment that wants one names it explicitly.

Before this ruling, every engine defaulted to `https://api.openai.com/v1` with
model `gpt-5`, and refused both routes without a key.

**Structured output follows the Ollama route's rule** (owner ruling, 2026-11-01;
`docs/OLLAMA_INTEGRATION.md`, "Structured output"). The universe model cannot take
a schema: Ollama's MLX runner answers `json_schema` with `structured output is
unavailable`. So for a model whose family (the tag before `:`) is in the
no-structured-output list (`nemotron-3-nano`), the dispatch sends **no
`text.format`** and appends the completion-contract prompt to `instructions`. That
prompt is the same text, byte for byte, that the Ollama route appends to its
system prompt. A request's own `text` object, or an explicit `responseFormatMode`,
still wins. Every other model keeps the strict `json_schema` built from the
mapping.

#### localAI invoke contract *(settled 2026-09-23, 3-of-3)*

Settled under `docs/INTEGRATION_ROADMAP.md` §6 Q7 (with Q1), and closes
RealityEngine_CI#445. Before this, each runtime kept its own hand-written allow-list:
- C++: 9 operations, exact match.
- LSP: 8, prefix match, and `/` allowed.
- Scala: OpenAI-shaped paths, most of which localAIStack does not serve, and it
  read only `path`.

The catalogs had three different shapes, and a refused call answered 403 on C++
and 200 on LSP.

**The allow-list is a policy, and it lives in one place:** `allowedOperations` on
the `localai` integration in `config/integrations.example.json`, which
`startUniverse.sh` materialises into the `INTEGRATIONS_CONFIG` every engine
receives. Each entry is `{id, method, path, description}`. The list is **curated**:
localAIStack serves routes the PE must not reach (file ingest, model listing,
the wellness simulator), so it is never derived from localAIStack's OpenAPI.
`scripts/check-localai-operations.py` (regression stage `local-ai`) fails if a
listed operation is no longer served, and prints served routes that are not
listed. A runtime whose config carries no list allows **nothing** (deny by
default), and says so in its catalog.

**LangGraph** is localAIStack's `graph_schema`, `graph_rag` and `graph_agent`
operations of kind `localai` (§6 Q1). There is no separate `langgraph` kind.

**`GET /api/integrations/localai/catalog`** →
`{ success, status, graphSchema, recentGraphQLEvents, invokeEndpoint, allowedEndpoints, allowedEndpointsSource, realityBridge }`:
- `allowedEndpoints` is the configured list, verbatim and in order.
- `allowedEndpointsSource` is the config path it came from, or `null` when there
  was none.
- `graphSchema` and `recentGraphQLEvents` are fetched from localAIStack; `null` if
  it does not answer.

**`POST /api/integrations/localai/invoke`**:
- **Request.** The target is `endpoint`, falling back to `path`, with a leading `/`
  added if missing. The query string is ignored for matching. `method` defaults
  to the method of the allowed operation with that path. The body sent upstream
  is `payload`, falling back to `body`. `correlationId`, `machineName`,
  `sequenceId`, `requestClass` and `resultClass` are carried into the ledger.
- **Allowed** when `(method, path)` exactly matches an allowed operation.
  Otherwise **403**
  `{ success: false, endpoint, method, correlationId, invocationId, error: "localAI endpoint is not allowed" }`,
  and the refusal is recorded in the ledger.
- **No target** → **400** `{ success: false, error: "localAI invocation requires endpoint or path" }`.
- **Success** → **200** `{ success: true, endpoint, method, correlationId, invocationId, response }`.
- **Provider failure** → **502**
  `{ success: false, endpoint, method, correlationId, invocationId, error }`.
- Ledger records name the operation by its `id` (`operationId`) whenever the
  route is allowed.

### Dispatch & Triggers

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/dispatch/ledger` | ✓ | ✓ | ✓ |
| GET | `/api/dispatch/records/:id` | ✓ | ✓ | ✓ |
| PATCH | `/api/dispatch/records/:id` | ✓ | ✓ | ✓ |
| POST | `/api/dispatch/records/:id/replay` | ✓ | ✓ | ✓ |
| GET | `/api/triggers/status` | ✓ | ✓ | ✓ |

#### Dispatch surface shapes *(settled 2026-09-23, 3-of-3)*

Settled under `docs/INTEGRATION_ROADMAP.md` §6 Q5. Before this, the routes above
were declared present on all three runtimes, and each answered in its own shape:

| | C++ | LSP | Scala |
|---|---|---|---|
| `/api/dispatch/ledger` keys | `enabled, mode, records` | `count, records, triggers` | `records, total` |
| `/api/triggers/status` | 8 keys | 12 keys, `graphqlUrl`, `ledgerSize` | `enabled, dispatchMode` |
| `GET /api/dispatch/records/:id` | `{record}` | bare record | bare record |
| `PATCH` response / WS event | `{success, record}` / `dispatch.record.updated` | bare record / `dispatch-updated` | bare record / `dispatch-updated` |
| ledger order | oldest first | **newest first** | oldest first |

No runtime is the reference. These shapes are what every voter must emit, verified
N-of-N (`docs/QUORUM_CONTRACT.md`), and the TypeScript PE conforms to them. Where
the runtimes used different names, the name was chosen by what consumers read
(the TS PE, its adapters and `mcp/src/tools.js` read `graphqlEndpoint` and a
`providerReceipt` object), not by which runtime had it.

**`GET /api/triggers/status`**, every key always present:

| Key | Type | Meaning |
|---|---|---|
| `participation` | string | `active` (dispatching), `not-active` (implemented; `TRIGGERS_ENABLED` is off), or `unsupported` (no dispatcher in this runtime). See Participation States. |
| `enabled` | bool | `TRIGGERS_ENABLED` |
| `mode` | string | `TRIGGER_DISPATCH_MODE`, default `dry-run` |
| `graphqlEndpoint` | string | `TRIGGER_GRAPHQL_URL`, default `<localAI base>/graphql` |
| `records` | int | Current dispatch-ledger size |
| `envelopesCreated` | int | |
| `droppedNoGovernance` | int | Merge entry carried no governance |
| `droppedNoDispatch` | int | Catalog loaded; the machine is absent from it or declares no agent/trigger |
| `replaysCreated` | int | Records created by replay (a subset of `envelopesCreated`) |
| `droppedCatalogCold` | int | The machine catalog has **never** loaded, so the drop says nothing about the machine (RealityEngine_LSP#63). Before this, C++ counted these as `droppedNoDispatch`: "this machine has no binding", the opposite of the truth. |
| `dispatchErrors` | int | |
| `machineCatalogCold` | bool | `true` until the first successful catalog fetch |
| `machineCatalogRefreshedAt` | int | Epoch ms of the last successful fetch; `0` = never |
| `machineCatalogSize` | int | Machines in the catalog |

**Once the catalog copy is removed** (roadmap phase A4, #972), the envelope
builders take their machine fields from a cache filled on demand, and these
keys keep their names with this meaning:
- **The cache** holds one entry per machine that has appeared in a governed
  merge entry, filled by `GET /api/machines/:id` on its RE the first time that
  machine needs one, and never the corpus. An entry is dropped when the
  machine's `mutation` Source presents ("Re-deployment"), or when the machine
  is removed.
- `machineCatalogSize`: entries in the cache.
- `machineCatalogRefreshedAt`: epoch ms of the last fill; `0` = never.
- `machineCatalogCold`: `true` until the first fill.
- `droppedCatalogCold`: governed merge entries dropped because their fill
  failed.
- `droppedNoDispatch`: the fill succeeded and the machine declares no agent or
  trigger.

The ledger's records, their shape and every route above are unchanged (owner,
2026-12-03).

**`GET /api/dispatch/ledger`** → `{ "enabled", "mode", "records": [...] }`. Records are
**oldest first**: the ledger is an append log. It is a diagnostic window, not an
audit trail (§6 Q2): a ring of `TRIGGER_DISPATCH_LEDGER_LIMIT` records, default 256.

**Dispatch record**, every key always present:
`id, envelopeId, correlationId, status, mode, target, machineId, sequenceIds, ragStatusCode, processStatus, attempts, createdAt, updatedAt, providerReceipt, envelope, error, semantics, replayOf, clock`.
`clock` is the PE's clock when it stored the record, `{instance, lamport}`
(RealityEngine_CI#600, "The instance clock"); a replay is a new record with a
clock of its own. Its values are participant facts, left out of comparison.
`ragStatusCode`, `processStatus`, `providerReceipt`, `error` and `replayOf` are `null`
when there is no value, never `""`. Provider details (`provider`, `adapter`,
`externalRunId`, ...) live inside `providerReceipt`, not flattened onto the record.
`replayOf` is the id of the record a replay re-emits, `null` on a primary record.

`semantics` is the record's link to the corpus ABox
(`RealityEngine_Machines/docs/SEMANTIC_AUDIT_CONTRACT.md`, M5):
`{ "machineIri", "sequenceIri", "actionCode" }`. It is always an object, with fields
`null` when there is nothing to link. It was TS-only; the owner extended it to every
runtime. The derivation is the same everywhere, so the values agree byte for byte:

- **base**: the `abox-manifest.json` entry whose `name` is the machine's name,
  with its `iri` cut at `#`. `null` when there's no entry.
- **`machineIri`**: `base + "#machine"`.
- **`sequenceIri`**: `base + "#seq-" + local`. The sequence is governance's
  `sequenceId`, or else the only element of `sequenceIds`, or else there isn't
  one and the field is `null`. `local` is that id with every character outside
  `[A-Za-z0-9_-]` replaced by `_` (`unnamed` if empty).
- **`actionCode`**: governance's `actionCode`.

Every record also increments `semantic_dispatch_records_total`, and, when
joined, `semantic_dispatch_records_iri_joined_total`. C++ and LSP declared both
counters but never incremented them.

**`GET /api/dispatch/records/:id`** → `{ "record": {...} }`; unknown id → 404
`{ "error": "Dispatch record not found" }`.

**`PATCH /api/dispatch/records/:id`** accepts `status` (including ruled A2A frame states `parked` and `unparked` alongside `recorded`, `delivering`, `delivered`, `failed`), `error`, `clearError`,
`attempts` or `incrementAttempts`, `providerReceipt` (merged onto the existing one),
and `provider` / `adapter` / `externalRunId` (folded into `providerReceipt`). Other
fields are ignored, so the envelope cannot be rewritten. Response
`{ "success": true, "record": {...} }`. It broadcasts
`{ "type": "dispatch.record.updated", "dispatchId", "status", "target", "attempts", "timestamp" }`.

**Scala** answers `participation: "unsupported"` until it has a dispatcher. RealityEngine_Scala#149 gave it one, and it now takes part fully.

#### Dispatch replay *(settled 2026-09-23, 3-of-3)*

Settled under `docs/INTEGRATION_ROADMAP.md` §6 Q6, which reinstates what #100
removed. Before this, no native runtime served a replay route. The MCP
`trigger.replay` tool pointed at `/api/triggers/replay/:dispatchId`, which only
the TypeScript PE served, and it was pulled from the gateway. LSP had
`replay-dispatch-record` implemented, but no route called it.

**`POST /api/dispatch/records/:id/replay`**, body `{ "freshIds"?: bool }` (optional):

- It creates a **new** record that re-emits the original's envelope:
  - a new `id`;
  - `mode: "replay"` and `replayOf: <original id>`;
  - `status: "recorded"`, `attempts: 0`, `providerReceipt: null`, `error: null`;
  - `target`, `machineId`, `sequenceIds`, `ragStatusCode`, `processStatus` and
    `semantics` copied from the original.
- The same envelope and correlation ids, so subscribers see the original causal
  chain. With `freshIds: true`, both are re-minted, and so are the envelope's own
  `envelopeId`, `correlationId` and `emittedAtMs`.
- It calls no provider and touches no PE or RE state.
- It counts toward `envelopesCreated` and `replaysCreated`, and broadcasts
  `trigger.envelope.created` with `replayOf`.
- Response **200** `{ success: true, record, replayOf, freshIds }`. An unknown id
  is **404** `{ "error": "Dispatch record not found" }`.

The TypeScript PE also keeps `/api/triggers/replay/:dispatchId` as a deprecated
alias for the same handler.

#### Frame starter

*Owner, 2026-12-03; #972.* A PE may start the lifecycle frames of its K-lines. The rules (which PE
starts, what each frame carries, how a frame continues and closes) are
authoritative in `docs/CONTINUATIONS_APPROVAL_CHAIN.md` 1.2.0, "Frames started
by a Perception Engine"; this is the PE's surface.

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| POST | `/api/frames/requests` | ✓ | ✓ | ✓ |
| GET | `/api/frames/started` | ✓ | ✓ | ✓ |

**Controls**, through `PATCH /api/config` beside `isreCapture`, and at boot:

| Control | Values | Boot |
|---|---|---|
| `frameStarter` | `off` (default), `self`, `oracle`, `delegate` | `PE_FRAME_STARTER` |
| `frameOracle` | the oracle's instance id, for a `delegate`; `null` otherwise | `PE_FRAME_ORACLE` |
| `frameSelect` | `[{machine, sequence?}]`, the K-lines framed; `[]` (default) frames none | `PE_FRAME_SELECT` (the same JSON) |

**Which K-lines are framed** (owner, 2026-12-04): none by default. A K-line is
framed when, at its open, its focal machine is in `frameSelect` and, when the
entry names a `sequence`, its focal sequence is that one. It keeps its frame to
its close whatever `frameSelect` does after.

**A frame is followed to its close.** The role, the oracle and the selection are
taken when a step is queued, so a K-line's frame is decided at its open however
late the starter's queue reaches it. A frame's firings, its `k0` resume and its
close go with the key that opened it, whatever the role or the selection does
after: switching a starter `off` stops new frames only. An `off` starter still
queues steps while it follows open frames or has steps queued. A malformed `frameSelect` is
`400 {"error": "frameSelect requires an array of {machine, sequence?}"}`.

- `self` needs `lifecycle-starter-<instance uuid>.token`, and `oracle` needs
  `lifecycle-starter-shared.token`, both in `$RE_SECRETS_DIR/RealityEngine_CI/`
  (0600). A role whose key is missing is `409 {"error": "frameStarter <role>
  requires its key"}` and changes nothing. A `delegate` holds no key.
- A sandbox replica (`PE_SANDBOX=1`, set by `scripts/sandbox.py`) accepts only
  `off`; anything else is `409 {"error": "a sandbox replica starts no
  frames"}`. The lifecycle refuses a sandbox-lane UUID as well.
- A `delegate` without `frameOracle` is `409 {"error": "a delegate needs
  frameOracle"}`.
- The answer adds `"frameStarter"`, `"frameOracle"` and `"frameSelect"`, the
  values in force.

**The lifecycle's address**: `LIFECYCLE_URL`, else
`$RE_SECRETS_DIR/RealityEngine_CI/lifecycle-starter.url`, read at use.
`startUniverse.sh --assets` starts the asset storage stack after the engines,
so it writes the address there with the keys; `stopUniverse.sh` removes the
address and keeps the keys.

**Lifecycle call timeout** (`RealityEngine_LSP#275`): the starter's HTTP calls
to the lifecycle service use a dedicated **120 s** request timeout (overrideable
via `PE_FRAME_STARTER_TIMEOUT_SECONDS`, positive integer seconds), separate from
each runtime's global outbound HTTP timeout so all five voters wait the same
duration when the lifecycle is under load.

**The shared key**, `re-frame-key/1`: the lower-case hex SHA-256 of these
UTF-8 lines, each followed by `\n`:
1. `re-frame-key/1`
2. the step's `corpus.fingerprint`
3. the K-line's focal machine name
4. its focal sequence id
5. its `open.step`, in decimal
6. its `open.reason` (`departure` under `re-kline/1`)

For a governed firing with no K-line (capture off), lines 3 to 6 are reserved
as the merge entry's `machineName`, its `sequenceIds` sorted and joined by `,`,
the step number, and `firing`; no starter opens such a frame yet, so a starter
needs K-line capture on. The key is equal on every voter for the same K-line, so
it is what arbitration and verification compare.

Every frame request and concurrence also carries the K-line's `id`
(`<instance>:<lamport>`) and the originating instance UUID: a machine's actions
are scoped to its instance, and these trace any frame to the instance that
originated it.

**What a starter does at each step**, from the step's `klines` delta and its
merge entries, off the push path and in step order:
- it opens a frame per opened K-line (`POST /klines/frames`, with the key, the
  K-line and the step's `corpus`); a K-line that continues another is opened
  with its `continues`, so the lifecycle links the two frames;
- on a governed firing it records the merge entry
  (`POST /klines/frames/:id/firings`), and at the frame's first firing resumes
  `k0`;
- it closes the frame at the K-line's close (`POST /klines/frames/:id/close`).

A `delegate` sends its `opened` and `firing` events to its oracle instead.

**`POST /api/frames/requests`** (served by an `oracle`), on lane mTLS from a
delegate resolved through the instance registry:

```json
{ "key": "<re-frame-key/1 hex>", "kline": "<id>", "instance": "<uuid>",
  "machine": "<focal machine>" | null, "sequence": "<focal sequence>" | null,
  "step": k, "event": "opened" | "firing" }
```

A delegate sends only its selected K-lines: `opened` with the K-line's machine
and sequence, and `firing` for a K-line it sent as `opened`. It answers
`{"success": true, "frame": "<frame id>" | null, "verdict":
"concurrence" | "divergence" | "pending" | "untracked"}`. An `opened` K-line
outside the oracle's own `frameSelect` is `untracked`, answered at once and
never held. An `opened` request whose key the
oracle has opened is recorded with the lifecycle
(`POST /frames/:id/concurrences`), which gives the verdict. A key the oracle has
not opened yet is `pending`, settled when its own step opens it. A `firing` is
`pending`: the oracle's own firing governs. A PE that is not an oracle answers
`409`. The lifecycle refuses a sandbox-lane UUID.

**`GET /api/frames/started`**: `{"role", "oracle", "select", "started", "resumed",
"closed", "concurrences", "divergences", "undelivered", "pending", "errors",
"queued", "open", "last": [ … ]}`, the counts since boot and the last 64 starts,
newest last. `errors` counts the lifecycle calls that did not answer as
specified (each is logged with the lifecycle's answer). `queued` is the steps
waiting or in progress, so a caller waits for `queued` 0 rather than for the
counts to stop moving; `open` is the frames this PE follows now. A delegate whose oracle
does not answer counts the request `undelivered` and starts nothing: it does not
fall back to `self`.

### MQTT Bridge

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/mqtt/status` | ✓ | ✓ | ✓ |
| GET | `/api/mqtt/mappings` | ✓ | ✓ | ✓ |
| PUT | `/api/mqtt/mappings` | ✓ | ✓ | ✓ |
| POST | `/api/mqtt/enable` | ✓ | ✓ | ✓ |
| POST | `/api/mqtt/disable` | ✓ | ✓ | ✓ |

### Streaming

| Protocol | Path | CPP | LSP | Scala |
|----------|------|-----|-----|-------|
| SSE | `/api/events` | ✓ | ✓ | ✓ |
| WebSocket | `/ws` | ✓ | ✓ | ✓ |

### ISRE Composition

The PE half of K-lines (RealityEngine_CI#603): the records, their store and the
controls are specified in "The PE half: ISRE composition", below.

| Method | Path | CPP | LSP | Scala |
|--------|------|-----|-----|-------|
| GET | `/api/isre-composition` | ✓ | ✓ | ✓ |
| GET | `/api/isre-composition/stats` | ✓ | ✓ | ✓ |
| POST | `/api/isre-composition/export` | ✓ | ✓ | ✓ |

---

## K-lines and runtime snapshots

*Specified 2026-10-05 (RealityEngine_CI#287, phase 1); boundaries, operation and
the per-instance K-line store added 2026-10-24 (RealityEngine_CI#603). K-lines are
implemented on the three voters (#603). Snapshots, phase 2 of #287, are implemented
on the three voters as of 2026-11-27 (RealityEngine_CPP#215, RealityEngine_LSP#208,
RealityEngine_Scala#229) and checked by the `snapshots` regression stage; their
routes are in the RE route table. The Qdrant store and the nearest-neighbour
route, phase 3, are implemented on the three voters (RealityEngine_CI#900).*

*Readiness decisions, 2026-11-24 (owner; RealityEngine_CI#603, #287), settled
before any runtime implements this section so the voters do not each guess:*
1. *The corpus fingerprint hashes each machine's **declared** object, without
   anything ingestion assigns ("The snapshot body").*
2. *Each pair carries a third element, **OSRE(m)**: every machine's own
   output before arbitration ("What a K-line is").*
3. *The full clock of RealityEngine_CI#600 lands on the three voters
   **first**; K-line work starts on it ("Identity, clock and parity").*
4. *Active lists are kept for **every retained step** (`historyLimit`), not
   only the start-state ring ("Managing K-lines during operation").*
5. *A K-line is **two streams joined by step**. The RE holds the episode and
   the OSRE side; the PE holds the ISRE composition: which source won each
   cell, of what kind. Neither process takes on the other's knowledge ("The PE
   half: ISRE composition").*

*Order of work: #600's clock on C++, LSP and Scala; then this section on the
three voters, compared 3-of-3; then the followers (RealityEngine_Rust#81,
RealityEngine_GO#17), held to what the voters agree on.*

### What a K-line is

**A K-line is the composition of (a) the active Reality Events of a set of
machines and (b) the ordered list of step pairs `(ISRE_k, OSRE_k)` those machines
went through** (owner definition, 2026-10-05, after Minsky's knowledge-line). It
is what it takes to put a set of machines back into a state they were in, and to
show that they got there.

**This definition governs every history, in every context.** A history is a
K-line, or a view of one. It is not a separate ISRE ring, OSRE ring and
active-event list that happen to share step numbers (see "Histories are
K-lines" below).

```
K-line(M, m..n) = ( active(M, before m),
                    [ (ISRE_k|M, OSRE_k|M)  for k = m .. n ],
                    active(M, after n) )
```

- **`M`, the scope**, is either `"corpus"` (every resident machine) or a list of
  corpus machine names.
- **`m..n`, the span**, is a range of step numbers, `m ≤ n`. It can sit anywhere in
  the steps an engine has taken, not only at the latest ones.
- **The active list is carried at both ends** (owner decision, 2026-10-05):
  - `active(M, before m)` is the state M's machines hold when ISRE_m is presented:
    after step m-1 committed, or after boot or reset when m is the first step.
  - `active(M, after n)` is the state after step n committed.

  The first makes a K-line self-verifying. The second makes it directly
  resumable.
- **Each active entry** is `{machine, sequence, event, justMatched}`:
  - `machine` is the corpus machine name;
  - `sequence` and `event` are the corpus-declared sequence and Reality Event ids;
  - `justMatched` is the event's `wasJustMatched` flag (owner decision,
    2026-10-05).

  Minted machine ids never appear, because they differ per runtime ("The OSRE
  value is the equality indicator across runtimes").
- **A pair** is `{"stepNumber": k, "isre": <entry>, "osre": <entry>, "contributions":
  [<contribution>, …]}`. `<entry>` is the trajectory entry shape (`stepNumber`,
  `length`, `nonZero`).
- **`contributions` is OSRE(m), the third element** (owner, 2026-11-24). ISRE
  and OSRE are the primary pairs, but the composed OSRE cannot say which
  machine asserted a cell, and K-line analysis needs that. Each contribution is
  one machine's own output at step k, **before cell arbitration**, as the
  step's `mergeBatch` carries it:
  `{"machine": "<name>", "region": {"offset", "length"}, "values": [...]}`.
  - It records what each machine asserted, never how the arbiter decided
    (arbiter internals stay out of scope, "Trajectory histories").
  - Only machines in the K-line's scope `M` and its contributors appear, and
    only when they asserted something that step. `values` are the machine's
    folded output (its `outputMergeTransformation`) over its region.
  - Ordered by `(region.offset, machine)`, machine names compared as UTF-8
    bytes.

**Projection.** For a scope narrower than the corpus, each pair is projected onto
M (owner decision, 2026-10-05):
- `ISRE_k|M` keeps only the cells in the union of M's declared input regions.
- `OSRE_k|M` keeps only the cells in the union of M's declared output regions.
- `length` stays the full width of the space, so every index stays absolute.

A corpus-scope K-line is not projected.

**Self-verification.** Re-establish `active(M, before m)`, present ISRE_m … ISRE_n
in order as each step's input space, and every committed OSRE must equal the
recorded OSRE_k|M. The final state must equal `active(M, after n)`. A K-line that
fails this was not produced by this corpus, and saying so is the check's job.

One limit applies to a narrowed scope. An output cell M shares with a machine
outside M is resolved by arbitration over both, so M alone cannot reproduce its
value. Such cells are carried at their resolved value, listed in `sharedCells`,
and excluded from the replay comparison. Every other cell is compared.

### Histories are K-lines

Each history the engines keep is a K-line, or one half of one:

| History | As a K-line |
|---|---|
| Trajectory histories (`/api/engine/isre-history`, `/api/engine/osre-history`, `/api/engine/steps/:n/pair`) | the pair list of the corpus-scope K-line over the retained span. Each route reads one half of each pair; the active lists at the span's ends are what those routes leave out |
| Arbitration retention (`/api/arbitration?step=N`) | records attached to a K-line's pairs by step number. They explain how each OSRE cell was resolved, and are carried beside a K-line, not inside its identity |
| Retention windows | a K-line span. A window is positioned by `m..n`, not by "the latest k", so its anchor can move to any range of steps |
| Snapshots (below) | a K-line plus the context needed to re-establish it |
| The K-line store (below) | the instance's population of closed K-lines, one record per window over the ISRE flow ("Windows"); by default an episode, bounded by the corpus's own events rather than by a caller's span |

A new history surface states its K-line scope and span, and keeps the active
lists if it keeps any pairs.

### Boundaries: where a K-line starts and ends

*Specified 2026-10-24 (owner decisions; RealityEngine_CI#603). Before
this, a K-line's span `m..n` was whatever a caller asked for, and the engines
retained only a sliding window of the latest steps. A sliding window has no
boundaries of its own. This section takes the boundaries from the corpus, so
that a K-line is a quantum the machines themselves define.*

*Generalized 2026-11-29 (owner; RealityEngine_CI#911): **a K-line is bounded by a
temporal window over the interesting flow of ISREs into the dFSAs**, "Windows"
below. A window that opens at a CES's initial event and closes at its final
event, the episode, is the usual case and stays the default. It is not a
requirement: a window may open at any active event and close at any event.
New CESs may evolve toward the alignment, but no theoretic need imposes it.
"Windows" is specified, not yet implemented. Until it lands, the engines
record episodes only, as `re-kline/1`.*

**The boundaries already exist in the transition rule.** All five voters
apply the same rule to every critical event sequence: C++
`RealityEvent::transition`, Lisp `transition-vector`, Scala
`RealityEvent.transition`, Rust `Machine::transition` and Go
`machine.Transition`.

*The rule (owner, 2026-12-20; RealityEngine_CI#1028, MACHINE_CONCEPT §1;
1.6.3).* Each CES is a regular expression, and the Active attribute is a parse
of it. A final event presents at step t exactly when the run of ISREs ending
at t is a word of the expression. Words are the expression's standard
language, matched unanchored: `c*(a+b)*c` has the words c, cc, cac, cbc, caac
and so on, so a lone `c` is a word.

- An **initial** event is always active, so a word may start at any step.
- A **non-initial** event that fails to match is cleared, together with its
  predecessor chain.
- **A matched event keeps nothing.** A non-initial event that matches,
  intermediate or final, is cleared after the step. A final event (with
  `outputEvents`) asserts its outputs on the step it matches, and is active at
  the next only if a matched event passed it Active again.
- **The next Active set** is the initial events plus every follower of every
  matched event. No follower is ignored, the event's own self-loop included:
  `ab+` (`b` lists itself) presents twice on ⟨a,b,b⟩, and `(a+b)+c` once on
  ⟨a,c,c⟩.
- A successor is activated only if it is not already active. The path that
  reaches an event first holds it.
- Every asserted output carries the provenance chain, from the initial event to
  the one that fired.

Measured on the corpus (2026-10-24), every one of the 5,075 sequences has
exactly one initial event and exactly one event without successors. The
longest path from initial to final is 7 events in the full corpus, and 6 in the
regression corpus. **These are measurements of that corpus, not rules**
(owner, 2026-11-27): a CES may have several initial and several final events,
every `isInitial` event is always active, and next-active lists may branch and
cycle within the closed CES.

#### Latched and single-shot outputs *(owner, 2026-12-10 and 2026-12-20; RealityEngine_CI#1028 part 2; 1.6.3)*

A final event presents its output on the step it matches. What the output
cell holds afterwards is a property of the machine's design, and the machine
declares it. It is never inferred from how outputs relate: there is no defined
relationship between a machine's outputs. The RS flip-flop latches because it
is designed to.

- **Declaration.** `latchedOutput` (boolean) on the final critical event, on
  its CES, or on the machine. The nearest declaration wins: event, then CES,
  then machine. Declared nowhere, the output is **single-shot** (`false`).
- **The latch lives in the RE's OSRE.** The RE keeps, for each machine, the
  cells of each output region it has presented into since the last reset:
  its `perceptualMapping.output`, and the bus output region of each bus-bound
  CES. For each cell it keeps its value and whether it is latched.
  - A final event that matches at step `t` presents its output vector into
    its region, and **writes** every cell whose value is not `-1`. A written
    cell takes the presented value. It is latched if the presenting event's
    declaration is `true`; where several of the machine's final events write
    one cell at one step, it is latched if any of them is.
  - At every step, for each region the machine has presented into and does
    **not** present into at this step:
    - a **latched** cell holds its value until a final event writes a
      different value into it. When the region holds a latched cell, the RE
      adds a **hold** entry to the merge batch for that machine and region,
      carrying each latched cell's held value and `-1` in every other cell;
    - an **unlatched** cell goes to `-1`, the don't-care, on the step after
      the one that presented it, unless a final event that writes that cell
      matches at that step, and it stays `-1` until one does. A final event of
      the same machine that writes other cells does not keep it. A `-1` cell
      that no merge-batch entry writes at a step is committed `-1` directly
      into the OSRE.
  - A hold entry is an ordinary merge-batch entry, with `"hold": true`,
    `sequenceIds: []`, `provenance: []` and `klines: []`; a presenting entry
    carries no `hold` key, and carries no `valuesPacked`, because no packing
    encodes `-1`. Only the cell arbiter and the fold read it, and nothing it
    carries is an assertion: it opens, advances and splices no K-line, a
    trigger dispatch skips it (and does not count it in `mergeOps`), a
    snapshot's retained contributions leave it out, and it adds no
    `activeRegions` entry: the machine presented nothing at that step
    (RealityEngine_CI#1108).
  - No output vector in the corpus holds `-1` (2026-12-20), so a presentation
    writes every cell of its region.
- **The fold and the arbiter.** `-1` abstains (1.6.1), in the machine's fold
  and in the cell arbiter alike. A cell whose every contribution abstains is
  written `-1` into the OSRE; it appears in the OSRE entry's `nonZero` with
  that value.
- **The ISRE.** A Reality Engine that steps without a new ISRE from its PE
  reads a `-1` cell of its space as `0`.
- **The PE.** Assembling the next ISRE, the PE reads a `-1` cell of the RE's
  space as abstaining: the cell presents `0` unless a source writes it, and a
  source on it is not folded with it. `-1` never reaches an ISRE (1.6.2).
- **Reset** clears the held cells, as it clears the active lists.
- **Snapshot and restore** *(owner, 2026-12-21; RealityEngine_CI#1108; 1.6.5)*:
  a snapshot keeps the held cells and a restore re-instantiates them, as it
  re-establishes the active lists ("The snapshot body", `heldAfter`). The
  restored engine then commits what the engine it was taken from committed:
  its latched cells hold, and its other presented cells go on being `-1`.
  Before 1.6.5 a restore cleared them, so a restored engine dropped every
  latched value and diverged on the next step.
- **K-lines** *(owner, 2026-12-21; RealityEngine_CI#1134; 1.6.6)*: a K-line
  records the held cells it opened over (`heldBefore`, `re-kline/4`), so a
  restore built from the K-line holds them too and commits its `-1` cells again.
- **The corpus (2026-12-20).** 9 machines declare `latchedOutput: true` (the
  RS flip-flops, the RS ring latch stages and the data-center flip-flops);
  every other output is single-shot. Before 1.6.3 every engine held every
  output, through the PE adopting the RE's space, so every output behaved as
  latched.

#### Windows: what bounds a K-line

*Owner, 2026-11-28 and 2026-11-29 (RealityEngine_CI#911). Decisions of
2026-11-29:*
1. *Interest is the histogram between the resting state and the K-line's
   ISRE/OSRE trajectory.*
2. *The span limit is finite.*
3. *Flow windows are phase 2.*
4. *An open K-line completes before a changed window applies to it.*
5. *Loops do not close a K-line. A K-line's contributions from one CES form a
   regular expression, because every CES is one, so `a(b+c)ac` loops back
   inside the K-line. A K-line extracted from a machine whose CESs are disjoint
   is valid. A machine whose CESs are not disjoint is invalid and is never
   interned ("Machine ingestion").*
6. *A K-line may span machines, as in the RS flip-flop chain, and any
   combination of machines continues its evolution.* Superseded in part on
   2026-12-20 (#1103): the threading is a **splice**, a new K-line that mutates
   no other, and feedback is just another splice ("Splices" below).

**The K-line definition needs no boundary from the CES.** `K-line(M, m..n)`
carries `active(M, before m)` and `active(M, after n)`, so a K-line over any
span replays and resumes ("Self-verification"). Where it starts and ends is a
choice of **window**: a run of steps over which the ISRE flow into a set of
dFSAs is interesting. The CES's initial and final events are the usual edges of
that flow, which is why the episode below is the default window. They are not
its definition.

**Rest.** A sequence is *at rest* when only its initial events are active and no
final event is sustaining. A machine is at rest when all its sequences are. The
**rest reference** `R` is the pair `(ISRE_r|M, OSRE_r|M)` at the step `r` the
window departed from:
- for an episode window, `r = m - 1`, the last step before it opened;
- for a flow window, the step at which the machine last settled (below);
- at boot or reset, with no such step, `R` is the zero pair and `r` is `null`.

**Interest is the histogram between rest and the trajectory.** For each step
`k` of the window, the deviation from rest is two whole numbers:
- `isre(k)`, the number of cells of `ISRE_k|M` that differ from `ISRE_r|M`;
- `osre(k)`, the number of cells of `OSRE_k|M` that differ from `OSRE_r|M`.

Cells are compared exactly, as parity compares values. Neither number depends
on a magnitude threshold, so every runtime computes the same ones. The K-line
records the histogram of each over its window:

```
"interest": { "rest": r | null,
              "isre": [ [d, steps], … ],
              "osre": [ [d, steps], … ] }
```

Each list is ascending by `d` and holds only the `d` that occur. `steps` is the
number of the window's steps with that deviation, so each list's `steps` sum to
`n - m + 1`. A step is **interesting** when `isre(k)` or `osre(k)` is
non-zero. Interest is a property of the ISRE flow into the dFSAs and of what
they answered, never of the clock.

**Openings** (`open.reason`):

| reason | when | path starts at |
|---|---|---|
| `departure` | an initial event matches and activates at least one successor (any initial event, when a sequence has several) | that initial event |
| `entry` | a non-initial event is active before step `k` (in `active(before k)`) and no K-line holds it | that event, held from `k` |
| `continuation` | the K-line holding these events closed `windowed` at `k - 1` | the held events, carried |

- **`entry` closes a gap, not only a rule.** Today the open is a departure only
  (C++ `kline.cpp`, the departure loop), so a path already in flight when
  capture first observes it is never recorded. That happens when capture is
  turned on mid-drive, after a restore (a restore is a reset for capture), and
  in a sandbox replica or a fresh engine booted from a snapshot.
  - An entry K-line opens at step `k`, holding the event, and step `k` is then
    applied to it as to any held K-line.
  - If the event matches, it is the first path entry and the path advances. If
    it fails, the K-line closes `abandoned` at `k` with its `difference`, which
    is a near-miss like any other.
  - Its `activeBefore` is `active(before k)`, the state capture found.
- **A path is held by exactly one K-line.** An entry never opens for an event a
  departure or continuation already holds, and the merge rule (the older holds
  it) applies to entries as to departures.

**Closings** (`outcome`): `completed`, `abandoned`, `subsumed` and
`interrupted` keep their meanings in the table below, with two
generalizations, and there is one new outcome:
- **`completed`** is the first match of **any** final event the K-line holds.
  When several match on one step, the smallest event id closes it, and sustain
  follows that event.
- **`abandoned` and `subsumed`** already close at a non-final event. A K-line
  that ends at an intermediate event is a near-miss, kept with its `difference`.
- **`windowed`**, new: the K-line has spanned `klineMaxSpan` steps and still
  holds events. It closes at `n`, and a `continuation` K-line opens at `n + 1`
  with the same held set and `continues` set to its id. The two are contiguous:
  the continuation's `activeBefore` equals the predecessor's `activeAfter`.

**A K-line's path is a word of its CES's regular expression.** Every CES is a
regular expression over its Reality Events (owner, 2026-11-27), so the
contributions one CES makes to a K-line form a regular expression too. A loop
is repetition inside that expression, and it never closes a K-line.
- **The path:**
  - an episode that completes is a word of the focal CES's language;
  - one that closes otherwise is a prefix of such a word;
  - an `entry`, `windowed` or `continuation` K-line is a factor of one.

  Each consecutive pair of path events is an edge of the CES's next-active
  graph, or two events matched on one step of a fork.
- **Loops stay inside the K-line.** A dwell (an event listing itself), a cycle
  through intermediate events, and a milestone that a matched event passes
  Active again and that matches again are each a further path entry. So is a return to an initial event:
  `a(b+c)ac` reads `a`, then `b` or `c`, then `a` again, then `c`, all one
  K-line.
- **Re-entering an initial event** needs one rule, because an initial event is
  always active, so its activation is refused:
  - A held event whose matched successor list names an initial event holds
    that initial event, though nothing is activated. Holding is K-line
    bookkeeping, not activation.
  - When the held initial event next matches, it advances the K-line that
    holds it. That match opens no departure.
  - An initial event that lists **itself** is still no re-entry ("Paths that
    dwell, fork or merge"). Its own match is the departure rule's to read.
  - When two K-lines hold the same initial event, the merge rule applies: the
    older holds it.
  - **Departure** is therefore restated: an initial event's match opens a
    K-line only when no K-line holds that initial event.
- **A sustain is not a loop.** A completed K-line's final event that keeps
  matching extends `sustain.through`, as before.

**Valid K-lines need disjoint CESs.** As long as the CESs of a machine `M` are
disjoint, they are valid, and the K-lines extracted from them are valid: each
path entry is a role, which belongs to one CES, so each K-line's word is read
in exactly one expression. The Reality Event behind a role may be shared with
another CES; its role there is another path. A machine whose CESs are not disjoint is invalid. It is never
interned, so it does not exist in the operational environment ("Machine
ingestion", "CESs are disjoint").

**The span limit.** `klineMaxSpan` (engine scope) is finite: a whole number in
`[1, 65536]`, default `256`. A loop can repeat for as long as the flow drives
it, so the span limit, not the CES, gives such a window its end (`windowed`,
then `continuation`). It also bounds a flow window whose input never settles,
such as a persisting sensor value. `L` in the ring's
`W = L × (klineFeedbackHops + 1)` is `klineMaxSpan`, the longest any window can
be. It no longer depends on the corpus's longest path, which a loop leaves
unbounded.

**A window changed at runtime does not cut an open K-line.** `klineMaxSpan`,
`klineQuietSteps` and `klineFlowCapture` apply to K-lines that open after the
change. An open K-line completes under the window it opened with, and its
record carries those values as `window`. The open-table checkpoint carries them
too, so a K-line closed `interrupted/shutdown` at boot reports the window it
had.

**Splices: how K-lines thread across CESs** *(owner, 2026-12-20; #1103)*.
A K-line's evolution doesn't stop at its CES. When one CES's output is read by
another CES, as RS1's output is read by RS2 in an RS flip-flop chain, the flow
continues there. Threading a K-line from CES_i to CES_j **splices** the two
K-lines together:
- **The splice makes a new K-line from the composition.** It mutates no other
  K-line: K_i and K_j run, close and are recorded exactly as they would be
  alone.
- **It happens only when the element lands on an Active event.** CES_i
  produced an element into the OSRE, and the OSRE → ISRE fold placed it where
  an **Active** event of CES_j reads it. Overlapping regions alone are not a
  splice.
- **Feedback is just another splice.** RS2's output returning to RS1 splices
  RS2's K-line into RS1's. RS1's K-line runs on; nothing closes on the loop.
- **A splice may stay in one machine.** CES_i and CES_j may be two CESs of the
  same machine, or of two machines in the same domain or in different domains.
  The splice point names that change. The same CES feeding itself is the one
  exception: that is self-feed, a star inside the K-line, below.
- **The rule, at step `k`.** A K-line `K_i` on `(A, s_i)` that asserted at
  `k - 1` (reading 4) splices into a K-line `K_j` on `(B, s_j)`, with
  `(B, s_j) ≠ (A, s_i)`, when for some cell `c` of `K_i`'s operation in step
  `k - 1`'s `mergeBatch`, with value `v ≠ -1`, all of these hold:
  - an event `e` of `s_j` is Active at `k`: `K_j` holds `e` at the start of `k`,
    or `e` is the initial event a departure `K_j` opens on at `k`;
  - `e` reads `c`: `c` lies in `B`'s input region and `e`'s element there is not
    `-1` (don't care);
  - the fold placed it: `ISRE_k[c] = v`.
- **One splice per pair.** A pair `(K_i, K_j)` splices once, at the first step
  that qualifies. Its `cells` are that step's qualifying `[c, v]` pairs.
- **The splice record** is a `re-kline/3` (from 1.6.6, `re-kline/4`) record with `kind: "splice"`, written
  right after `K_j`'s close record, whatever `K_j`'s outcome, `interrupted`
  included. Several are ordered by `(splice.step, splice.from.kline)`. Its
  fields:
  - `id` is ticked as any record's; `focal` is `K_j`'s focal;
  - `open` is `K_i`'s open stamp, with `reason: "splice"`;
  - `close` and `outcome` are `K_j`'s;
  - `path` is `K_i`'s entries with `step ≤ k - 1`, then `K_j`'s with
    `step ≥ k`, one entry per matched event per step, unfolded (no `repeat`);
  - `splice` is the splice point: `{step, cells, change, from, into}`.
    - `from` and `into` are each `{kline, machine, sequence, domain}`. `domain`
      is the machine's `metadata.domain`, `null` when it declares none.
    - `change` is `sequence` (another CES of the same machine), `machine`
      (another machine with the same `domain`) or `domain`.
- **Base K-lines only.** A splice record is never itself a `K_i` or a `K_j`. A
  thread across more CESs is read by following `from.kline` and `into.kline`.
- **Pending splices are checkpointed.** A splice found while `K_j` is open is
  kept with `K_j`, its `K_i` open stamp and path prefix included, so a `K_j`
  interrupted by a shutdown still writes it.
- **Retired** (`re-kline/2`'s chain model, #913): `chain`, `fedBy`, the
  `fed-back` close, the `feedback` opening, and `GET /api/klines?chain=`.
- **Self-feed is regular repetition, compressed** (owner, 2026-11-29). A
  machine whose output overlaps its own input feeds itself on every step it
  asserts. Seen from the K-line, `abc` and `ab*c` can't be told apart: the
  persisting output presents `b` again, and nothing in the pair says whether
  `b` happened once or the self-feed repeated it. So self-feed is a Kleene star
  inside the member:
  - it **never splices**: the same CES feeding itself is no splice;
  - it **is a loop**, read like a dwell: the member stays open, and the path
    stays a word of its CES's expression;
  - the K-line **records it compressed** ("Runs" below), so a `b` held for any
    number of steps costs one entry.

  Today's corpus has one such machine.
- **A sustaining K-line still asserts**, so it may splice on a later step. It
  splices into a given `K_j` once. *Since 1.6.3 an output persists only when it
  is latched ("Latched and single-shot outputs"): a single-shot output's cell
  goes to `-1` the step after it is presented, so only a latched output keeps
  asserting through a sustain.*
- **Precedence at one step:** `completed`, then `abandoned` or `subsumed`, then
  `windowed`. The first that applies closes the K-line.

**Runs: how a K-line represents `b*`.** A self-feed, a dwell, and a milestone
that a matched event passes Active again and that matches again each repeat
one step of the path. The
record folds the repetition into a **run** rather than writing it out:
- **Rule.** Step `k` folds into the entry for step `k − 1` when, apart from the
  step number, it is identical to it: the same path events, matched in the same
  order, and the same pair (`ISRE_k|M`, `OSRE_k|M` and the contributions),
  compared exactly. A path entry and its pair fold together or not at all.
- **Representation.** The entry gains `"repeat": r`, the number of further
  identical steps it stands for (`0` when there are none). An entry at step `k`
  with `repeat: r` covers steps `k` to `k + r`. It is `b` followed by `r` more
  `b`, a word of `b*`.
- **Lossless.** The count is kept, so the record still replays and resumes step
  by step, and `close.step − open.step` is still the number of steps covered.
  The interest histogram already counts steps, so it is unchanged.
- **Canonical.** The folded form is the only form. Every engine folds the same
  steps, so parity compares runs as recorded. A `re-kline/1` record, which has
  no runs, is folded by the same rule before it is compared.
- **Span.** `klineMaxSpan` counts steps, not entries: a run does not extend a
  window.
- **The count bounds the star** (owner, 2026-11-29). Keeping the count is right,
  but it puts an upper bound on `b*`. A run lies inside one window, so `repeat`
  is at most `klineMaxSpan − 1`, and the star a K-line records is
  `b{1,klineMaxSpan}`, not unbounded `b*`. At the default of 256 that bound is
  small, and it stays small while the span limit is kept low.
  - A longer repetition is not lost: the K-line closes `windowed`, and its
    `continuation` opens with the run's remaining steps as its first entry. The
    star is read across the continuation chain (`continues`), one window at a
    time.
  - Raising `klineMaxSpan` (up to 65536) raises the bound for K-lines opened
    after the change, at the cost of the ring's `W` growing with it.
  - So no single record proves a word of unbounded `b*`. That needs the
    continuation chain, and a reader that joins runs across `continues`.
- **Scope and splices read the flow in two directions.** Contributors
  (backward, up to `klineFeedbackHops`) still fix each K-line's scope `M` and
  projection. Splices are forward: where the flow went, and only where it
  landed on an Active event.
- **Measured** on 2026-11-29 over the 1,571 machines of the Machines corpus and
  localAI's:
  - 1,434 feed edges, with 908 machines fed by another;
  - 23 cross-machine feedback cycles, involving 214 machines;
  - one self-feeding machine.

  The corpus RS machines do not feed each other: RS Flip Flop and RS2 both
  read `[3910:3912]` and write separate outputs. The RS splice check therefore
  uses a wired fixture.

**Flow windows** (`kind: "flow"`), phase 2. An episode window follows one
sequence's path. A flow window follows one **machine**'s input and answer:
- **Rest reference:** the pair at the step the machine last **settled**. That
  is the zero pair at boot or reset, then the pair at each `quiescent` close.
- **Open** at the first step that is interesting against that reference: a
  deviation in `ISRE_k|M` or `OSRE_k|M`, or a sequence leaving rest. Its focal
  is `{machine, sequence: null}`.
- **Close `quiescent`** at the `klineQuietSteps`-th consecutive step (engine
  scope, default 3, in `[1, 1024]`) whose pair equals the previous step's, with
  the machine at rest. The machine has then settled, and that pair is the next
  window's rest reference. The quiet tail is part of the window.
- **Span:** bounded by `klineMaxSpan` (`windowed`, then `continuation`).
- **Path:** every event match of any of the machine's sequences, in
  `(step, sequence, event)` order. It spans the machine's disjoint CESs, so
  it is the interleaving of their words, not a word of one.
- **`episodes`** lists the ids of the episode K-lines that opened inside it. It
  is the edge set joining the two populations.
- **Why:** it captures flow that no event matched, such as an ISRE that moves
  through a machine's region and never satisfies an initial event. Its
  histogram is non-zero, but there is no episode to carry it.
- **Capture:** `klineFlowCapture` (engine scope, default `false`). It lands
  after phase 1, compared 3-of-3 the same way.

**The corpus may evolve toward alignment.** The evidence that a new CES would
bracket a flow is the windows the CES does not bracket today:
- `entry` and `continuation` openings;
- `windowed` and `quiescent` closings;
- flow windows that contain no episode;
- splices that recur across the same CESs, which a machine combining them
  could bracket.

Their interest histograms show how far each such flow moved from rest.
`GET /api/klines/stats` counts them (`byOpenReason`, `byOutcome`, `byKind`).
The machine factory may read them to propose a CES whose initial and final
events bracket a recurring flow. Nothing requires one: an unaligned window is a
valid K-line.

**Determinism.** Every window rule, the histogram included, is a function of
the corpus, the ISRE flow and the engine controls only. Engines given the same
stimulus and controls open and close the same windows with the same
histograms, so windows join the parity comparison ("Identity, clock and
parity").

**Order of work.**
1. **Schemas:** RealityEngine_Machines adds `re-kline/2` and `re-kline-bundle/2`
   beside the `/1` schemas, which stay for the archive.
2. **Phase 1 on the three voters**, compared 3-of-3 in `kline-boundaries`:
   - the interest histogram;
   - `entry`, `windowed` and `continuation`;
   - re-entry into an initial event;
   - the generalized `completed`;
   - `klineMaxSpan`, applied at open;
   - chains: join, `fed-back` and `feedback` (superseded by splices, #1103).

   The stage adds eight checks:
   - a wired RS1 → RS2 fixture splices RS1's K-line into RS2's (#1103; was:
     forms one chain);
   - RS2's output returning to RS1 splices RS2's K-line into RS1's, which runs
     on and completes (was: closes `fed-back` and opens a `feedback` K-line);
   - capture turned on mid-drive opens `entry` K-lines for the paths in flight;
   - a restore followed by a drive does the same;
   - a looping path (a dwell, and a return to an initial event, as in
     `a(b+c)ac`) stays one K-line, and every completed path is a word of its
     CES;
   - a self-feeding machine held over several steps stays one member, closes
     no splice, and records the repetition as one run with its
     `repeat` count;
   - a path longer than a small `klineMaxSpan` closes `windowed`, and its
     continuation is contiguous;
   - a `klineMaxSpan` changed mid-drive leaves the open K-lines' `window`
     unchanged.
3. **Phase 1 on the followers** (Rust, Go), held to what the voters agree on.
4. **Phase 2, flow windows**, in the same order.

The config table gains each control in the change that lands it on the voters.

#### Readings that pin the rules *(2026-11-29)*

*Written so that five engines compute the same K-lines
(`docs/KLINE_UNIFORMITY_ROADMAP.md`, W0). Each one is an implementation
reading of the owner's rules above. The owner may overrule any of them.*

1. **The interest projection.** In "Interest", `ISRE_k|M` is the focal
   machine's input region and `OSRE_k|M` its output region. The histogram is
   built step by step while the K-line is open, before its scope is resolved
   at close, so it depends neither on contributor resolution nor on the ring
   surviving a shutdown. A flow K-line (phase 2) uses its machine's regions.
2. **The rest reference.** For an episode window, `r = open.step - 1` when
   that step was committed since the last boot, reset or capture start.
   Otherwise `r` is `null` and `R` is the zero pair: there is no recorded
   step to depart from. The same rule gives a continuation its `r`, the
   predecessor's close step.
3. **Continuations open at the start of step `n + 1`**,
   before that step's entries and advances, holding the carried events. Step
   `n + 1` is then applied to them as to any held K-line. Its first match is
   their first path entry, and a failure closes them `abandoned` at `n + 1`.
4. **Feed.** Machine `A` feeds machine `B` at step `k` when an operation of `A`
   in step `k - 1`'s `mergeBatch` has a region that overlaps `B`'s input
   region. The feeding member is the K-line that asserted for `(A, sequence)`
   at `k - 1`, for a sequence that operation names (a milestone, a
   completion, or a sustain). It is the relation contributors read at hop 1.
5. **Entry after release.** A K-line that completes releases its other held
   events. They stay active with no holder, so each opens an `entry` at the
   next step, by the rule as written. No engine treats this as a special case.
6. **Order of event ids.** "The smallest event id" is byte order of the UTF-8
   id, as record order is everywhere else.
7. **Runs fold whole steps.** Step `k` folds into the run that ends at
   `k - 1` when its path entries (`event`, `milestone` and `outputs`, in
   order) and its pair (`isre`, `osre` and `contributions`) equal that run's.
   Every path entry of the step takes the same `repeat`. An open K-line
   matches at least one held event on every step it covers, except the step
   an `abandoned` or `subsumed` K-line closes at, whose path group is empty.
   An empty group never folds into a non-empty one.
8. **The ring is sparse.** `W` is `klineMaxSpan × (klineFeedbackHops + 1)`,
   1,024 steps by default. An engine keeps each ring step's ISRE and OSRE as
   their non-zero cells. Dense, the corpus's 16,944 cells would take about
   270 MB per engine. The records are unchanged.
9. **Retired: `fedBy`** (#1103). Splice records name the flow instead.
10. **A continuation is the same K-line** carried on: `continues` names its
    predecessor, and it never splices from it (the same CES).
11. **Retired: joining a chain** (#1103). See "Splices".
12. **K-lines that open on one step of one sequence** are taken in
    processing order (continuations, then entries, then
    departures), and within each by the smallest event id they hold. That is
    their record order, and the order their open boundaries tick.
13. **An export that spans the format change stops at it.** A bundle carries one
    record format. An export whose range holds `re-kline/1` and `re-kline/2`
    records returns the `/1` records as `re-kline-bundle/1`, and the next
    export, from where that one ended, returns the `/2` records as
    `re-kline-bundle/2`. The same holds at `/2` → `/3` and `/3` → `/4`: `/3`
    records are exported as `re-kline-bundle/3`, `/4` records as
    `re-kline-bundle/4`.

#### Readings for flow windows (phase 2) *(2026-11-29)*

*Implementation readings of "Flow windows" above, numbered after the phase 1
readings. The owner may overrule any of them.*

14. **A machine at rest.** A machine is at rest after step `k` when every event
    of it active after `k` is an initial event and no event without successors
    matched at `k`. This reads the engine's state, not the episode tracker's
    sustain records, so it holds whatever `klineCapture` recorded before.
15. **The settled pair.** A machine's rest pair is the zero pair at boot, reset
    and capture start, and the close step's `(ISRE|M, OSRE|M)` after each
    `quiescent` close. A flow K-line's `interest.rest` is the step its rest
    pair came from, or `null` for the zero pair.
16. **Opening.** While `klineFlowCapture` is on, a machine with no open flow
    K-line opens one at step `k` when `isre(k)` or `osre(k)` against its rest
    pair is non-zero, or the machine is not at rest after `k`.
    - `open.reason` is `departure`, or `continuation` for the K-line that
      carries on a `windowed` flow K-line at `n + 1` (reading 3);
    - `focal.sequence` is `null`; a flow K-line never splices;
    - `window` is `{maxSpan, quietSteps}` as the controls stood at open.
17. **Quiet steps and the close.** A step `k` inside the window is quiet when
    the machine is at rest after `k` and its pair equals step `k - 1`'s,
    compared exactly. The K-line closes `quiescent` at the `quietSteps`-th
    consecutive quiet step; a step that is not quiet resets the count.
    `quiescent` is tested before `windowed`.
18. **The path** holds every event that matched at each step of the window, of
    every sequence of the machine, ordered by `(sequence, event)` within the
    step. Each entry carries `"sequence"` beside `event`; `milestone` and
    `outputs` are as for an episode.
19. **`episodes`** lists the episode K-lines of the same machine whose
    `open.step` lies in the window, in record order.
20. **Record order.** On one step, a machine's flow K-line ticks after the
    boundaries of that machine's episode K-lines. In record order it sorts
    after them: `focal.sequence: null` sorts after every sequence id.
21. **Interruptions and the control.** A reset, a machine's removal and a
    shutdown close an open flow K-line `interrupted`, as for an episode.
    Turning `klineFlowCapture` off stops new flow K-lines; an open one runs to
    its close under the window it opened with (decision 4). The rest of the
    record is an episode's: scope and contributors from the focal machine's
    input, `difference` and `subsumedBy` `null`, `sustain` ended at the close.

#### The episode window (the default)

**The default window is one episode of one sequence: the complete path, from
departure to its end** (owner, 2026-10-24). Its **focal** machine and sequence
are the ones that took the path. The table gives the episode's boundaries;
"Windows" above adds `entry` and `continuation` openings, re-entry into an
initial event, the `windowed` close, splices across CESs, and the interest
histogram.

| boundary | when | at step |
|---|---|---|
| **open** (departure) | the initial event matches and at least one successor is activated | `m` |
| **milestone** | an intermediate event on the path that also declares `outputEvents` matches. Its outputs are recorded on the K-line, and the episode continues | inside `m..n` |
| **close: `completed`** | the path's final event matches **for the first time** | `n` |
| **close: `abandoned`** | the path's active event fails to match before the final event fires | `n`, the step that failed |
| **close: `subsumed`** | the path's next event is already held by an older path in the same sequence, so activation is refused | `n` |
| **close: `interrupted`** | a reset, a removal of the focal machine, or an engine shutdown ends the path | `n`, the last committed step |

- **Start state.** A K-line's start state is `active(M, before m)`: the state
  when ISRE_m is presented. Its end state is `active(M, after n)`. These are
  the K-line definition's two active lists, now at fixed points.
- **Completion closes the K-line, and sustain is a duration on it** (owner
  decision 1). While the final event is Active again and keeps matching after
  `n`, the K-line records `sustain.through`, the last step it matched. Under
  the transition rule a matched final event is Active again only if it is
  initial or a matched event passed it Active (its own self-loop included);
  otherwise the sustain is the completing step alone and ends at `n + 1`
  (1.6.3). A `sustain-end` entry is
  appended when it stops matching. Re-firing during sustain does not open a new
  K-line.
- **One-event sequences** (the initial event is also the final one; 3,181 of
  the 5,075) open and complete on the same step, so `m = n`. Consecutive
  matches are that K-line's sustain. The next K-line opens only after a step
  without a match.
- **Abandoned K-lines are kept** (owner decision 2). They are near-misses, and
  they record what differed: the event that was expected, the element index
  that failed, the value and threshold it was held to, and the ISRE cells that
  the comparison read (`difference`, below). Near
  misses are the initialization context for a sandboxed learning deployment
  (below).
- **Milestones belong to the episode** (owner decision 4). An intermediate
  event that emits output is a milestone, never a boundary. The 24
  intermediate events with `outputEvents` in today's corpus are these.

#### Paths that dwell, fork or merge

*Owner, 2026-11-26.* An event can list more than one successor, and an event
can be reached from more than one predecessor. The corpus has every case: 53
initial events list themselves, 9 non-initial events dwell (list themselves and
a successor, `dc-net-esc-elevated → [dc-net-esc-elevated, dc-net-esc-burst]`), 4
fork into two successors and 4 events have two predecessors (all 8 in
`KleeneStar`). **A departure is one K-line, and a K-line holds a set of events.**

- **Held events.** At open, the K-line holds every successor the initial event
  activated. At each later step, for each event it holds, in event id order:
  - it **matches and is intermediate**: it is cleared, and each successor it
    activates is held from the next step. A dwell re-activates the event
    itself, so it stays held and the path records it again. Each match is a
    `path` entry; entries of one step are in event id order.
  - it **matches and is final**: the K-line closes `completed` at the first such
    match. Its other held events are released, and no K-line holds them;
    sustain follows the final event that completed it.
  - it **fails to match**: it is cleared and released.
- **An initial event that lists itself** changes nothing: it is always active,
  so its activation is refused. It never subsumes a K-line.
- **Close.** A K-line that holds nothing after a step, and did not complete,
  closes at that step:
  - `subsumed` when a successor it activated was refused because another
    K-line already held it, with `subsumedBy` that K-line's id;
  - `abandoned` otherwise, with `difference` taken from its first held event,
    in event id order, that failed at that step.
- **Merge.** Two K-lines that activate the same successor on the same step:
  the **older** holds it, the one with the smaller `open.step`, then the smaller
  id of the event that activated it. The younger counts that successor as
  refused. Who holds an event is K-line bookkeeping, decided the same on every
  runtime, and independent of which activator's provenance chain the engine
  stamps on the event.

#### Scope: the focal machine plus its feedback

**A K-line's scope `M` is its focal machine plus every machine whose output fed
the path through arbitration feedback** (owner decision 3). That feedback is
`ISRE(n) = mergeBatch(ISRESeed(n), arbiter(OSRE(n-1)))`.

- **Contributors.** For each step `k` in `m..n`, every machine whose OSRE(m)
  at `k-1` asserted a cell inside the focal machine's input region is a
  candidate source of that cell. Its K-line, the episode open or sustaining at
  `k-1`, is a **contributor**. The RE resolves this from the contributions
  (OSRE(m)) it records, so it does not depend on `arbitrationRetention`.
  Contributors are followed again, from their own spans, for up to
  `klineFeedbackHops` hops (an engine control, default 3).
  - Whether the fed-back value actually **won** the cell is the PE's fold's
    decision, not the RE's. The PE half records it (`kind: "feedback"`), and an
    analysis that joins the two streams can narrow candidates to the cells
    feedback won. The RE half names candidates; it never claims the fold's
    outcome.
- If the closure would go further, the K-line records `feedbackTruncated: true`.
  A K-line never silently claims a cause set that it cut short.
- `M` is the focal machine plus every contributor's focal machine. Each pair is
  projected onto `M`, as for any K-line. Cells that `M` shares with a machine
  outside `M` are listed in `sharedCells`.
- Each contributor is referenced by K-line id with its hop count, and is not
  copied. The population is a graph of K-lines, and these are its edges.

#### Source kinds, under a versioned taxonomy

**Which kind of source drove each input cell is recorded by the PE, not the
RE** (owner decision 5, placed by the owner on 2026-11-24). Providers act only
on the ISRE composition, in the PE's Source-vs-OSRE fold (`docs/ARBITER_CONTRACT.md`
§1.1, §4.4b). The RE is presented the composed ISRE and knows nothing of its
sources. The vocabulary, its versioning and the per-step record are specified
in "The PE half: ISRE composition" below. The RE's K-line record carries no
`sources`.

#### Identity, clock and parity

- **Each boundary is a Lamport event of its own** (owner, 2026-11-26). Every
  open, milestone, close and `sustain-end` ticks `lamport` once, after the
  step's own commit tick, so no two K-lines share a lamport even when many open
  on one step. Within a step the K-lines are taken in record order,
  `(focal.machine, focal.sequence, open.step)`, and each K-line's boundaries in
  causal order (open, milestones, close, `sustain-end`); a one-event K-line
  therefore opens and completes on two consecutive ticks. `commit` and `step`
  do not move: every boundary of a step carries that step's `commit` and
  `step`. The ticks are reserved and persisted like any other ("Persistence").
- **`id`** is `<instance>:<lamport at open>`. It is unique per instance, and
  stays unique across restarts.
- **Clock.** Every boundary (open, each milestone, close, `sustain-end`) is
  stamped `{instance, lamport, commit, step}`, the instance clock of
  RealityEngine_CI#600. **#600 lands on the three voters before any K-line
  work** (owner, 2026-11-24), so K-lines are built on the full clock from the
  start: `lamport` with the receive rule, `commit` counting committed steps.
- **Causality** belongs to the PE half: the PE records the `RE-Clock` of each
  external write that reached a cell (`causedBy` on a source entry). The RE
  never sees those writes, so its record carries no `causedBy`.
- **The step response carries its clock.** `POST /api/perceive` (and every
  route that commits a step) answers with the committed step's
  `clock: {instance, lamport, commit, step}` in its body, so the PE can key its
  half by the RE's `(instance, commit)`, which never resets, where `step` does.
  `clock` is one of the step's declared keys ("POST /api/push response shape",
  and `ALWAYS` in `scripts/regression-pe-step-contract.py`), declared in the
  change that landed #600 on the three voters.
- **Corpus.** Every K-line carries the corpus fingerprint
  (`sha256/resident-declared-v1`). It is valid only against that corpus.
- **Cross-runtime parity.** The boundaries come from the corpus, so engines
  given the same stimulus must open and close the same K-lines. The comparison
  key is `(focal machine, sequence, open.step, close.step, outcome, path event
  ids)`, plus `scope` and `contributions`. Under `re-kline/2` it adds `kind`,
  `open.reason`, `interest`, `window`, each entry's `repeat`, and `continues`
  and `episodes` resolved to the named K-lines' `(focal, open.step)`, never
  their ids. Under `re-kline/3` a splice record is compared by `focal`,
  `open.step`, `close.step`, `outcome`, its path event ids and steps, and
  `splice` with `from.kline` and `into.kline` resolved the same way. Under
  `re-kline/4` a K-line also adds `heldBefore`. `id`, `instance`, `lamport` and
  `commit` are excluded, as everywhere else. The PE half is compared on its own
  terms (below).

### Managing K-lines during operation

The engine maintains the K-line population **as it steps**. It does not
reconstruct it afterwards.

- **The open table.** Each sequence holds the K-lines of its paths that are in
  flight, at most one per active non-initial event, keyed by the event the path
  currently holds. Each open K-line holds its pairs so far, its milestones, and
  its start state.
- **Active lists for every retained step** (owner, 2026-11-24). The engine
  keeps the active list after each committed step for the last
  `max(historyLimit, W)` steps, as deltas between consecutive steps, beside the
  trajectory pairs. `W = L × (klineFeedbackHops + 1)`, where `L` is the longest
  initial-to-final path in the **resident** corpus, recomputed whenever the
  corpus changes at runtime.
  - The **start-state ring** is the newest `W` of them: what K-line closure
    needs, so a contributor's start state is available when a K-line closes
    even if `historyLimit` is set below `W`.
  - Every retained trajectory pair can therefore start a snapshot: `activeBefore`
    of step `m` is the list after `m-1`, or the boot/reset state when `m` is the
    first step since either.
  - A reset clears them with the histories. Narrowing `historyLimit` drops the
    oldest at once, never below `W`.
- **At each committed step**, in the same place as arbitration retention, that
  is, **before** the step's completion point is published:
  1. Read each sequence's transition result: matched, activated, asserted, and
     cleared.
  2. Apply the boundaries above: open, advance, milestone, close, sustain, and
     sustain-end. Under "Windows" the order within a sequence is:
     1. open the continuations of the previous step's `windowed` closes,
        holding the events carried;
     2. open an `entry` for each non-initial event in `active(before k)` that no
        K-line holds;
     3. advance and close every held K-line, entries and continuations
        included, a held initial event's match advancing the K-line that
        holds it: `completed`, then `abandoned` or `subsumed`, with `windowed`
        tested last;
     4. open the departures, from initial events no K-line holds;
     5. add step `k` to each open K-line's interest histogram;
     6. find the splices into each episode K-line touched at `k` ("Splices"),
        and write them after its close record when it closes.

     Continuations open first so that step `n + 1` is
     applied to what they carry (reading 3, below).

     Flow windows (phase 2) are applied per machine, after its sequences.
  3. For each K-line that closed, resolve its contributors from the arbitration
     records and the ring, take its start state from the ring, project it, and
     **append it durably to the store**.
  4. Persist the open table's checkpoint.

  An observer woken for step `n` therefore finds every K-line that closed at
  `n` already stored.
- **Runtime corpus changes.**
  - A runtime edit of a resident machine is a re-deployment, and K-lines
    cross it by the rules in "Re-deployment" (#972): an open K-line on an
    unchanged CES continues; one on a changed or removed CES closes
    `interrupted`, `reason: "machine-redeployed"`.
  - An added machine starts at rest.
  - A removed machine's open K-lines close `interrupted`, with
    `reason: "machine-removed"`.
  - Stored K-lines are never deleted because their machine went away. That
    something existed is a persistent observation.
- **Reset** closes every open K-line `interrupted` (`reason: "reset"`). `step`
  restarts. `lamport` and `commit` continue, so ids stay unique.
- **Shutdown and crash.**
  - At boot, the open-table checkpoint from the last committed step is read
    back.
  - An engine's active events do not survive a restart, so every K-line in the
    checkpoint is closed `interrupted` (`reason: "shutdown"`) at that step.
  - A record that was only half written is truncated.
- **Controls.**
  - `klineCapture` (engine scope). **K-lines are not captured from the start**
    (owner, 2026-11-27): the default stays `false`, now that both halves are
    checked 3-of-3. Capture is **configurable** at boot and **dynamic** at
    runtime:
    - at boot, `RE_KLINE_CAPTURE=1` (RE) and `RE_ISRE_CAPTURE=1` (PE) set the
      controls' initial values. `startUniverse.sh --kline-capture` sets both on
      the native and Docker lanes, and an install configured with
      `RE_KLINE_CAPTURE=on` (`realityengine`, `reinit --kline-capture on`)
      writes them into every instance's env files and keeps the choice across
      `up` and `upgrade`;
    - at runtime, `PUT /api/engine/config/klineCapture` and
      `PATCH /api/config {"isreCapture"}` turn capture on and off, without a
      restart, whatever the engine booted with. Manager's K-line panel is the
      operator surface for this (RealityEngine_Manager, release-v0.0.3).

    `false` stops capture and leaves the store and its checkpoint
    untouched. Turning it on starts capture afresh: the K-lines the checkpoint
    holds are first closed `interrupted` (`reason: "shutdown"`) at their step,
    as at boot. The store is opened at boot whatever the control says, so the
    routes always answer from it.
  - `klineFeedbackHops` (default 3).
  - `klineStoreMaxBytes` (see below).
  - With "Windows": `klineMaxSpan` (default `256`, in `[1, 65536]`), and in
    phase 2 `klineFlowCapture` (default `false`) and `klineQuietSteps`
    (default 3). A change applies to K-lines that open after it. An open K-line
    completes under the window it opened with (owner, 2026-11-29).

  All are set through `/api/engine/config` at runtime, without a restart.

#### The step's K-line delta *(owner, 2026-12-03; #972)*

The step reports the bookkeeping above instead of leaving a PE to poll
`/api/klines/open`. It is the step's `klines` key, `null` with capture off:

```
"klines": {
  "opened": [ { "id", "focal": {"machine", "sequence"}, "open": {"step", "reason"},
                "continues" } ],
  "closed": [ { "id", "outcome", "reason", "close": {"step"},
                "difference", "subsumedBy" } ],
  "sustainEnded": [ "<kline id>" ] }
```

- Each field means what it means in the record ("Record"). `open.reason` and
  `continues` are `re-kline/2`'s and `/3`'s (`chain` and `fedBy` retired with
  `/3`, #1103); under `re-kline/1` they
  read as that section says a `re-kline/1` record reads.
- Each list is in record order, `(focal.machine, focal.sequence, open.step)`.
- It is computed at the step's commit, before its completion point is
  published, so it agrees with the store: every `closed` entry is already
  stored.
- **Compared** by the parity key, ids resolved to `(focal, open.step)`, as the
  store is.
- **Measured volume** (C++ RE, capture on, the corpus's own interned sources,
  120 steps from boot, 2026-12-03): the regression corpus (28 machines) opens
  19.5 K-lines a step (p95 28, max 30); the full corpus (1,552 machines) opens
  836 a step (p50 818, p95 1,321, max 1,548) and writes 3.4 MB of store a
  step. The delta is sized by that, not by the corpus.

### The K-line store: persistent, per engine instance

**Each engine instance keeps its own K-line population on disk, under its
instance UUID.** The population belongs to the instance, the same way its clock
does (RealityEngine_CI#296).

- **Location.** `$RE_INSTANCE_STATE_DIR/klines/<instance_uuid>/`, with
  `~/.reality-engine/klines/<uuid>/` as the native default. The Docker lanes
  bind-mount it next to the clock dir. A release install keeps it in a named
  volume. An instance restarted under the same UUID therefore resumes its
  population, and a different instance never shares one.
  - **The engine reads it from `INSTANCE_KLINE_DIR`**, the parent of the
    per-UUID directories, as it reads `INSTANCE_CLOCK_DIR`; the PE reads its
    ISRE store's parent from `INSTANCE_ISRE_DIR`. Unset, each is the sibling
    of `INSTANCE_CLOCK_DIR` (`<clock>/../klines`, `<clock>/../isre`), so the
    native default is the location above. CI sets both on every lane.
- **Format.** Append-only segments, the same on every runtime:
  - `segment-<first commit>.jsonl` holds one record per line: `re-kline/1`
    records, and `re-kline-event/1` entries for `sustain-end`.
  - `open.json` is the open-table checkpoint. It is written by temp file plus
    rename at every committed step.
  - `index.json` maps id → (segment, offset), with counts by focal
    machine/sequence and outcome.
  - A segment is **sealed** when it reaches 64 MiB, or when the corpus
    fingerprint changes. Its sha256 is recorded in `manifest.json`.
- **Loading: after the corpus, and on demand** (owner ruling, 2026-12-02).
  The engine opens the store only after its machine corpus is loaded, and reads
  it only when something needs it: the first K-line route (`/api/klines`,
  `/api/klines/:id`, `/stats`, `/open`, `/export`), the first captured step, or
  a budget or control change. Boot reads no segment, so a large population never
  delays `/api/health`. Reading a store of ~900 MB at boot outran the engines'
  health waits, and a regression run could not start.
- **Kept on stop** (owner ruling, 2026-12-29, RealityEngine_CI#1215). From
  release-v0.0.3 `stopUniverse.sh` keeps each native instance's K-line and ISRE
  stores, so a stop and a start of the same instance find its store intact.
  `--purge-klines` (`RE_PURGE_KLINES=1`) removes them, `--purge-isre`
  (`RE_PURGE_ISRE=1`) the ISRE stores only, always except a store whose
  instance lock is held or whose UUID a starting universe leases;
  `--keep-klines` and `--keep-isre` are still accepted. Until release-v0.0.3 a
  stop removed them (owner ruling, 2026-12-02). The regression harness purges
  explicitly, so each run starts from empty stores. The archive
  (`$RE_KLINE_ARCHIVE_DIR`) is never touched; export to it to keep history. The
  Docker lane's and a release install's stores are not covered.
- **Durability.** Records for step `n` are flushed (fsync) before step `n`'s
  completion is published.
- **Lock.** The instance's existing lifetime lock on its UUID covers the store.
  A second process with the same UUID refuses to boot, so it can never open the
  store.
- **Budget.** `klineStoreMaxBytes` (default 2 GiB) bounds the sealed segments
  kept live.
  - When the budget is reached, the oldest sealed segment that has been
    **exported** is moved to `archive/`.
  - A segment that has not been exported is never evicted. The engine warns
    instead, on `/api/health` and in the stats, and keeps writing. A
    population is never silently dropped.
  - On `/api/health` the warning is a `warnings` array beside `status`, present
    only when there is one; `status` stays `healthy`, because the store still
    writes. The RE carries its K-line store's warnings, the PE its ISRE
    composition store's, and each names its own budget control
    (`"klineStoreMaxBytes reached: <n> unexported sealed segment(s) are kept;
    export them to free space"`, or `isreStoreMaxBytes`). Health is a liveness
    probe, so it reads what the store last computed (at each budget check,
    export and budget change) and never waits on a step. A store not yet read
    since boot has computed nothing, so it carries no warning until then.

#### Record

```
{ "format": "re-kline/1",
  "id": "<instance>:<lamport>",
  "corpus": { "algorithm": "sha256/resident-declared-v1", "fingerprint": "<hex>" },
  "focal": { "machine": "<name>", "sequence": "<id>" },
  "outcome": "completed" | "abandoned" | "subsumed" | "interrupted",
  "reason": null | "reset" | "machine-removed" | "machine-redeployed" | "shutdown",
  "open":  { "step": m, "commit": …, "lamport": …, "instance": … },
  "close": { "step": n, "commit": …, "lamport": …, "instance": … },
  "path": [ { "event": "<id>", "step": k, "milestone": false, "outputs": [] }, … ],
  "difference": null | { "expected": ["<event id>"], "elementIndex": i, "cell": c,
                          "value": v, "comparator": "<name>", "threshold": t, "cells": [<from>, <to>] },
  "subsumedBy": null | "<kline id>",
  "sustain": { "through": n, "ended": false },
  "scope": ["<machine name>", …],
  "contributors": [ { "kline": "<id>", "machine": "<name>", "hops": 1 }, … ],
  "feedbackTruncated": false,
  "sharedCells": [ … ],
  "activeBefore": [ {machine, sequence, event, justMatched}, … ],
  "activeAfter":  [ … ],
  "pairs": [ { "stepNumber": k, "isre": <entry>, "osre": <entry>,
               "contributions": [ { "machine": "<name>", "region": { "offset": o, "length": l },
                                    "values": [ … ] } ] }, … ],
  "outputs": { "outputVector": …, "mergedOutputVector": … } }
```

**`re-kline/2`** ("Windows") is `re-kline/1` with these changes, and nothing else:
- `"format": "re-kline/2"`;
- `"kind": "episode" | "flow"`; a flow K-line's `focal.sequence` is `null`;
- `"open"` gains `"reason": "departure" | "entry" | "continuation" | "feedback"`;
- `"chain": "<root kline id>"` and `"fedBy": [ "<kline id>", … ]` ("K-lines
  span machines: chains"); a root's `chain` is its own id;
- `"outcome"` gains `"fed-back"`, `"windowed"` and, for flow K-lines,
  `"quiescent"`;
- `"interest": {"rest": r | null, "isre": [[d, steps], …], "osre": [[d, steps], …]}`,
  the histogram between rest and the trajectory;
- `"window": {"maxSpan": n, "quietSteps": q | null}`, the window the K-line
  opened under (`quietSteps` for flow K-lines only);
- `"continues": null | "<kline id>"`, the K-line a continuation or `feedback`
  K-line carries on;
- `"episodes": [ "<kline id>", … ]`, flow K-lines only, else `[]`;
- each `path` and `pairs` entry gains `"repeat": r` ("Runs"), the further
  identical steps it covers.

**`re-kline/3`** (#1103, owner, 2026-12-20) is `re-kline/2` with these
changes, and nothing else:
- `"format": "re-kline/3"`;
- `"kind"` gains `"splice"`, a splice record ("Splices"), whose fields are
  `format`, `id`, `kind`, `corpus`, `focal`, `outcome`, `open` (with
  `"reason": "splice"`), `close`, `splice` and `path`, and no others;
- `"open.reason"` loses `"feedback"` and gains `"splice"` (splice records only);
- `"outcome"` loses `"fed-back"`;
- `"chain"` and `"fedBy"` are removed;
- `"splice": {"step": k, "cells": [[c, v], …], "change": "sequence" | "machine" |
  "domain", "from": {"kline", "machine", "sequence", "domain"}, "into": {…}}`,
  splice records only.

**`re-kline/4`** (#1134, owner, 2026-12-21; 1.6.6) is `re-kline/3` with these
changes, and nothing else:
- `"format": "re-kline/4"`, splice records included;
- every record except a splice record gains `"heldBefore": [<held>, …]`: the
  output regions held when the K-line opened ("Latched and single-shot
  outputs"), that is after step `open.step - 1`, of the machines in its
  `scope`. Each `<held>` is `{"machine", "region": {"offset", "length"},
  "latched": [[cell, value], …]}`, in the shape, order and meaning of the
  snapshot body's `kline.heldAfter` (1.6.5). A region holding no latched cell is
  listed with `latched: []`, because its cells are committed `-1`. When the step
  ring did not survive (`feedbackTruncated`), it is the focal machine's alone,
  as `activeBefore` is.

`heldBefore` is what a restore from a K-line needs to commit its OSREs again: a
narrowed snapshot built from the record carries it as `heldAfter` ("The
sandbox"). A `re-kline/3` record has none, and a restore from it holds nothing.

A `re-kline/2` record keeps the meaning it was recorded with, its `chain` and
`fedBy` included; nothing converts it. A `re-kline/3` record likewise.

A `re-kline/1` record reads as `kind: "episode"`, `open.reason: "departure"`,
`continues: null`, `episodes: []`, `chain` its own id and `fedBy: []`, with
`interest` and `window` absent. It was recorded before any of these existed,
and none is reconstructed. A store writes one format, sealing its
segment when the format changes, as for a fingerprint change. A bundle carries
one record format, so the bundle becomes `re-kline-bundle/2`, then
`re-kline-bundle/3`, and then `re-kline-bundle/4`, with it. The
archive keeps each bundle as exported.

- **`difference`** (an `abandoned` K-line only) names the first comparison that
  failed, with no score invented: `expected` is the event the path held,
  `elementIndex` its first element in index order whose comparison failed,
  `cell` that element's absolute ISRE index, `value` the ISRE value there,
  `comparator` and `threshold` what it was held to ("Comparators"), and `cells`
  the input region the comparison read.
- **`re-kline-event/1`**, appended to the segment when a sustain ends:
  `{"format": "re-kline-event/1", "kline": "<id>", "event": "sustain-end",
  "through": n, "at": {instance, lamport, commit, step}}`.
- **Order.** Records are appended, and listed, by `close.commit`; K-lines
  closing on the same step are ordered by `(focal.machine, focal.sequence,
  open.step)`, names and ids compared as UTF-8 bytes. The order is part of the
  compared surface.

#### Routes

```
GET  /api/klines?outcome=&machine=&sequence=&since=<commit>&limit=   the stored population, oldest first by close.commit
GET  /api/klines/open                                                 the open table, now
GET  /api/klines/:id                                                  one K-line
GET  /api/klines/stats                                                counts by outcome and machine; segments, bytes, budget, warnings
POST /api/klines/export   {"outcome": [...], "since": …, "machines": [...]}  → a re-kline-bundle/1, and marks the segments it covered as exported
```

Bodies:
- `GET /api/klines` → `{"klines": [<record>, …], "next": <commit> | null}`.
  `limit` defaults to 100 and is capped at 1000; `next` is the `since` for the
  following page.
- `GET /api/klines/open` → `{"commit": c, "open": [{"id", "focal", "open",
  "path", "held": "<event id>"}, …]}`, ordered as closed records are.
- `GET /api/klines/:id` → the record, or 404 `{"error": "no K-line <id>"}`.
- `GET /api/klines/stats` → `{"byOutcome": {<outcome>: n}, "byMachine":
  {<name>: {<outcome>: n}}, "segments": n, "bytes": n, "budget": n,
  "warnings": ["…"]}`. Under `re-kline/2` it adds `"byOpenReason":
  {<reason>: n}` and `"byKind": {<kind>: n}`.
- Under `re-kline/2`, `GET /api/klines` also takes `kind=` and `openReason=`
  (`kind=splice` lists the splice records). The `/2` filter `chain=` is retired
  with `/3`.
- With `klineCapture` off, every route still answers from the store; capture
  alone stops.

A bundle (`re-kline-bundle/1`) holds:
- the selected records;
- the corpus fingerprint;
- the engine controls in force;
- the source instance UUID;
- a sha256 over the records.

**A bundle is JSON Lines** (owner, 2026-11-26), `application/x-ndjson`, the
same layout for `re-kline-bundle/1` and the PE's `re-isre-bundle/1`:
- **Line 1, the header**, one compact JSON object:
  `{"format": "re-kline-bundle/1", "source": {"instance": "<uuid>"},
  "corpus": {algorithm, fingerprint}, "controls": {klineFeedbackHops, …},
  "count": n, "sha256": "<hex>"}`.
- **Lines 2 to n + 1, the records**, each exactly as its segment stored it: the
  bytes of the stored line, never re-serialized. `re-kline-event/1` lines for
  the selected K-lines are included after the record they name.
- **`sha256`** is the lower-case hex SHA-256 of the record lines as they appear
  in the bundle, each followed by `\n`: everything after the header line. An
  importer verifies those bytes as received, so no runtime needs a JSON
  canonicalizer, and a mismatch refuses the import.
- Every line, the last included, ends in `\n`. `count` is the number of record
  and event lines.

All three runtimes serve the routes (RealityEngine_CPP#209, RealityEngine_LSP#203,
RealityEngine_Scala#224), so they are in the RE route table.

### The historical archive *(owner, 2026-11-27)*

An engine's store is bounded, and a sealed segment may be evicted once it is
exported. History is kept in an archive outside every repository and every
install: `$RE_KLINE_ARCHIVE_DIR`, else `$RE_INSTANCE_STATE_DIR/kline-archive`,
default `~/.reality-engine/kline-archive` (RealityEngine_CI
`scripts/lib/kline_archive.py`).
- **Layout:** `<participant uuid>/klines/` (`re-kline-bundle/1`) and
  `<participant uuid>/isre/` (`re-isre-bundle/1`), one file per export, named
  `<first commit>-<last commit>-<sha8>.jsonl`, and `catalog.jsonl`, one line per
  bundle.
- **Integrity:** a bundle is kept exactly as its engine exported it. It is
  written only after its header's `sha256` is verified against its body,
  atomically, and is then read-only. `verify` re-checks every bundle against
  the catalog.
- **Incremental:** each export starts one commit after the newest one the
  catalog holds for that participant and kind (`since` by `close.commit`,
  `from` by `re.commit`), so nothing is archived twice. The participant is read
  from its clock route, never from an export, because an export marks
  segments exported.
- **Persistent:** no stop, uninstall or purge removes the archive. Archive a
  release install before `uninstall --purge`, which removes the engines' own
  store volumes.
- **Known gap:** a `re-kline-event/1` sustain-end travels with its K-line, so
  one recorded after its K-line was archived is not archived again.

Manager's K-line panel (RealityEngine_Manager#372) exports into it.

### The PE half: ISRE composition

*Owner, 2026-11-24.* A K-line is two streams joined by step. The RE records
the episode and the OSRE side (above). The PE records the ISRE composition, the
one thing only it knows: which source won each input cell at each step, and of
what kind. They are joined on the RE's `(instance, commit)`.

**The taxonomy.** The vocabulary of source kinds is contract data in
`RealityEngine_Machines`: `schemas/source-kinds/re-source-kinds-<N>.json`.
- Each entry is `{kind, provider?, class}`:
  - `kind` is the source's own kind;
  - `provider` is taken from `origin` through the provider mapping above
    (`openclaw` → `acp`; `ollama` and `localaistack` → `localai`);
  - `class` is one of `docs/ARBITER_CONTRACT.md`'s determinism classes,
    `deterministic`, `measured` or `generated`, with its default providers.
    An unknown or absent provider is recorded as `unattributed`, `generated`
    ("when in doubt it is generated").
- **Version 1** has these kinds:
  - `test`: a machine-derived interned source;
  - `sensor`, with its `provider`: `mqtt`, `healthkit`, `carekit`, `acp`,
    `mcp`, `localai` or `signal`;
  - `feedback`: the fold kept the `OSRE(k-1)` term for the cell;
  - `none`: nothing wrote the cell that step.
- **Changing the taxonomy means a new version**, never an edit. Each version
  after the first ships a mapping from the previous one.
- **The corpus carries the taxonomy** (owner, 2026-11-27). Corpus
  materialization (`RealityEngine_CI scripts/materialize-machine-corpus.sh`,
  which also builds the release corpus image) copies `schemas/source-kinds/`
  beside `machines/`, and a PE reads
  `<MACHINES_DIR>/../schemas/source-kinds/re-source-kinds-<N>.json`. With
  `isreCapture` on, a PE whose version is not there refuses to boot; with it
  off, the PE boots and reports the missing version in its stats.
- **The PEs record `re-source-kinds/2`** (owner, 2026-11-27), which adds the
  `simulated` kind (class `measured`, as §4.4b maps `simulated` to `synthetic`)
  and the `openai` sensor provider (`generated`) to version 1.
- **`re-source-kinds/3`** (#972, specified) adds the `mutation` kind (class
  `deterministic`, no provider): a machine's `mutation` Source presenting its
  notification cell ("Re-deployment"). It ships in `RealityEngine_Machines`
  with its mapping from version 2 (roadmap B1). The PEs record it from B3,
  and record version 2 until then.
- **Deriving an entry.** `kind` is the source's kind (`test`, `sensor`,
  `simulated`). A `sensor`'s `provider` is the first `.`-separated segment of
  its `origin`, lowercased and mapped through `providerMapping`; an empty
  `origin` is `signal`; a provider the version does not list is recorded as
  `unattributed`, `generated`. `class` is the version's class for that kind and
  provider. A cell the fold kept for the `OSRE(k-1)` term is `feedback`, with
  no `provider` and no `id`.
- Version 1 is `schemas/source-kinds/re-source-kinds-1.json`, validated by
  `schemas/source-kinds.schema.json` and pinned by
  `tests/contracts/source_kinds_test.py` (RealityEngine_Machines#290).

**The record, one per committed step** (`re-isre-composition/1`):

```
{ "format": "re-isre-composition/1",
  "taxonomy": "re-source-kinds/1",
  "re": { "instance": "<RE uuid>", "lamport": …, "commit": c, "step": k },
  "pe": { "instance": "<PE uuid>", "lamport": … },
  "sources": [ { "cells": [a, b], "kind": "sensor", "provider": "healthkit",
                 "class": "measured", "id": "<source id>",
                 "causedBy": null | { "instance": "<uuid>", "lamport": n } }, … ],
  "folds": [ <fold record>, … ],
  "delta": true | false }
```

- `re` is the step response's `clock`; `pe` is the PE's own clock when it
  recorded the step. Recording is a stored message, so it is a tick of its own
  (the "Storing is an event" rule), taken after the push's RE response is
  received.
- `sources` covers every input cell some source or the feedback term wrote,
  as runs of consecutive cells with one winner, ascending by `cells[0]`. Cells
  nobody wrote are `none` by omission. `cells` is `[first, last]`, inclusive.
  A run ends where the winner's `kind`, `provider`, `class`, `id` or
  `causedBy` changes.
- **Who won a folded cell** (owner, 2026-11-27): where the Source-vs-OSRE fold
  ran, `kept: "source"`, `"both"` and `"combined"` all record the source; only
  `kept: "osre"` records `feedback`. The fold record in `folds` keeps both
  sides. Where two sources contended, the STT winner (`cells` of
  `GET /api/sources/contention`) is the source.
- `causedBy` is the `RE-Clock` of the external write that delivered the
  winning value, when the writer sent one.
- `folds` are the step's Source-vs-OSRE fold records, as
  `GET /api/sources/contention` reports them (§4.4b), in their canonical order.
- `delta: true` means `sources` lists only the runs that changed since the
  previous record. The first record after boot, a reset, or a new segment is
  complete (`delta: false`). A delta has no way to say that a run went away
  (`none` is recorded by omission), so all three runtimes write every record
  complete, `delta: false`, and `true` is reserved until a removal is
  encodable.

**The store, per PE instance.** `$RE_INSTANCE_STATE_DIR/isre/<pe_uuid>/`,
`~/.reality-engine/isre/<pe_uuid>/` natively, in the K-line store's format:
append-only `segment-<first commit>.jsonl`, `index.json`, and `manifest.json`
for sealed segments, flushed before the PE answers the push. The PE's own
lifetime lock on its UUID (#600) covers it. `isreStoreMaxBytes` (default 2 GiB)
bounds it as `klineStoreMaxBytes` does the K-line store: an unexported segment
is never evicted.

**PE controls**, through `PATCH /api/config`: `isreCapture` and
`isreStoreMaxBytes`.
- `isreCapture` defaults to `false`, as `klineCapture` does: off at boot unless
  configured, switched at runtime (owner, 2026-11-27).
  It behaves as `klineCapture` does: off stops capture and leaves the store
  untouched; on starts afresh; the store opens at boot whatever it says.
  `RE_ISRE_CAPTURE=1` sets its initial value.
- `isreStoreMaxBytes` defaults to `2147483648`, a whole number in
  `[0, 9007199254740991]`.
- `PATCH /api/config` takes either as an optional body field beside
  `matchAlgorithm` and answers `{"success": true, "matchAlgorithm",
  "isreCapture", "isreStoreMaxBytes"}`, the values now in force. A field of the
  wrong type or out of range is `400 {"error": "<field> requires a boolean"}`
  or `"<field> requires a whole number in [0, 9007199254740991]"`, and changes
  nothing.
- `GET /api/isre-composition/stats` reports both, with the taxonomy version
  in use (`"taxonomy": "re-source-kinds/2"`, or `null` when it is missing).

**Routes (PE)** (listed in the PE route table, "ISRE Composition"):
```
GET  /api/isre-composition?from=<commit>&to=<commit>&limit=   records in commit order, deltas expanded
GET  /api/isre-composition/stats                               segments, bytes, budget, warnings
POST /api/isre-composition/export {"from", "to"}               → a re-isre-bundle/1, and marks the segments exported
```
`GET /api/isre-composition` answers `{"records": [...], "next": <commit> | null}`
with every record complete, so a reader never applies deltas itself. `from` and
`to` bound `re.commit`, inclusive (default: everything); records ascend by
`re.commit`; `limit` defaults to 100 and is capped at 1000, and `next` is the
`from` of the following page.
A `re-isre-bundle/1` holds the selected records (complete), the taxonomy
version, the PE's instance UUID, its RE's instance UUID, and a sha256 over the
records. It is JSON Lines as a `re-kline-bundle/1` is ("Routes", above): its
header is `{"format": "re-isre-bundle/1", "source": {"instance": "<PE uuid>"},
"re": {"instance": "<RE uuid>"}, "taxonomy": "re-source-kinds/<N>", "count": n,
"sha256": "<hex>"}`. Its records are complete, so a record that was stored as a
delta is written expanded; `sha256` covers the lines as the bundle carries them.

**The join.** A K-line's ISRE side is the PE records whose `re.instance` is the
K-line's instance and whose `re.commit` lies in its span. An export or an
analysis joins them; neither process stores the other's half. A
`re-kline-bundle/1` and a `re-isre-bundle/1` over the same commits form a whole
population.

**Parity.** Engines given the same stimulus must record the same composition.
The PE half is compared per step by `re.step`, on `sources` (`cells`, `kind`,
`provider` and `class`) and `folds`. Source `id`s, every `instance`, `lamport`
and `commit`, and `causedBy` are excluded.

### Sandboxed learning deployment: initialization from the population

**Abandoned K-lines, which are the near-misses, are prepared as the
initialization context for a sandboxed learning deployment**, a replica of an
instance used for experimentation (owner decision 2).

- **A replica is a new instance.** It gets its own UUID, allocated in a
  `sandbox/<id>` lane, never the source's UUID. It boots the bundle's scoped
  corpus (below) with the bundle's controls.
- **A sandbox is three new instances** (owner, 2026-11-30, RealityEngine_CI#935):
  one replica per voting runtime (C++, LSP and Scala), each booted from the same
  bundle and the same scoped corpus. Every experiment runs on all three and is
  compared 3-of-3, as any other stage is.
- **The replica's corpus is the K-lines', not the source's** (owner, 2026-11-30,
  #935). It is a machine corpus that agrees with every CES the bundle's K-lines
  affect, and nothing else:
  - **Affected:** for each K-line in the bundle, its focal machine, every
    machine in its `scope`, and every machine in its `contributors`. A splice
    record adds both machines it names (`splice.from`, `splice.into`). A CES belongs to one machine,
    and a machine is interned whole, so the corpus is those machines, each with
    all of its CESs.
  - **Agrees:** each machine is the source's own **declared** form, the one its
    fingerprint hashes ("Corpus fingerprint"), whether a file declared it or it
    was ingested at runtime (`POST /api/machines`). A replica booted from files
    on disk would miss runtime machines and could carry a file edited since the
    source loaded it.
  - **Asked of the source** (owner, 2026-11-30): the definitions are a request
    made of the source instance, a **replica clone** of each affected machine
    (`POST /api/engine/clone/machine/:machineId` with no asset and no
    envelope, "Replica clone"), which answers it in a form the replica
    interns as it stands.
  - **Checked by a scoped fingerprint:** `sha256/resident-declared-v1` computed
    over exactly the affected machines, from the line hashes the replica
    clones answer.
    The replica holds only those, so its own fingerprint after its first, empty
    step must equal the scoped one, or it refuses to start. The bundle header's
    whole-corpus fingerprint stays as a record of where the K-lines came from.
    It is not the replica's.
  - **Why:** the source's resident set is larger than any file manifest. Every
    run ingests machines at runtime (46 resident against 44 declared in files on
    the regression corpus), so a whole-corpus match could never hold. It was
    also never needed: a K-line verifies against the CESs it touched.
- **Seeding.** The replica imports a bundle exported from the source instance:
  every `abandoned` K-line in the selection, plus the `completed` K-lines that
  share their focal sequence, for contrast.
  - The imported K-lines are **read-only context**. They keep their original
    ids and `instance`, and they are stored under
    `klines/<replica uuid>/imported/<source uuid>/`.
  - The replica's own K-lines are written to its own store as usual.
- **Re-establishing a K-line.** A replica can put a near-miss back by restoring
  its `activeBefore` and presenting its ISRE pairs, which is the K-line
  self-verification above. It can then vary what it presents at the step that
  failed.
- **Isolation.** Nothing flows back. A replica never writes to the source's
  store or instance registry entry, and never to a live provider.
  Replica lanes are excluded from production instance registries.

**Implemented 2026-11-27 (RealityEngine_CI#605)** in CI, with no engine route of
its own: `scripts/sandbox.py` (`export`, `up`, `replay`, `down`) and
`startUniverse.sh --sandbox-from=<id> --bundle=<file>`. How to run an experiment:
`docs/SANDBOX_EXPERIMENTS.md`. The regression stage `sandbox` checks it 3-of-3.
- **The bundle** is one `POST /api/klines/export` of
  `{"outcome": ["abandoned", "completed"], "machines": [...]}` for the focal
  machines of the source's abandoned K-lines. The contrast set is therefore
  every completed K-line of those machines, a superset of the ones sharing a
  focal sequence. The bundle is kept exactly as the engine sealed it.
- **A replica** is an RE of the source's runtime on the TLS lane:
  - a `sandbox/<name>/<source id>` UUID;
  - its own state directory (`$RE_INSTANCE_STATE_DIR/sandbox/<name>/`), store,
    port and certificate;
  - an instance registry written as a sandbox one and checked with
    `check-registry --sandbox`.

  It has no PE, and no provider variable reaches it. Its deployed corpus is a
  scratch directory holding the machines the source answered, one file each,
  every file exactly the `declared` object. It compares its fingerprint with the
  **scoped** fingerprint after its first, empty step, because an engine
  computes the fingerprint with its first step, and refuses to start on a
  mismatch.
- **Cloning the corpus.** The harness resolves each affected machine's id on
  the source (`GET /api/machines`, by name), asks a replica clone of each, and
  writes each `declared` object to the replica's corpus directory. It
  recomputes every line hash with `scripts/lib/jcs.py` and refuses an answer
  whose `declared` does not reproduce its `sha256`. The scoped fingerprint is
  then the fingerprint of those lines. The route already exists on every
  engine; making its drivers optional is the only engine change.
- **Assets in a sandbox** (owner, 2026-11-30). A sandbox needs no asset. When
  an affected machine holds one (its replica clone answers `asset`), a
  **simulacrum** of the asset is cloned with it:
  - **What the asset is to the K-line.** An asset reaches a clone only through
    its frame's lanes: the lifecycle service writes the frame's observations
    into the clone's reserved cells (2–7: in workflow, re-pinned, approved,
    rework, running, head stale) through a sensor source on the PE. Those
    values are already in the K-line's recorded ISRE pairs, so a faithful
    replay needs nothing more.
  - **What the simulacrum adds** is the asset behind those values, so that an
    experiment can vary it. It is a read-only copy, taken when the sandbox is
    built, with the lifecycle service's engine role:
    - the asset (`GET /assets/:id`): its pinned revision, hash, case,
      dependencies and authority;
    - its frame (`GET /frames/:id`, and `/history`): the continuations up to
      and including the K-lines' steps;
    - the lane allocation of the clone (`GET /lanes`, for `cloneId` and
      `generation`);
    - the pinned document revisions, through the engine role.
  - It is stored under the sandbox's state, `assets/<assetId>/`, each file
    with its sha256, and read-only, like the imported bundle.
  - **Isolation holds.** A replica never calls the lifecycle service, a POD or
    an agent. A varied experiment varies the lane values the simulacrum
    implies, presented as ISRE, never the live frame. No continuation, receipt
    or allocation is created on the live stack.
  - **No lifecycle reachable,** or an asset it no longer holds: the sandbox is
    still built, and the report names each asset whose simulacrum could not
    be taken. Faithful replays still run, because the lane values are in the
    K-line; experiments on that asset do not.
- **Which bundle.** The regression stage exports a bundle from every voter. The
  three must name the same affected machines, give the same scoped
  fingerprint from their replica clones, and hold the same records
  once instance facts are removed, or the stage fails with all three named
  (no voter is the reference). The sandbox is then built from one of them.
  The replays on its three replicas must agree.
- **Re-establishing a near-miss** restores a narrowed `re-snapshot/1` built from
  the record: its `scope`, its `activeBefore` as `activeAfter` and its
  `heldBefore` as `heldAfter` (`re-kline/4`; a record without one holds
  nothing, and its `-1` cells are left out of the reproduction check), with a
  digest computed by `scripts/lib/jcs.py`. It then presents the record's ISRE
  pairs, faithfully and then varied at the failing step.
- **`causedBy`.** The engines' K-line records have no `causedBy` field. The link
  from a replica's K-lines to the imported one they re-establish is kept in the
  replica's `experiments.jsonl`, one entry per experiment.
- **On a release install**, `realityengine sandbox export|up|replay|down|list`
  does the same through the `re-init` image, which carries `scripts/sandbox.py`.
  The replica is a container from the instance's own image, on a network of
  its own, with a certificate from the install's CA. TLS installs only.

### The snapshot body

A snapshot is a K-line with what it takes to re-establish it on an engine
holding the same corpus. It must be **runtime-independent**: a snapshot taken
from one runtime restores into any other, and that is the property phase 2 has
to prove.

```
{
  "format":  "re-snapshot/1",
  "corpus":  { "algorithm": "sha256/resident-declared-v1",
               "fingerprint": "<hex>", "machines": <count> },
  "controls":         { "<engine-scope control>": <value>, … },
  "machineControls":  { "<machine name>": { "<machine-scope control>": <value>, … }, … },
  "machineOverrides": { "<machine name>": { "arbiterRule": …,
                                            "outputMergeTransformation": …,
                                            "outputMergeLocked": … }, … },
  "kline": {
    "scope": "corpus" | ["<machine name>", …],
    "span":  { "from": m, "to": n },
    "clocks": { "from": <clock at step m>, "to": <clock at step n> },
    "activeBefore": [ <active entry>, … ],
    "pairs":        [ <pair m>, … , <pair n> ],
    "activeAfter":  [ <active entry>, … ],
    "heldAfter":    [ { "machine": "<machine name>",
                        "region": { "offset": o, "length": l },
                        "latched": [ [ <cell>, <value> ], … ] }, … ],
    "sharedCells":  [ <cell index>, … ]
  },
  "arbitration": [ <retained step>, … ] | null,
  "digest": "sha256:<hex>"
}
```

**Fields:**
- `controls` / `machineControls`: every control `/api/engine/config` declares,
  by scope, with machine-scope values keyed by machine name and not by minted id.
- `machineOverrides`: the per-machine values that can be retuned at runtime, by
  machine name.
- `clocks`: the instance clock (`{instance, lamport, step}`) at the span's two
  ends, as each step committed: `instance` is the instance that committed the
  step, which is not always the one capturing it (a capture right after a
  restore, below; RealityEngine_CI#904).
- `arbitration`: the retained arbitration steps inside the span when
  `arbitrationRetention` is on, otherwise `null`.
- `heldAfter` *(1.6.5, owner 2026-12-21, RealityEngine_CI#1108)*: the held
  output cells after `span.to` ("Latched and single-shot outputs"). One entry
  per output region a scoped machine has presented into since the last reset,
  by machine name: `latched` is its latched cells as absolute `[cell, value]`
  pairs, and every other cell of the region holds `-1`. A region with no
  latched cell is still listed, with `latched: []`, because its cells go on
  being committed `-1`. A body without `heldAfter` restores as `[]`.

**Corpus fingerprint, `sha256/resident-declared-v1`.** A restore must be refused
into a different machine set: restoring machine state into other machines
produces nonsense silently (#220). The fingerprint covers the machines that are
**resident**, not the files on disk, because machines are also ingested at
runtime (`POST /api/machines`). To compute it:
1. For each resident machine, take the SHA-256 of its **declared** form,
   serialized by RFC 8785 (JCS). The declared form is the machine object as its
   corpus file or request body declares it, **without anything ingestion
   assigns** (owner, 2026-11-24): no `id`, minted or kept, and the declared
   `name`, not a versioned one. A fingerprint over assigned fields would differ
   per runtime, and refuse every cross-runtime restore. Machine lines with the
   same name keep both lines, ordered by their hex.
2. Write one line per machine, `"<name>\t<hex>\n"`, ordered by name.
3. The fingerprint is the SHA-256 of those lines.

`RealityEngine_Machines/scripts/ces_corpus_fingerprint.py` already answers the
on-disk question for CES contract shards (`sha256/relfile-sorted-v1`). This
answers the resident question, and the two are not interchangeable.

**Canonical form and digest.**
- **Serialization:** RFC 8785 (JCS) throughout, so key order and number
  formatting are defined once and not per language.
- **Order:**
  - Active lists are ordered by `(machine, sequence, event)`. Each part is
    compared as the **bytes of its UTF-8 encoding**, and duplicates are kept.
  - Pairs ascend by `stepNumber`; `nonZero` ascends by index.
  - `heldAfter` is ordered by `(machine, region.offset)`, the machine as UTF-8
    bytes; each `latched` ascends by cell.
  - `sharedCells` ascends.
- **Collation:** "Active events" declines to order `activeEvents` because each
  language compares strings differently above U+FFFF. Here the collation is
  declared, not assumed: an implementation encodes to UTF-8 and compares bytes,
  never its native string order.
- **Digest:** `digest` is the SHA-256 of the canonical body without `digest`,
  `clocks.*.instance` and `clocks.*.lamport`. The same state therefore yields the
  same digest on every runtime.

**Excluded from cross-runtime comparison:** `clocks.*.instance` and
`clocks.*.lamport` (instance facts), and the arbitration fields already excluded
under "Retained step shape". Everything else is compared, the digest included.

**Not in a snapshot:**
- wall-clock times, which order nothing;
- minted ids;
- Perception Engine state (sources, the dispatch ledger). The PE has its own
  persistence and lifecycle, and folding it in before the RE side is proven
  would confuse two problems.

### Routes

| Method | Path | Does |
|---|---|---|
| POST | `/api/runtime/snapshot` | capture a K-line over the retained steps (the trajectory histories' `historyLimit`, whose active lists are kept with them). Body `{scope?, from?, to?}`: scope defaults to `"corpus"`, span to the newest committed step alone; right after a restore, both default to the restored snapshot's (#904). Returns `{id, digest, span}` |
| GET | `/api/runtime/snapshots` | list `{id, digest, scope, span, machines}`, oldest first by `clocks.to.lamport` |
| GET | `/api/runtime/snapshot/:id` | one snapshot body, in full |
| POST | `/api/runtime/restore` | `{id}` or `{snapshot: <body>}`: re-establish it (below). Returns `{digest, step}` |
| DELETE | `/api/runtime/snapshot/:id` | drop one |
| POST | `/api/runtime/snapshots/nearest` | `{isre, limit?}`: the stored snapshots whose state is most like `isre` (below). Returns `{snapshots: [{id, score, scope, span, machines}]}` |

All six are in the RE route table, implemented on the three voters (the first
five 2026-11-27, `nearest` with phase 3, #900).

**Settled while implementing (2026-11-27):**
- **Ids.** A snapshot's id is the hex of its digest, without `sha256:`. The same
  state has the same id on every runtime, so a snapshot taken from one runtime is
  found under the same id on another. An id is hex only, never a path. An
  unknown id answers 404 `{"error": "no snapshot <id>"}` on `GET`, `DELETE` and
  restore by `{id}`.
- **Retention.** For every retained step (`historyLimit`) an engine keeps the
  active list and the held output cells after it, its contributions and its
  clock, whether or not
  `klineCapture` is on. The clock is the one the step committed under, its
  instance included. The first step after boot or a reset starts from every
  machine at its initial events.
- **Restore** answers `step`: `span.to` for a corpus scope, and the newest
  committed step for a narrowed one.
  - Each scoped machine's events take exactly the listed state. Restored events
    start a fresh predecessor chain: a snapshot carries no provenance, and OSRE
    values do not depend on it.
  - A restore is a reset for K-line capture: open K-lines close
    `interrupted` (`reason: "reset"`).
  - The overrides restored are the retunable ones, `outputMergeTransformation`
    and `outputMergeLocked`. `arbiterRule` is declared, and is already covered by
    the corpus fingerprint.
- **Self-verification** needs no route of its own. A narrowed snapshot ending at
  step `m-1` has `activeBefore(m)` as its `activeAfter`. Restore it, present the
  span's ISREs through `POST /api/perceive`, then compare the committed OSREs
  outside `sharedCells` and the final active list.
- **`qdrant:<url>`** is the phase 3 store (#900, below).

**A restore is capturable (owner, 2026-11-28; RealityEngine_CI#904), on any
instance, a sandbox replica included.**
- **Restore then capture is an identity.** Until the next committed step, a
  capture returns the restored snapshot's K-line and arbitration, with the
  engine's corpus, controls and overrides. Those are the snapshot's own once it
  is restored, so the body comes back byte for byte, with the same digest and id.
  - The request's scope and span default to the restored snapshot's.
  - Naming them is the same only if they are the restored ones. Any other
    scope or span is 410
    `{"error": "no step is retained since the restore; only the restored snapshot is capturable"}`.
  - This holds for a narrowed restore as for a corpus one.
- **Instances are told apart by the clocks.** A captured snapshot's clocks keep
  the instance and lamport of the steps they stamp, so the snapshot names the
  instance that committed them.
  - Restored on another instance, such as a sandbox replica re-establishing its
    source's near-miss, and captured again, the snapshot still names the source.
    The replica never stamps the source's steps as its own.
  - The id and digest leave out `instance` and `lamport`, so the same state has
    the same id on both instances. Each keeps it in its own store, and a Qdrant
    point belongs to its instance (`INSTANCE_UUID:<id>`).
- **Any restore is a retention boundary**, narrowed or corpus. The steps
  retained before it are dropped, and the restored state is the base of the next
  step.
  - So the first step after the restore has the restored state as its
    `activeBefore`, with the restoring instance's own clock.
  - A capture never spans a restore: a span crossing one would join two states
    that never followed each other.

**Restore re-establishes `activeAfter` and `heldAfter`**, the controls and the
overrides. Each scoped machine's held cells take exactly the listed state: its
latched cells hold their values, and its other listed cells hold `-1`.
- For a corpus-scope snapshot it also replaces the trajectory history with the
  snapshot's pairs and sets the step count to `span.to`, so the next push
  commits step `span.to + 1`.
- A narrowed scope touches only M's machines and leaves the trajectory history
  and step count alone. Its snapshot retention is a boundary all the same
  (above).
- Restore commits no step, so `lamport` does not tick.

| Status | Body | When |
|---|---|---|
| 200 | `{"digest", "step"}` | restored |
| 409 | `{"error": "corpus mismatch", "expected", "actual"}` | the fingerprint differs from the resident corpus |
| 410 | `{"error": "step N is no longer retained"}` | capture asked for a span outside the retained steps |
| 410 | `{"error": "no step is retained since the restore; only the restored snapshot is capturable"}` | capture right after a restore asked for another scope or span (#904) |
| 422 | `{"error": …}` | malformed body, unknown `format`, or a digest that does not match the body |
| 503 | `{"error": "snapshots are disabled"}` | the store is off |

**The store is optional and never a startup requirement.** `RE_SNAPSHOT_STORE`
is `memory` (default), `file:<dir>`, `qdrant:<url>` or `off`. With `off`, all
five routes answer 503 and nothing else changes: no boot failure and no other
route affected.

**Nearest (phase 3, #900).** `POST /api/runtime/snapshots/nearest` answers
"find a past state like this one" on every store, and the same way on each.
- **The body** is `{"isre": {"length", "nonZero": [{"index", "value"}]}, "limit"?}`.
  `limit` is 1 to 100, default 5. A missing or malformed `isre`, or a `limit`
  out of range, is 422.
- **A snapshot's state** is its ISRE at `span.to`: the `isre` of the pair whose
  `stepNumber` is `span.to`. A snapshot with no such pair has an empty state.
- **The score** is the sparse dot product of the query and that state,
  Σ query[i]·state[i] over the cells both hold, in IEEE double, summed in
  ascending cell order. The order is part of the contract: a different order
  can move the last bit, and with it a ranking.
- **The answer** lists only snapshots scoring above 0, ordered by score (highest
  first), then by id (bytes), at most `limit` of them: `{"snapshots": [{"id",
  "score", "scope", "span", "machines"}]}`. A score is compared as a number,
  never as text.
- **Stores:** `memory` and `file` compute it over the instance's own stored
  snapshots. `qdrant` asks Qdrant for candidates (below), then scores and
  orders them the same way. Ties at the `limit`-th place are the one point
  where a Qdrant store may choose differently from a memory store holding the
  same snapshots, because Qdrant breaks ties among its candidates by its own
  order.

**The Qdrant store (phase 3, #900).** `RE_SNAPSHOT_STORE=qdrant:<url>`.
- **https only.** A `qdrant:http://…` URL leaves the store `off`, with the
  reason in the engine's log: a snapshot store is never a plaintext link
  (ENGINEERING_CONTRACT, data in motion). With the lane on, the engine presents
  its lane certificate and trusts the lane CA alone, as on any internal link.
  Qdrant verifies client certificates on the lane (transport inventory
  `re-to-qdrant-snapshots`).
- **The collection** is `RE_SNAPSHOT_COLLECTION`, default `re-snapshots`.
  - It has one sparse vector, `isre`, and no dense one, so it never depends on
    the space's width, which can grow.
  - The engine creates it on first use when absent, and uses an existing one as
    it is. Nothing happens at boot.
- **A point** is one stored snapshot.
  - **id:** the UUID formed from the first 16 bytes of
    sha256(`<instance uuid>:<snapshot id>`), hex in 8-4-4-4-12 form.
    `<instance uuid>` is `INSTANCE_UUID`, or `unidentified` without one.
  - **vector:** `isre`, the snapshot's state (above), as indices and values.
  - **payload:** `instance`, `id`, `digest`, `scope`, `span`, `machines`,
    `lamport` (`clocks.to.lamport`) and `body`. `body` is the snapshot's JCS
    serialization as a string, so `GET` returns exactly the bytes whose digest
    was computed.
- **One instance's points.** Every read and delete filters on `instance`, so
  instances sharing a Qdrant, or a collection, never see each other's
  snapshots. This is the parity hazard that once removed Qdrant from the
  engines, a shared collection answering differently per engine; the filter is
  what keeps it from returning.
- **Reads:** `GET` retrieves by point id. `list` scrolls every page of the
  instance's points, ordered as the memory store orders them
  (`clocks.to.lamport`, then id). `nearest` is a Qdrant query on `isre` with the
  instance filter and `limit`.
- **Failure.** If Qdrant is unreachable or answers an error, that request
  answers 503 `{"error": "snapshot store unavailable: <reason>"}`. Boot never
  fails, and no other route is affected.
- **The clock.** Qdrant is not a clock participant, so calls to it carry no
  `RE-Clock`, and storing a snapshot never moves the engine's clock.

### Acceptance (phase 2)

1. **Round trip, per runtime:** snapshot, `POST /api/engine/reset`, restore. The
   digest is identical, and the following steps are byte-identical to an engine
   that was never reset.
2. **Cross-runtime:** a snapshot from any runtime restores into the other two,
   and all three then commit byte-identical OSRE for the same stimulus. No
   runtime is the source of truth. Each restores each other's snapshots, 3-of-3.
3. **Self-verification:** for a captured K-line, re-establishing `activeBefore`
   and presenting its ISREs reproduces its OSREs (outside `sharedCells`) and ends
   in `activeAfter`, on every runtime.
4. **Corpus mismatch is refused** with 409, naming both fingerprints.
5. **With `RE_SNAPSHOT_STORE=off`**, every engine boots and passes the full
   regression suite.
6. A regression stage exercises 1–4 beside the arbiter and arbitration-retention
   stages.
7. **Restore then capture** (#904): a capture right after a restore is the
   restored snapshot byte for byte, from and into every runtime, its clocks
   naming the instance that committed the steps; a narrowed restore too.

---

## Gap Register

### Resolved gaps (v1.1.0)

| Runtime | Route | Resolution |
|---------|-------|------------|
| LSP RE | 8 routes (vectors/search, vectors, vectors/:id×2, sequences×4) | Promoted from dead `reality-routes` block into active route table |
| Scala RE | `GET /` | Added bare root handler outside `pathPrefix("api")` via outer `concat` |
| Scala PE | `GET /` | Confirmed present at `pathEndOrSingleSlash` outside any prefix |
| All | HealthKit/CareKit status+ingest semantic shape | Unified (see Semantic Contracts section below) |

### Open gaps

All routes listed in this spec's route tables are implemented by all three
runtimes, and the one open **payload** gap has since been closed. The snapshot
routes under "K-lines and runtime snapshots" are specified and not yet
implemented. They are kept out of the route tables for that reason (#287). It is kept here because the
register is the record of how a gap was settled, not only of which are open.

#### `GET /api/machines` — the sequence summary is not the same shape everywhere *(settled 2026-09-09)*

This route serves each machine's sequences in summary form rather than in full.
The runtimes disagree about what that summary contains:

| Runtime | `sequences[]` keys on this route | Emitted by | Before |
|---------|----------------------------------|------------|--------|
| CPP | `id`, `name`, `initialEventIds` | `reality.cpp`, `Machine::to_json` (non-`full` arm) | `id`, `name` |
| LSP | `id`, `name`, `initialEventIds` | `model.lisp`, `machine-json` (non-`full` arm) | `id`, `name` |
| Scala | `id`, `name`, `initialEventIds` | `Machine.scala` | unchanged |

**This is not internal augmentation, and the distinction is the point.** The
rule under "The observable boundary" permits a runtime to carry more than its
peers and directs the boundary to *filter* rather than replicate — but that rule
is about fields no consumer reads, which is what made `valuesPacked` a
non-issue (#208). `initialEventIds` has a consumer. The Scala Perception Engine
builds its machine corpus from this exact route and reads the key for
`provenance()`; `MachineCorpus.scala` states it outright — "everything comes
from `GET /api/machines` ... and each sequence's initial vector ids" — and falls
back to an empty vector when the key is absent. A Scala PE paired with a CPP or
LSP Reality Engine therefore reports an empty provenance trail and no error,
which is the failure mode this register exists to catch.

So the summary shape is a contract this document had never stated, and the three
runtimes answered it two ways.

**Settled the first way: `initialEventIds` is part of the sequence summary, and
CPP and LSP now emit it.** Both already computed the initial-event list on the
`full` path, so each change was small — `RealityEngine_CPP#91` made
`CriticalEventSequence::initial_vector_ids()` public for the summary builder,
and `RealityEngine_LSP#105` factored `sequence-initial-event-ids` out for the
same reason. The ids are id-sorted in all three, so the comparison has
something to agree on (#197).

The alternative — declaring the key out and fixing the Scala PE to source
provenance elsewhere — was rejected because the PE would then need a
full-detail request per machine to read one field.

Verified on a live `cpp:1,lsp:1,scala:1` universe over the full 1338-machine
corpus: all three emit the key on every machine, and the three-way comparison
finds no disagreement across 5112 sequences.
`RealityEngine_Machines/tests/integration/machine-summary-initial-events.spec.ts`
holds it there, asserting presence before agreement — three runtimes that all
omit the key agree perfectly.

Discovered by the tri-runtime comparison in
`e2e/tests/tree-to-pe-manager-equivalence.spec.ts` on 2026-09-08
(RealityEngine_CI#321), where it appeared as a 1563-byte difference on a route
nothing had declared byte-equivalent — which is the case for a declared surface
rather than a blanket hash: the same run raised two findings, and only this one
was a defect. `e2e/lib/parity-surface.ts` is where the
comparison now records what each captured surface is held to and why.

---

## Reality Event key names — migration complete

The theory has no vectors, only Reality Events. The domain type was renamed in
`#219`; `ISRE`/`OSRE` already carried the right language. Everything else was a
contract rather than a name, so it moved under a stated migration rather than a
sweep — `RealityEngine_CI#220`, in three layers, **all now complete**:

| layer | what | ended |
|---|---|---|
| 2 | response-body keys | tolerance removed in 2c |
| 1 | corpus schema keys | schema tightened to canonical only |
| 3 | the Qdrant collection | `reality-vectors` → `reality-events` |

The table below is kept as the record of what moved.

| old spelling | canonical |
|---|---|
| `inputVector` | `inputEvent` |
| `activeVectors` | `activeEvents` |
| `totalVectors` | `totalEvents` |
| `vectorDimension` | `eventDimension` |
| `matchedVectors` | `matchedEvents` |
| `activatedVectors` | `activatedEvents` |
| `initialVectorIds` | `initialEventIds` |

**Only the canonical spelling is accepted.** Each layer ran the same three
landings — tolerate, migrate, remove tolerance — and every one of them ended by
deletion rather than by deprecation. `EVENT_KEY_RENAME` is gone from
`parity_identity.py`; `at_either`, `jget-either` and the per-repository accessor
modules are gone; `RealityEngine_Machines/schemas/machine.schema.json` now *rejects* the old spelling with an
explicit `not: { required: [...] }`, because `additionalProperties: true` would
otherwise have left a legacy machine valid-but-ignored.

The tolerance was what let four runtimes move one at a time. Without it the
rename would have had to land in C++, LSP, Scala and the TypeScript PE
simultaneously, with the Manager UI, the CI stages and the MCP tools in the same
window, or every parity run between the first merge and the last is red for a
reason that is not a divergence.

**What the migration was actually guarding against.** Not incompatibility — a
missed read. Every reader of these keys used a `.get()` with an empty default,
so a reader looking for a spelling that had moved returned an empty list and
reported success. Nothing threw. The defects this rename produced were found by
comparing counts, never by a test going red: a binding derivation that dropped
178 output-actor bindings with its full suite green, a generator that emptied
`semantic-bus-registry.json` of 1,276 lines, a checker that certified "70
machines scanned, 0 violations" over a corpus it could not see, a PE that
created 0 sources instead of 1,328 and logged `errors=0`. A corpus-load count
across all four runtimes is the check that catches this class, and it gated
every landing.

Language-level data structures — `std::vector`, the C++ `Vector` alias, Scala
`Vector[Double]`, `vector-push-extend` — are not Reality Events and were never
touched. Neither were the `/api/vectors` route segments or Qdrant's own
`"vectors": { size, distance }` collection body.

`POST /api/perceptual-simulation/configure/chunk` was once listed here too, as
"numeric vectors". That exemption was withdrawn on 2026-10-01: the chunk carries
the input sequence's Reality Events, and its field is `events` (RealityEngine_CI#489).

## Quorum is 5-of-5

**All five voters — C++, LSP, Scala, Rust and Go — must agree, or the signature
is a disagreement** (5-of-5 since 2026-12-09, RealityEngine_CI#839; 3-of-3
among C++, LSP and Scala before). There is no majority rule, no reference
runtime and no designated baseline. A 4-1 split is a disagreement, not a
decision.

The TypeScript PE conforms to the agreed contract; it is not a vote. Manager
follows it.

The full rule, with the reasoning and the conformance checklist a harness is
held to, is **`docs/QUORUM_CONTRACT.md`**. It is binding on every harness that
compares runtimes, and the Participation States below are how a runtime declines
to take part without being counted as agreement.

Why a majority is not enough, in one case: on `GET /api/machine-graph` the LSP
and Scala runtimes emitted identical bodies and C++ emitted a different one at
*identical byte length* — the same six edges in map order rather than canonical
order (#349, `RealityEngine_CPP#94`). Two agreed. They were correct only by
accident of which defect happened to exist, and under a majority rule the result
reads as consensus.

---

## Participation States

**A surface that will not answer must say so. Silence is not a state.**

Every integration-backed surface reports one of these when asked to take part in
a lane. The set is closed: a caller may switch on it exhaustively, and a value
outside it is a contract violation rather than an extension point.

| State | Means | Conforming? |
|---|---|---|
| `active` | Participating; answers are real. | yes |
| `not-configured` | The integration is implemented but this deployment gave it nothing to talk to — no broker, no endpoint, no credential. | yes |
| `not-active` | Configured and reachable, deliberately not participating in this lane. | yes |
| `unsupported` | This runtime does not implement the surface at all. | yes |
| `unavailable` | Configured and expected to participate, but could not — the dependency is down or erroring. | **no** — a finding |

### Why the vocabulary exists

`not-configured`, `not-active` and `unsupported` are all *conforming* answers, and
they are not interchangeable: they say, respectively, that the deployment
withheld something, that the lane withheld something, and that the runtime never
had it. `unavailable` is the only one that means something is wrong.

**A runtime that simply returns nothing is none of these, and that is the
defect.** Absence and refusal are indistinguishable at the wire, so a comparison
across runtimes reads both as "no disagreement" — which is how a Scala PE paired
with a C++ engine reported an empty `provenance()` audit trail with no error
(#321), how a bootstrap counter divergence rode along as an allowance, and how a
trajectory exclusivity check disabled itself without saying so (#307). Each was
one surface staying quiet where it should have declared.

### Reporting

- `GET /api/health` carries the state per integration it owns.
- A comparison gate records the declared state alongside each signature, so a
  skipped surface is auditable rather than merely absent from the output.
- **Where every runtime answers `unsupported` for a signature, that agreement is
  itself a result and must be reported as one**: it says the shape is
  unimplemented everywhere, which is a real and useful fact about the surface —
  a gap in the contract rather than a gap in one engine. Reporting it is how an
  unbuilt surface becomes visible instead of looking like a surface nobody
  happened to exercise.

### An unimplemented route answers `unsupported`

Owner ruling, 2026-10-31 (jateeter/RealityEngine_Rust#15). A route this
specification defines and a runtime does not implement answers **`501 Not
Implemented`** with the error envelope and two more keys:

```json
{
  "error": "GET /api/arbitration is not implemented by this runtime",
  "participation": "unsupported",
  "surface": "GET /api/arbitration"
}
```

- `surface` is the method and the route as this specification writes it
  (`:param` placeholders, not the request's values), so callers can match it
  against the route tables.
- `501`, not `404`: a 404 says the resource is absent on a route that exists,
  and a caller that reads only the status could not tell the two apart. It stays
  non-2xx, so a gate that reads a unanimous non-2xx as unanimous silence keeps
  working while runtimes adopt this.
- Only for routes this specification defines. A path it does not define is
  still a plain `404`.

---

## Response Shape Conventions

All runtimes must conform to these envelope shapes. Deviations are bugs in the runtime, not workarounds to implement in the Manager.

### Success envelope
```json
{ "success": true, "<resource>": { ... } }
```

### Error envelope
```json
{ "error": "<message>" }
```
HTTP status: 400 for bad input, 404 for not found, 500 for runtime error, 501 for a
specified route this runtime does not implement ("An unimplemented route answers
`unsupported`").

**A request body that is not valid JSON is bad input: `400` with the error
envelope** (owner ruling, 2026-11-01). It applies to every RE and PE route that
reads a JSON body: `{nope`, a truncated `[1,` and plain text alike answer
`400 {"error": "<message>"}`, with `Content-Type: application/json`. The message
is the runtime's own and is not compared; it names the parse failure and does not
expose the runtime's internals. A malformed body is never a `500`. The ruling
concerns a body the route reads. A route that ignores its body (`POST
/api/reset`) and a check a route makes before it reads the body (`PUT
/api/mqtt/mappings` without a bridge answers `409`) are unaffected.

Found on 2026-11-01 by sending three malformed bodies to ten PE routes on every
engine: C++ and LSP answered `500` (their parse error falls through to the
route's general handler; LSP's message is a Lisp stream or `ECASE` condition),
Scala answered `400` with akka-http's plain-text rejection rather than the
envelope, and RealityEngine_Rust answered `400 {"error": "invalid JSON body:
…"}`. Each RE parses bodies the same way as its PE.

### Health response
```json
{ "status": "healthy", "timestamp": 1748000000000, "version": "x.y.z" }
```

**This shape is authoritative** (owner ruling, 2026-10-31, RealityEngine_CI#610).
All five voters (C++, LSP, Scala, Rust, and Go) emit `{status, timestamp, version}`
on both RE and PE `GET /api/health` (plus optional `warnings` when store budgets
warn). `version` is a deliberate release value, not a build string. `timestamp`
changes on every call, so no gate compares health bodies byte for byte.

### Streaming events (SSE and WebSocket)

Both SSE (`/api/engine/stream`, `/api/events`) and WebSocket (`/ws`) deliver newline-delimited JSON event objects.

**RE stream** (`/api/engine/stream`): after every `POST /api/perceive`, the
step itself, exactly as that call returned it, with no wrapper:
- `{ "stepNumber": ..., "perceptualSpace": ..., ... }`

**The C++ signature is authoritative** (owner ruling, 2026-11-01). C++, Scala
and RealityEngine_Rust send the bare step. LSP wraps it as
`{ "type": "step-result", "step": { ... } }`, as this specification used to
say, and is brought to the bare form.

**PE stream** events each have a `type` field:

**PE stream** (`/api/events` and `/ws`):
- `{ "type": "state-update", ... }`
- `{ "type": "push-result", ... }`
- `{ "type": "agent.completion.received", ... }`
- `{ "type": "carekit.ingest", ... }`
- `{ "type": "mqtt-ingest", ... }`
- `{ "type": "dispatch-updated", ... }`

SSE framing: `data: <json>\n\n` with `: keepalive\n\n` every 15 s.  
WebSocket framing: RFC 6455 text frames; ping frames sent every 15 s on idle.

---

## Acceptance Smoke Test

A conformance script must make one request to each route listed in this spec against a running runtime instance and verify:
- HTTP status is not 404 (route exists)
- HTTP status is not 500 (handler is wired)
- Response body is valid JSON

Script location: `scripts/smoke-test.sh` (accepts `--target <url>` for RE and `--pe-target <url>` for PE).

---

## Semantic Contracts

Route parity (a route exists) is necessary but not sufficient. The following contracts specify the exact JSON fields each endpoint must emit and accept. Deviations are bugs in the runtime.

### Comparators: how a Reality Event element accepts an input cell

**Owner ruling, 2026-10-30 (RealityEngine_CI#606): the three engines are the
source of truth, and this is what they do.** A Reality Event accepts an input
symbol when every element accepts its cell; the elements are ANDed.

| `comparatorType` | accepts when | `threshold` default |
|---|---|---|
| `gte` (the default) | both sides are binarized at `t` and agree: `(input ≥ t) == (value ≥ t)` | 0.5 |
| `equals` | `input == value`, exactly | — |
| `threshold` | `abs(value − input) ≤ t` | 0.1 |
| `pattern` | `1 − abs(value − input) ≥ t` | 0.5 |

- `t` is the element's own `threshold`, else the default in the table. No
  engine-wide or machine-wide threshold enters the comparison.
- `custom` is accepted as an alias of `equals` by all five voters.

#### The comparator names, and what a load does with any other *(1.6.0)*

*Owner, 2026-12-14.* These five names are the whole list. A `comparatorType`
on an element, or a machine's `matchAlgorithm`, names one of them; the match is
case-insensitive.

| name | status |
|---|---|
| `gte` | implemented (table above) |
| `equals` | implemented |
| `threshold` | implemented |
| `pattern` | implemented |
| `custom` | **named but not implemented**: no comparator has been defined for it, and every voter matches it as `equals` |

No other name is valid. In particular `exact`, which Scala alone once read as
`equals`, is not on the list.

**For now a load warns and goes on; it does not refuse.** The warning exists so
that a corpus needing a comparator the engines lack is found, not hidden.

- When an engine interns a machine (boot load, `POST /api/machines`,
  `POST /api/machines/json/import`) whose `matchAlgorithm` or any of whose
  elements' `comparatorType` is not one of the four implemented names, it
  loads the machine and logs one line per machine and distinct
  (field, name):

  ```
  comparator warning: machine <machine name>: matchAlgorithm "<name>" <reason>
  comparator warning: machine <machine name>: comparatorType "<name>" <reason>
  ```

  `<reason>` is `is not implemented; matched as equals` for `custom`, and
  `is unknown; matched as gte` for any other name. `<name>` is written as
  declared.
- An unknown name is then matched as `gte`, the default at the bottom of the
  precedence: the element's `comparatorType`, else the machine's
  `matchAlgorithm`, else `gte`. An unknown element name is not skipped in
  favour of the machine's `matchAlgorithm`.
- Before 1.6.0 the voters split silently: C++ and Scala refused the machine
  (C++ threw from `comparator_from_string`, Scala from
  `ComparatorType.fromString`), while LSP, Rust and Go loaded it and matched the
  name as `gte`. The corpus on 2026-12-14 uses only `equals` (450 elements) and
  `threshold` (4), plus `gte` and `equals` as `matchAlgorithm`, so nothing in
  it warns.
- A request is not a load. An unknown name in a `comparatorType` posted to
  `/api/sequences` or a `matchAlgorithmOverride` on `POST /api/perceive` still
  answers `500`, as below.
- Precedence: the element's `comparatorType`, else the machine's
  `matchAlgorithm`, else `gte`. Each engine's loader copies the machine's
  `matchAlgorithm` onto every Reality Event; none reads a `matchAlgorithm` on
  the event itself, and no corpus event declares one. A route that takes an
  explicit comparator override applies it above all three.
- **The don't-care element `{"value": -1}` comes before all of this** *(1.5.0)*.
  It accepts every input cell, and no comparator, `matchAlgorithm` or override
  applies to it ("A machine's alphabets: every CES is a regular expression over
  them"). All five voters implement it (2026-12-12: RealityEngine_CPP#249,
  RealityEngine_LSP#247, RealityEngine_Scala#264, RealityEngine_Rust#118,
  RealityEngine_GO#70). Before them, `gte` read `-1` as "off" and `equals`
  never matched it.
- **An unknown comparator name answers `500`** with
  `{"error": "Unknown comparator type: <name>"}`, as C++ answers it (owner
  ruling, 2026-11-01). That covers a `comparatorType` posted to `/api/sequences`
  and a `matchAlgorithmOverride` on `POST /api/perceive`.
- **`gte` is not numeric `≥`.** Under `gte` a `0` means "this cell must be off",
  not "any input". The corpus is written that way: replayed under numeric `≥`,
  2,081 of 5,846 input sequences emit differently and 2,012 contradict their
  own declared outputs (RealityEngine_CI#672).

C++ `RealityEvent::match` (`src/reality.cpp`), LSP `match-element`
(`src/model.lisp`), Scala `RealityEvent.match`
(`models/RealityEvent.scala`), Rust `Event::matches` (`src/lib.rs`) and Go
`Event.Matches` (`internal/machine/machine.go`) implement exactly this table, and each also
computes a graded match score that is not part of the contract. The comparator
is the subject of a line of experiments whose stated goal is a quantum
resolution (RealityEngine_CI#672). Until one is agreed, this table is the
contract.

### Vectors

`/api/vectors` is a **JSON document store**, not a Reality Event constructor.
Settled here for RealityEngine_CI#288, where Scala did the other thing.

#### `GET /api/machines/json/:name` — the full form, or the list form on request *(owner, 2026-11-27; #886)*

The route loads a corpus file by basename into the running system and answers
`{"success": true, "machine": …, "message": "Machine loaded successfully"}`.
Which `machine` it answers was never stated, and five engines answered it three
ways: C++ and LSP the full form, Scala the list form (per sequence `id`, `name`,
`initialEventIds`), and Rust and Go a load summary with no `sequences`.

**Settled:**
- By default `machine` is the machine **in full**, exactly as
  `GET /api/machines/:id` serves it: every sequence with its `events`,
  `initialEventIds`, `outputEventIds` and `metadata`.
- With the universal control `machineJsonSummary` on, `machine` is the
  machine's **list form**, exactly as `GET /api/machines` lists it: the sequence
  summary above.
- `message` is `Machine loaded successfully` on every engine.

In regression both forms are compared across the voters. In the full form,
`outputEvents[].timestamp` is set aside: it is each engine's load time, an
instance fact. Settling the full form also aligned Scala's event serialization,
which `GET /api/machines/:id` and export share: an output event always carries
`provenance` (empty until a transition stamps it), and an element that declares
no `comparatorType` or `threshold` omits the keys rather than writing them as
`null`.

#### `POST /api/vectors`

Store the posted body verbatim under an id and hand it back:

```json
{ "success": true, "vector": "<the body you posted, plus \"id\">" }
```

- `id` is taken from the body when present, generated when absent.
- **Every other field in the body is preserved.** The runtime does not parse,
  validate or reshape the document — a field it has never heard of comes back
  unchanged, and is still there on a later search.
- The stored document is exactly what the response echoes.

#### `POST /api/vectors/search`

```json
{ "results": [ { "vector": "<the stored document>", "score": 0.97 } ] }
```

Scoring reads the numbers out of the stored document: the `vector` array when
present, otherwise `elements[].value`. Selection is **first-k above threshold in
id order** — not top-k by score. Documented at the implementation in each
runtime.

#### `GET /api/vectors/:id` — internal, and engine-scoped

- present in this engine's store → `200 {"vector": <the stored document>}`
- absent → `404 {"error": "Vector not found"}`

**A vector id is only meaningful inside the engine that minted it.** Each runtime
keeps its own store, so the same id can name different documents on different
engines, or exist on exactly one. A bare `/api/vectors/:id` therefore answers
from whichever engine the request reached, and the caller cannot tell which
answer they got.

So this route is the **internal** surface. The external read is engine-qualified,
on the Manager:

```
GET /api/engine/:engineId/vectors/:vectorId
GET /api/engine/:engineId/sequences/:sequenceId
```

Those resolve the engine by instance id and proxy to that engine's own route. An
unknown instance is refused, never substituted — the same rule the
`X-RE-Instance` binding follows. A 404 from the engine is passed through with
the engine named, so "no such id" stays distinguishable from "not on this
engine".

The same scoping applies to `GET /api/sequences/:id`, which has always had this
ambiguity and is likewise internal.

Before RealityEngine_CI#397 the vector route was a stub in all three runtimes:
it returned `200 {"message": "Vector retrieval endpoint", "id": …}` for every
id, including ids that existed nowhere, so a caller read "not found" as "found".
It was byte-equivalent across the three while carrying no information, which is
why parity checks never flagged it.

#### Why this shape

C++ and LSP already agreed on it, which is the usual tiebreak, and the companion
`GET /api/vectors/:id` is a stub in all three runtimes — so this family is a
plain store rather than part of a retrieval API that would justify a typed
model. "Store what you were given, hand it back with an id" is also the only
shape under which an unknown field survives, which is what makes the route
usable by callers the runtime does not know about.

Scala previously read `elements` and `isInitial`, constructed a `RealityEvent`,
returned `RealityEvent.toJson` — carrying `isActive`, `matchCount` and the rest
— and **stored nothing**. Two consequences: the response could not pass byte
equivalence, and a POST followed by a search found the document on C++ and LSP
and never on Scala.

### Perceptual simulation state

#### `GET /api/perceptual-simulation/state`

```json
{
  "state": {
    "perceptualSpace": [0, 0, 1, 0],
    "currentStep": 0,
    "isRunning": false,
    "machines": [ { "id": "...", "name": "...", "...": "as GET /api/machines" } ]
  }
}
```

- **The payload is nested under `state`.** Consumers read
  `state.perceptualSpace`. The owner ruled C++ and Scala's shape correct
  (RealityEngine_CI#453). LSP returned `{running, dimension, perceptualSpace}`
  flat until RealityEngine_LSP#140, so every consumer reading
  `state.perceptualSpace` (localAIStack's health readers among them) saw
  nothing from it.
- `perceptualSpace`: the full vector, length equal to the engine's current
  dimension.
- `currentStep`: integer, the number of `POST /api/perceptual-simulation/step`
  calls since the last reset. Pushes (`POST /api/perceive`) do not advance it.
- `isRunning`: boolean, set by `start`, cleared by `stop` and `reset`.
- `machines`: every loaded machine, in canonical order, each serialised exactly
  as `GET /api/machines` serialises it.
- Scala additionally emits a top-level `"success": true`. That is additive and
  permitted; a consumer must not depend on it, because C++ and LSP do not emit
  it.

Held N-of-N by
`RealityEngine_Machines/tests/integration/perceptual-simulation-state-quorum.spec.ts`.
The behaviour behind `currentStep` (what a step does with a configured input
sequence) still diverges on LSP: RealityEngine_LSP#141.

### HealthKit Integration

#### `GET /api/integrations/healthkit/status`

All runtimes must return:

```json
{
  "bridgeId":              "healthkit-ios-bridge",
  "enabled":               true,
  "tokenConfigured":       false,
  "nativeAppRequired":     true,
  "nativeWorkOutsideRepo": true,
  "registryKey":           "healthkit:<typeIdentifier>",
  "statusEndpoint":        "/api/integrations/healthkit/status",
  "ingestEndpoint":        "/api/integrations/healthkit/ingest",
  "contract": {
    "transport":    "https",
    "singleSample": ["type", "value", "sourceName"],
    "batchSamples": ["bridgeId", "samples[]"],
    "auth":         "none"
  }
}
```

`tokenConfigured` is `true` when `HEALTHKIT_BRIDGE_TOKEN` is set; `auth` becomes `"bridgeToken"` in that case.  
Field `enabled` reflects `HEALTHKIT_ENABLED` env (Scala) or `true` always (CPP/LSP — routes are always active).

**Removed fields (no longer emitted):** `tokenRequired`, `configured`, `bridgeEndpoint`.

#### `POST /api/integrations/healthkit/ingest`

**Request — single sample (flat body):**
```json
{ "type": "HKQuantityTypeIdentifierHeartRate", "value": 72.0, "sourceName": "Apple Watch" }
```

**Request — batch:**
```json
{ "bridgeId": "healthkit-ios-bridge", "bridgeToken": "<token>", "samples": [ { "type": "...", "value": 72.0 } ] }
```

**Token auth rules (all runtimes):**
- If `HEALTHKIT_BRIDGE_TOKEN` is unset: ingest is accepted with no auth check (no-token / dev mode).
- If set: body must contain `bridgeToken` (primary) or `token` (secondary alias). Bearer `Authorization` header is **not** accepted.
- Missing / wrong token → `401 Unauthorized`.

**Mapping lookup order (two-level registry):**
1. Explicit `sourceMappingId` or `mappingId` field in the sample, if present.
2. `healthkit:<type>:<sourceName>` if `sourceName` is non-empty.
3. `healthkit:<type>` (generic fallback).

**Response:**
```json
{
  "success":  true,
  "bridgeId": "healthkit-ios-bridge",
  "resolved": [ { "resolved": true, "sensorId": "...", "type": "...", "sourceMappingId": "...", "values": [...], "ttlMs": 3600000 } ],
  "unmapped": []
}
```

HTTP status: `200` (all resolved) · `207` (mixed) · `400` (all unmapped).

**Unmapped entry shape:**
```json
{ "unmapped": true, "type": "...", "sourceName": "...", "reason": "no registry mapping (declare healthkit:<type>[:<sourceName>])" }
```

---

### CareKit Integration

#### `GET /api/integrations/carekit/status`

```json
{
  "bridgeId":               "carekit-ios-bridge",
  "enabled":                true,
  "defaultSourceMappingId": "carekit-task",
  "tokenConfigured":        false,
  "nativeAppRequired":      true,
  "nativeWorkOutsideRepo":  true,
  "registryKey":            "carekit:<sampleType>",
  "statusEndpoint":         "/api/integrations/carekit/status",
  "ingestEndpoint":         "/api/integrations/carekit/ingest",
  "contract": {
    "transport":    "https",
    "singleSample": ["bridgeId", "sampleType", "sourceMappingId", "values"],
    "batchSamples": ["bridgeId", "samples[]"],
    "auth":         "external-transport"
  }
}
```

`auth` becomes `"bridgeToken"` when `CAREKIT_BRIDGE_TOKEN` is set.

**Removed fields:** `tokenRequired`, `configured`, `bridgeEndpoint`.

#### `POST /api/integrations/carekit/ingest`

Same token auth rules as HealthKit. Same no-token / dev mode behavior.

Top-level body fields are merged into each batch sample (sample keys win); `samples`, `bridgeToken`, `token` are stripped from the merge.

**Response:**
```json
{
  "success":  true,
  "bridgeId": "carekit-ios-bridge",
  "results": [ { "success": true, "sampleType": "...", "sourceMappingId": "...", "sensorId": "...", "taskId": null, "carePlanId": null } ]
}
```

HTTP status: `200` (all ok) · `207` (partial failures).

---

## Out of Scope

The following routes appeared in the locked historical prototype surface
that has been replaced by Scala, but are not part of the canonical surface and
must not be implemented in CPP, LSP, or Scala:

- `GET /api/mqtt/example`
- `GET /api/integrations/healthkit/example`
- `GET /api/integrations/carekit/example`
- `POST /api/triggers/replay/:dispatchId`
- `GET /api/logs/ingest` (Loki-specific, Manager visualizer backend only)
- `GET /api/viz/*` (Manager visualizer backend only)

The Manager visualizer backend exposes `/api/pe/mqtt/*` proxy routes that
forward to the active Perception Engine (`GET /api/pe/mqtt/status`,
`GET /api/pe/mqtt/mappings`, `PUT /api/pe/mqtt/mappings`,
`POST /api/pe/mqtt/enable`, `POST /api/pe/mqtt/disable`). These are
Manager-internal forwarding routes and are not part of the runtime contract;
CPP, LSP, and Scala must not implement them.
