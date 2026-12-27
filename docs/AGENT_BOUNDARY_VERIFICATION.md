# Agent boundary verification follow-up for v0.0.3

Verified 2026-12-26/27 against CI main `f1597b2`, merged into this report branch. Manager was fetched and built separately at `2a7e8c8`; localAI source `22a9abe0`; lifecycle source `e3e65c7`. The main workspace and running universe were preserved.


Release init configuration verification: **228 passed, 0 failed**, using `scripts/tests/test-release-init.sh` against disposable installs. It verifies key and policy mounts and OpenClaw-off rendering; no live release vote is implied.

## Results

| Verification | Result | Scope |
|---|---|---|
| MCP admission proxy | 5 passed, 0 skipped | Includes HMAC verification, repeated request identity, fail-closed decisions, HTTPS/mTLS refusal and admitted frame-scoped smoke |
| A2A full self-test | Passed | 6 schemas, 5 golden vectors, 11 negative vectors, mock agent roundtrip |
| ACS conformance | 6 passed, 0 skipped | Includes current compiled Manager; 5-voter signed agreement, split/missing voter denial, default-deny fallback |
| Manager Guardian implementation | 15 passed across 3 files | Protocol, ISRE hooks and orchestrator tests on current source build |
| localAI ACS wrapper | 7 passed | Existing virtual environment; 18 dependency deprecation warnings |
| localLangChainStack MCP/capabilities | 4 passed | `test_mcp_acs` and `test_capability`; source `e634e7af`, disposable environment using pinned requirements; dependency deprecation warnings |
| Lifecycle frame policy | 3 passed, 0 skipped | Missing/forged/split votes refused, signed 5-of-5 allowed |
| Current running PEs | 5 passed | Read-only K2 surface checks against registry-selected C++, Lisp, Scala, Rust, Go PEs; compatible service and TS follower were not selected in this check |

Reproduce the component checks with `node --test mcp/test/admission-proxy.test.js`, `python3 conformance/a2a/harness/driver.py --self-test`, `node --test scripts/tests/acs-conformance.test.mjs` (compiled Manager sibling required); Manager: `npm run build` then `vitest run src/__tests__/acsGuardianProtocol.test.ts src/__tests__/acsIsreHooks.test.ts src/__tests__/acsOrchestrator.test.ts`; localAI: `PYTHONPATH=services/api .venv/bin/python -m pytest services/api/tests/test_acs_mcp_wrapper.py -q`; lifecycle: `node --test lifecycle/test/frame-policy.test.js`.

The original dependency failure is resolved by provisioning MCP using the regression lane's `npm install` convention. No dependency lockfile change is included. An old Manager checkout initially returned `allow` in the compiled fallback test; testing a freshly fetched and compiled current Manager resolves that discrepancy. The obsolete local artifact was not accepted as current implementation evidence.

## Decisions and issue state

GitHub #841 and #850 are CLOSED. #928 remains OPEN. The current conformance claim explicitly describes the mounted Manager Guardian as the quorum orchestrator alongside per-PE K7/K8. The earlier report's architecture conflict is superseded by that source and its endpoint-equals-orchestrator owner decision. No new architecture ruling is proposed here.

Current release provisioning creates the shared ACS master key and mounts per-instance engine keys/policy (#1176, #1183, #1184). Manager #470/#471 supply the opt-in orchestrator and verify engine signatures. Do not report these implemented fixes as missing code.

## Evidence limits and remaining v0.0.3 blockers

1. **Clean integrated release certification is outstanding.** Saved release run `rel1014-20261225b` (CI `98cf10d`) failed MCP for a missing ACS master key and asset-workflow for insufficient/unverifiable lifecycle votes. Those receipts predate merged #1176/#1183/#1184. They are historical failures, not proof that the new fixes fail. #1175's closing evidence reports 70/70 native votes and recovered stages, but explicitly says no release install voted live and no single regression passed end to end. Require a cold release run on the merged revisions with MCP, actual engine-signed Guardian votes, frame starter, lifecycle asset chain and TS follower disposition all recorded in one run.
2. **ASK needs disposition.** #1175 records that `ask` is signed as `verdict: deny` on the quorum path and never reaches an approver. Read-only allow/deny tests do not discharge the GOV07 distinct-approver obligation. Correct the path or obtain an explicit owner scope decision before claiming full v0.1.5 closure.
3. **Lifecycle trust configuration needs end-to-end verification.** Lifecycle voter keys and per-instance engine keys are currently separate. Component tests pass with valid fixture signatures; the release run must prove actual generated entry votes verify under deployed lifecycle trust.
4. **Release vehicle and follower receipts.** #847 still requires the installer step to move from v0.0.2 at the v0.0.3-rc1 cut and a live dual-lane certifying run. #842 has negative follower gate evidence, but its comments explicitly distinguish an after-run fault injection from a fault exercised through a complete regression. #1181 fixes the former mandatory OpenClaw-stage refusal; do not keep reporting it as open. Verify the final release manifest, pinned images and follower agreement on the candidate.
5. **#928 checklist and conformance receipts need reconciliation.** Attach evidence to the actual child obligations. A K2-compatible service response proves surface compatibility, not K4–K11 behavior, live ASK/DEFER, signed vote lineage, or a live TS follower. Preserve v0.2.0 deferrals separately from v0.0.3 obligations.

Docker-lane ACS key/policy wiring is a reported gap in #1175; classify it against the chosen release vehicle rather than describing it as verified. Do not turn accepted transport exceptions or v0.0.4 dynamic-domain work into new v0.0.3 blockers.

A full new release deployment was not started: the host has another session's five-engine universe and only 12 GiB free. This follow-up performed read-only live checks and isolated component tests. Release certification remains explicitly unverified.

## Verification receipt fingerprints

- MCP admission and isolated mTLS: SHA-256 `196a6fb5869eef58ade508e29f76040a7325fb8c13da15ab148f5ebfc55040fc`.
- A2A schemas, vectors and mock roundtrip: SHA-256 `0b323c5707c1b18c88bf5cae0269d242d068be55cb397fa09480d28a39242859`.
- ACS conformance with compiled Manager: SHA-256 `8a73abbe59a6539d41232b6bf3697f2c0e4f4dfd96b6ddce8cc6652a0720d7e0`.
- Manager implementation: SHA-256 `5bbc8da422a88d2ae9c87a7eacbd643ce189d6f1150ae865c6476ad63354eaf7`.
- localAI wrapper: SHA-256 `a1756879fab7c2e53b674fd0942ecab2bd3a4b0c03016b7a0c5790c37b0561e1`.
- Lifecycle frame policy: SHA-256 `97a13d224ec4004a203c498f01e17f10828aa11bca07c682a038fabbc3fd8487`.
