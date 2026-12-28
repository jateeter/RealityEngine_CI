# Shared-core parity diagnosis — V0.0.4

Failed evidence is retained, not relabeled. V0.0.3 stays closed; remaining
Mosquitto work stays open. No domain acceptance, production recovery or
non-author approval follows from this repair.

## Exact failing run

[Run 52134625132](https://github.com/jateeter/RealityEngine_CI/actions/runs/52134625132),
job 161210750967, CI head `dbdabbd2f84cb90285a61027be1faa7ed50de9fc`:
all five voters plus cpp-2 started; smoke 6 passed; integration 5 passed/4 skipped;
broader CI e2e 26 passed/1 skipped/1 failed (the all-voter comparison, including
both retries). The dedicated later parity step did not run. Loki startup also
reported unhealthy; this repair does not resolve that separate observation.

Artifact `multi-engine-parity-report` 17986973439, archive digest
`sha256:c502c8beef0db45877f2ed2b9572d902304ca2e2cb150ae9d148e35e0e01aebe`.
Exact first-attempt LSP/Rust response copies and their byte hashes are tracked in
`scripts/tests/fixtures/shared-core-52134625132/provenance.json`. The original
artifact and earlier false-green run 52131281701 remain historical failures.

## Findings and repair

1. **Active-event order:** all five return the same 100 complete active-event
   entries over 28 machines. Rust/Go order sequences lexically, while the other
   responses use a different within-machine order. `SURFACE_SPEC.md`, “Active
   events”, explicitly declares the array unordered and requires a multiset
   comparison. The comparison now sorts only the top-level `activeEvents` array
   by complete serialized entry. It retains duplicate counts, identity, values,
   metadata, nested array order and all other fields; it drops no event.
   The rule and capture manifest explicitly report this allowance.
2. **PE width:** all three older PEs launch with seed 7680 and grow to 16942
   from the same 28 registered Sources. Rust/Go's launch hook omits `--width`,
   so it queries a resident RE's already-grown `eventDimension` and seeds the
   PEs at 18993. The PEs therefore have different deployment inputs despite
   equal Sources. `startUniverse.sh` now explicitly supplies its common
   `VECTOR_DIMENSION` seed to both hook launches. Dynamic standalone additions
   keep their existing default; no deployed engine behavior is changed.
   **No vector is truncated or padded in the comparison.** `/api/pe/state`
   stays byte-strict and the original width mismatch still fails locally.

## Verification and limits

- Captured-response regressions accept the original active-event multiset and
  reject missing/duplicate events, changed event IDs/values and nested ordering.
- Exact captured PE width differences remain failures.
- Executing the actual startup hook block against a recording launcher proves
  both Rust/Go receive seed 7680 and an explicit alternative seed 20000. A
  negative mutation removing `--width` fails the test.
- Hosted rerun is required at the new head. This document does not preclaim its
  result. Sibling repositories are still checked out at their default branches;
  this job does not qualify the six open PR heads together.

Fresh non-author review is required after the candidate changes. No merge is
performed as part of this diagnosis. The run's energy-corpus omission and
observability gaps remain separate from this bounded parity repair.
