# Energy Infrastructure integration handoff

This tracked directory owns durable CI-side energy integration findings. Domain engineering and condition decisions live in the [Machines handoff](https://github.com/jateeter/RealityEngine_Machines/blob/main/docs/handoffs/energy-infrastructure/README.md), not a local worktree. The workspace persistence rule is in [ENGINEERING_CONTRACT.md](../../ENGINEERING_CONTRACT.md).

## CI991 transport verification

[PR991](https://github.com/jateeter/RealityEngine_CI/pull/991) merged tested head 63f38c3df7bba9cece10b17e11e60c66563e924c as d40afa0683143e7f72ec91ab01bac1c56e6e0c3c after [run47886225188](https://github.com/jateeter/RealityEngine_CI/actions/runs/47886225188) passed all nine checks. The missing AC01 transport BOM component was added; four changed paths were verified equal to the tested head. [The exact verification summary](ci991-verification-summary.json) records sibling revisions, local log digests, merged paths and limits. Its log names identify historical local evidence; the public hosted run is the portable source for hosted output, not a promise every historical local log is copied here.

Prerequisite source fixes merged in Manager #419/#421/#422, CPP #246, LSP #241, Scala #259 and Rust #108. They addressed explicit negative fixture markers and TLS/mTLS test fixtures. Earlier CI991 attempts failed those transport/BOM gates and were repaired; no failure was waived. LSP oracle parity was skipped where sibling oracles were unavailable; do not label it passed. Rust R0/R1, relevant Manager/C++/Scala/LSP checks and the final hosted shared-core lane passed within their recorded scope.

This verifies transport inventory/BOM and bounded native integration, not full AC01 acceptance, live specialist qualification, physical certification or domain admission. The former CURRENT_STATUS local note contains intermediate ACTIVE updates followed by COMPLETE; this curated final record supersedes those intermediate operational directions without rewriting history.

## Durable ownership and next work

Use repository-relative files or commit/permalink references when handing work to another machine. Runtime credentials, private PKI, raw grant-bearing histories and mutable service state require a separately authorized protected evidence store; an index or redaction is not the original evidence. Local caches/builds and retained worktrees are disposable execution locations, subject to owner retention/deletion authorization, not the only home for directives or findings.

Current domain work is the Machines status: complete-path boundary/refusal evidence, recovery qualification and a reviewed complete-case runner with fresh execution. Do not treat the merged CI transport work as completion of those gates.

## Persistence-publication validation finding

The first CI#1010 publication run [47979904861](https://github.com/jateeter/RealityEngine_CI/actions/runs/47979904861) failed the transport guard on two newly merged Machines specialist test declarations. The shared-core lane was skipped, not passed. [Machines#505](https://github.com/jateeter/RealityEngine_Machines/pull/505) provides a scoped fixture/namespace-data correction without waiving or growing the guard baseline. [publication-findings.json](publication-findings.json) preserves the original diagnostic and failed-log digest; the public run is the cross-machine access path. The publication workflow must be validated again after the corrected source is available; the original failure is not relabeled as success.
