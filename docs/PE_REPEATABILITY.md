# TypeScript PE repeatability (#398)

The PE must not select a clock driver merely because the corpus has test
sources. A bootstrap interns seed material; explicit pushes or an explicit
`/api/auto/start` request drive it. The TypeScript fix is stacked on Manager
#464; this verification is stacked on CI#1113, reusing its isolated TLS launcher.

## Reproduction and fix

On the 28-machine regression corpus, the unchanged TypeScript PE started its
1,000 ms automatic timer after bootstrapping recurring sources. With no push
request, its RE advanced from commit 0 / step -1 to commit 2 / step 1 over the
idle observation. All five voters stayed idle. This provides a concrete cause
for #398's extra dispatches and ever-growing K-line counts.

The TypeScript change removes that timer start. It also honors
`PE_SOURCE_BOOTSTRAP=off|0|false|no` for boot-time interning; the dynamic
bootstrap route remains available. Persisted sources are still restored, so
this flag does not erase an operator's source store. Source activity and
recurrence rules, live inputs, randomness and provider responses are unchanged.

## Verification design

`regression-pe-repeatability.py` requires all five voters and exactly one
TypeScript follower in a disposable `pe-repeatability-isolated` instance
registry. It never targets a deployment universe. The isolated launcher uses
free ports, task-private PKI, TLS 1.3/mTLS and task-only K-line/source stores.
It copies one corpus and supplies one pinned semantic manifest to all engines.
The TypeScript follower has a separate C++ RE.

The gate waits for corpus bootstrap, checks that no participant starts an auto
driver or commits during idle observation, then arms the corpus test sources.
For each participant it resets both layers, clears the diagnostic ledger via
`clearAudit`, and performs three independent 30-push drives. It checks exactly
30 RE commits per drive and no further commits, records or K-lines after a
1.3-second idle observation. Dispatches are real `dry-run` dispatcher records,
not cached provider replies. Closed K-lines are measured as store deltas, and
compared by outcome and machine, with open counts by machine.

Every runtime's complete normalized dispatch payload repeats across its three
runs. Only generated record/envelope/correlation identities, participant clocks,
wall-clock timestamps and paired RE endpoints are abstracted. Across runtimes,
semantic dispatch comparison additionally accounts for the variants explicitly
allowed by Machines' `ai-trigger-envelope.schema.json`: singular/plural CES
identities, display names/outputIndex, and optional processId/processName.
Sequence attribution must still equal the dispatch record's sequenceIds.
Governance, actions, values, provenance, semantic IRIs and all other fields stay
in comparison. Four comparison tests prove these values cannot be hidden.

**Full ledger wire identity is a separate verdict.** The report retains full
normalized payloads and each runtime's envelope key sets. It does not label the
schema-permitted wire variants byte-identical. The initial strict comparison
exposed those differences and a manifest-resolution mismatch in the test lane;
the manifest mismatch was corrected by pinning the same input for everyone.

After the parity drive, a fresh TypeScript process verifies boot interning off,
dynamic interning while boot interning is off, and explicit automatic start and
stop. Neither bootstrap may commit a step. Explicit automatic driving must
advance the RE and stop advancing after the stop request settles.

## Final local results, 2026-12-21

The final gate passed **1,480 checks** (18 drives, 540 requested pushes).
Each of the three runs on **each** participant produced:

| Participants | Dispatch records | Closed K-lines | Open K-lines |
| --- | ---: | ---: | ---: |
| C++, Lisp, Scala, Rust, Go, TypeScript (each) | 107 | 597 | 11 |

All five voters agree on semantic dispatch records and K-line counts by machine
and outcome; TypeScript conforms. Every participant repeats its full normalized
ledger. All three TypeScript drives have exactly 30 requested RE commits and
remain idle after driving stops. Separate boot-off/dynamic-bootstrap/explicit
auto-control checks passed: zero boot sources, 28 dynamically interned sources,
and exactly one explicitly requested automatic commit. TypeScript typecheck,
build and all 403 unit tests passed; four comparison-safety tests passed.
The stacked clone-composition regression also passed all 242 checks.

Full ledger wire identity is **false**, as reported rather than hidden:
Lisp carries `sequenceNames`; TypeScript carries the schema's singular CES fields
and omits optional process identity/display fields. These existing allowed
variants were preserved. No machine/engine was selected as a reference.

Final lane: `/private/tmp/pe-repeatability-398/final/run-20261221T072116-d7e93f01`.
The runtime code is the TypeScript server change on this branch; voter artifacts
are the exact five previously built clone-composition worktrees recorded in lane
provenance. Both this CI branch and Manager's branch are stacked on the unmerged
#324 branches; coordinated review must retain that dependency.

## Reproduction

Build each runtime first, then run from this CI checkout:

```bash
python3 scripts/verify-clone-composition-local.py \
  --repeatability --corpus-dir /path/to/pinned/regression-corpus \
  --runtime-root cpp=/path/to/RealityEngine_CPP \
  --runtime-root lsp=/path/to/RealityEngine_LSP \
  --runtime-root scala=/path/to/RealityEngine_Scala \
  --runtime-root rust=/path/to/RealityEngine_Rust \
  --runtime-root go=/path/to/RealityEngine_GO \
  --runtime-root typescript=/path/to/RealityEngine_Manager \
  --java /path/to/java --node /path/to/node \
  --evidence-dir /private/tmp/pe-repeatability
python3 -m unittest discover -s scripts/tests -p test_pe_repeatability.py -v
```

The corpus in the local run was copied from `config/regression-corpus.txt`,
resolving machine JSON under Machines and localAIStack. Its source-file hashes
are in `/private/tmp/pe-repeatability-398/corpus-provenance.json`. The baseline,
first comparison and final comparison are retained under that task directory.
Each lane holds `report.json`, source/binary `provenance.json`, the pinned
semantic manifest and hash, process logs and its disposable instance registry.
The lane also contains private PKI material; do not publish that material.
No runtime artifacts or keys are committed.

## Scope

This verifies repeatability of explicit corpus-test-source drives and dry-run
dispatch. It does not make inherently random simulated inputs or external
provider replies deterministic, certify a full-corpus sweep, or resolve the
schema-permitted envelope wire variants. The historical 583 K-lines in #398
are not a fixed oracle for a different corpus revision; the five live voters'
agreement is the comparison, never one nominated engine.
