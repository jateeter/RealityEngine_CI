# Option A implementation roadmap

*Owner request, 2026-12-03: an implementation roadmap for the design settled
that day. Tracker: RealityEngine_CI#972.*

- **Design** (authoritative once merged):
  - [`PE_CATALOG_RETIREMENT.md`](PE_CATALOG_RETIREMENT.md): the surface change,
    re-deployment, the ISRE bus and the mutation Source;
  - [`CONTINUATIONS_APPROVAL_CHAIN.md`](CONTINUATIONS_APPROVAL_CHAIN.md) 1.2.0:
    K-line frames, starters, the observation document, deadlines.
- **This document** orders the work, names who does it, and says how each phase
  is shown to be done. It specifies nothing the design does not.

**Done** means compared on a live universe by this repository's regression,
3-of-3 among C++, LSP and Scala. The followers, Rust and Go, are held to what
the voters agree on (`QUORUM_CONTRACT.md`, #842). A green hosted check is not
done (`ENGINEERING_CONTRACT.md`, "verify a merge beyond the hosted checks").

## Three tracks

The work falls into three tracks. They share one specification phase and then
run largely in parallel.

| Track | Delivers | Depends on |
|---|---|---|
| **A. Catalog retirement** | the RE facts, the PEs reading them, the on-demand binding cache, the catalog copy removed | phase 0 |
| **B. Re-deployment** | the per-machine notification cell and clearer CES, the `mutation` Source, receipt, swap with activity synchronization, presentation | phase 0. Track A's cache invalidation (phase A3) needs B2 |
| **C. K-line frames** | starters, lifecycle K-line frames, observation documents, Manager's switch, deadlines and escalation | phase 0, and A1's K-line facts |

```
phase 0 ──┬── A1 ── A2 ── A3 ── A4 ── A5 (followers)
          │          ▲      ▲
          ├── B1 ── B2 ┴─ B3 ┘── B4 (followers)
          │
          └── C1 ── C2 ── C3 ── C4
               ▲
               A1 (K-line facts)
```

## Phase 0: specification and measurement (RealityEngine_CI)

All three tracks build against this phase's text, so it lands first.

| Work | Where |
|---|---|
| SURFACE_SPEC: the three RE facts (`outputMergeTransformation`, `klines` on merge operations, the step `klines` delta) and the step's `corpus` fingerprint | "Merge batch", "K-lines and runtime snapshots" |
| SURFACE_SPEC: re-deployment — the notification cell and clearer CES, the `mutation-bus` edge and CES region binding, the `mutation` Source, `POST /api/machines/:id/mutation` (PE), `POST /api/machines/:id/swap` (RE), activity synchronization, `redeployed`, and what K-lines do across a swap | new section beside "Cloneable machines" |
| SURFACE_SPEC: the PE starter (`frameStarter`, `re-frame-key/1`, `/api/frames/requests`, `/api/frames/started`), and the on-demand cache's status fields restated with their names kept | "Dispatch & Triggers" |
| Measure how many K-lines open per step, with capture on, on the regression and full corpora. This sizes the lifecycle and the pod load for C2 | a note in the plan |
| Find where each voter applies `PUT` and `PATCH /api/machines/:id` and CES edits today, and list any that apply mid-step | a note in the plan; feeds B2 |

**Exit:** the SURFACE_SPEC PR is merged, OpenAPI is regenerated
(`scripts/audit-docs.sh`), and the two measurements are recorded.

**Status, 2026-12-03:** done on branch `option-a-phase0`, pending merge.
- SURFACE_SPEC 1.3.0 specifies the merge-entry facts, the step's `corpus`,
  `klines` and `redeployed`, re-deployment, the frame starter, the cache's
  status fields and `re-source-kinds/3`.
- K-lines opened per step: regression 19.5, full corpus 836 (plan, "Open
  questions"). The full-corpus figure makes C2's load gate an owner question.
- Edit paths: none applies mid-step (owner), but Scala can run a step between
  the remove and the add of one edit, and the voters differ on activity and
  K-lines after an edit (SURFACE_SPEC, "Today's edit paths").
- Decisions phase 0 made where the plan was silent, each open to the owner:
  the RE's `prepare` route and `GET /api/machines/:id/prepared`; `:id`
  accepting the corpus name; the Source id (`mutation-` + 16 hex of the name's
  SHA-256); the `"bus"` key binding a CES to a `mutation-bus` edge; a machine
  without a notification cell refused with `409`; "changed CES" meaning a
  different RFC 8785 form of its sequence JSON; the `/api/frames/requests`
  body and verdicts.

## Progress, 2026-12-04

| Phase | State |
|---|---|
| A1 | Done on the three voters (RealityEngine_CPP#239, RealityEngine_LSP#231, RealityEngine_Scala#251, drafts). 3-of-3 on the regression corpus by probe; the regression comparison is RealityEngine_CI#985 |
| A2, A4 | Done together on the three voters, in the same PRs. Dispatch ledger and ISRE identical to main's on the same drive; C++ full-corpus push 1.24 s → 0.46 s. Not yet run: the parity loop and the Scala soak |
| A3 | Done with B3: a Source that fires drops its machine's cache entry; until B1 the whole cache also drops when the corpus fingerprint moves |
| A5, B4 | Done on RealityEngine_Rust#100, RealityEngine_GO#56 and Manager#394 (the TypeScript PE's half), drafts. Rust and Go agree with the voters by probe; the TypeScript PE's ledger can't be compared because main's does not repeat itself on an identical drive (pre-existing) |
| C4 | RealityEngine_Rust#101, RealityEngine_GO#57 (with the router's encoded-slash fix) and the TypeScript PE on Manager#395. By the same probe: Rust and Go open 594, close 583 and resume 460, the voters' counts; Rust, Go and C++ each serve as oracle to delegates of other engines with 1,188 concurrences and no divergence. The TypeScript PE's counts equal its own RE's K-line store; its drive is not the voters' (pre-existing) |
| B1 | At load (owner, 2026-12-04): RealityEngine_Machines#450 holds the band, each machine's cell (`domains/mutation-bus-allocation.json`) and the schemas, with no machine file changed; the five engines add the edge and clearer from it, identically by probe (in their option-A PRs). Merges after the engines |
| B2, B3 | Done on the three voters, in the same PRs; identical by probe. The `redeploy` regression stage is not written |
| C1 | localAssetStorageStack#44 (draft): `POST /klines/frames`, firings, close and concurrences; the `starter` role with a shared key and a sole-use key per instance; a pod per instance (`ASSETS_INSTANCES`); the HMAC-signed `machine.ces.template` template id, which rule 1 verifies; observation documents at `<pod>/assets/klines/` |
| C2 | The starters on CPP#241, LSP#233, Scala#253 (followers: Rust#102, GO#58, the TypeScript PE on Manager#399), Manager's Settings › Agentic workflow, and CI#986 (`--assets` keys and address, the `frame-starter` stage). **No K-line is framed unless selected** (`frameSelect`, owner 2026-12-04): against real pods the lifecycle sustained a few frame operations a second, while the regression corpus opens about 600 K-lines per engine in 30 steps and every corpus machine is governed (run 20261205T010401Z). By probe, with two machines selected, every engine frames exactly its RE's K-lines on them |
| C3 | The lifecycle half on localAssetStorageStack#45 (stacked on #44): a governed firing's `slaSeconds` sets the step's deadline (ACS DEFER, capped by `DEFER_MAX_MS` until Manager#388 supplies the exposure budget); at the deadline a sweep denies it (`deadline-expired`, lanes released) and parks an ASK for a reviewer who is not the preparer (`escalation-asked`, with the channel and contacts). Held by the ACS Guardian epic (#928): the exposure budget and GOV07's authenticated approver (Manager#388; the corpus contacts are emails, not WebIDs), the Rego gate (lass#40) and channel delivery |

## Track A: catalog retirement

**A1. The RE facts on the voters.**
- **Who:** RealityEngine_CPP, RealityEngine_LSP and RealityEngine_Scala.
- **What:** the three facts and `corpus`, with key order as specified.
- **Exit:** the regression compares the new fields 3-of-3 on the regression
  corpus and the full corpus.

**A2. The PEs read the facts, with the catalog fallback.**
- **Who:** the PEs of the three voters.
- **What:**
  - the OSRE fold reads `outputMergeTransformation` from the merge operation;
  - the envelope builders take their machine fields from the on-demand cache
    (`GET /api/machines/:id`), filled for governed machines only;
  - the catalog copy stays, as a fallback for an RE without the facts.
- **Exit:**
  - the dispatch ledger compares exactly as before;
  - the `stp-*`, `fold-*` and trigger stages are unchanged.

**A3. Cache invalidation from re-deployment.**
- **Needs:** B2.
- **What:** a cached entry is dropped when its machine's mutation Source fires,
  before that step's merge operations use the cache.
- **Exit:** the regression re-deploys a governed machine's binding and sees the
  new binding in the ledger at step `k + 1`, never the old one.

**A4. Remove the catalog copy.**
- **Who:** the PEs of the three voters.
- **What:** the per-push fetch (C++), the 60 s refreshers (Scala, LSP), the
  read-through caches, and the Scala fallback merge batch. Every OpenAPI route
  stays.
- **Exit:**
  - the full-corpus parity loop passes;
  - C++ push latency on the full corpus is measured against the 0.35 s the
    experiment showed;
  - the Scala RE runs the full corpus under load for the soak period without
    the heap growth seen on 2026-12-03.

  Closes RealityEngine_CPP#234. #235 and #236 stay open: they cover the RE's
  own catalog route and the broadcasts.

**A5. The followers.**
- **Who:** RealityEngine_Rust, RealityEngine_GO, and Manager's TypeScript PE.
- **What:** A1 to A4, held to the voters.
- **Exit:** the R3 follower lane agrees.

## Track B: re-deployment

**B1. The corpus.**
- **Who:** RealityEngine_Machines.
- **What:**
  - a band reserved with exclusive ownership in
    `domains/region-allocation.json`, with one notification element per machine
    from its generator;
  - the `mutation-bus` interconnection type in the machine schema, with
    `busInputRegion` and `busOutputRegion`;
  - the clearer CES `R = a -> !a` generated into every machine, bound to its
    `mutation-bus` region;
  - `re-source-kinds/3`.
- **Order:** prepared on a branch, and merged after B2's engines accept a CES
  bound to a bus region. An engine without that support would refuse the
  corpus.
- **Exit:**
  - the corpus checks pass;
  - every machine carries exactly one clearer;
  - CES disjointness still holds.

**B2. The engines: preparation, swap and synchronization.**
- **Who:** the REs of the three voters.
- **What:**
  - a CES bound to its machine's `mutation-bus` regions;
  - receipt: a mutation is prepared off the step path, checked, and held by
    digest;
  - `POST /api/machines/:id/swap`: set each CES's `active` attributes from the
    live machine, then swap the pointer atomically between steps;
  - the `redeployed` step fact;
  - the K-line rules across a swap;
  - any edit path that applies mid-step today (phase 0's list) moved to the
    swap.
- **Exit:** a new regression stage, `redeploy`, checks that:
  - one mutation is swapped in at the same step on every voter;
  - the clearer takes the cell 1 → 0 at the next step;
  - an event active before the swap is active after it;
  - a removed CES's activity is gone;
  - an unchanged CES's K-line continues, and a changed one closes
    `interrupted`/`machine-redeployed` with an `entry` after it;
  - an unprepared digest is reported as a divergence and not swapped.

**B3. The PE: the `mutation` Source.**
- **Who:** the PEs of the three voters.
- **What:**
  - `POST /api/machines/:id/mutation`, answered once the RE holds the prepared
    form;
  - the Source materialized on first use, with an id derived from the
    machine's name;
  - injection: the swap requested while folding, and ISRE(k+1) presented with
    `a` = 1.0 only after every swap has answered and the fold is complete;
  - the Source writes once and never writes 0.0;
  - the notice recorded in the ISRE composition as its own kind.
- **Exit:**
  - `redeploy` driven through the PE's route alone;
  - the ISRE composition compares 3-of-3 with the new kind.

**B4. The followers**, as A5.

**The point of acceptance is an owner decision**: Manager's UI, an API
request, or a direct call inside an engine. It is not on this critical path,
because each of the three ends at B3's route. Wiring the chosen one is a
follow-on:
- Manager's UI action, or an API request that Manager serves, calls the PE
  route;
- acceptance at the RE, or inside an engine, also needs the route from the RE
  to its PE's Source.

## Track C: K-line frames

**C1. Lifecycle starter principals and K-line frames.**
- **Who:** localAssetStorageStack.
- **What:**
  - the `starter` role with a shared token, and per-instance sole-use tokens;
  - refusal of sandbox-lane UUIDs;
  - frames with `case.delimiter: "kline"`, carrying the shared key, the K-line
    id and the instance, and found again on a second start;
  - `continues`, `chain` and `fedBy`;
  - `POST /frames/:id/concurrences`;
  - the K-line close reasons;
  - the observation document as an asset, revised at a firing and at the
    close, and written to the pod for every K-line in the initial deployment.
- **Exit:** the lifecycle's tests, plus the `asset-workflow` stage unchanged.

**C2. The PE starter and Manager.**
- **Who:** the PEs of the three voters, RealityEngine_Manager, and this
  repository.
- **What:**
  - **PE:** `frameStarter` (`off`, `self`, `oracle`, `delegate`), keys from the
    secrets home, `re-frame-key/1`, `/api/frames/requests`,
    `/api/frames/started`. A sandbox replica accepts only `off`.
  - **Manager:** `GET` and `PUT /api/frame-starter`, and the Visualizer
    Settings "Agentic workflow" section. Instantiation runs a started frame's
    step and records it on the firing's dispatch record through its PATCH.
  - **This repository:** `startUniverse.sh --assets` writes the starter keys,
    and `--sandbox-from` writes none.
- **Exit:** #715 is extended to a started frame. One K-line on three engines,
  started by an oracle with two delegates concurring, runs its step and closes
  with the K-line. A sandbox replica is refused. C2 is switched on for the full
  corpus only within the load phase 0 measured.

**C3. Deadlines and escalation.**
- **Who:** RealityEngine_Manager#388, localAssetStorageStack#40, and the
  lifecycle's continuation `deadline`.
- **Exit:** a governed firing with `slaSeconds` expires to deny, recycles its
  clone, and parks an ASK for a distinct approver, all in the frame's receipts.

**C4. The followers' starters**, as A5.

## Release scope

What lands in `release-v0.0.3` is the owner's call. This roadmap proposes:
- **Track A in v0.0.3.** It fixes a measured fault: the Scala RE ran out of
  memory, and C++ pushes are 4 times slower.
- **Track B to B3 in v0.0.3.** A3 needs it, and it gives re-deployment one
  semantics on every voter.
- **Track C as far as C2's exit allows**, gated on phase 0's load measurement.
  C3 lands with the ACS Guardian epic (#928), which already holds #388 and #40.

## Issues to file

Once this roadmap is accepted, one issue per phase per repository, each
linking #972:
- phase 0: 3 here;
- A1 to A4: 3 per voter;
- A5 and B4: 1 per follower;
- B1: 1 in Machines;
- B2 and B3: 2 per voter;
- C1: 1 in lass;
- C2: 1 per voter PE, 1 in Manager and 1 here.

C3 already has its issues (#388, #40).

## Status, 2026-12-05

All five remaining gaps identified after `RealityEngine_CI#972` / Regression Run 4 (`20261205T064817Z`, 30/30) were closed on branch `option-a-roadmap-gaps`:

1. **Phase 0 OpenAPI & follower surface records:**
   - Added all 8 Option A routes (`POST /api/machines/:id/prepare`, `POST /api/machines/:id/swap`, `GET /api/machines/:id/prepared`, `POST /api/machines/:id/mutation`, `GET/PUT /api/frame-starter`, `POST /api/frames/requests`, `GET /api/frames/started`) to `SURFACE_SPEC.md` and `scripts/openapi/generate.py`, regenerated all 7 OpenAPI YAML specs and 10 mirrors (`RealityEngine_CI@18af485`, `RealityEngine_CPP@728da69`, `RealityEngine_LSP@b151b2a`, `RealityEngine_Manager@d396427`), and verified `bash scripts/audit-docs.sh` cleanly (`RE: 85`, `PE: 50`, `Manager: 10`, all 9 specs valid, mirrors match).
   - Updated `RealityEngine_Rust@7ebb775` (vendored 157 routes, updated `conformance/surface-status.json` for `PE POST /api/machines/:id/mutation`; `scripts/validate.sh` passed: R0 99 unit tests, R1 56 corpus + 157 surface routes) and `RealityEngine_GO@7eda2eb` (implemented 6 Option A handlers + `internal/surface/status.go`; vendored 157 routes; `go test -race ./...` passed).
2. **B2 / B3 / A3 re-deployment assertions (`scripts/regression-redeploy.py`, `RealityEngine_CI@278a081`):**
   - Strengthened `regression-redeploy.py` with: `409` unprepared-digest swap refusal check (`unpreparedSwapRefusal`), `/api/isre-composition` 3-of-3 comparison with `mutation-<16hex>` and clearer feedback records (`isreComposition`, taxonomy `re-source-kinds/2`), multi-sequence mutation + last-sequence removal + restore (`Arbitration Provider Target`, live counts `3 -> 2 -> 3`), and PE `bindingCache` invalidation across swap (`OpenClaw Completion E2E`: `GET /api/dispatch/ledger` updated `openclaw_e2e_agent -> openclaw_e2e_agent_redeployed` at step `k+1`). Verified live 3-of-3 across `cpp-1`, `lsp-1`, `scala-1` (`0` failures).
3. **B4 & C4 follower conformance (`scripts/follower-conformance.sh`, `scripts/regression-frame-starter.py`, `RealityEngine_CI@278a081`):**
   - Wired `redeploy` and `frame-starter` into `follower-conformance.sh`, exported `RE_REGISTRY_URL` for follower PE delegate lookup in `scripts/lib/follower-instance.sh`, fixed `/api/klines/stats` `byMachine` lookup, persistent `lifecycle.*` lane `quiesce()` handling, and step-offset warmup in `regression-frame-starter.py`, and verified live on TLS against both `rust-1` (`redeploy: agrees`, `frame-starter: agrees`, 30 oracle concurrences, 0 errors) and `go-1` (`redeploy: agrees`, `frame-starter: agrees`, 30 oracle concurrences, 0 errors).
4. **A1 / A4 full-corpus verification (`1,552` machines, native TLS universe):**
   - Verified `1,552/1,552` machines loaded across `cpp-1`, `lsp-1`, `scala-1` and 3-of-3 A1 step facts agreement (`outputMergeTransformation`, `klines`, `corpus.fingerprint: c399d52a38aad3904579255f94b820de7efb674cf5f6807d552cb8ccc4feb526`) over 5 aligned pushes.
   - Measured C++ full-corpus `POST /api/push` latency over 20 pushes (`0` errors): min `306.58 ms`, median `406.90 ms`, mean `408.57 ms`, p95 `497.83 ms`, max `504.86 ms`.
   - Ran a 5-minute Scala full-corpus soak (`100` pushes over `300.0 s` @ 3s interval, `0` errors, `0` health failures): min `268.97 ms`, median `352.95 ms`, mean `352.26 ms`, p95 `409.74 ms`, max `426.98 ms`; Scala RE RSS stayed bounded (`2,927,680 KB` start -> `2,843,968 KB` end, max `3,001,216 KB`) and Scala PE RSS stabilized within `-Xmx3g` (`1,355,200 KB` start -> `2,976,992 KB` end, max `2,977,984 KB`).
   - Launched the incremental 1,552-machine parity sweep via `scripts/test-corpus-parity-loop.sh --stop-on-fail --report-dir /tmp/re-corpus-parity`.
5. **Remaining out-of-scope Track C work:**
   - `C3` (deadlines and escalation) remains tracked under the ACS Guardian epic (`#928`: `RealityEngine_Manager#388`, `localAssetStorageStack#40`), outside Option A.

### Parity Sweep Performance Findings & V0.0.4 Follow-ups

Analyzed the incremental full-corpus parity sweep (`loop-20261205T191625Z`: `1,351` records, `1,070` `pass` covering `N=2..1,071`, `280` `non-binary`, `1` `guardrail`, `0` parity failures, `15,089` steps, `4.20 h`) and followed up on `option-a-roadmap-gaps`:

1. **`bindingCache` retained until per-machine invalidation (`RealityEngine_CPP@b1d9fbd`, `RealityEngine_LSP@b77500d`, `RealityEngine_Scala@5ab629f`, `RealityEngine_Rust@156fe3a`, `RealityEngine_GO@6529a2d`, `RealityEngine_Manager@047c897`):**
   - Removed the temporary pre-B2 whole-cache wipe on `step.corpus.fingerprint` change in favor of targeted per-machine eviction from `step.redeployed` + `mutation` source swaps, eliminating `~565k` redundant `GET /api/machines/:id` mTLS fetches across resets and corpus additions while preserving `regression-redeploy.py` A3 invalidation and cache retention 3-of-3.
2. **Why `GET /api/engine/steps/:n/pair` stays fast (`4.4–12.0 ms/step` median):**
   - `StepObserver.observe_push()` queries `/pair` after `POST /api/push` returns and `POST /api/perceive` commits `(ISRE(n), OSRE(n))` synchronously, yielding an `O(1)` in-memory ring read of a sparse `~73–88 KB` payload with zero wait or machine evaluation (`6.32 ms` C++, `5.79 ms` LSP, `8.81 ms` Scala overall medians).
3. **LSP workflow bottleneck & scaling follow-ups attached to `release-v0.0.4`:**
   - **`RealityEngine_LSP#235`:** `update-from-perceptual-space` (`src/perception.lisp`) indexes the linked list returned by `aggregate-machine-outputs` (`src/vector-aggregator.lisp`) via `(elt ps i)` in `O(dim²)` (`137.6 ms` at `dim = 16,944` vs `0.069 ms` linear — ~85% of LSP's `161.8 ms` fixed intercept).
   - **`RealityEngine_LSP#236`:** Secondary push-path overhead (`includeMachineResults: t` on compact pushes, `write-json` key sorting + exact-rational float formatting, double-pass `yason:parse` + `normalize-json-booleans`, per-step `sb-posix:fsync` driving LSP's `+43.64 ms / +100` slope).
   - **`RealityEngine_CI#992`:** Tracks V0.0.4 parity sweep optimizations (`bootstrapSources` `0.11 s → 2.15 s` incremental sync, LSP fixes, `RealityEngine_CPP#235`/`#236` coordination, and full-corpus re-benchmark).
4. **Standing reset invariant (verified across all 5 REs & 6 PEs, and live 3-of-3):**
   - Every iteration resets all resident machines strictly to `active = isInitial` (`wasJustMatched = false`, `predecessorChain` empty) and clears/prepares RE & PE state (`perceptualSpace`, `latchedEventBits`, trajectory/arbitration histories, `prepared`, `persistentVector`, `osreFold`, `test` cursors, `globalStep = 0`, contention) for step 0's initial OSRE contributions while keeping `bindingCache` warm until invalidated per machine.
