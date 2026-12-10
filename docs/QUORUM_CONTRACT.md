# Quorum Contract v2.0

Status: **decided.** Binding on every harness that compares runtimes.
Decided 2026-09-11, recorded from RealityEngine_CI#327 (v1.0, 3-of-3).
Amended 2026-12-09 (v2.0, 5-of-5): Rust and Go promoted to voters by the owner
(RealityEngine_CI#839).
Applies to: `RealityEngine_CI` harness scripts and e2e, `RealityEngine_Machines`
contract tests, and any future comparison across runtimes.

## 1. Quorum is 5-of-5

**All five voting runtimes — C++, LSP, Scala, Rust and Go — must agree, or the
signature is a disagreement.** There is no majority rule, no reference member,
no designated baseline.

The voting set is named once, in `scripts/lib/voting_set.py`, and every harness
imports it (`scripts/lib/voting_set.sh` for shell, `RUNTIMES` in
`e2e/lib/parity-surface.ts`; `scripts/tests/test-voting-set.sh` holds them
equal). The rule is N-of-N over that set; this document states N.

A 4-1 split, or any split, is a **disagreement**, not a decision. Reporting it
as "the majority says X" anoints the larger group as correct on no evidence
beyond its number, and silently records the rest as acceptable deviation.

### The voters

| Runtime | Repository | Voting since |
|---|---|---|
| C++ | `RealityEngine_CPP` | 2026-09-11 (v1.0) |
| LSP | `RealityEngine_LSP` | 2026-09-11 (v1.0) |
| Scala | `RealityEngine_Scala` | 2026-09-11 (v1.0) |
| Rust | `RealityEngine_Rust` | 2026-12-09 (v2.0), a follower from 2026-10-30 (#607) |
| Go | `RealityEngine_GO` | 2026-12-09 (v2.0), a follower from 2026-11-22 (#968) |

Each voter's instance is registered in the instance registry **without** a
`role`, started with its universe (`startUniverse.sh --engines`; Rust and Go
through `scripts/engine-instance.sh`), and counted by every comparison.

### The promotion, 2026-12-09

Owner decision (RealityEngine_CI#839): Rust and Go are ready for inclusion in
release-v0.0.3 as voters. The evidence recorded with it:

- **Go** implements 151 of 151 specified routes (`conformance/SURFACE_STATUS.md`).
- **Rust** serves every specified route; the rows its surface status marks
  `implemented-error` or `implemented-bad-envelope` are served, and most of
  their notes record answers identical to C++. The exception is `POST /a2a`,
  which answers a JSON-RPC 2.0 error object (RealityEngine_Rust#104).
- **Agreement.** In the local regression runs 20261203T052249Z,
  20261203T204729Z and 20261204T000928Z, rust-1 and go-1 were `agrees` on every
  stage they were compared on (MQTT was skipped in the first, so `not-compared`
  there). The second run failed on a voter-side stage, `transport-probe`, not
  on a follower.
- **Not yet measured.** As followers they were compared on trajectory parity,
  MQTT and the arbiter only. As voters they are held on every stage. The first
  5-of-5 certifying run is where the rest is measured, and its disagreements
  are findings like any other.

The promotion rule below asks for the whole surface and three consecutive
certifying runs. The owner ruled the evidence above sufficient; the decision is
recorded on #839.

### Conformance followers

A runtime measured against what the voters agree on, but never voting, is a
**conformance follower**. There is one (owner, 2026-12-09):

- the TypeScript PE in `RealityEngine_Manager` (`perception-engine/backend/`),
  PE only. Its lane is Manager's own tests and the PE contract specs in
  `RealityEngine_Machines`, which hold it to the contract the voters agree on.

A follower:

- It is measured against what the voters agree on. It never votes, so it can
  neither form nor break a quorum. A split among the voters stays a
  disagreement whatever the follower says.
- It is kept out of `quorum_composition()`. An engine follower would be listed
  in the instance registry with `"role": "follower"` and dropped by every
  comparison (`scripts/lib/followers.py`); the follower lane
  (`scripts/follower-conformance.sh`, `regression-test.sh --follower`) and its
  gate (`scripts/lib/follower_gate.py`) remain for one. None exists today.
- A surface it does not implement is reported as its declared participation
  state (`unsupported`), never as "QUORUM NOT FORMED".
- **The TypeScript PE is bound to Manager** (owner, 2026-11-22). It follows
  Manager's lead first, because it exists for Manager's observation, manual
  testing and validation. Second, it is measured and reported against what the
  voters agree on. A TypeScript PE deviation does not block a release
  automatically. Each one is decided by the owner **case by case**, and the
  decision is recorded on the deviation's issue and in the release notes.

**Shipping is not voting.** A runtime can ship as a follower, as Rust did in
release-v0.0.2 (`re-rust`, owner 2026-11-13); only promotion makes it a voter.

**Promotion.** A follower becomes a voter when it implements the whole RE and
PE surface and has then passed three consecutive certifying runs, or when the
owner rules its evidence sufficient. The quorum then becomes N-of-N in one
deliberate change to this contract and to `scripts/lib/voting_set.py`, which
sweeps every file that names the voting set (#839 is the record of the 5-of-5
sweep).

### Why not a majority

The worked example, and the reason this is not abstract
(RealityEngine_CI#349):

```
GET /api/machine-graph
  cpp    2db006dda0eb
  lsp    bfaf274cd919   ← identical
  scala  bfaf274cd919   ← identical
```

Two runtimes agreed; one did not (v1.0, three voters). The cause was real — C++ emitted graph edges
in map (id) order while the other two used canonical (name) order, so the same
six edges came back permuted at *identical* byte length. **Under a 2-of-3 rule
this reports as consensus and C++'s ordering is recorded as acceptable.** Under
N-of-N it is a disagreement, and it was a defect (RealityEngine_CPP#94). With
five voters the temptation is larger, not smaller: a 4-1 split looks even more
like consensus, and is exactly as much a disagreement.

This is the same failure the harness already names as "#138: never silently
anoints the majority". This contract makes that a rule rather than a caution.

## 2. Non-participation is declared, never silent

A runtime that cannot or will not take part answers with a **participation
state** — the closed set in `SURFACE_SPEC.md` → *Participation States*:

| State | Conforming |
|---|---|
| `active` | yes |
| `not-configured` | yes |
| `not-active` | yes |
| `unsupported` | yes |
| `unavailable` | **no — a finding** |

**`missing` is not one of them.** A runtime that simply returns nothing is not
declining; it is failing to answer, and that is a finding in its own right.

A comparison **must not** treat an absent runtime as agreement, and must not
treat it as a reduced quorum either: 5-of-5 means five declared `active`
answers. Four `active` and one `not-configured` is a lane that cannot evaluate
this signature, and it reports as such.

## 3. Unanimous silence is a result, not a skip

**Where every runtime answers `unsupported` for a signature, that agreement is
itself a finding and must be reported as one.**

It says the shape is unimplemented *everywhere* — a gap in the contract rather
than in one engine. Filing it under "skipped" is how an unbuilt surface becomes
indistinguishable from one nobody happened to exercise.

The skip output **enumerates** every such signature. It does not summarise them
as a count.

## 4. Authority lives in git; derived artifacts track their source

- **Anything carrying authority is a file in git**, changed through review, with
  history and blame. No authoritative artifact is generated into a temp
  directory and trusted.
- **Work-product whose lifecycle belongs to a regression run may live outside
  git** — but it **must be able to tell it is stale** relative to the
  authoritative documents it derives from.
- **And once it can tell, it refreshes itself.** A registry that disagrees with
  the dynamic operational system is regenerated from that system automatically;
  only a disagreement surviving regeneration is a finding. Stated once, in
  `ENGINEERING_CONTRACT.md`, "a stale `<registryName>` registry is regenerated,
  not failed" — detecting staleness is the precondition this rule builds on, not
  a competing one.

The case that produced this rule: `contracts.json` sat two months behind the
corpus it described, because its `--check` drift gate was wired to nothing
(#327). A derived artifact that cannot detect its own staleness is an assertion
about the past wearing the appearance of a current check.

**Settled consequence:** `ces-contracts.json` carries authority, so it is a file
in git under `RealityEngine_CI/config/` — not a per-run computation, and not
generated into a temp directory and trusted.

A related trap the same case exposes, worth naming because it is not a quorum
question but is what quorum replaces: a contract recorded by **replaying the
corpus through one engine** makes that engine unfalsifiable. The gate can never
find a defect *in* the oracle, because to regenerate you must already trust the
thing the gate exists to check. Deriving the expected stream from N-of-N
agreement retires the privileged participant; where the voters disagree, that
*is* the finding. A contract recorded under v1.0 said `"quorum": "3-of-3"`.
Every shard was re-recorded 5-of-5 against a live five-voter universe on
2026-12-09 (#839): each machine contract came out byte-identical to its 3-of-3
recording, so the new voters reproduce what the first three agreed.

## 5. A disagreement reports, with enough detail to act

Not merely "they differ". A disagreement carries:

- the **signature**;
- **what each runtime emitted** — hash or value, not just "differs";
- **which rule** it was held to, and what that rule already allows;
- enough that a reader need not re-run to know what happened.

`e2e/lib/parity-surface.ts` implements this for the browser-captured surface: it records the rule
each compared signature resolved to **whether or not it agreed**, because a gate
that reports only its failures cannot be audited for what it stopped checking.

## 6. What this forbids, concretely

- Designating a reference member and comparing others against it — the
  designated-baseline defect (#138).
- Calling the largest cluster "the majority" and the remainder "divergent".
- Passing a signature because the runtimes that answered agreed, when one did
  not answer.
- Recording a skip without naming what was skipped and why.
- Relaxing a rule to make a gate green. An allowance must name what it gives up
  and show that coverage is preserved elsewhere (PR #324).

## 7. Conformance

A harness conforms when, for every compared signature, it can answer:

1. Did every voter return `active`? If not, which state did each return?
2. Did every voter agree? If not, what did each emit?
3. Which rule was applied, and what does that rule allow?
4. If skipped: which signatures, and for what declared reason?

### Where the rule is implemented

| Harness | How it conforms |
|---|---|
| `scripts/regression-universal-vectors.py` | `quorum_composition()` reports a run missing a native runtime; a multi-cluster result is a `"disagreement"` carrying every cluster's signature, with no reference member. |
| `scripts/lib/voting_set.py` | Names the voting set and the default universe once; every stage below imports it. |
| `e2e/lib/parity-surface.ts` | `compareSurface()` is symmetric — the verdict does not depend on which runtime dissents — and the finding carries every voter's emission. `unanimousSilence()` implements §3. |
| `e2e/tests/tree-to-pe-manager-equivalence.spec.ts` | Enumerates `signaturesOutsideQuorum` (§2) and `noRuntimeImplements` (§3) to stdout and into the run manifest. |
| `scripts/tests/parity-surface.test.mjs` | Pins the rule: one dissenter among five must produce a finding whose record contains no "baseline", "reference", "majority" or "divergent"; the verdict must be identical whichever voter dissents, Rust and Go included. |

Known non-conformance at the time of writing:

- Participation states are specified in `SURFACE_SPEC.md`, with the `501`
  wire shape for an unimplemented route since 2026-10-31, but not yet emitted by
  the runtimes; until they are, "no answer" cannot be distinguished from
  "declined", and §2 is enforced by *presence* of a response rather than by a
  declared state. `unanimousSilence()` reads a unanimous non-2xx as the closest
  available proxy for a unanimous `unsupported`.
- `scripts/regression-trajectory-parity.py` and the other Python stages compare
  without a quorum-composition precondition. They fail loudly on divergence, so
  none anoints a majority, but a two-runtime run still reports as parity.
