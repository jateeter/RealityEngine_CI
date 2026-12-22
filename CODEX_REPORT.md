# Issue #842 follower release gate

Checked `scripts/lib/follower_gate.py`, `scripts/release-manifest.py`, regression/release scripts and existing gate tests. No services or full regression were run; no GitHub changes were made.

## Findings and changes

- `scripts/lib/follower_gate.py:30,55`: excluded TypeScript and required no followers. Now requires `ts-1`, the Manager TypeScript PE. Missing, differing and unsupported evidence blocks release certification.
- `scripts/release-manifest.py:439`: already consumes the required follower set; no change needed.
- `scripts/lib/voting_set.py:23`: already includes Rust and Go, with a derived 5-of-5 quorum. Release voter validation already enforces this.
- `scripts/regression-test.sh:408`: stale comment called Rust/Go followers; corrected. Its runtime checks already reject voters as followers. Lines 421-423 describe the standalone follower launcher, which does not support Manager; this remains a live-evidence integration requirement.
- No `gate_3of3_parity` name exists in the repository, so no alias was necessary. Historical 3-of-3 references are retained as history.
- Updated `docs/QUORUM_CONTRACT.md:84` to align the TypeScript release requirement with this task.
- Updated existing release-manifest fixtures with TypeScript agreement and an explicit missing-TypeScript rejection. Historical Rust/Go follower fixtures remain to verify old evidence can still be read.

## Verification

`/opt/homebrew/bin/bash scripts/tests/test-release-manifest.sh`: **138 passed, 0 failed**. Only file-based unit tests ran.

## Remaining for closure

A live certifying run must demonstrate all five voters agree and Manager TypeScript agrees on every required stage. The native run must supply `reports/follower-ts/summary.json` with `follower: ts-1` and stage verdicts (plus lane exit evidence). The current standalone follower launcher does not produce TypeScript evidence; wire/verify the Manager lane evidence before certification. A deliberately differing or unsupported TypeScript result must demonstrate release refusal. Unit tests do not certify live parity.

#842 can close once that live certification and negative-gate evidence pass and are retained; it cannot close on this unit-only change.
