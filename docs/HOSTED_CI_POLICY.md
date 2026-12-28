# Hosted CI: E2E/parity on demand

Owner decision, 2026-12-28: stop running the hosted shared-core E2E/parity job
on every pull request; run it explicitly when runtime evidence is needed.

## Automatic PR and push checks

The `E2E Tests` workflow still runs on pull requests and pushes to `main` or
`develop`. Shell lint, Dockerfile/security checks, specification drift, corpus
gates, script unit tests and dry-run validation stay automatic. The aggregate
`Test Summary` also runs. Lightweight unit tests of parity helpers remain here.

`multi-engine-and-parity-tests` is scheduled only for `workflow_dispatch`.
Automatic runs report this job as **not requested (on demand)**. They do not
start its engines, services or browsers, download runtime test artifacts, or
claim that E2E/parity passed. Job-level conditions keep the workflow/check
context present rather than leaving a required check pending through whole-
workflow filtering. See [GitHub's job-condition documentation](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-jobs-with-conditions).

## Request a runtime run

In GitHub, open **Actions → E2E Tests → Run workflow**, select the branch and
run it. From the CLI:

```bash
gh workflow run e2e-tests.yml --repo jateeter/RealityEngine_CI --ref <branch>
gh run list --repo jateeter/RealityEngine_CI --workflow e2e-tests.yml \
  --event workflow_dispatch --branch <branch>
```

Use the desired PR head branch to qualify a proposed change, or `main` to
qualify merged work. Record the actual run URL and head SHA. Re-running an
automatic PR run does not change its event to `workflow_dispatch`; use **Run
workflow** or the CLI command above to request runtime execution.

A manual dispatch runs the usual prerequisites and the existing shared core:
all five canonical voters plus cpp-2, smoke/integration/E2E tests, same-runtime
checks, cross-runtime contracts, all-voter byte parity and corpus addressing.
The runtime commands, canonical voting set and zero-skip execution guards are
unchanged. Manual runs are additional evidence; they must not be described as
an automatic PR execution or as full release certification.

## Accurate summaries

Only the deliberately omitted parity job can be ignored on an automatic run.
Failed, cancelled or unexpectedly skipped static checks still fail the summary.
A requested parity job that fails, is cancelled, skips or lacks a conclusion
also fails it.

For manual runs, the summary downloads the producer's actual
`all-voter-parity-result` artifact and reads its existing mandatory
`tri-runtime-results.json` report in `parity-results/`. The diagnostic bundle
keeps its original paths; the dedicated single-file artifact avoids depending
on runner-specific parent directories. The table describes that
all-voter byte-parity invocation, not every test in the workflow. Missing,
malformed, zero-execution, failed, skipped or flaky parity results cannot become
a green summary. The runtime job retains its deeper execution-record checks.

The explicit automatic omission is not retroactive: retain earlier failures,
skips, approvals and execution receipts as they were recorded.

## Scope and verification

This changes the shared-core E2E/parity schedule, not release certification,
local regressions, scheduled full-corpus/OWL work, path-gated feature workflows
or release-image builds. Published releases and candidate artifacts are not
modified. Runtime/corpus admission obligations still need real execution when
applicable; an automatic PR summary cannot supply that evidence.

`node --test scripts/tests/hosted-ci-policy.test.mjs` exercises the actual
workflow summary script for automatic and manual events, including failure,
cancellation, skipped/missing reports and stale artifacts. Actionlint validates
workflow syntax/expressions. No local universe or installation is started by
these policy checks.
