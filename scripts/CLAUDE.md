# RealityEngine_CI Scripts Guidance

This directory contains operational helpers for startup, testing, OpenAPI, and visualizer workflows.

- Keep script defaults aligned with `startUniverse.sh` and the root application map.
- Prefer explicit `RE_REGISTRY_URL`, `RE_BASE_URL`, `PE_BASE_URL`, `VIZ_BASE_URL`, and `VIZ_FRONTEND_URL`.
- Preserve compatibility with native multi-engine runs.

## Quorum is 5-of-5

Every stage in this directory that compares runtimes is bound by
`docs/QUORUM_CONTRACT.md`. The short form:

- **Every voter must agree, or it is a disagreement.** The voters are C++, LSP,
  Scala, Rust and Go (since 2026-12-09, #839), named once in
  `lib/voting_set.py` (`VOTING_RUNTIMES`, `QUORUM_NAME`, `DEFAULT_ENGINE_SPEC`;
  `lib/voting_set.sh` for shell). Import them; never write the list out
  (`tests/test-voting-set.sh` fails a stage that does). No majority, no
  reference member, no designated baseline. A 4-1 split is not a result with
  an outlier; it is a disagreement with five parties.
- **A runtime that does not answer is not agreement.** `regression-universal-
  vectors.py` reports the composition up front (`quorum_composition`) so a
  two-runtime run is never read as parity.
- **Unanimous refusal is a finding**, and says nobody implements the shape.
- **A disagreement carries every party's emission**, not one measured against
  another, and states the rule it was held to on the failure line.

If you are adding a stage and reach for "compare everything against
`instance_order[0]`", that is the defect in #138 and the reason this rule is
written down.

**A number compared across instances goes through `lib/numeric_agreement.py`**
(#1139; owner, 2026-12-21/22). `judge()` passes only when every instance
reports the same value, and that value is the result, with no pinned constant.
Otherwise the stage fails. The failure line adds the **machine registry**'s
value: the corpus inventory that `RealityEngine_Machines/scripts/corpus_contract.py`
computes over the booted corpus (`MachineRegistry`, `--machines-repo` and
`--registry-corpus`). The line also names the instances that match it. The
registry annotates only and never decides. For a measure it holds no value
for, the line says so. Using it today: reset-contract (machine count, with
the registry), the corpus loop, frame-starter's counters, sandbox's affected
machines, MQTT parity, kline-boundaries' per-runtime counts (all instances at
once, before the pairwise record diff), the CES recorder's resident machines
and stimulus counts, and `regression-report.py`'s per-instance measures (stated
in the summary, with the registry reset-contract recorded for `machines`).
localAssetStorageStack's `chain-voters.js` applies the same rule to the chain's
numeric outcome fields. A booted universe holds
localAI's runtime-registered topology machines as well, so on agreement its
count can exceed the registry's (48 against 46 on cold1134).

**Rust and Go vote** (owner, 2026-12-09, #839). `startUniverse.sh
--engines=…,rust:N,go:N` and the launch hook `engine-instance.sh add rust|go` /
`remove <id>` (what Manager's Visualizer Settings call) start them through
`lib/follower-instance.sh`, the single copy of their build and launch, and
register them in the published instance registry **without a role**, so every
comparison counts them. `regression-test.sh` pins and builds both on every
native lane, and `release-manifest.py` refuses a release-v0.0.3+ run whose
engine spec lacks a voter (`voter_problems`).

**A conformance follower never votes** (`"role": "follower"`, QUORUM_CONTRACT.md
section 1). `lib/followers.py` `voters()` drops followers. A stage that reads
instance data runs it through `voters()` before composing a quorum, as the four
RE-only parity stages, `regression-arbitration-retention.py` and both
`quorum_composition()`s do; a new stage does the same. No engine is a follower
today: Manager's TypeScript PE, the one follower, has its own lane and is not
gated here (the owner decides its deviations case by case). The follower lane
(`follower-conformance.sh`, `regression-test.sh --follower`) and its gate
(`lib/follower_gate.py`: a run fails as `follower:<id>` on `differs`,
`unsupported` or a failed lane; a release is strict) stay for a future engine
follower. `--follower rust|go` is refused: they are voters.

## The CES contract

`record-ces-contracts.py` derives the shards in `config/ces-contracts/` from
**N-of-N agreement** across the voters (`lib/voting_set.py`; 5-of-5 from
2026-12-09, shards recorded before then say `"quorum": "3-of-3"` and are
re-recorded against a five-voter universe, #839). It arms the
corpus's own interned sources, so one push advances every machine together
(`ISRESeed(n)`), and projects that drive onto each domain's machines. It never
registers its own source: a probe that does measures a synthetic stimulus, not
the corpus (SURFACE_SPEC.md).

Verdicts: `agreed` (this is the contract), `agreed-silent`, and `disagreement`,
which carries every party's stream with none as the reference. `--check` is the
drift gate `run-all-tests.sh` runs; a shard recorded under a different stimulus
(resident machines, seed depth, steps) is `incomparable`, not drift. Record a
shard with `record-ces-contracts.py --only <domain> --write`.

A test-environment corpus is one shard, `corpus-<NAME>.json`, recorded with
`--corpus <NAME> --write` and checked with `--corpus <NAME> --check` against a
universe booted on that corpus. The check compares with that shard and nothing
else, and names any machine added to, removed from or edited in the manifest
since recording (re-record it). Plain `--check` reads only domain shards, which
are incomparable on a corpus-manifest universe, so `run-all-tests.sh` passes
`--corpus <NAME>` for the manifest `.universe-engine-selection` stamps
(`booted_corpus_name`). Pause autopush first: a push the recorder did not cause
makes the run incomparable (#307).

No runtime is the oracle: replaying the corpus through one engine makes that
engine unfalsifiable, so the contract is agreement, not a reference replay.
Three runtimes can still be wrong the same way; deriving expected streams from
the corpus and the declared fold rule is option (3) on #327.

Each shard carries `corpusFingerprint` (defined in
`RealityEngine_Machines/scripts/ces_corpus_fingerprint.py`).
`RealityEngine_Machines/tests/contracts/ces_contract_registry_test.py` fails on
any shard the corpus has moved out from under, against the cesgen registry
`domains/ces-contract-registry.json`.

`regression-ces-contracts.py` and `record-ces-contract-shards.sh` are retired
and refuse to run without `CES_ALLOW_RETIRED_RECORDER=1`. Their per-chain design
notes are in `docs/CES_CONTRACT_RETIRED_RECORDER.md`.

## Parity stages

- `regression-trajectory-parity.py`: ISRE/OSRE trajectory comparison across the
  registered runtimes for one seed sequence against whatever corpus is loaded.
- `regression-escalation-dispatch.py` (stage `escalation-dispatch`, beside
  trajectory parity): trajectory parity's drive, imported, measured at
  `semantic_escalation_dispatches_total` (`GET {pe}/api/metrics`) and the
  dispatch ledger. The counter is never reset, so the stage compares each
  runtime's change across the drive per `rag`, and the ledger records the
  drive created per machine and action; the runtimes must agree on both.
  Failures: a split, an escalation under an explicit non-RED status, and with
  `--expect-escalation` (the harness passes it for the regression and full
  corpora) no RED escalation at all. A zero counter on every runtime is what an
  engine that never counts reports (CPP#179, LSP#175). Skipped when no runtime
  has trigger dispatch active. The per-machine check is dropped, with a
  warning, only when the 256-record ledger ring may have dropped the drive's
  own records: no record from before the drive survived it.
- `regression-machine-output-parity.py` (stage `machine-output-parity`, beside
  `engine-process-parity`): each corpus machine's declared input sequences
  through `POST /api/machines/:id/process`, from an engine reset, on every
  runtime. Each step's `machineOutput` (the pick) and `mergedOutput` (the fold)
  are compared field by field with `strip_engine_identity`, which leaves out
  ids, timestamps and clock facts; numbers to 1e-9. The pick's order is
  canonical: sequences by id, then events by id (owner ruling 2026-12-02,
  #678). Machines are matched by corpus `name`, never id. A split carries every
  runtime's emission at its first differing step. The follower lane runs it as
  `machine-output`.
- `regression-universal-vectors.py`: single-step response contract checks. Not
  the parity gate (see the comment above `run_trajectory_parity` in
  `regression-test.sh`). It records **both halves of every observation** — the
  response payloads and, alongside each one, the source set that runtime was
  holding at the moment of the push (`<event>-<instance>-sources.json`, #174).
  The comparison census is keyed on machine **name** and drops ids, `lastValue`
  and `lastUpdated`, so only genuine stimulus differences register.

  A parity mismatch therefore states whether the runtimes were given the same
  thing, on the failure line itself:

  ```
  event-1 parity mismatch: cpp-1+scala-1 | lsp-1 [stimulus equal — same sources on every runtime]
  event-1 parity mismatch: cpp-1+scala-1 | lsp-1 [stimulus DIFFERS — source counts {...}; may not be an engine defect]
  event-1 parity mismatch: cpp-1+scala-1 | lsp-1 [stimulus unknown — source set unreadable on lsp-1]
  ```

  A source set that could not be read is recorded as an error and never as an
  empty set, and it suppresses the equality verdict rather than manufacturing an
  inequality out of a failed GET. Recording stimulus is diagnosis
  infrastructure: it adds no failure of its own and never changes the exit code.
- `test-corpus-parity-loop.sh` + `regression-corpus-parity-loop.py`: incremental
  corpus parity. Boots one universe holding a single machine, then adds one
  corpus machine per iteration over the RE/PE APIs and re-runs the trajectory
  comparison, so the first machine whose presence splits the runtimes is named.
  The loop driver reuses `regression-trajectory-parity.py` as a module — keep
  one definition of what parity means rather than restating the comparison.

  The stimulus is the corpus's own. Loading a machine interns its
  `inputSequences` as a test source over its region, so iteration n has machines
  1..n interned and activating all of them applies the merged set: one push
  advances every machine's sequence a step at once. There is no synthetic seed.

  A machine declaring `bitsPerElement > 1` is multi-valued and is **tested
  like any other**. Every engine folds a machine's outputs over its declared
  output alphabet, so parity at the machine level is claimed for it. Until
  2027-01-01 the sweep set these aside (`non-binary`, `MVAL`) on the grounds of
  #158, written when the fold was still Boolean; that left 296 machines, all of
  ifrs-accounting among them, without corpus parity coverage. The record keeps
  a `multiValued` label saying what the declared values show: values above 1,
  fractional values in (0,1) (a scalar or ternary alphabet), or all 0/1. On the
  2026-12-26 corpus 294 are fractional (IFRS's ternary `{0, 0.5, 1}` among
  them) and 2 exceed 1 (RealityEngine_Machines#603). They are listed with their
  verdicts in `multi-valued-machines.json`; `--multi-valued-only` walks just
  them.

  Each iteration records wall-clock per phase under `timings` and prints it
  beneath the verdict line, because a 1328-iteration sweep is long enough that
  "it is slow" names nothing. `perStepPerRuntime` is the figure that stays
  comparable when the step count or instance count changes between runs.
  Measured at 1328 machines:

  ```
  [1/3] PASS AGX001 — 495.57s total: reset=4.55 ingestMachine=1.08
        bootstrapSources=16.89 activateSources=188.95 stepCycle=281.27
        trajectoryCompare=2.62 [79 steps, 1.1868s/step/runtime]
  [2/3] PASS AGX002 — 286.08s: activateSources=2.62 stepCycle=274.82
  ```

  `stepCycle` is ~96% in steady state. `activateSources` is large only on the
  first iteration — 1342 sequential PATCHes, and only lsp needs them, since its
  reset is the one that deactivates (#163). Inside a step the engine is ~95 ms
  of the ~1.1 s; the remainder is PE-side assembly over the active sources and
  wants its own measurement. The fold itself measures 0.028 ms (#256).

  `stepCycle` is split per runtime under `stepBreakdown` and printed beneath
  the timing line: `push` is `POST PE /api/push` (PE assembly over the active
  sources plus the RE step it drives), `pair` is the wait on
  `GET RE /api/engine/steps/:n/pair`. `engineReported` sums any duration field
  the push response states about itself; no runtime reports one yet, so the
  PE/RE split inside a push is still unmeasured. Full corpus on
  `release-v0.0.1` (2026-11-01, 1270 machines, 6.6 h): push was 97–99% of every
  step on all three and the pair wait stayed at 1–12 ms. Push cost per step
  grows linearly in the loaded machine count: cpp ≈ 0.83 ms/machine from ~0,
  lsp ≈ 154 ms + 0.25 ms/machine, scala ≈ 0.26 ms/machine. With the step count
  set by the longest loaded sequence, a sweep's cost is quadratic in the
  corpus size.

  **The step-cost gate** (`lib/step_ratio_gate.py`, #1167) fails a sweep whose
  parity held but where one runtime's cost ran away. Each iteration it divides
  every runtime's push ms/step by the fastest runtime's (printed as `Nx fastest`
  on the step line, recorded as `stepRatio`). A runtime breaches when, over the
  last `--step-ratio-window` iterations (default 5), the median of its ratio is
  above `--step-ratio-ceiling` (default 3.5) and the median of its own time is
  above `--step-ratio-floor-ms` (default 50). The window absorbs one slow
  iteration; the floor ignores large ratios of small times. The summary carries
  `stepRatioGate` (verdict, breaches, worst median ratio per runtime), and a
  breach exits **3**, after every parity verdict, so a parity break is still
  what a failing run reports first. `--step-ratio-ceiling 0` turns it off. It is
  a cost gate, not a vote: it never decides agreement, so measuring against the
  fastest runtime is not a reference member.
  - Why it exists: on run `20261224T143824Z` Scala reached 3.1x and lsp 3.8x the
    fastest, with lsp at 172 ms against 5 at three machines. Parity held 1,285
    of 1,285, and the growth was found only by reading the log.
  - What it reads after the #1167 fixes (2026-12-26): two to 41 machines, every
    runtime under 30 ms, so the floor holds (lsp's ratio is about 4 there and
    falling); at 1,002 to 1,014 machines, lsp 2.79x, rust 1.21x, scala 1.17x and cpp 1.12x
    the fastest (go), with lsp at 271 ms/step. The default 3.5 leaves lsp about
    25% headroom. It would have caught the old lsp fixed cost (172 ms against 5
    at three machines), but not Scala's 3.1x. A forced `--step-ratio-ceiling 2`
    run exits 3 and names lsp.

  `--quarantine-failures` turns a sweep into a defect walk: each machine that
  fails, errors, trips the cycle guardrail or exceeds capacity is appended,
  with its record, its corpus document and what was loaded before it, to
  `defects-queue.jsonl`; a fail or error is also unloaded from every runtime so
  the walk continues without it. The walk halts only when an RE or PE half
  stops answering `/api/health`. An unloaded machine's record carries
  `quarantined: true`, and `corpus-parity-checkpoint.py` leaves it out of the
  resident set, along with the `guardrail` and `skipped` iterations (and the
  `non-binary` ones of older runs), none of which load their machine. Only a machine about to be
  loaded is registered for the cycle guardrail, so later machines are never
  refused over a cycle with one the engines do not hold. Every iteration prints
  `Machine #<n>: <name>` (1-based corpus position) before it runs, so a tailed
  log names the machine in flight.

- `regression-reset-contract.py`: the acceptance stage for
  `RealityEngine_CI#163` and `#166`. Registers the corpus-test integration
  (`POST /api/sources/bootstrap-from-machines`), then reads `GET /api/sources`
  **as the first call after `POST /api/reset`** on each runtime and compares the
  declared sets. Ordering is the whole stage: cpp materialises its source set on
  the first read, so anything between the reset and that read repairs the defect
  before it can be seen. Reuses `regression-corpus-parity-loop.py` as a module,
  which in turn carries `regression-trajectory-parity.py` — one definition of
  parity, one definition of how a machine is loaded.

  Wired as the `reset-contract` stage of `regression-test.sh`. It asserts the
  settled contract from #163: registration declares; reset is
  membership-neutral and *validates* activity rather than assigning it.

  Activity *at registration* is asserted (#358): `compare_activity` across
  runtimes and `registration_activity_violations` against the rule, for `test`
  and `simulated` sources. Sensors are left to `ingress_violations`, because
  their activity follows ingress, and ingress is not equal across runtimes on
  a lane with a live bridge.

  `--at-boot` is the same assertion taken at the one observation point the
  full stage cannot reach: the registration the boot itself performed, read
  with no reset first. Wired as `boot-source-declaration`, the first
  measurement after `service-inventory`, because every later stage may reset
  and a reset re-evaluates the rules. The full stage passed while scala-1 booted
  with 0 of 21 corpus test sources armed against 21 on cpp-1 and lsp-1: its
  store's cached flag was applied over the registration rule.

  What it asserts about `active`, since this is the part that moved twice while
  the issue settled and is easy to re-break:

  | kind | validates active iff |
  |---|---|
  | sensor | it holds a value inside its TTL |
  | test | its interned sequence is **non-empty** — not unconditional `true` |
  | simulated | always |

  Reset recomputes from those rules *alone*. It never reads the prior `active`
  flag, so an operator pause is run state and does not survive a reset — the
  stage pauses one test source and arms another before resetting, and both must
  come back active. Sitting under all of it: **ingress is the only way an
  integration source becomes active**, so a source that never received a value
  reports inactive at every observation point, and the stage checks that at
  registration, before the reset and after it. One clock read per validation
  pass, with `--clock-margin-ms` skipping sensors too near their TTL boundary
  to call either way.

  The TypeScript PE in `RealityEngine_Manager` is the fourth implementation of
  this surface and is not in the instance registry; pass it with
  `--extra-runtime ts-1=<re_url>,<pe_url>`.

## Steps are read at their completion point (#375)

No stage sleeps to let a step settle. Every driver that pushes and then reads a
step — `regression-trajectory-parity.py`, `record-ces-contracts.py` (through
`lib/ces_seed_drive.drive`), `regression-corpus-parity-loop.py`,
`regression-reset-contract.py` — takes the step number from the push response
(`step.stepNumber`) and waits for that step's (ISRE, OSRE) pair with
`lib/step_observer.StepObserver`, which calls
`GET /api/engine/steps/:n/pair?timeoutMs=` (SURFACE_SPEC.md, "Step completion").
The window is `--step-window-ms` (default 5000); `--settle-ms` is gone. A step the
observer did not cause between two of its own is reported by number as an
exclusivity violation. Still on elapsed time, and not step boundaries: the
post-reset waits in `regression-universal-vectors.py` and
`regression-pe-step-contract.py`.

## Arbitration is read by step (#296)

`regression-arbiter.py` turns `arbitrationRetention` on for its run, drives each
fixture once, waits for that step's completion point and reads
`GET /api/arbitration?step=N` — the step it drove, which no interloping push can
replace. The sleep and the five-attempt retry are gone, as is the
`/api/perceptual-simulation/step` call that answered 400 on every runtime. The
declared defaults are restored in a `finally`.

**9b reads the PE's fold record, on both lanes (#525).** The machine and the
replayed `acp` source meet in the PE's Source-vs-OSRE fold into ISRE(n+1), not
in the RE arbiter. Each case does four things:
- drives `ArbitrationProviderPeer` through `00` then `10` with a sensor of its
  own;
- delivers both values through `POST /api/sensors/:id`, which is the only way a
  sensor becomes active;
- pushes once more;
- reads `GET /api/sources/contention` `folds`.

It asserts the declared `PRECEDENCE` with the machine kept and the agent
attributable. Its sources are deleted in a `finally`. A lane where 9b observes
nothing fails the stage. Before #525 it passed while 9b had observed nothing on
any lane.

`regression-arbitration-retention.py` (stage `arbitration-retention`, beside the
arbiter) is the acceptance stage: the declared controls, the legacy body byte for
byte against `config/arbitration-legacy-baseline.json` (`registrySource` and
`shards` masked), the reset fix, n = 0/1/2, every `?step=N` status, both toggle
directions without a restart, and the instance clock (`lamport` never resets,
`step` does) — then 5-of-5 byte equality of the retained bodies with the instance
facts (`clock.instance`, `clock.lamport`) and deployment facts removed.
`--record-legacy-baseline` re-records the baseline from a conforming universe.

`regression-clock-causality.py` (stage `clock-causality`, after retention) checks
the full Lamport clock of #600 on every voter RE and PE, 5-of-5.
- **The clock routes** (`GET /api/engine/clock`, `GET /api/clock`) report the
  clock at the participant's last committed step. Its current lamport is the
  response's `RE-Clock`.
- **Receive:** an `RE-Clock` injected 10⁶ ahead moves the participant past it.
  The persisted `<uuid>.lamport` mark must cover the injection. The stage reads
  the mark from the clock directory, or on the containerized lane from the
  install's `engine-clock` volume with `docker exec`.
- **Malformed headers** each get 400 and still count as a receive.
- **`causedBy`:** a completion naming a ledger record has that record's clock as
  `causedBy`, a well-formed echo is kept, and a malformed one is nulled. The
  dispatch path needs `escalation-dispatch`'s records in the ledger first.
- **The in-PE commit (`inPeCommit`, #916):** the PE dispatches a ledger record
  through its own `POST /api/integrations/{ollama,openai}/dispatch` with
  `commitCompletion` and explicit `values` (the four `agent-completion-risk`
  cells, so the model's text is never parsed). The completion it commits must
  have the record's clock as `causedBy` and a later clock of its own. The
  `causedBy` check above posts completions directly, so it never saw that every
  PE's own commit carried `dispatchId` only in `metadata`, or not at all, and
  reported `causedBy: null`. Both routes reach the host Ollama (the OpenAI route
  defaults to its `/v1`, no key). A route is "not evaluable" only when the
  PE's own `/api/integrations/<route>/status` reports `reachable: false`, and a
  check that evaluated neither route reports "not evaluable", never ok; any
  other dispatch refusal fails, so five engines refusing alike cannot agree
  their way to a pass. The dispatch moves the record's status to
  `delivered` and its attempt count up. Test: `tests/test_clock_causality_in_pe.py`.
- **localAI** (`--localai-url`, given when localAI is on):
  - one `POST /rag/retrieve` broadcast (no LLM) is one origin event of
    localAI's clock;
  - every voter gets a write after that origin and answers it past `sent + 1`,
    read from localAI's `engine_parity.causal`;
  - a localAI with no `clock` on `/health` predates localAIStack#140 and is
    reported "not evaluable".

  `startUniverse.sh` allocates localAI's UUID as `<lane>/localai` and passes it
  as `LOCALAI_INSTANCE_UUID` to every localAIStack compose call.
- **Not in the follower lane yet.**

`regression-kline-boundaries.py` (stage `kline-boundaries`, after clock-causality)
checks both halves of a K-line on every voter, 5-of-5 (#603):
- **Capture** (`klineCapture` on the RE, `isreCapture` on the PE) is turned on
  for the stage's own drive and restored after it. Both default to `false`.
- **Stimulus:** after the reset it waits (at most `--sensor-quiesce-s`, 120 s)
  until no PE holds a sensor value inside its TTL. The voters are driven one
  after another, so a value an earlier stage wrote lapses at a different step on
  each. In run 20261127T211524Z, `clock-causality`'s localAI broadcast left
  `localai_rag_retrieval` (30 s) live on all three: C++ was driven inside it and
  LSP and Scala as it lapsed, which read as 74 composition and 227 K-line
  records differing.
- **The drive:** `--steps` pushes (default 120) through the PE, each read at its
  completion point.
- **Reset:** the K-lines open after the drive close `interrupted/reset`, every
  one of them.
- **Recovery:** a capture off/on toggle closes what the checkpoint holds
  `interrupted/shutdown`, as a boot does; an off capture writes nothing.
- **Across voters:** the same K-lines by the parity key and the same records
  once `id`, `instance`, `lamport`, `commit`, `kline` and `subsumedBy` are
  removed; the same composition records by `re.step`.
- **Schemas:** `re-kline/1` and `re-isre-composition/1`, from the run's
  Machines worktree with its ajv (`--machines`).
- **Corpus:** every record against the declared files (`--corpus`, repeatable:
  `active_machines_dir` and `localAIStack/data/machines`), never an engine's
  served copy, which carries run state and, under `machineJsonSummary`, no
  `events` (#886). A machine no file declares (localAI's topology builder
  registers `localai/agent_topology` and `localai/rag_topology` at runtime) is
  checked against its registration, `GET /api/machines/:id` in full, and the
  report counts those (`checkedAgainstRegistration`).
- **Diagnosis:** a split names its first differing records and paths
  (`firstRecords`, `firstCompositions`).
- **Restart** (`lib/kline_restart.py`; owner, 2026-11-27): the voters are never
  restarted. While capture is off, each runtime gets a fresh RE on the same corpus
  with a copy of its voter's store, plus a half-written record planted at the end of
  the last segment, so the store is applied at a real boot. Every stored K-line must
  survive, changed only by a sustain the restart ended (`sustain.ended`); every
  checkpointed K-line closes `interrupted/shutdown`; the half record is truncated;
  and the three fresh engines recover the same K-lines. Each fresh engine takes a
  `sandbox` UUID, a certificate from the lane PKI and a scratch store, and is
  stopped and removed afterwards. TLS lane only: with `RE_TLS` off it is "not
  evaluable", never plaintext. Launch follows each repo's `start.sh`; the harness
  passes `--repo cpp=… lsp=… scala=…`.
  On the local-containerized lane the stores are the install's `engine-klines`
  volume: `--kline-volume` copies each voter's out with `docker cp` once
  capture is off (`restartStoreSource` in the report), and a runtime with no
  native build to restart is "not evaluable", a skipped leg (#1198, #1214).
- **Not evaluated:** the self-verification replay. No route restores
  `activeBefore` yet; that is the snapshot restore (#287).
- Measured on main builds, 2026-11-27: 2,935 K-lines and 151 compositions per
  voter, 0 differences, in 43 s.

`lib/kline_archive.py` is the K-line historical archive (SURFACE_SPEC "The
historical archive"; owner, 2026-11-27):
- `export --registry <file|url> [--instance ID] [--kind klines|isre]` archives
  each participant's records since the newest it holds, one bundle per export,
  sha256-verified and read-only, with a `catalog.jsonl` line each. It goes
  through the lane opener, so it works with `RE_TLS=on`.
- `list` prints the catalog, `verify` re-checks every bundle, and `root` prints
  where it is.
- It reads the participant UUID from the clock route and never probes with an
  export: an export marks the engine's segments exported, which lets its
  budget evict them.
- `tests/test-kline-archive.sh` replaces its two HTTP calls with a stub engine
  in-process, so no plaintext listener is needed.

`regression-snapshots.py` (stage `snapshots`, beside arbitration-retention)
checks runtime snapshots on every voter, 5-of-5 (#287, phase 2):
- **The drive:** each RE is reset and driven with the same explicit vectors
  through `POST /api/perceive`, each step read at its completion point.
- **Digest:** the same state has the same digest on every runtime, for one step,
  a 10-step span and a narrowed scope.
- **Round trip and cross-runtime:** every voter's snapshot restores into every
  voter, all pairs, and the target then commits the source's next steps
  exactly. That holds only because a snapshot carries the held output cells
  (`heldAfter`) and a restore re-instantiates them (SURFACE_SPEC 1.6.5,
  #1108): before that a restore cleared them, and every runtime, restored
  into itself included, diverged at the first latched cell.
- **Self-verification:** restore a narrowed snapshot one step before a span, so
  that its `activeAfter` is the span's `activeBefore`. Present the span's ISREs:
  the OSREs outside `sharedCells` and the final active list must match.
- **Refusals:** an evicted span is 410, a tampered digest 422, and a real corpus
  mismatch 409. The mismatch is made by POSTing a copy of a machine, which the
  engine versions, and the copy is deleted again.
- **Nearest (#900):** three snapshots in an otherwise empty store, and the
  third's state as the query. Every runtime answers the same ids, in the same
  order, with the same scores, and the queried state comes first.
- **The Qdrant leg (#900)** runs when the run has an https Qdrant (the registry's
  `qdrant` service on the TLS lane, or `--qdrant`).
  - It boots a fresh RE per runtime (a `sandbox` lane UUID and its own
    certificate) on `RE_SNAPSHOT_STORE=qdrant:<it>`, in a collection named for
    the run.
  - Each RE is driven as the voters were. Its ids, list, get (digest
    re-verified), restore and nearest must match its memory-store voter's.
  - Each must list only its own points, and the collection is deleted after.
  - Without an https Qdrant, the lane TLS, or `--corpus` and `--repo`, the leg
    is not evaluated, with the reason.
- **Cleanup:** it deletes every snapshot it made and resets every voter.
- **Not evaluated:** `RE_SNAPSHOT_STORE=off`, a boot setting covered by each
  engine's unit tests.
- Measured on the snapshot branches, 2026-11-27: PASS in 7 s. With the Qdrant
  leg, on a TLS Qdrant v1.20.0 verifying client certificates: PASS in 23 s.
`regression-sandbox.py` (stage `sandbox`, after kline-boundaries) checks the
sandboxed learning deployment, 5-of-5 (#605; scoped corpus #935, #943). How to
run an experiment by hand: `docs/SANDBOX_EXPERIMENTS.md`.
- **Every voter exports** its near-misses (`sandbox.py export`). The three must
  agree on what the sandbox replays:
  - the near-miss sample;
  - the affected machines (each K-line's focal machine, `scope` and
    `contributors`);
  - the scoped fingerprint from each voter's replica clones.

  Bundle sizes may differ, because each store keeps its instance's whole
  history, so they are reported, not compared.
- **One sandbox of three new instances** is built from one bundle: a replica of
  each voting runtime (`up --runtime`), one at a time.
  - Each replica's corpus is cloned from the source: a replica clone
    (`POST /api/engine/clone/machine/:id` with no asset and no envelope) of
    each affected machine, every line hash re-checked with `lib/jcs.py`.
  - The source corpus's `schemas`/`domains` are linked beside it.
  - Each replica has a `sandbox` lane UUID, its own state, store, registry,
    port and certificate.
  - It runs only once its fingerprint, read after its first, empty step,
    equals the **scoped** fingerprint.
  - The bundle is imported read-only.
  - **Assets** (owner, 2026-11-30; lass#41): when a replica clone answers
    `asset` (a clone made for a frame), `take_simulacra` asks the lifecycle's
    read-only `GET /frames/:assetId/simulacrum` with the engine role. It writes
    `<state>/assets/<assetId>/simulacrum.json` with its sha256, read-only.
    - The lifecycle is found from `LIFECYCLE_URL`, `LIFECYCLE_ENGINE_TOKEN_FILE`
      and `LIFECYCLE_CA`, else from `config/integrations.json`, the secrets home
      and the stack's `runtime/registry.json`.
    - An asset it can't take is named (`assetsMissing`), not failed: its lanes
      are already in the K-lines' ISRE.
    - A replica never calls the lifecycle.
- **Replay:** a spread of 8 near-misses, the earliest of each focal sequence
  taken a machine at a time (`sandbox.sample_near_misses`), each faithfully
  and then with the failing cell flipped. Then `down`.
- **Pass needs:**
  - every faithful replay reproduces its OSREs, `-1` cells included, and is
    abandoned again. The restore body carries the K-line's `heldBefore` as
    `heldAfter` (`re-kline/4`, #1134). A record from before `/4` has none, so
    its `-1` cells are left out on both sides (#1108);
  - every replica recorded K-lines of its own;
  - no voter's K-line store or the instance registry changes;
  - the three replicas agree on every outcome.
- **The release CLI** (`realityengine sandbox up`, `release/init/reinit.py`)
  works the same way:
  - `sandbox-prepare` runs on the install's network and clones the affected
    machines into `<state>/sandbox/<name>/corpus/machines`;
  - the replica container mounts that directory over the install corpus's
    `machines/`, so its domains, schemas and semantics stay the install's;
  - `--runtime` picks the replica's runtime;
  - `--whole-corpus` keeps the install's corpus and the bundle's whole-corpus
    fingerprint, for a source that can no longer be cloned (#943).

  `startUniverse.sh --sandbox-from` takes `--sandbox-runtime=` too.
- **TLS lane only:** without `RE_TLS=on` it reports not-evaluable.
- `scripts/lib/jcs.py` is RFC 8785 plus the `re-snapshot/1` digest, for a
  restore body the harness builds itself.
- Measured 2026-11-30 on the regression corpus, with the replica clone on the
  voters' feature branches: PASS. The scoped corpus had 11 machines,
  fingerprint `1214595f…` on all three voters. Each replica reproduced and
  recaptured 8 of 8, completed 2 when varied, and recorded 103 K-lines of its
  own. (2026-11-27, whole corpus: 8 of 8, 240 replica K-lines per runtime.)

## Push response shape

`regression-pe-step-contract.py` probes the push response at three levels, not
one — `response` (the top level, where `dispatch` lives), `step`, and
`step.mergeBatch[]` (element keys, unioned across elements). It read
`set(step.keys())` and stopped, so divergence above or below that level was
invisible to the stage whose job is catching it (#231), which is how #208
regressed after being closed.

Two properties, kept separate because they have different causes:

- **Conformance** — a runtime emits the declared key set. Only `step` has a
  declared set today (`COMPACT_KEYS` / `FULL_KEYS`, from SURFACE_SPEC.md).
- **Uniformity** — the runtimes emit the *same* key set as each other. Checkable
  at every probe point without first settling what the declared set ought to be,
  which is why it catches `dispatch` and `valuesPacked` now.

A runtime whose own `mergeBatch` elements disagree with each other is reported
separately again — that is a local defect, not a cross-runtime one.

`BOUNDARY_FILTERED` names the keys SURFACE_SPEC designates as **internal
augmentation** — `valuesPacked` on merge entries, C++'s `dispatch`, Scala's
top-level `id`. These are removed before the comparison, not reported after it,
and logged so the filtering is auditable rather than silent.

They are **not** pending defects. Per SURFACE_SPEC.md, "The observable
boundary", a runtime may carry more on its internal hop, and when that reaches
an observable route the correct handling is to filter it there rather than
require every other runtime to implement it. An earlier revision of this gate
registered them as divergences awaiting a fix — the exact reading that nearly
had base64 bit-packing implemented in a third runtime, byte-for-byte across
three languages, to satisfy a field no consumer reads (#208).

`scripts/lib/parity_identity.py` already applies this rule via `shape_only_keys`;
this is the same rule one layer down, so the two cannot disagree about what a
key set means. Adding a key here is a contract decision that belongs in
SURFACE_SPEC's "Already-settled instances" first. Anything not listed still
fails the stage.

A key present as `null` is not an observation and is dropped before comparison:
C++ and Scala carry `error: null` on a success response where LSP omits the key,
and all three are reporting the same absence of an error.

## Reset

`POST {pe}/api/reset` is **layer-local**: it resets the Perception Engine and
does not clear the RE's CES activation, its ISRE/OSRE histories or its step
counter. A defined starting point costs two calls and the obligation is the
caller's (SURFACE_SPEC.md, "Reset is layer-local", #211).

`scripts/lib/reset_contract.py` is the one implementation. Call
`reset_pair(post, re_url, pe_url, label)` or `reset_instances(post, instances)`
rather than restating the pair. Every comparison stage resets both halves
through it; `regression-reset-contract.py` resets the PE only, because that is
the contract it tests.

Reset **before** arming, never after: reset validates activity rather than
assigning it (#163), so arming first and resetting second discards the arming.

Both parity stages take `--no-reset` for a caller deliberately measuring
accumulated state.

- `corpus-parity-checkpoint.py`: reconstruct the corpus resident at iteration N
  of a completed loop run, from its `corpus-parity-loop.jsonl`.

  `--resume` reuses a *running* universe, which is no help once the universe is
  gone — and the interesting failures appear hundreds of iterations in. #167
  halted at iteration 862 after 6h27m; replaying that incrementally is ~6.5
  hours per attempt. The investigation instead rebuilt the resident manifest by
  hand and boot-loaded it, which ran in minutes. This is that, automated:

  ```bash
  scripts/corpus-parity-checkpoint.py summary  --results /tmp/re-corpus-parity/loop-*/corpus-parity-loop.jsonl
  scripts/corpus-parity-checkpoint.py command  --results ... --before 862 --out repro.txt
  ```

  **It reconstructs the corpus, not engine state.** A boot-loaded universe at N
  machines is not the same as one that reached N incrementally, and #167 turns
  on exactly that difference — the same machine set reproduced cleanly when
  boot-loaded, which is why "accumulated state surviving reset" is its leading
  hypothesis. A clean result means "not a function of corpus content", never
  "not reproducible".

  Machines from `skipped` iterations are never resident (they were not loaded),
  and an `isolated`-mode run is refused without `--force` because its corpus
  never existed all at once.

Notes that bite when changing these:

- What a comparison may compare is contract, not local convention:
  `SURFACE_SPEC.md`, "The OSRE value is the equality indicator across runtimes".
  In short — compare **values**, match by corpus `name`, never compare identity,
  and treat order as evidence only for the two fields that declare one
  (`activeRegions`, `mergeBatch`). Everything else compares as a multiset.
  `scripts/lib/parity_identity.py` applies the identity half so it is stated
  once rather than per stage.
- Per-iteration `POST /api/engine/reset` is what makes RE histories comparable:
  it clears ISRE/OSRE *and* zeroes the step counter.
- The corpus drives the perceptual space to 16944, above the 7680 every engine
  seeds at. **That is a seed, not a limit** — every engine grows its Reality
  Event length during machine loading to fit each declared mapping, so a
  universe launched at 7680 reaches 16944 on its own with every machine resident
  and live. `test-corpus-parity-loop.sh` and `startUniverse.sh` both seed at the
  final width (`scripts/lib/corpus-dimension.sh`) to avoid the reallocations,
  not to make the machines work.
  - Read the width from `GET /api/config`, key **`eventDimension`**. It reported
    the *seed* on cpp and scala and the grown space on lsp, so a default launch
    read 7680/7680/16944 and the 2-1 split was investigated as an engine
    disagreement (RealityEngine_CI#422, CPP#120, Scala#137). If you see a
    dimension split again, suspect the report before the space.
- Sources must be equalised before anything is compared. An active source one PE
  has and another does not is stimulus, and the trajectory comparison will
  faithfully report the difference as engine divergence.

## Known limits

- `GET /api/engine/stats` is not a parity-proven interface. Gates that relied on
  it are skipped (#311). Read the perceptual space width from `GET /api/config`,
  key **`eventDimension`** — no runtime emits `vectorDimension`.
- `regression-trajectory-parity.py` seeds one source without checking the
  others match, so it is exposed to unequal stimulus. Equalise sources first.

## The PIM mirror leg

`pim-mirror-leg.sh`, stage `pim-mirror` (local profile only), is the
HealthKit → PIM → POD leg of `localHealthkitBridge/docs/MIRROR_CONTRACT.md`
§8. MVP_ROADMAP D2 makes it block the MVP, so its skip report is a recorded
reason, never a pass. It is independent of the universe: it starts its own
CSS (compose project `re-ci-pim-mirror-<port>`) and PIM from the pinned
worktrees, with a per-run account password and bridge token, runs the bridge's
`PIMWireTests` against PIM's public API, requires `/api/pod/healthkit/status`
to count what landed, and tears everything down. The run's credentials are
deleted before the report directory is retained. It never touches an
operator's PIM stack or `.solid` data.

## MQTT in regression runs: the live Yuma broker, every lane

`regression-test.sh` defaults `--mqtt-broker-url` to
`mqtt://yuma.lateraledge.cloud:1883` on every profile, hosted and local (owner
decision, 2026-10-03). It replaced the hosted lane's seeded local mosquitto and
the local lane's default of no broker; the retained-fixture republish (#304)
and `seed-mqtt-fixtures.py` went with the seeded broker. `none`/`off`/`skip` is
the explicit opt-out (#311). Mappings default to
`RealityEngine_CPP/config/mqtt-mappings.yuma.json`. The bridges are live from
boot and muted before the first measurement stage; `run_mqtt_yuma` enables the
bridge it tests and re-mutes on the way out (#307).

**If the broker is there, test it; if it does not respond in 10s, skip with the
reason** (owner decision). `probe_mqtt_broker` decides once, before the universe
starts, with a 10s TCP connect: an absent broker is not handed to the engines
(no bridge spends the run retrying it) and `run_mqtt_yuma` records the skip and
its reason in `reports/mqtt-yuma-skipped.json`. A third-party broker's absence
says nothing about the engines.

## Node: one minor, and it tracks upstream

Every repo pins the same Node minor, held once in its `.nvmrc`. Workflows read
it (`actions/setup-node` `node-version-file`); `lib/node-env.sh` and
`regression-test.sh` read CI's. What cannot read a file names it: the
`node:<minor>-alpine` / `-bookworm-slim` images (CI, Manager, PIM,
`release/images.json`, localOpenClawStack's `NODE_IMAGE`) and PIM's strict
`engines` range.

When Dependabot proposes a new node image, or nodejs.org ships a newer minor,
run `advance-node.sh` (a plan) and then `advance-node.sh --execute`. It branches each repo
from `origin/main`, rewrites its pins, opens a PR, moves the local nvm install
and its default alias (carrying the global packages over), and re-pins
localOpenClawStack's operator `.env` digest after backing it up. Dependabot
alone moves only a Dockerfile, so its node PR fails
`tests/test-node-env.sh` until the advance has run; the advance PR supersedes
it. Merge the sibling PRs before CI's: the test checks every sibling checked
out next to CI.

## The nightly regression on the long-run Mac

The long runs go to the more capable Mac (owner, 2026-12-30): the Mac Studio,
where the test iPhone is attached, so the `healthkit-bridge` device leg runs
there. Its v0.0.3 release install was retired the same day (volumes backed up
under `~/.reality-engine/backups/v003-install-20261230/`; images and Ollama
models kept) so the regression has the machine to itself.

- `nightly-regression.sh` runs the full live regression of origin/main:
  `RE_FREE_PORTS=true RE_TLS=on RE_ACS_VOTE_ORCHESTRATOR=on regression-test.sh
  --execute --no-openclaw --keep-runs 2`, from a workspace of its own
  (`RE_NIGHTLY_WORKSPACE`, default `~/workspace/re-nightly`). It clones and
  resets every repository in `regression-test.sh`'s `REPOS` (read from the
  script), so an operator's checkouts are never touched; a non-empty
  directory without its `.re-nightly-workspace` marker is refused.
- It skips, and records the skip, while `$RE_NIGHTLY_STATE/PAUSED` exists (the
  file's text is the reason) or while anything else holds the machine: a
  regression run, `startUniverse.sh`, or a held engine instance lock. **Pause it
  for a certification window** (RELEASE.md E3 on that Mac).
- The regression leaves its universe up when it exits, pass or fail. The
  wrapper stops it afterwards with that run worktree's own `stopUniverse.sh
  --stop-docker --keep-ollama`, and again before a run for one an interrupted
  night left behind. An engine running from a nightly run worktree is the
  nightly's own and never counts as the machine being busy; otherwise one
  failed start (studio-20261230d) would skip every later night.
- Results: `~/.reality-engine/nightly/latest.json`, `history.jsonl` (run id,
  status, every pinned commit, stage counts, failed stages) and
  `logs/<run-id>.log`; the run directory is the regression's own.
- `install-nightly-regression-agent.sh` prints, and with `--execute` installs,
  the LaunchAgent `org.energyos.realityengine.nightly-regression` (01:00 local
  by default; `--hour`/`--minute`; `--remove --execute`). It runs bash 5
  directly from the workspace's own clone, so each night runs that night's
  main. On demand: `launchctl kickstart gui/$(id -u)/org.energyos.realityengine.nightly-regression`,
  or run the wrapper with `--run-id` and `-- <regression args>`. A sleeping Mac
  runs it on wake; waking it needs the owner's `sudo pmset repeat wakeorpoweron`,
  which the installer prints and never runs.
- The runtime has no login profile, so the wrapper also sets the Machines
  semantic gates' tools when present: `~/.local/bin/robot` on PATH and
  `PYSHACL_PYTHON`/`QUDT_PYTHON` from `~/.venvs/realityengine-semantics`.
  Without them `validate-machines` stops the run (it did on the Studio's first
  run, studio-20261230a). Likewise `DEVELOPER_DIR` is Xcode
  (`RE_NIGHTLY_XCODE`) when `xcode-select` names the Command Line Tools,
  which have no XCTest: the bridge's `swift test` stopped studio-20261230b.
  And `RE_HOST_VENV` names `~/.reality-engine/venv-py315` when it exists: the
  harness's `bash -lc` steps get path_helper's PATH, where `python3` was 3.10
  on the Studio and the Ollama TLS front refused to start (studio-20261230c);
  that Mac's `~/.bash_profile` puts the venv and Homebrew OpenSSL first when
  the variable is set. The log records the login shell's `python3`.
- `~/.reality-engine/nightly/nightly.env` (mode 600, `KEY=VALUE` lines, never
  executed) holds that Mac's own settings, since the workspace clones carry no
  `.env`: `DEVELOPMENT_TEAM` for the `healthkit-bridge` device leg (it skipped
  without one, studio-20261230f). The log names each key it sets, never a value.
- **Its own compose projects** (owner, 2026-12-30). Every stack's compose
  file names its project `${RE_COMPOSE_PREFIX:-}<name>` (unset: today's name),
  and the wrapper exports `RE_COMPOSE_PREFIX=nightly-`
  (`RE_NIGHTLY_COMPOSE_PREFIX`), so the nightly's containers, volumes,
  networks and built images are `nightly-…` and the Docker preflight's `down
  --rmi local` never reaches an operator workspace on the same Mac. The first
  Studio run, before this, removed that workspace's `localaistack-api` and
  `local/openclaw-gateway` images. Fixed `container_name`s (`localai_*`,
  `reality-engine-*`) are still global: the two workspaces never run at once.
  Its stacks also take their own subnets, 10.211-10.215 (`RE_CI_SUBNET`,
  `LOCALAI_SUBNET`, `LANGCHAIN_SUBNET`, `OPENCLAW_SUBNET`,
  `RE_RELEASE_SUBNET`; #984 pins the defaults in 10.203-10.210), except the
  fixed-name `reality-engine` network.
- `tests/test-nightly-regression.sh` covers the plist, the `REPOS` read, the
  workspace refusal, the paused run and the recorded status, writing only to
  a scratch directory.

## Regression run history is bounded: two runs

`regression-test.sh` keeps the **2** most recent run directories under
`.regression-tests/runs/`, the current run included, and removes older ones with
their git worktrees and `Regression-Test-*` branches in every member repo. Each
run holds full worktrees and builds (1.6-3.9 GiB). Unbounded, they filled the
disk twice on 2026-09-24 and put Docker's containerd store into I/O errors and
then read-only. Pruning runs after the Docker preflight has stopped the
old universe, so nothing still mounts what is removed. Change it with
`--keep-runs N` or `REGRESSION_KEEP_RUNS`; `0` keeps everything.

**"Most recent" is by time, and the newest certifying run is always kept.**
`scripts/lib/run_history.py` decides both, for pruning, for `--retain`, and for
the comparison baseline in `regression-report.py`:

- A run's time is its manifest's `finishedAt`, else `startedAt`, else the
  directory mtime, never its id. Ids are free-form, and sorting them by name
  deleted the release candidate on 2026-10-08: build-only `build-1008` kept
  `pr544-1639` (10-05) and removed `main-1007` (10-07).
- A *certifying* run completed and ran the live stages. The manifest records
  this as `phases.liveTests`; for older manifests, `reports/service-inventory.json`
  marks a run that started a universe. The newest certifying run is kept even
  when `--keep-runs` leaves no room for it. It is the comparison baseline, and
  the release candidate (D3, `docs/MVP_ROADMAP.md`). A build-only run is never
  the baseline.
- Still pin a release candidate as soon as it exists (copy its
  `release-manifest.json` into `releases/`). A newer certifying run will
  supersede it here.

## Transport security: TLS 1.3 on every link (#668)

The rule is in `docs/ENGINEERING_CONTRACT.md`; the design in
`docs/TRANSPORT_SECURITY.md`.

- `lib/re_pki.py`: the system PKI. A CA per lane under
  `~/.reality-engine/pki/<lane>`; ECDSA P-384 service and instance
  certificates (`urn:uuid:<instance_uuid>` for an engine instance); renew,
  revoke, CRL, verify; `paths NAME` for a service's files. It never edits a
  trust store; `trust-command` prints the owner's step.
- `check-transport-inventory.py`: checks `config/transport-profile.json` and
  `config/transport-inventory.json`. With `--require-compliant` it is the
  release gate.
- `transport-probe.py` (#728): probes every inventory link the running lane
  serves (resolved from the instance registry, the universe manifest and
  `config/integrations.json`), with `openssl s_client` 3.5+ and a plain socket:
  TLS 1.3 as a profile client with and without the harness certificate,
  TLS 1.2, a suite outside the profile, and plaintext. It fails on plaintext or
  a downgrade an accepted deficiency does not allow, and records mTLS as
  observed. `--write` stores `probe.<lane>` in the inventory and moves a link's
  status only when every lane it lists has a probe; `--apply REPORT...` records
  saved reports the same way. The asset stack's own service file
  (`localAssetStorageStack/runtime/registry.json`) names its listeners and
  their CA. `--endpoints FILE` adds listeners the lane knows that nothing else
  names; `--only-endpoints` probes just those (a pass from a container on a
  compose network). An external link (`audience: external`) is probed at its
  inventory `probeTargets` as the profile holds outside parties: a profile
  client verified against the system store, never a stage failure
  (`--external-only`, `--no-external`). A deficiency's `probeAccepts` names
  findings the owner accepted, which are recorded instead of failed. The
  `transport-probe` regression stage runs it with `RE_TLS=on`: on the release
  lane from the host with the install's endpoints
  (`lib/release_probe_endpoints.py`) and from a container on the install's
  network; the PIM mirror leg probes PIM and its CSS while they are up
  (`transport-probe-pim.json`).
- `transport-bom.py`: the transport inventory's bill of materials. Resolves
  `config/transport-bom-components.json` (the component behind every link, and
  each lane's artifact) into `config/transport-bom.json` and
  `docs/TRANSPORT_BOM.md`; `--check` fails a stale BOM, a link no component
  serves, or a component naming an unknown link. Commits are a release's
  (its manifest), never the BOM's.
- `lib/obs_front_conf.py` (#729): the OpenSSL (nginx) fronts of Loki,
  Prometheus and Grafana, from the profile. On the lane each Go service listens
  on its container's loopback and its front serves the public port with mTLS
  (Grafana's 3000 is the browser's; tls-proxy reaches it on 3443).
- `follower-conformance.sh` runs on the lane with `RE_TLS=on`: rust-1 serves
  TLS 1.3 with an instance certificate from the lane PKI, every call presents
  the harness certificate, and its listeners are probed
  (`transport-probe-rust.json`). go-1 serves TLS 1.3 + mTLS too, but Go
  cannot restrict TLS 1.3 suites, so each of its listeners takes a loopback
  port of its own behind `lib/tls_front.py`, an OpenSSL (Python 3.15 `ssl`)
  front that serves the public port at the profile and re-originates TLS 1.3
  + mTLS to Go (RealityEngine_GO#6). The front → Go hop is inventory link
  `go-front-to-go`: TLS 1.3 + mTLS, with Go's extra AES-128 suite accepted
  as a deficiency on `loki-front-to-loki`'s terms (owner, 2026-11-24). The
  lane probes it beside `go-re-pe`. Clearing both Go-suite deficiencies is
  the release-v0.0.3 stretch goal #854.
- `check-insecure-transport.py`: fails a new `http://`, `ws://`, `curl -k`,
  `rejectUnauthorized: false`, `verify=False` or similar, across the focus
  set. The baseline only shrinks; `--write --ref origin/main` records it from
  every sibling's `main`, with this repository as checked out.
- `lib/lane-tls.sh` (#732), sourced by `startUniverse.sh`: prepares the lane's CA
  and the harness client certificate, and issues each engine instance its
  certificate (`urn:uuid:<instance_uuid>`, `<id>.localhost`, `$HOST_IP`).
  **`RE_TLS` (default `off`) is the lane switch.** Off: nothing changes for the
  engines and no `RE_TLS_*` reaches them. On: each spawn gets
  `RE_TLS_CERT/KEY/CA/CRL`, URLs are `https`, and health polls go through
  `lane_curl_get` with the lane CA and the harness certificate. The switch is
  turned on only when every voter and client on the lane supports TLS (the
  lockstep in `docs/TRANSPORT_SECURITY.md`). `lane_curl` refuses macOS's
  SecureTransport curl when the lane is on.
- Tests: `tests/test-re-pki.sh`, which runs a real TLS 1.3 + mTLS handshake on
  loopback (`X25519MLKEM768` where OpenSSL supports it),
  `tests/test-transport-inventory.sh`, and `tests/test-transport-probe.sh`
  (three loopback listeners under a throwaway CA; skips without OpenSSL 3.5+).

## Standing rules

The standing rules are in
`../docs/ENGINEERING_CONTRACT.md`, which is
authoritative. They are not listed or summarised here, so this file never
falls behind the contract. Read it before changing anything here.

## Managed BACnet provider

`bacnet-service.py` is the foreground TEST_ONLY operator; `lib/bacnet_universe.py` owns its launch receipt and confirms Source retirement before stop success. `lib/bacnet-provider.sh` connects explicit private configuration to universe hooks. External MCP attachment remains separately owned. `test-bacnet-service.py` tests actual isolated native SC/PE recovery and operator helpers; `tests/test-bacnet-operator.py` tests ownership plumbing, not native conformance. See `../docs/BACNET_INTEGRATION.md`.

`test-bacnet-asset-models.py` qualifies the complete declared nominal sixteen-kind inventory via 49 explicit native SC/PE Sources, independent PCC arithmetic, signed scripted model effects and fail-closed quality/retirement. It neither broadens storage-only MCP actuation nor qualifies the entire domain.

`test-bacnet-per-asset-control.py` qualifies the explicitly opted-in per-asset MCP profile via eight native ACK paths, guarded existing-gateway task mapping, replay refusal and non-storage reopen. `bacnet-service.py` accepts `controlProfile: PER_ASSET_NOMINAL_V1`; absence retains storage-only behavior. Managed policy hashes cannot be silently changed on reopen. See `../docs/BACNET_INTEGRATION.md` for the unbound/certification and denied-breaker boundaries.

Live Energy coupling: `test-energy-live-coupling.py` composes the existing domain A2A adapters with the per-asset native fixture. `lib/energy_advisory_coupling.py` owns the independent TEST_ONLY storage policy; no model receives signing authority. See `../docs/ENERGY_LIVE_COUPLING.md` for scope, invocation and retained historical SOAP/WSDL assets.
