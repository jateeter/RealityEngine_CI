# Full-corpus native PE-loop sparsity — Go and Rust, 2 January 2027

V0.0.4 observational study. V0.0.3 remains closed. CI #1267 remains ON HOLD; its owner-held specification and YAML are unchanged, and all ten allocator findings remain open.

This is the successor to the [initial go-1 RE-only measurement](../full-corpus-sparsity-20270102/README.md). It adds native Source assembly, PE-to-RE submission and RE-to-PE feedback. Earlier reports and raw observations remain historical evidence; this report does not replace their bytes.

## Measurement protocol

- Load every machine in the canonical corpus: 1,582 definitions across 15 domains. Include the 21 separately owned localAI definitions; preserve two pre-existing runtime topology machines. Factory candidates outside these two roots are excluded.
- Preserve existing exports, event histories, dry-run dispatch ledgers, settings and K-line state before the run. Skip resident names rather than overwrite them. Do not reset either engine or rewind existing Sources.
- Use the existing native Source bootstrap to intern full-corpus `inputSequences`. Validate existing Source membership and test definitions afterward. Check that the PE dimension, assembled-vector length, RE dimension and committed pair lengths all cover the full corpus.
- Keep automatic stepping OFF, frame starter OFF and dispatch in its existing dry-run mode. Use bounded synchronous `POST /api/push` requests. The PE itself assembles its native Sources, invokes the RE and adopts/folds the returned space. The observer does not submit direct RE inputs.
- Retain the complete paired observation and per-machine result for each sampled push. Recalculate sparsity from saved records independently. Existing live providers, source precedence, held state and prior histories remain in force; this is not an isolated/reset-state parity experiment.
- Keep the existing zero-seed matcher behavior as a **pre-CI #1289 baseline**. The new -1 unasserted-cell ruling is tracked separately; no new seed/comparator behavior or held allocator wording is implemented by this study.

## Results and interrupted live window

Rust loaded all **1,603 expected file-backed definitions across all 15 canonical domains**, preserving two existing topology machines (**1,605 resident machines**). It added 1,556 missing definitions, skipped 47 existing names and reported no errors, in 70.18 seconds. Its allocated span was **20,212 cells**; resident mapping high water was **20,206**, leaving six extra allocated tail cells. No allocator interpretation or safe-removal claim is inferred from that tail.

| Rust loaded-set structural metric | Cells |
|---|---:|
| Input coverage | 9,838 |
| Output coverage | 5,872 |
| Combined coordinate footprint | 12,880 |
| Allocated positions outside both window types | **7,332 (36.28%)** |

The canonical-only packing estimate remains **37.11%**, and preserving non-clone infrastructure gives **24.38%**, as below. The loaded-set figure includes both localAI definitions and retained topology machines, and uses Rust's actual allocated length.

Go's PE initially reported **16,944** cells. Two intervening pushes advanced its global step from31 to33 and grew it to **20,206 before** the explicit bootstrap. The study then bootstrapped 1,556 missing test Sources, preserved existing test bindings and verified PE/RE dimensions and assembled lengths. No guard Source or restart was needed. This chronology is retained; the study does not falsely attribute the earlier growth to its bootstrap.

Go completed **23 paired native PE-loop observations**, RE steps112–134, each evaluating all **1,605 machines** with **20,206-cell ISRE and OSRE**. Among those saved samples:

| Activity metric | ISRE | OSRE |
|---|---:|---:|
| Cells changing value | 8,036 | 5,515 |
| Union of nonzero positions | 8,145 | 5,583 |
| Peak nonzero positions | 4,598 | 4,565 |
| Peak nonzero positions excluding legal -1 | 4,598 | 1,343 |

There were **34,488 matched-event occurrences** across **1,584 machines**. Complete per-machine matched/activated identifiers and counts are preserved in [the partial match table](go-per-machine-matches-partial.json). K-line capture was disabled as found, so this is not K-line qualification.

**The planned 79-step run was interrupted, not passed.** During collection an external activity reset Go from1,605 machines to29, its step counter to0 and its required footprint toward the regression selection. Rust's step counter also reset. The next paired-record read returned HTTP408; the collector stopped without replaying the push. All23 complete records are retained. The original collector had not journaled that final successful push before its pair read, so that unsaved receipt/pair is an explicit evidence gap, not reconstructed data.

The conflicting local process tree was identified read-only: `scripts/deploy-validate-scheduled.sh` → `scripts/deploy-validate-agent.sh` → `scripts/run-all-tests.sh --deployment` → Manager Playwright tests. The deployment validator had been running over three hours, and its operational test phase over an hour. Its exact individual reset request was not captured, so the process ownership and concurrent corpus/reset observations establish overlap, not a packet-level attribution of every reset. Codex issued no reset, unload or restart. No foreign process was stopped.

Further pushes and Rust Source bootstrap/loop execution are paused pending an exclusive window. Rust's all-domain load is measured; a clean Rust PE-loop measurement is **NOT RUN**. The Go results are **PARTIAL/INTERRUPTED**, not a clean end-to-end pass. Histories already cleared by the competing run cannot be restored from invented observations; pre-run snapshots and saved records remain local.

The collector successor now checks resident count, dimension, instance identity and step rollback before another push, and journals each successful push result before retrieving its pair. A failed pair read does not cause command replay. Two isolated regressions pass: reset refusal before push, and receipt preservation/no replay after HTTP408. This successor has not been rerun on the contested live universe.

The report PR's hosted shared-core workflow was skipped, so that hosted lane is not the identified mutator. Hosted script checks separately failed on a sibling Manager Ladybird driver's newly counted plaintext URL; that failure is preserved and remains open, with no transport-baseline waiver or unrelated Manager edit in this study.

## Scope of the conclusions

Every recorded step must contain a result for every resident machine, with full-sized committed ISRE and OSRE records. These checks establish full-corpus loop coverage for the sampled workload, not that every CES path or hardware integration passed.

The source-interference policy differs from the earlier direct-RE composite schedule: the native PE applies incumbent activation order, live-versus-test precedence, declared arbitration and output folding. New test Sources loop; existing Sources retain their prior phase. Different initial states and current provider values also limit direct Go/Rust behavioral comparison. A similar cell count is not a parity verdict, and a difference is not automatically an engine defect.

Observed nonzero presence, merged writes and value changes are separate metrics. Zero is meaningful. Legal OSRE -1 readings are reported separately. Cells without observed changes are not authorized for removal.

Per-machine matched/activated event counts and asserted-output observations are preserved for later seed-change comparison. K-line capture settings and per-step K-line facts are retained as found. When capture is disabled, empty facts are **not** proof of K-line correctness or equivalence.

## Static packaging estimate

The source corpus is unchanged from the earlier study: 20,206 addresses, 12,708 combined canonical input/output positions, and 7,498 machine-window gaps (**37.11%**). With separately owned localAI definitions the combined footprint is 12,868; retaining non-clone provider/reserved bands requires 15,279 positions, leaving a conditional **24.38%** packing estimate. The inactive full clone reservation is a separate capacity scenario.

These are hypothetical coordinate-remapping savings. External references, saved histories, arbitration and provider mappings must be audited/remapped and compared before a packed package can be accepted. Fixed high-address dense consumers can eliminate dense-length savings. No compact package or allocator implementation is delivered here.

## Reproduction

The observer is [observe-pe-loop-sparsity.py](../../../scripts/analysis/observe-pe-loop-sparsity.py). It requires a fully loaded, correctly sized pair and a coordinated live window. `--execute` advances the selected runtime; it never bootstraps Sources, resets state, changes seed behavior or enables capture itself. Recalculate saved results with [verify-pe-loop-observations.py](../../../scripts/analysis/verify-pe-loop-observations.py).

Raw runtime observations remain locally retained; portable aggregate/per-machine event counts and byte commitments are published separately. Hashes alone do not make raw private state remotely available. Live binaries are not independently build-attested by this study. No release, five-voter certification, production actuation or merge is implied.


## Remaining execution requirement

Obtain an exclusive live window by allowing the scheduled validator to finish, or by owner-authorized stopping of that specific run with its evidence retained. Then re-inventory the runtime, reload only missing definitions, verify/synchronize PE capacity, and run fresh Go and Rust observations without replaying an uncertain prior operation. Neither a fixed corpus hash nor a safe removal decision can be inferred from the interrupted run alone.


Portable results: [Rust structural snapshot](rust-structural-summary.json), [Go interrupted aggregates](go-pe-loop-interrupted-summary.json), [independent recalculation](go-partial-independent-check.json), [checks](checks.json), [evidence commitments](evidence-index.json), and [collector regression log](collector-guard-tests.txt).
