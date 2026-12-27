# Cross-repository documentation sweep and validation plan

Status: **DOC-01 through DOC-07 implemented and verified** (`2026-12-27`;
wave 1 merged in `RealityEngine_CI#1190` `f2543b6`, `RealityEngine_CI#1191` `0d21caf`,
`RealityEngine_GO#96` `97ffb50`, `RealityEngine_CPP#282` `b1c3fda`; wiki published at
`da08298`; recurring CI gate wired in `.github/workflows/e2e-tests.yml` with explicit
waiver policy `config/doc-audit-waivers.json`; `#611` workspace `CLAUDE.md` verified
0 findings). Remaining deferred item: `DOC-F011` (`v0.0.4` energy-infrastructure
handoffs, explicitly waived while parallel work is active). Not a claim that the
suite runtime or release has been certified.
Tracked audit artifacts:
- Baseline (DOC-01): [audit/DOC_SWEEP_BASELINE.md](audit/DOC_SWEEP_BASELINE.md)
- Classified asset index (DOC-02): [audit/DOC_ASSET_INDEX.json](audit/DOC_ASSET_INDEX.json)
- Findings register (DOC-03 + `#611`): [audit/DOC_SWEEP_FINDINGS.md](audit/DOC_SWEEP_FINDINGS.md)
- Cross-repo claim evidence matrix (DOC-04): [audit/DOC_CLAIM_EVIDENCE_MATRIX.md](audit/DOC_CLAIM_EVIDENCE_MATRIX.md)
- Tooling, waiver policy & fixture tests (DOC-07): `scripts/doc-audit.py`, `config/doc-audit-waivers.json`, `scripts/tests/test-doc-audit.sh`
Scope: [current repository inventory](../README.md#running-from-source), the
separately scoped historical RealityEngine_AI prototype, and the CI wiki at its
tracked gitlink and published revision.

## Objective and authority

Establish a traceable, consistent, navigable documentation set for the integrated
system. Correct claims against their owning authorities and test evidence; do
not change a specification or implementation simply to erase a disagreement.

Read [CI guidance](../CLAUDE.md), [Codex guidance](../AGENTS.md) and the
[engineering contract](ENGINEERING_CONTRACT.md) before work. Use the CI-owned
[deployment contract](../DEPLOYMENT_CONTRACT.md),
[canonical API surface](../SURFACE_SPEC.md), [quorum contract](QUORUM_CONTRACT.md),
[transport security](TRANSPORT_SECURITY.md), and the
[integrated specification](../INTEGRATED_SPECIFICATION.md) as the initial
authority map. Use the Machines
[operations contract](https://github.com/jateeter/RealityEngine_Machines/blob/main/docs/REALITY_PERCEPTION_OPERATIONS.md)
and domain/schema authorities for machine behavior. Extend the authority map by
subject rather than copying mutable normative text. Where two authorities or
an authority and observed behavior conflict, record both and escalate to the
owner instead of silently picking one.

## Work packages (execute in order)

| ID | Work package | Deliverable / exit gate |
| --- | --- | --- |
| DOC-01 | Freeze the evidence baseline | Exact commit and branch per checkout; CI wiki gitlink and published wiki SHA; release manifests and applicable tags; inventory with exclusions, inaccessible files and dirty-state notes. |
| DOC-02 | Index and classify every documentation asset | Inventory of tracked README, AGENTS.md, CLAUDE.md, Markdown, wiki, relevant configuration/schema/API docs, generated docs, reports, release/install instructions and domain docs. Each entry has repo, path, revision, role (normative, descriptive, generated, historical or evidence), authority, and review status. |
| DOC-03 | Validate mechanical consistency | Reproducible link/anchor and filename-case checks for local, sibling, wiki and remote references; master/pointer checks; duplicate and orphan report; generated-doc freshness; no unexplained skipped files. |
| DOC-04 | Validate cross-repo claims | Evidence matrix covering all five voters and the non-voting TypeScript PE, API/route coverage, runtime/build roles, service ports and instance discovery, environment/config names, TLS profile and deficiencies, agent transition, optional BACnet provider, machine corpus/domain counts, release and install claims. |
| DOC-05 | Repair in the owning repos | Small reviewable docs-only PRs ordered by authority dependencies; changes to behavior or normative decisions require separate owner-reviewed issues/PRs. Update wiki index and links after source documents are reconciled. Preserve dated release evidence and clearly label historical examples. |
| DOC-06 | Verify locally and publish | Run existing applicable CI-owned and repo-local validation gates; exercise impacted integration points in the local environment as required by the engineering contract. Record exact results, omissions, and commit identities; merge only after verification and review. |
| DOC-07 | Prevent recurrence | Add or extend a lightweight CI-owned documentation gate with tests, baseline/waiver policy and periodic full sweep; keep peripheral CI minimal and respect the existing Rust exception. |

## Evidence and ownership

Start with read-only discovery across all 15 current/related repositories and
the historical prototype. Use separate worktrees or clean sibling checkouts;
do not overwrite uncommitted work. Inspect the actual code, commands, manifests,
schemas and test results for behavior claims. Capture source links pinned to
commits and file/line or section locations.

Maintain a tracked audit index and findings table in this repository, linked
from this plan, with fields: finding ID, severity, repository/path/line,
claim, authoritative source and revision, observed evidence, classification,
proposed owner/fix, PR/issue, status, and verification result. Use statuses
open, awaiting-owner-decision, fixed-pending-verification, verified, historical,
or explicitly excluded with reason. Never turn inaccessible or untested into
passing. Publish durable non-sensitive evidence and reproducible instructions;
do not commit credentials, private keys, generated runtime state, raw private
logs or personal health samples.

Suggested severity: P0 unsafe or misleading operational/security/release
instruction; P1 conflicting normative contract or wrong integration claim;
P2 broken navigation, stale descriptive text or incomplete ownership map;
P3 style and low-risk editorial issues. Triage by impact, not bulk replacement.

## Initial findings to reproduce (not a completed audit)

- The CI README's former counts were ten and twelve while the checkout list
  already named thirteen; it omitted the LangChain stack and optional BACnet
  provider. The companion README change addresses this entry point only.
- The integrated specification still describes three native engines, four
  byte-identical surface copies, and a two-runtime deployment gate. Compare
  with the single-master pointer gate and the 5-of-5 quorum decision (#839).
- Its public RE endpoint is listed as :3000, while the deployment contract
  records :5001 and identifies :3000 as Grafana. Verify the applicable
  deployment profile and transport policy before correcting examples.
- The canonical surface introduction and local runtime READMEs have older
  scope/reference wording. Go's README claims bootstrap-only status; the quorum
  contract records 151/151 routes and promotion. Reconcile against actual
  implementation, conformance status and test evidence, rather than assuming
  a promotion proves a fully certified release.
- The CI guidance records localLangChainStack replacing localOpenClawStack
  for release-v0.0.3 (#847). Check agent documentation and profile-specific
  behavior separately from closed release-v0.0.2.
- BACnet is independently owned and optional. Do not turn component-test
  evidence into a full source/actuation/admission claim.
- Check whether the wiki's published revision and tracked gitlink actually
  match, and whether its system document index covers the current scope.

## Verification and acceptance

Reuse existing gates instead of inventing parallel authorities. In the local
workspace, inspect each script's current usage and run
`bash scripts/check-surface-specs.sh`, the voting-set test
`bash scripts/tests/test-voting-set.sh`, and applicable transport, shared-service
version, machine corpus and deployment gates. Run repository-specific checks
and live CI regression/integration lanes to substantiate changed operational
claims; a static documentation scan or hosted green check is not proof of
runtime parity. Do not start or stop an unrelated live universe. Use the
engineering contract's shell and artifact-hygiene requirements.

For new documentation tooling, test against fixtures including a missing link,
bad anchor, wrong case, stale pointer, deliberately historical link, inaccessible
remote, and conflict with current scope. Keep cheap deterministic checks per PR;
run remote link checks with bounded retries and categorize unavailable targets,
and schedule heavier full-workspace audits through CI after owner review.

The sweep is complete only when:

- All in-scope assets at the pinned baseline are enumerated and dispositioned,
  including the wiki and historical/optional exclusions.
- All current internal links resolve, and external links are checked or have
  explicit, reasoned exceptions; canonical documents are not duplicated.
- No unresolved P0/P1 findings remain without a documented owner disposition;
  remaining findings have accountable follow-up issues and verification status.
- Claims of API compliance, quorum, transport, deployment and release status
  have evidence or explicit limits. Historical manifests/receipts remain intact.
- Every merged repair records actual local checks, source revisions and gaps.
- The documentation gate and its tests are reviewed and the index links to the
  resulting audit and owner-approved follow-up process.

## ChatGPT / Codex handoff

ChatGPT maintains the proposed work packages, reviews findings and cross-repo
PRs, and raises owner decisions. Codex.app performs the local inventory,
mechanical checks, evidence collection and bounded implementation. Begin
with DOC-01 and DOC-02 only; return the inventory and coverage/exclusions before
bulk edits. Use a separate branch/PR per coherent owning-repository repair.
The owner resolves authority conflicts and approves release-related decisions.

At each checkpoint, update the tracked audit index (not only chat), include
commands/results and commit SHAs, link open PRs/issues and state the next work
package. Follow the engineering contract: never commit to main; PR, local
verification, reviewed merge, then authorized cleanup. No automatic merging or
release certification is part of this plan.
