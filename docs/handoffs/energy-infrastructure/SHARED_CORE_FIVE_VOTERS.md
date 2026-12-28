# Shared-core voter and parity-gate correction (V0.0.4)

The original [run 52131281701](https://github.com/jateeter/RealityEngine_CI/actions/runs/52131281701)
reported success, but its byte-equivalence guard exited 1 after zero executions
and one skip. The saved report explicitly named missing `rust-1` and `go-1`.
The former workflow started only `cpp:2,scala:1,lsp:1` and masked the guard with
`continue-on-error`. The original [findings and evidence hashes](https://github.com/jateeter/RealityEngine_CI/pull/1185#issuecomment-8124304670)
remain historical; this correction does not relabel that run as qualified.

## Corrected execution path

- Checkout Rust and Go alongside the existing sibling repositories. Rust uses
  its repository-pinned rustup toolchain; Go setup reads its `.go-version`.
- Derive startup from the canonical voting set, with a second C++ instance for
  same-runtime comparisons. Resolve all endpoints from the instance registry,
  and refuse startup qualification when any canonical voter ID is absent.
- Execute the all-voter byte-equivalence test without an error waiver. Preserve
  Playwright's exit status and require its JSON report to contain successful
  execution records matching positive pass statistics, with no failures, skips
  or flakes. Missing/malformed reports and zero executions fail the job.
- Run workflow topology and report regressions before hosted shared-core starts.
  Negative workflow controls remove a voter, unpin Go, remove the report guard,
  or restore an error waiver; each must fail. The original skipped report's
  statistics and suites are preserved as a regression fixture with its hash.

The check's historical display name remains stable. Its coverage follows the
canonical voting contract, rather than the legacy "tri-runtime" wording.
Hosted sibling checkouts still use their default branches; this is not a bundle
of the five open native implementation PRs. The pinned five-voter Source test
packet remains the separate proof for that candidate combination.

Fresh hosted results and any newly exposed product failures are recorded on
[CI #1185](https://github.com/jateeter/RealityEngine_CI/pull/1185). An earlier
approval at another head does not establish review of this change. Observability
bring-up and the missing energy-corpus coverage found in the old run remain
separate open findings; neither is waived by repairing the parity gate.

All historical qualification packets remain unchanged. V0.0.3 stays closed;
remaining Mosquitto work stays open in V0.0.4. See the
[remaining-work inventory](MOSQUITTO_REMAINING_V004.md).
