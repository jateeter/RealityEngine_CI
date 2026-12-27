# RealityEngine_Rust validation workflow

> **Rust is a voter since 2026-12-09** (owner, RealityEngine_CI#839;
> [`QUORUM_CONTRACT.md`](QUORUM_CONTRACT.md) v2.0). Every regression run starts
> it with the other four voters and holds it 5-of-5; R3, the follower lane, no
> longer runs it (`--follower rust` is refused). R0, R1 and R2 below stand as
> Rust's own additional validation. Where this document calls Rust a follower,
> it describes the period 2026-10-30 to 2026-12-09.

Owner decision, 2026-10-30: `RealityEngine_Rust` gets a Rust-specific
validation workflow that runs self-contained, and the full regression suite
runs on it on a much less frequent basis. This document is that workflow. The
exception to "peripheral CI stays minimal" that allows it is bounded in
[`ENGINEERING_CONTRACT.md`](ENGINEERING_CONTRACT.md), "The one exception".
Where Rust stands against the specifications is
[`RUST_RUNTIME_EVALUATION.md`](RUST_RUNTIME_EVALUATION.md); its role, a
non-voting conformance follower, is CI#607.

**Amended 2026-11-13 (owner):** release-v0.0.2 ships Rust, so the regression
suite includes it. R3 is the default of every native local regression run
(`--profile local`); `--no-follower` opts out. Rust still never votes: its
result stays out of the run's verdict and exit status.

**Amended 2026-11-14 (owner):** the 09:17 daily hosted run includes it too
(`--profile hosted` defaults `--follower rust`). It needs no localAI: the follower
lane's localAI slice runs only when the `localai_api` container is up, and the
hosted lane starts none, so it is skipped there.

**Amended 2026-11-18 (owner):** Rust is in the parity check, shown beside the
voters, and still non-voting. `summary.md` puts its verdict under each voters'
parity result it ran (`  - Follower rust-1 (non-voting): \`agrees\``). A Rust
divergence is reported there and in the follower section, and the run still
passes on the voters' 3-of-3.

**Amended 2026-11-22 (owner):** followers must agree with the voters, and a
Rust follower that does not blocks the release (RealityEngine_CI#842). This
supersedes the 2026-11-18 rule that a divergence leaves the run passing.
Rust still never votes. Shipping in release-v0.0.2 does not make Rust a
voter; promotion is the rule in `QUORUM_CONTRACT.md` section 1.

## The four tiers

| tier | what it is | where it runs | needs | proves |
|---|---|---|---|---|
| **R0** static | `cargo fmt --check`, `clippy -D warnings`, unit tests, release build, toolchain pin | hosted, `RealityEngine_Rust/.github/workflows/validate.yml` | the Rust checkout | it builds, lints and its unit tests pass |
| **R1** conformance | the current regression corpus (resolved by [`config/STANDALONE_CORPUS_CONTRACT.md`](../config/STANDALONE_CORPUS_CONTRACT.md): explicit env → sibling checkouts → runtime upstream fetch, never a stored copy or count), replayed through the HTTP router against what the corpus declares; and every route `SURFACE_SPEC.md` defines, probed for its implementation status | hosted, same workflow | the Rust checkout (+ runtime upstream fetch when siblings are absent) | Rust conforms to the current regression corpus, and the implementation status of every specified route is known |
| **R2** follower | Rust beside a live 3-of-3 universe as a non-voting extra RE+PE pair: the RE parity stages, the stages that push through each PE, plus the corpus declarations held against the three engines | local, `scripts/validate.sh r2` → `RealityEngine_CI/scripts/rust-conformance.sh` | sibling checkouts, a universe | Rust agrees with the voters on what it implements |
| **R3** full suite | `scripts/regression-test.sh` with Rust registered as a follower | local, from `RealityEngine_CI` | the whole workspace | the release candidate, Rust included, end to end |

Every tier reports availability, contract conformance and parity separately,
as the e2e rules require. A tier that could not run reports **unavailable**
(exit 3 from `validate.sh`), never a pass.

## Cadence

| tier | when | rough cost |
|---|---|---|
| R0 + R1 | every push and pull request on `RealityEngine_Rust` | ~2 min hosted; R1 itself is under a second |
| R2 | each phase exit of the repair plan (Rust#2), any Rust change to engine-visible behaviour before it is relied on, and weekly while Rust is under active development | a universe boot plus the follower lane's twelve stages |
| R3 | every regression run on native engines: `--profile local` (since 2026-11-13) and the 09:17 daily `--profile hosted` run (since 2026-11-14), and so every release candidate | the follower lane's twelve stages inside the full run |

**R3 blocks the release when Rust does not agree** (owner, 2026-11-22;
RealityEngine_CI#842). Rust never votes, but on a certifying run every parity
stage must record `agrees` for it. `differs`, `unsupported` or an unavailable
lane block the release (QUORUM_CONTRACT §1). Until #842 lands, the harness
reports this without failing the run. On the hosted lane, which starts no
localAI, the lane's localAI slice is not run for any engine and is reported as
not run.

These cadences are the starting point; changing them is an edit to this table.

## R1 in detail

`RealityEngine_Rust/tests/conformance.rs`, run by `scripts/validate.sh r1`.

- **The regression corpus (owner decision 2026-12-09, RealityEngine_CI#1024 /
  RealityEngine_Rust#116).** The vendored `conformance/corpus/` snapshot,
  `conformance/corpus.lock.json`, and `scripts/refresh-corpus.sh` are retired.
  R1 resolves `config/regression-corpus.txt` and the machines it names at run
  time via [`config/STANDALONE_CORPUS_CONTRACT.md`](../config/STANDALONE_CORPUS_CONTRACT.md):
  explicit `RE_CORPUS_MANIFEST` / `RE_MACHINES_DIR` → sibling checkouts
  (reporting commit/branch/behind when off `origin/main`) → runtime sparse
  shallow fetch from `RealityEngine_CI` and `RealityEngine_Machines` `main`
  into a temporary directory → hard failure. Non-corpus `localAIStack` entries
  are explicitly reported as excluded, and every run prints one summary line
  naming both sources/commits, the manifest `sha256`, and the file count.
- **Black box.** Each machine is registered through `POST /api/machines` on a
  fresh engine and each declared input sequence is driven through
  `POST /api/engine/reset` and `POST /api/engine/process` as universal Reality
  Events at the machine's input offset, the path the evaluation measured.
- **The oracle is the corpus.** `expectedOutputCount` is read as the number of
  steps with a non-null arbitrated output, and `expectedOutputVector` as the
  vector of the last one. No specification defines those keys, so this reading
  is R1's, and R2 holds it against the engines (below). Sequences that declare
  neither are reported `not compared`: 30 of the 59 in the snapshot today, as
  the corpus uses several other metadata vocabularies.
- **Canonical keys, findings not crashes.** R1 reads `eventDimension`,
  `outputs[].vector`, `inputEvent` and the canonical event keys. Where Rust
  answers otherwise, R1 falls back so the downstream checks still measure, and
  records the key as its own failing check.
- **The ratchet.** `conformance/known-failures.json` lists each current failure
  with its issue. An unlisted failure fails R1; so does a listed failure that
  now passes, a listed id that no longer exists, or an entry with no issue. A
  fix therefore has to delete the entries it closed, and the list cannot
  outlive the defects.

At the first commit: 8 pass, 47 known failures (all 23 machines load with zero
events, Rust#3, which masks #4 and #5 behind it; `eventDimension` absent,
Rust#6), 30 not compared, 0 unexpected. That is the evaluation's "as shipped"
result reproduced without a live engine.

## R1: the API surface

`RealityEngine_Rust/tests/surface.rs`, also run by `scripts/validate.sh r1`.
Its goal: **every API the specification defines exists in a record, with its
implementation status known.** The readable answer is
`RealityEngine_Rust/conformance/SURFACE_STATUS.md`.

- **Driven by the spec, not a hand list.** `scripts/refresh-surface.sh` parses
  the route tables of this repo's `SURFACE_SPEC.md` into
  `conformance/surface/spec-routes.json`. That file holds the spec's commit,
  its sha256 and a digest of the parsed routes, which R1 recomputes. It takes
  the RE and PE `| Method | Path | CPP | LSP | Scala |` and `| Protocol | ... |`
  tables (79 RE and 47 PE routes, streaming included) and the 5 phase-2 K-line
  routes, which the spec writes outside those tables. The Manager section is
  Manager's surface and is left out.
- **Probed, black box.** Each route is sent through the router in process, with
  `{}` as its body and `probe` for each path parameter, and classified as one of:
  - `implemented`: the router serves it, without a 5xx, and any 4xx carries
    `{"error"}`;
  - `implemented-bad-envelope`;
  - `implemented-error`;
  - `declared-unsupported`: it answers with the participation state;
  - `missing`: the router's own empty 404/405, or no service (Rust has no PE).

  A unit test holds the classifier to each state against a synthetic router.
- **The record.** `conformance/surface-status.json` gives each route its status
  and, for anything not implemented, its tracking issue. R1 fails when:
  - an observed status differs from the record;
  - a spec route has no entry;
  - an entry names no spec route;
  - a non-implemented route names no issue;
  - the generated `SURFACE_STATUS.md` is out of date.

  So a newly added route, or a new route in the spec, cannot go unrecorded.
- **Existence, not behaviour.** A route recorded `implemented` may still be
  non-conforming. The record's notes name the known shape defects
  (`/api/config` #6, `json/list` #7, `engine/process` #5), and behaviour is the
  corpus replay and R2.

At the first record: RE 14 of 79 implemented, PE 0 of 47 (no PE),
phase 2 0 of 5. Every `missing` route answers silently, which "Participation
States" forbids; declaring them is Rust#15, which waits on the wire shape
(CI#607).

## R2 in detail

### Built: the live comparison (Rust#9, 2026-10-30)

`RealityEngine_Rust/scripts/differential.py` compares a candidate RE with a
reference RE, both running on the same corpus. For every corpus input
sequence it resets both engines and drives each event through
`POST /api/machines/:id/process` (`{"inputEvent": ...}`). It then compares each
step's `machineOutput.vector` (the arbiter's pick) and `mergedOutput` (what the
machine presents). A difference carries both emissions.
`RE_REFERENCE_URL=<re> scripts/validate.sh r2` starts the Rust build on the
same corpus and runs it. Check the reference's build provenance first.

First live result, on the full corpus (1327 machines, 5846 sequences), with
each engine built from current `main`:

| Rust vs | identical |
|---|---|
| C++ | 5846 / 5846 |
| LSP | 5844 (2 differ) |
| Scala, seed 16944 | 5841 (5 differ) |

Every difference is the arbiter's representative pick, never the presented
output, and the reference engines disagree among themselves on exactly those
sequences (#678). A Rust build with the retired numeric `gte` fails with 2289
different. Found along the way: RealityEngine_Scala#200, where the
single-machine route fails beyond the 7680 seed.

Not compared by the differential: `POST /api/engine/process` (the universal
path) and the PE. The follower lane below covers both.

### Built: the follower lane (CI#607, 2026-10-31)

`scripts/rust-conformance.sh` is the runner. `validate.sh r2` calls it without
`RE_REFERENCE_URL`, after its own `refresh-corpus.sh --check` and
`refresh-surface.sh --check`, so a stale snapshot is named first.

- **Follower support in the harness** (`scripts/lib/followers.py`). An instance
  with `"role": "follower"` never votes (QUORUM_CONTRACT.md section 1). The four
  RE-only stages drop it when they read instance data, and both
  `quorum_composition()`s leave it out. `scripts/tests/test-followers.sh`
  covers this, including that a 2-1 split among the voters stays a
  disagreement whichever side the follower takes.
- **The runner.** It builds Rust and checks its provenance:
  `verify-build-provenance.py --repos rust`. A run with a follower passes it to
  the run's own provenance check too (`--repos cpp,scala,lsp,rust`), so the
  certifying run refuses a stale Rust build as it does a voter's. The runner then starts `rust-1` on
  5801 beside the universe, on the corpus the universe booted and at the width
  the voters report. Its UUID is allocated as `native/rust-1`. Once the RE
  answers, the runner starts `rust-1`'s PE on 5800 (`--pe-port`) driving that
  RE; it interns the RE's machines as it boots unless `PE_SOURCE_BOOTSTRAP`
  says not to. It writes its own instance data, the universe's plus `rust-1` as
  a follower with both URLs, and never touches the universe's instance registry.
- **The localAI slice.** localAIStack declares its `localai/*` machines and
  sensors in every engine its instance registry names, once, from its API's
  startup hooks. `rust-1` joins later and is in no registry localAI reads, so the
  runner runs the same hooks, in the same order, inside the `localai_api`
  container, against an instance registry naming `rust-1` alone. It then interns
  them on `rust-1`'s PE (`POST /api/sources/bootstrap-from-machines`), as
  `--pe-source-bootstrap=auto` does for the voters, and prints both slices
  (machines, and `localai/*` sources of every kind). Without this, the first
  live run (2026-11-01) reported 18 machines and four stages as Rust
  differences that were stimulus.
  The bootstrap interns every localAI machine, while the voters hold only what
  their history interned, so the runner then deletes each `localai/*` source on
  `rust-1` that not every voter holds (`reports/.../localai-reconcile.json`).
  One every voter holds and `rust-1` lacks cannot be copied and is named. On
  2026-11-04 (`20261104T232450Z`) the voters held 27 of `rust-1`'s 43, and
  trajectory differed at cell 7452, `agent_activity_classifier`'s input, on
  that stimulus alone.
- **One verdict per stage.** The runner covers `machine-set`, `engine-process`,
  `export`, `engine-config --no-step` and `arbitration-retention`, and the three
  stages that push through each instance's PE: `trajectory`
  (`regression-trajectory-parity.py`), `pe-step-contract` and `reset-contract`
  (`--skip-trajectory`), each invoked as `regression-test.sh` invokes it. Since
  2026-11-01 it also runs `escalation-dispatch` (`--expect-escalation` on the
  regression and full corpora), `arbiter`, `metrics-parity`
  (`verify-metrics-parity.sh`) and, last, `mqtt-yuma`. Since 2026-11-28 it also
  runs `snapshots` and `kline-boundaries` before `mqtt-yuma` (#287, #603): the
  follower's snapshots restore across every runtime, and its K-lines and ISRE
  composition records are held to the voters'. `kline-boundaries` runs only on
  a K-line corpus (regression, extension or full) and is `not-compared` with
  its reason otherwise; its fresh-engine restart check spawns the follower too. The last tests each PE's
  bridge against the live broker (`--mqtt-broker-url`, default Yuma, `none` to
  skip), is `not-compared` with its reason when the broker doesn't answer a TCP
  connect within 10s, and disables every bridge it enabled. An
  essential route marked `pe:` is probed on `rust-1`'s PE. It runs each
  stage twice: the voters
  alone, then the voters with Rust as one more instance. The stage's own
  comparison decides both runs.
  - `agrees`: the voters agree and the joint run passes.
  - `differs`: the voters agree and the joint run fails. The joint report names
    the difference.
  - `unsupported`: Rust answers one of the stage's essential routes with the
    ruled `501`.
  - `not-compared`: the voters disagree, so there is nothing to follow.
- **Exit status.** 0 when at least one stage agrees and none differs. 1 when a
  stage differs, the build is stale, or Rust will not start. 3 when the lane is
  unavailable or nothing was compared.
- **Every stage resets every voter**, as it does in the regression run. Run it
  beside a development universe, not one whose state you want to keep.

First live result (2026-10-31). The voters were cpp-1, lsp-1 and scala-1 built
from current main, on the full corpus (1327 machines) at width 16944. They
agreed on every stage, so each row is Rust alone:

| stage | rust-1 | why |
|---|---|---|
| machine-set | agrees | |
| engine-process | differs | all 167 outputs are numerically identical, but Rust encodes integral values as `1.0` where all three emit `1` (Rust#33) |
| export | unsupported | `GET /api/machines/:id/export` answers the ruled 501 |
| engine-config | differs | seven of the eight universal controls are absent (Rust#11, #12) |

Second live result (2026-11-01), with `rust-1` a full RE+PE pair. The voters
were cpp-1, lsp-1 and scala-1, a native universe built from current main on
the regression corpus plus the IFRS domain (269 machines, 225 of them IFRS) at
width 16960. Each row is Rust alone where the voters agreed:

| stage | rust-1 | why |
|---|---|---|
| machine-set | agrees | |
| engine-process | agrees | |
| export | not-compared | the voters split: Scala drops an explicit `comparatorType: "equals"` from IFRS sequence elements on export |
| engine-config | agrees | |
| arbitration-retention | agrees | |
| trajectory | agrees | after Rust#67: the chain folds now read cells as chain members (C++ `mv_value`), where Rust had folded raw floats, so `join` of a lone 0.5 presented 0.5 instead of 1 |
| pe-step-contract | agrees | |
| reset-contract | agrees | |

Run the same way, outside the runner, with the voters' PE environment given to
`rust-1`: `escalation-dispatch` (31 steps, 21 RED escalations on every
runtime), `arbiter` and `verify-metrics-parity.sh` agree. `test-mqtt-yuma.sh`
passed 4 of 4 on `rust-1` and `cpp-1` against the live broker. Not exercised:
the HealthKit bridge (it needs a device) and the OpenClaw e2e (it targets the
active engine, not an instance).

Found on the way:
- **The localAI slice** was missing from `rust-1` (#694, now in the runner).
- **The runner starts `rust-1`'s PE without the voters' PE environment:**
  `TRIGGERS_ENABLED`, `INTEGRATIONS_CONFIG`, the `ACP_*` settings, and the
  HealthKit token. None of the first eight stages reads them, but escalation
  dispatch, metrics and MQTT do; since #697 the runner gives `rust-1`'s PE the
  voters' environment (`scripts/lib/pe-env.sh`).
- **Every PE connects to the MQTT broker as `reality-engine-pe`.** On a real
  broker each new connection evicts the last, so two enabled bridges flap: 81
  reconnects on cpp-1 during the run.
- **A visualizer left open on the universe moves the voters.** Its Load
  Machines action loads into the active engine only, and its Play button
  auto-pushes it, which split the voters until both were undone.

Until Rust had a PE (Rust#20), its registry entry declared `pe_participation:
"unsupported"` and `reset_contract` reset only its RE half. Since 2026-11-01 it
carries `rust-1`'s `pe_url` and is reset as a pair. The declaration stays
supported for any follower without a PE; an undeclared missing PE is still a
failed reset.

`arbitration-retention` joined the lane on 2026-11-01, when Rust gained
`GET /api/arbitration` (Rust#12). The stage resets each instance itself, so it
reads the same declaration, and `config/arbitration-legacy-baseline.json` carries
a `rust` legacy body. That body was recorded from Rust and is byte-identical to
C++'s. Against standalone C++ on the regression corpus, with Rust as a follower
in the joint registry, the stage passes 2 of 2 with the retained bodies
byte-identical. The lane has not yet run it against a live universe.

**The PE stages joined on 2026-11-01**, when Rust gained a PE that drives its RE
(Rust#46, #48, #50, #52). Against two standalone C++ RE+PE pairs on the
regression corpus as the voters, the lane reports all eight stages `agrees`; the
joint runs compare three runtimes, `rust-1`'s PE among them (trajectory over 31
steps). The lane has not yet run them against a live universe.

**Stages a follower cannot join yet.** `regression-corpus-parity-loop.py` (its
own universe lifecycle) and `regression-arbiter.py` (whose 9b reads the PE's
fold record through sensors the Rust PE now serves, but has not been run with
it) are not in the lane. Rust#11's and #12's acceptance criteria name them.

Still to build:

3. **The declaration cross-check.** For every sequence R1 compares, replay it
   on the active voting set (`docs/QUORUM_CONTRACT.md`, 5-of-5 since 2026-12-09
   `#839`; historically 3-of-3 when drafted) and compare their unanimous agreement
   with the corpus declaration. Agreement confirms R1's oracle for that sequence.
   **A disagreement between the corpus declaration and the voting engines is
   reported to the owner to arbitrate**: the run names the machine, sequence,
   declaration and every engine's emission, and neither side is changed to make
   the other pass. Until the owner rules, R1 keeps the sequence as a known
   failure or not-compared, naming the pending ruling.

## R3 in detail

Built 2026-11-02: `scripts/regression-test.sh --execute --follower rust`.
It is the default under `--profile local` (since 2026-11-13) and `--profile
hosted` (since 2026-11-14); `--no-follower` opts out. local-containerized
refuses `--follower` and builds Rust's release image instead.

- **Built with the run.** `RealityEngine_Rust` joins the run's repos, so it gets
  a run worktree on `origin/main`, a release build (`build-rust`), a pin in the
  release manifest, and a place in the pre-start provenance check
  (`--repos cpp,scala,lsp,rust`).
- **Measured before `mcp`.** After `universal-vectors` and before the `mcp`
  stage, the harness runs the follower lane, `rust-conformance.sh`, on the
  run's own universe, corpus, broker and worktree build. Its twelve stages and
  verdicts are R2's. It first ran after `openclaw`, and on 2026-11-04
  (`20261104T195423Z`) trajectory and reset-contract differed on residue alone:
  the MCP smoke registers a source at cell 4200 on the voters that no reset
  removes, and rust-1, started after it, never had it. The lane resets every
  voter it reads and restores the MQTT sensors its own `mqtt-yuma` leaves, and
  every voting stage after it resets or registers for itself.
- **Never a vote.** Its result goes to `reports/follower-rust/` and
  `reports/follower-results.tsv`, not to the stage results, so it is not in
  `STAGE_FAILURES`, the run's exit status, `failingSections` or the comparison.
  In `## Results` it is shown, never counted: an indented line under the
  voters' result of each stage it ran (`regression-report.py`
  `FOLLOWER_RESULT_LINES`), which the issue filer, reading only top-level
  `- <label>: \`status\`` lines, cannot see. `summary.md` also lists every stage it
  ran in `## Followers (non-voting)`, and `regression-status.json` has a
  `followers` block with no top-level `status`.
  `scripts/tests/test-regression-stage-results.sh` holds all of this: a
  follower that differs is shown under the voters' result, leaves
  `failingSections` empty and the issue filer's signature unchanged.

R3 is what a release candidate that ships `re-rust` must pass.

## Noticed, not chased

- The evaluation of 2026-10-24 counted 78 RE and 45 PE route rows. The spec at
  `fc60831` has 79 and 47, counting the streaming rows (SSE `/api/engine/stream`,
  SSE `/api/events`, WebSocket `/ws`) that sit in `Protocol` tables. Which
  counting the evaluation used was not re-derived.
- The surface probe cannot see routes Rust serves that the spec does not define
  (axum does not list its routes). Today all 14 of Rust's routes are in the spec.

- 30 of the 59 regression-corpus input sequences declare no
  `expectedOutputCount`/`expectedOutputVector`. They carry other vocabularies
  (`expectedOutputs`, `expectedTerminalOutput`, `expectedOutputSequence`,
  `redExpected`, ...). Giving the corpus one declared-expectation vocabulary
  would let R1 compare all of them; that is a corpus decision for
  RealityEngine_Machines, not something R1 should guess at.
- The hosted R0/R1 lane has not run yet; it first runs on the PR that adds it.
