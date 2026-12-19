# Standalone Regression Corpus Resolution Contract

> **Authority:** Owner decision 2026-12-09 (`RealityEngine_CI#1024`,
> `RealityEngine_GO#68`, `RealityEngine_Rust#116`, `RealityEngine_CPP#247`,
> `RealityEngine_LSP#242`, `RealityEngine_Scala#261`).
>
> Lives alongside [`regression-corpus.txt`](regression-corpus.txt).

Every voting engine (C++, LSP, Scala, Rust, and Go) resolves its regression
corpus by the same four-step rule whenever it replays the regression corpus
standalone (tier R1), without the full universe harness.

## Core Invariants

1. **No count-based or alphabetical fallback.** The manifest size changes as
   the regression corpus evolves; replaying "the first N files" is never valid.
2. **No stored or vendored copy.** A committed snapshot of the manifest or
   corpus (such as Rust's retired `conformance/corpus/` and `corpus.lock.json`)
   drifts as soon as upstream changes and is not a valid fallback.
3. **Every run declares what it replayed.** A run that cannot state the exact
   inputs, commits, manifest digest, and file count is not a result.

## Resolution Order

Both the manifest (`config/regression-corpus.txt`) and the machine corpus
(`machines/`) resolve in the same order:

1. **Explicit environment overrides**
   - `RE_CORPUS_MANIFEST`: path to a manifest file. If set and unreadable, fail
     immediately (do not fall back).
   - `RE_MACHINES_DIR`: path to a corpus directory. If set and unreadable, fail
     immediately (do not fall back).
2. **Sibling checkouts**
   - Manifest: `../RealityEngine_CI/config/regression-corpus.txt` (or four
     levels up when running from a `.claude/worktrees/<name>` checkout).
   - Corpus: `../RealityEngine_Machines/machines`.
   - **Off-`origin/main` reporting:** Whenever a sibling checkout is used and
     its `HEAD` is not on branch `main` at `origin/main` (`behind=0`,
     `ahead=0`), the run **must** emit a visible warning naming the sibling
     repo, its commit, its branch, and how far behind/ahead of `origin/main` it
     is.
3. **Current upstream default branch (runtime fallback)**
   - When a sibling checkout is absent, fetch at run time into a temporary
     directory that is removed when the run exits:
     - Manifest from `https://github.com/jateeter/RealityEngine_CI.git`
       (`main`, `config/regression-corpus.txt`; overridable via
       `RE_UPSTREAM_CI_REPO` for local tests).
     - Corpus files named by the manifest from
       `https://github.com/jateeter/RealityEngine_Machines.git` (`main`,
       `machines/<entry>`; overridable via `RE_UPSTREAM_MACHINES_REPO`).
   - Use a shallow sparse fetch (`git clone --depth 1 --filter=blob:none --sparse`)
     so only the manifest and the files it names are downloaded and both
     upstream commits are recorded from `git rev-parse --short=12 HEAD`.
4. **Hard failure**
   - If none of steps 1–3 succeeds, or if the manifest yields zero corpus
     files, or if any `domains/...` manifest entry is missing from the corpus
     directory, fail non-zero.
   - Non-corpus entries owned by `localAIStack` (e.g. `rag_corrective_cycle.json`,
     `session_rag_context.json`, `session_agent_context.json`) are explicitly
     reported as excluded rather than silently dropped.

## Mandatory Summary Line

Every standalone corpus replay prints one summary line stating:

- the source of the manifest (`env:<path>`, `sibling:<commit>`, or `upstream:<commit>`);
- the manifest's `sha256` hex digest;
- the source of the corpus (`env:<path>`, `sibling:<commit>`, or `upstream:<commit>`);
- the number of replayed files (and excluded non-corpus entries, when any).

Canonical format:

```text
corpus-replay: manifest=<source> sha256=<hex> corpus=<source> files=<n> excluded=<m>
```

## Shared Shell Helper

[`scripts/lib/resolve-regression-corpus.sh`](../scripts/lib/resolve-regression-corpus.sh)
implements steps 1–4 for shell-based entry points (`validate.sh`, `Makefile`),
and each voting engine implements the same rules natively so standalone runs
work with zero sibling checkouts present.
