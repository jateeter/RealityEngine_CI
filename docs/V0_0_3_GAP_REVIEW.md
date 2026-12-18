# release-v0.0.3: gap review and plan to close the gaps

Reviewed: 2026-12-02, against `origin/main` of every focus-set repository and
the `release-v0.0.3` milestone of each.

This is a working review for reference and refinement. It does not set scope.
The scope of record is [`ReleaseRoadmap.md`](ReleaseRoadmap.md) § "In scope for
`release-v0.0.3`" (owner, 2026-11-22 and 2026-11-23). The plans it draws on are
[`OWASP_ACS_ROADMAP.md`](OWASP_ACS_ROADMAP.md) § A2A (K1–K14),
[`GO_ENGINE_ROADMAP.md`](GO_ENGINE_ROADMAP.md) (G0–G6) and
[`A2A_FRAMEWORK_SPEC.md`](A2A_FRAMEWORK_SPEC.md). When an owner decision changes
something below, record it here and in the scope of record. The current
application map is `/Users/johnt/workspace/GitHub/CLAUDE.md`.

## Summary

- **Milestone size:** 160 issues are open and 46 are closed across 13
  repositories. PIM's milestone is empty.
- **Mostly done:** the Go engine and K-lines.
- **What sets the release date:** the A2A framework. Only the K1/K3 specification
  exists, as `re-a2a-v0.1-draft`. No engine or Manager repository has A2A code
  or an A2A issue, except the tracker Rust#81.
- **Scope drift:** about 30 issues on the milestones are outside the recorded
  scope, and some of them contradict it (§ 3).

## 1. Scope items

| Scope item | State | Gap |
|---|---|---|
| **Go RE/PE, non-voting follower** (G0–G6) | 15 of 20 Go issues closed. CI#836 (C1) and CI#837 (C2) closed. Load baseline landed (Go#37). | Go#2, Go#9, Go#14. CI#838 (C3: the `re-go` image, release bundle and transport inventory). CI#854 is a stretch goal (the Go TLS 1.3 deficiencies). |
| **Followers block the release** (CI#842) | The condition holds: in local run `20261130T223843Z`, rust-1 and go-1 agreed with the voters on all 14 parity stages. | Nothing enforces it yet. `regression-test.sh` still keeps the follower lane out of the stage verdicts and the exit status, and `scripts/release-manifest.py` has no follower check. A certifying run would pass with a differing follower. |
| **K-lines and snapshots** (CI#603, #287, #911) | Closed. Windows phases 1 and 2 merged on C++, LSP, Scala, Rust and Go. Snapshot phase 3 (CI#900) and #904 are closed. | Rust `conformance/surface-status.json` shows 148 of 151 rows `implemented`. Three are not: `PE GET /api/machines` (`implemented-error`), `PE POST /api/integrations/healthkit/ingest` and `RE POST /api/sequences` (`implemented-bad-envelope`). Under CI#842 each blocks once a parity stage reaches it. Rust#14 (load baseline) is not measured. Rust#81 needs closing out. |
| **A2A framework** (CI#841, K1–K14) | K1/K3: `A2A_FRAMEWORK_SPEC.md`, `re-a2a-v0.1-draft`, "draft for owner review". | See § 2. |
| **localLangChainStack replaces localOpenClawStack** (A13, A14) | A14 decided: the open-source path (`langgraph` plus `a2a-sdk`, no LangSmith key; localLangChainStack#2). Persistent tasks and checkpoints (lcs#12) and agent behaviours as A2A skills (lcs#14) merged. | lcs#2–#6 and #8 open. Nothing on the CI#847 (L1) checklist is done: focus set, build control, universe flag, regression, transport, shared versions, release, disposition. |
| **Leftovers from v0.0.1 and v0.0.2** (owner, 2026-11-23) | Of the 60 issues moved on 11-23, some are closed (CI#607, #577, #797, #808; Rust#11, #12, #17, #20). | About 50 remain. See § 4. |

## 2. The A2A framework: the critical path

- **Specification and kit, in CI, not yet done:**
  - the K2 routes in `SURFACE_SPEC.md` (dispatch records, held `ask`s, the
    Agent Card, the A2A ingress endpoints);
  - the K7 policy decision table and the K8 audit chain encoding;
  - the K12 conformance kit: JSON Schemas, golden and negative vectors, the
    test agent and the test caller;
  - the `acs-a2a` regression stage (G9), which today exists only in the
    specification.
- **Implementations, not yet filed:** K4–K11 in each of six PEs (C++, LSP,
  Scala; Rust, Go and the TypeScript PE). They cannot start until K2, K3, K7
  and K12 are frozen.
- **Operator surface and migration (K14):** Manager observes dispatch through
  the K2 routes. The localOpenClawStack v0.0.3 issues (#68, #82–#85, #91,
  #104, #108) are moved to localLangChainStack or closed with the reason.

## 3. Scope drift and contradictions: owner decisions needed

**Rulings, 2026-12-02** (owner). These are recorded in `ReleaseRoadmap.md` and
`OWASP_ACS_ROADMAP.md` (A15, A16).
- **Item 1:** the ACS Guardian is in v0.0.3, folded into K7/K8.
- **Item 2:** K14 stands, so Manager hosts no ACS orchestrator or endpoint.
  Manager#382–#388 are re-homed.
- **Item 3:** energyInfrastructure moved to Machines `release-v0.0.4`.
  The V0.0.3 energy bookkeeping is closed by [CI #1087](https://github.com/jateeter/RealityEngine_CI/issues/1087) and the [scoped release checklist](../releases/release-v0.0.3-energy-infrastructure.md); EI04–EI24 remain deferred. The original decision questions below are historical, not reopened scope requests.
- **Item 4:** CI#851 closed, localOpenClawStack#108 moved to
  localLangChainStack#16, CI#592 closed.
- **Item 5 (2026-12-02):**
  - #562 moved to `release-v0.0.4`.
  - #678 is ruled: a canonical pick order and a field comparison (#955).
  - #681 is closed.
  - #677 is ruled: option C, the listing is a catalog of files (#956).
- **Item 6:** the task table and the
  v0.0.1 reconciliation are in `ReleaseRoadmap.md`.

1. **ACS Guardian epic (CI#928),** added 2026-11-29/30. About 20 issues:
   Manager#382–#388, CI#929–#934, verdict signing on every engine (CPP#224,
   LSP#218, Scala#237, Rust#94, Go#49), lass#40, localAI#197, Machines#369.
   It is not in the recorded v0.0.3 scope, and it overlaps K7 (governance port)
   and K8 (audit and signing). Decide whether it is in v0.0.3, and whether it
   folds into K7/K8.
2. **Where the ACS orchestrator lives.** Manager#382 and #385 put the ACS
   orchestrator and its endpoint in Manager. K14 records the opposite: "No AGT
   or ACS host goes in Manager (2026-11-11)".
3. **energyInfrastructure, EI04–EI24** (Machines#264, #268–#288; 21 open). Not in
   the recorded scope, and release-sized on its own. Decide: v0.0.3, or a later
   milestone.
4. **New OpenClaw and ACP work during the OpenClaw sunset:** localOpenClawStack#108
   (ACS-wrapped MCP for OpenClaw sessions), CI#851 (inbound ACP admission proxy),
   CI#592 (OpenClaw gateway native on Apple Silicon). Decide: migrate to A2A,
   or close.
5. **On-hold issues on a must-resolve milestone:** CI#562, #677, #678, #681.
   Each needs a decision recorded on its issue.
6. **No v0.0.3 release checklist.** There is no task table like v0.0.1's and no
   `releases/release-v0.0.3.md`. The v0.0.1 table (B1–B4, B6, C1–C6, D1–D7, F5)
   has not been reconciled, as the 2026-11-23 entry requires.

## 4. Remaining leftovers, grouped

- **Bugs repeated on the three voters** (one ruling in CI, three engine fixes
  each):
  - malformed JSON body is a 400 with the error envelope (CI#691): CPP#185,
    LSP#178, Scala#202;
  - threshold configuration (CI#674): CPP#180, LSP#176, Scala#199;
  - OpenAI route defaults (CI#692, #693): CPP#186, #187; LSP#179, #180;
    Scala#203, #204;
  - default Ollama model (CI#697): CPP#188, LSP#181, Scala#206, Manager#309.
    The CI side is merged; check whether these are partly done.
- **Memory, a soak risk:** CPP#204 (about 105 KB per step under autopush),
  Scala#222 (`historyLimit` never applied), LSP#191 (heap exhaustion on the full
  corpus without `--dynamic-space-size`).
- **Other engine defects:** Scala#200; CPP#181–#183, #203, #205, #206; LSP#102,
  #190.
- **Install, uninstall and rollback (v0.0.2 deficiencies):** CI#810, #817,
  #819, #825–#831, #834, #835.
- **TLS:** CI#728, #730 and #732 were verified live on 2026-11-07/08 and have no
  update since; check and close. CI#729 (release gate and `re-init` on the shared
  PKI) has work left. CI#668 is the umbrella.
- **Asset workflow and the IFRS chain:** CI#715; Machines#240, #229, #231;
  localAI#160–#163; localOpenClawStack#82–#85 and #91 (to move to
  localLangChainStack); lass#8 (to be settled in this cycle); lass#37 (the asset
  Solid Community Server stops on a lock expiry); lass#4.
- **Everything else:**
  - CI#686 (drift in the full-corpus cycle), #707, #636, #165, #610, #611,
    #317, #563, #564, #623;
  - Manager#248, #250, #298, #324;
  - localAI#134, #139, #173 (worker killed for memory on `/rag/query`);
  - Machines#117, #164, #225, #233, #257–#259;
  - localHealthkitBridge#61, #62.

## 5. Plan

Each phase lists its exit condition. Phases 1 and 2 run in parallel. Phase 3
starts when Phase 2 is frozen.

### Phase 0: scope and cleanup (owner)

- Rule on § 3 items 1–5.
- Add a v0.0.3 release task table to `ReleaseRoadmap.md`, and reconcile the
  v0.0.1 table.
- Check and close done work: CI#728, #730, #732, CI#611 (the workspace
  `CLAUDE.md` is now the integrated application map), the K-line parts of
  Rust#81, and Go#2 where the load baseline covers it.

**Exit:** the milestone holds only in-scope issues, each with a phase.

**Progress, 2026-12-02:**
- Items 1–4 of § 3 are ruled and applied.
- CI#728 and #732 are closed on evidence.
- CI#730, #611 and Rust#81 have status comments that narrow what's left.
- The v0.0.3 task table (V1–V15) and the v0.0.1 reconciliation are in
  `ReleaseRoadmap.md`.
- Still open in Phase 0:
  - the on-hold rulings (#562, #677, #678, #681);
  - #611's scope;
  - confirming B2, B6 and D6;
  - Go#2, whose remaining routes need checking against its acceptance.

### Phase 1: release gate and quick fixes

- CI#842 enforcement: the follower verdict counts in the stage verdicts and the
  exit status, `release-manifest.py` refuses a candidate whose followers
  differ, and tests cover both.
- The repeated voter bugs: one ruling and three PRs each (§ 4).
- The memory defects (CPP#204, Scala#222, LSP#191) and the three Rust rows.
- Install, uninstall and rollback (CI#825–#831).

**Exit:** a native regression run fails on a differing follower, and the
voters' and followers' known defects are closed.

### Phase 2: freeze the A2A specification and kit

- K1/K3 out of draft, to `re-a2a-v0.1`.
- K2 in `SURFACE_SPEC.md`.
- K7 and K8, with CI#929 and #930 merged into them if the Guardian is kept.
- K12: schemas, golden and negative vectors, test agent and test caller.
- The `acs-a2a` stage (G9).
- K4–K11 issues filed in C++, LSP, Scala, Rust, Go and Manager (TypeScript PE).

**Exit:** the kit runs against a stub PE, and every engine has its K4–K11
issues on its milestone.

### Phase 3: implementations

- Voters first (C++, LSP, Scala), then Rust, Go and the TypeScript PE, each
  aligned when it passes the kit.
- localLangChainStack #3–#6 and #8, and the CI#847 checklist.
- K14: Manager observes only; the OpenClaw issues are moved or closed, and
  `--openclaw` is deprecated.

**Exit:** `acs-a2a` is 3-of-3 among the voters, and Rust and Go agree.

### Phase 4: integration leftovers

- The IFRS chain (CI#715 and its Machines, localAI and localLangChainStack
  issues), and the lass#8 ruling.
- CI#686, and decisions on CI#677, #678, #681.
- CI#729 (TLS wave 4/5), CI#838 (`re-go` packaging), CI#707 (shared service
  versions).

**Exit:** every remaining issue is done or carries an owner decision.

### Phase 5: certify

- A certifying regression run with followers blocking and `acs-a2a` passing.
- Cut the release candidate, with `releases/release-v0.0.3.md`.

## Open questions for refinement

- Sizes and dates are not estimated here. Add them once Phase 0 settles scope.
- The TypeScript PE's deviations are decided case by case (owner,
  2026-11-22). Its A2A implementation needs the same treatment named in its
  issues.
