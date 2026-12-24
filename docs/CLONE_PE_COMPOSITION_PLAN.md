# Clone PE composition: implementation and verification

Owner decision: machine-authored normalization and `cloneId` plus `generation`
completion identity. Implements the PE work tracked by RealityEngine_Manager#324
across C++, Lisp, Scala, Rust and Go voters and the TypeScript PE follower.
The follower never votes. Changes are prepared on `feat/324-clone-pe-composition`;
this document does not claim review, merge, deployment or full-corpus migration.

## Contract and behavior

[SURFACE_SPEC, Cloneable machines](../SURFACE_SPEC.md#cloneable-machines)
is authoritative. Machines' `schemas/fanout-normalization.schema.json` defines
executable rule data on producer edges. Rules name an output-relative element
and `copy`, `eq`, `ne`, `lt`, `lte`, `gt` or `gte`; predicates take a numeric
operand. Edge order, then target-element order, determines private fanout order.
No implementation parses `normalizedElements` prose or invents positional rules.

Every PE validates the complete authored rule set before stepping its paired RE.
It folds committed clone outputs into only that clone's allocated fanout in its
next-input persistent vector. Zero-cell handoffs do not enlarge that vector;
16-cell fanout occupies its full quarter without touching the private bus.
Definitions are cached by clone identity and generation; retired entries are
pruned. Allocation lookup remains fresh on every push.

Clone completions resolve against the paired RE's live allocation, override a
template source mapping, and create a source scoped to the clone tenancy.
Malformed identity/values return 400, missing clones 404, and stale generations,
conflicting envelopes or explicit regions 409. Ordinary completion mapping is
preserved. Completion sources retain existing source lifetime semantics within
their tenancy; they are removed before assembling a different tenancy's push.

Each PE includes a complete `cloneGenerations` snapshot in its RE step request.
Each RE verifies it inside the same lock/actor that serializes clone recycling
and stepping. A changed snapshot returns 409 without committing a step. A
malformed snapshot returns 400. This closes the lookup-to-step recycle window.
On tenancy changes, the PE clears retained block values and fold bookkeeping
before assembly. The guard remains optional for existing manual-perception
callers; identity persistence across an RE restart is unchanged.

## Implementation map

| Repository | Main implementation |
| --- | --- |
| CPP | `include/reality/clone_composition.hpp`, PE server, RE step guard |
| LSP | `src/perception-service.lisp`, actor-serialized RE step guard |
| Scala | `CloneComposition.scala`, PE routes/engine, RE routes guard |
| Rust | `src/pe/clone_composition.rs`, push/ingest/state, RE step guard |
| Go | `internal/pe/clone_composition.go`, push/ingest/state, RE step guard |
| Manager | `cloneComposition.ts`, PE server/state, completion request fields |
| Machines | normalization schema, schema fixtures and validation gate |
| CI | normative surface, synthetic fixture, isolated launcher and parity gate |

## Final local verification, 2026-12-21

The tracked launcher ran prebuilt artifacts from the isolated task worktrees.
It used `RE_FREE_PORTS=true`, task-private PKI, TLS 1.3 with client certificates,
and one identical synthetic machine corpus per engine. TypeScript was paired
with a separate C++ RE. Only task-owned processes were launched and stopped.
No deployment universe or foreign service was restarted.

| Live case | Checks | Result |
| --- | ---: | --- |
| Seven authored rules, multiple edges, repeated/nonconsecutive targets | 242 | PASS |
| Zero-cell document handoff | 242 | PASS |
| Full 16-cell fanout | 242 | PASS |
| Missing normalization | 38 | PASS: refused, no RE step |
| Unknown operator | 38 | PASS: refused, no RE step |
| Output index outside allocation | 38 | PASS: refused, no RE step |
| Rule/target count mismatch | 38 | PASS: refused, no RE step |
| **Total** | **878** | **Five voters agree; TypeScript conforms** |

Positive runs check health, allocation-relative numeric results, assembled
vector length, template/shared-bus isolation, clone isolation, completion mapping
override, invalid identity/envelope/region/width, malformed and stale snapshot
refusal with unchanged RE clock, and block recycle/reuse with source retirement.
The authored output includes fractional values, so `copy` is distinguished from
booleanization. All seven operations have explicit expected results. The gate
checks stale snapshot rejection deterministically; it does not claim a stress
test of every possible concurrent HTTP interleaving.

Supporting checks: C++ `make test`; Go PE/engine race tests and `go vet ./...`;
Rust R0/R1 (116 library tests, release build, corpus and surface conformance);
Scala RE 254 and PE 252 tests; TypeScript typecheck, build and 403 tests; Machines schema
validation 1,666 artifacts and 15 cloneability contract tests. Final Lisp image
build succeeded and all live cases passed. Its broad suite is blocked by a
pre-existing corpus-count assertion: expected 1,058, measured 1,074. The exact
unchanged base revision also measures 1,074; that assertion was left untouched.

Raw local evidence is under `/private/tmp/clone-pe-324/final/run-*`: each run
contains `report.json`, `provenance.json` (source base/diff and artifact hashes),
task process logs and its disposable instance registry. Private PKI material is
also there and must not be published. Raw runtime artifacts are not committed.

Reproduce after building each checkout (pass runtime overrides for worktrees):

```bash
python3 scripts/verify-clone-composition-local.py \
  --runtime-root cpp=/path/to/RealityEngine_CPP \
  --runtime-root lsp=/path/to/RealityEngine_LSP \
  --runtime-root scala=/path/to/RealityEngine_Scala \
  --runtime-root rust=/path/to/RealityEngine_Rust \
  --runtime-root go=/path/to/RealityEngine_GO \
  --runtime-root typescript=/path/to/RealityEngine_Manager \
  --java /path/to/current/java --node /path/to/node \
  --evidence-dir /private/tmp/clone-composition --fanout-case normal
```

Repeat with `--fanout-case zero` and `full`, then with
`--invalid-rule-case missing`, `unknown-op`, `out-of-range`, `count-mismatch`.
The launcher creates an isolated instance registry. The underlying
`regression-clone-composition.py` refuses inventories without its disposable
purpose marker and requires all five voters plus one TypeScript follower.

## Remaining corpus work and limits

Existing producer edges do not yet carry executable normalization. Schema
compatibility is preserved, but their clones now fail closed when a PE push
needs those missing rules. A prior static assessment found 1,287 cloneable
templates and 121 edges whose normalization wording differs from the common
text; that assessment is not a runtime vote or a semantic authoring decision.
Machine owners must author and review those rules. No bulk conversion from
prose, full production clone sweep, lifecycle document delivery, or external
agent/provider integration is claimed here. These remain separate from the
verified PE implementation and #324 follower parity.
