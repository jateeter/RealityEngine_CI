# K-line uniformity roadmap

*Owner request, 2026-11-29: a roadmap of work to make every engine's K-line
support uniform, and then the work itself. Tracker: RealityEngine_CI#911.*

**Uniform** means every engine that records K-lines does so by the same rules,
from the same contract, and that a regression stage proves it:

- the three voters (C++, LSP, Scala), compared 3-of-3;
- the two followers (Rust, Go), held to what the voters agree on (#842).

The contract is SURFACE_SPEC "Windows: what bounds a K-line" and "CESs are
disjoint" (owner, 2026-11-28 and 2026-11-29; merged in #913). Today all five
engines record episodes only, as `re-kline/1`. Manager's TypeScript PE is not a
party: it talks only to Manager, and its part in K-line work is observational
and operational (owner, 2026-11-29).

## Where every engine stands

All five engines record `re-kline/2` windows, phases 1 and 2, as of
2026-11-29. Manager's TypeScript PE is out of scope (observational only).

| | C++ | LSP | Scala | Rust | Go |
|---|---|---|---|---|---|
| `re-kline/1` episodes, store, routes, bundles | ✓ | ✓ | ✓ | ✓ | ✓ |
| PE half (`re-isre-composition/1`) | ✓ | ✓ | ✓ | ✓ | ✓ |
| CES disjointness refused at boot and on POST | ✓ #221 | ✓ #215 | ✓ #235 | ✓ #91 | ✓ #47 |
| `re-kline/2`, phase 1 | ✓ #221 | ✓ #215 | ✓ #235 | ✓ #91 | ✓ #47 |
| Phase 2: flow windows | ✓ #223 | ✓ #217 | ✓ #236 | ✓ #92 | ✓ #48 |

Contracts: Machines#357 and #358. Readings: CI#920 (1-13) and #922 (14-21).
Stage: CI#921 and #924.

**Verified so far:** each engine's own tests, and the stage's fixture checks
run live against REs launched from the PR branches: all 11 pass 3-of-3, and
the fixture K-lines agree record for record.

**Full regression, 2026-11-30** (local run `20261130T165046Z`, main, the
regression corpus (44 machines, `config/regression-corpus.txt`),
`--follower rust,go`):

- **K-line half: passes 3-of-3.** Each voter has 5263 K-lines. Parity keys
  and K-line records differ in 0 cases, for both cpp–lsp and cpp–scala.
- **Window checks:** all 11 pass on cpp, lsp and scala, with 0 fixture
  differences.
- **The stage still fails, on its PE half only.** The LSP PE's ISRE
  compositions differ from C++ and Scala at `.sources` (120 of 151, from
  step 0); C++ and Scala agree. This is outside the window rules and is
  tracked in #906. Root cause: a stale sensor wrote nothing instead of zeros
  (LSP#219).
- **Followers:** rust-1 and go-1 agree on all 13 compared stages.
  `kline-boundaries` is `not-compared` for both. The follower lane read
  the boot label (`standard-deployment`) rather than the regression
  manifest, so it skipped the stage (fixed in #937).
- **Sandbox:** the `sandbox` stage fails a corpus fingerprint check, because
  the stages before it intern machines at runtime, the K-line fixtures among
  them. This is filed as #935.

**Still to do:**
- LSP#219 (#906), so the stage passes, and #937, so the follower lane
  compares it.
- A regression run with `--follower rust,go` after both merge, so the stage
  is compared for Rust and Go (#842).

## Work items

Each item is one PR per repository, merged once its checks pass. The order is
the spec's: contracts first, then the voters, then the followers, then phase 2.

### W0. Pin the rules five engines must compute alike (RealityEngine_CI)

A rule that leaves room for interpretation splits the voters. These are
written into SURFACE_SPEC before any engine code:

1. **The interest projection.** `ISRE_k|M` and `OSRE_k|M` are the focal
   machine's input region and output region. The histogram is built step by
   step while the K-line is open (processing order, step 5), before its scope
   is resolved at close, so it doesn't depend on contributor resolution or on
   the ring surviving a shutdown.
2. **The rest reference.** `r = open.step - 1` when that step was committed
   since the last boot, reset or capture start, else `null` and the zero pair.
3. **When continuations open.** Continuation and `feedback` K-lines open at the
   start of step `n + 1`, beside entries, so their held events are applied at
   `n + 1`. Read as written, the processing order would open them after that
   step's advance, and they would skip it.
4. **Feed.** Machine `A` feeds `B` at `k` when an operation of `A` in step
   `k - 1`'s `mergeBatch` overlaps `B`'s input region. The feeding member is
   the K-line that asserted for `(A, sequence)` at `k - 1`, for a sequence the
   operation names. This is the relation contributors already use.
5. **Entry after release.** An event released when its K-line completes stays
   active with no holder, so it opens an `entry` at the next step. This
   follows from the rule as written, and it is pinned here so that no engine
   treats it as an edge case.
6. **Smallest event id** means byte order of the UTF-8 id, as record order
   does everywhere else.
7. **Runs fold whole steps.** Step `k` folds into the run that ends at
   `k - 1` when its path entries (event, milestone, outputs, in order) and its
   pair (ISRE, OSRE, contributions) equal that run's. Every entry of the step
   takes the same `repeat`.
8. **The ring.** With `W = klineMaxSpan × (klineFeedbackHops + 1)` (1,024 steps
   by default), each engine keeps a step's ISRE and OSRE sparsely: the cells
   that are non-zero. A dense ring at the corpus's 16,944 cells would hold
   about 270 MB.

9. **`fedBy`** lists every member, of any chain, that fed the K-line's machine
   at its open step.
10. **A continuation is the same member:** it keeps its predecessor's chain,
    and has `fedBy: []`.
11. **A join** needs a feeding member on another machine, a CES new to the
    chain, and no feeder downstream of the joining machine.

12. **Order on one step:** continuations and `feedback` K-lines, then entries,
    then departures, each by the smallest event id held.
13. **An export stops at the format change**, so each bundle has one format.

The owner may overrule any of these. Each one is marked in the spec as an
implementation reading.

### W1. Contracts (RealityEngine_Machines)

- Add `schemas/re-kline-v2.schema.json` and `re-kline-bundle-v2.schema.json`
  beside the `/1` schemas, which stay for the archive. `re-kline-event/1` is
  unchanged.
- Add a disjoint-CES corpus gate: every role `(sequence, event id)` appears
  once in its sequence, and every `nextEventIds` entry names an event of its
  own sequence. Measured on 2026-11-29: no machine of the 1,571 violates it.
- Add the stage's fixtures as machine files under `tests/fixtures/kline/`, kept
  out of the corpus. The stage POSTs them, so no corpus shard moves:
  - a wired RS1 → RS2 chain, with RS2's output fed back into RS1;
  - a looping CES, `a(b+c)ac`, with a dwell;
  - a self-feeding machine;
  - a CES longer than a small `klineMaxSpan`.

### W2. CES disjointness on every engine (C++, LSP, Scala, Rust, Go)

- At boot, a machine whose CESs are not disjoint is not loaded. It is logged
  with the reason and reported among the load's refused machines.
- `POST /api/machines` and `POST /api/machines/json/import` answer 422
  `{"error": "CESs are not disjoint", "machine": …, "events": […]}`, and
  nothing is interned.

### W3–W5. Phase 1 on the voters (C++, then LSP, then Scala)

Each voter gains, in one PR:

- the `re-kline/2` record: `kind`, `open.reason`, `interest`, `window`,
  `continues`, `episodes`, `chain`, `fedBy`, and `repeat` on every path and
  pair entry;
- the openings `entry`, `continuation` and `feedback`;
- re-entry into an initial event, and departure only from an initial event that
  no K-line holds;
- `completed` at the first match of any held final event, the smallest id when
  several match;
- the closes `windowed` and `fed-back`, at the spec's precedence;
- chains: join, root and `fedBy`;
- runs (W0.7);
- `klineMaxSpan` in `/api/engine/config` (default 256, in `[1, 65536]`),
  applied at open and carried in `window` and in the open-table checkpoint;
- a store that seals its segment when the record format changes, and
  `re-kline-bundle/2` exports;
- `GET /api/klines` filters `kind`, `openReason` and `chain`, and
  `/api/klines/stats` reports `byOpenReason` and `byKind`;
- unit tests for each rule, on the W1 fixtures.

C++ goes first. LSP and Scala follow it, so each difference is caught against a
working implementation, but no engine is the reference: the stage (W6) decides.

### W6. The regression stage (RealityEngine_CI)

`regression-kline-boundaries.py` moves to `re-kline/2`:

- the spec's parity key, with `continues`, `episodes`, `chain` and `fedBy`
  resolved to `(focal, open.step)`;
- `/1` records folded by W0.7 before any comparison;
- schema validation against `re-kline/2`;
- the spec's eight new checks, on the W1 fixtures, POSTed to each voter and
  deleted after.

`scripts/lib/kline_archive.py` accepts `re-kline-bundle/2`.

### W7–W8. Phase 1 on the followers (Rust, then Go)

The same items as W3–W5, then the follower lane (`follower-conformance.sh
--follower rust|go`) runs the W6 stage against what the voters agree on.

### W9. Phase 2: flow windows (voters, then followers, then the stage)

- `kind: "flow"`, the settled rest reference, `quiescent` closes and
  `episodes`;
- the controls `klineFlowCapture` (default `false`) and `klineQuietSteps`
  (default 3, in `[1, 1024]`);
- the stage compares flow K-lines 3-of-3, as for episodes.

### W10. Records

Update the config table, the CLAUDE.md files that describe K-lines,
`conformance/SURFACE_STATUS.md` for Rust and Go, and close #911 when phase 2
lands.

## Done when

- The `kline-boundaries` stage passes 3-of-3 on `re-kline/2`, with all eight
  new checks, on the regression corpus.
- The follower lane reports `agrees` for Rust and Go on the same stage.
- Phase 2 passes the same way.
