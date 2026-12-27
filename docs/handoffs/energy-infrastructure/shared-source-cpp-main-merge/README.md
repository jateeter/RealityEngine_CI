# C++ shared-PE Makefile conflict follow-up (V0.0.4)

This successor records merging the current C++ main into PR #281. Both the
shared Source regression target and upstream ACS vote target are preserved.
The [merge provenance](merge-provenance.json) and three Makefile snapshots
show the exact parents and resolution. No engine-specific feature was dropped.

## Validation

C++ `make all` and `make test` pass. The test recipe executed both
`shared_source_reconciliation_tests` and upstream `acs_vote_tests`; ACS golden
vectors and refusal checks reported zero failures. The first build attempt
failed when Homebrew auto-detection produced an empty OpenSSL prefix for one
link command. That attempt is preserved. The successful retry used explicit
paths to existing OpenSSL and Boost; no installation or global configuration
changed. [C++ validation](cpp-validation.json) records the scope and command.

The [fresh five-voter run](fresh-run/summary.json) passes **166 checks**, with
**25 unanimous numeric measures** and **55 exact expected HTTP 409 probes**.
Every voter completed 33 cases, and the completion gate passed. The real
restart-between-readbacks cases stay HOLD. All task-owned children stopped.
See [evidence index](evidence.json) for exact native heads, executable digests
and file hashes. Reproduce using the runner in
[shared-PE qualification](../SHARED_PE_SOURCE_QUALIFICATION.md) with these pins.
This is bounded synthetic, same-host verification, not production/physical,
full corpus, full AC01–AC43 or independent organizational qualification.

All 103 indexed files in the prior remediation packet verify unchanged.
Private PKI, SQLite state, caches, binaries and raw build/process logs remain
in protected task execution storage; the portable packet contains the public
synthetic observations and a safe failure excerpt.

## Review and release boundaries

The conflict-resolving commit updates the existing C++ PR branch only; it is
not a merge into main. Fresh non-author review remains pending for the new
candidate. No fresh review was requested or approval issued in this follow-up.

 The original [remediation evidence](../shared-source-review-remediation/README.md)
and all earlier packets remain historical and unchanged. Fresh non-author review
remains pending because Copilot's monthly limit is reached; no approval or main
merge is inferred. V0.0.3 remains closed; remaining Mosquitto work stays open.
