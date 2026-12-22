# G2 agent boundary evidence review

Reviewed 2026-12-21 at commit `941d502`. Only this report was changed. No services started, dependencies installed, or GitHub writes performed. Scope is repository evidence, not a fresh verification of GitHub issue bodies/comments or sibling implementations. Requirements below are reconstructed from the local authoritative release documents and the owner's supplied issue summaries; exact issue checklists still need comparison before closure.

## #841 — A2A gateway

**Requirement:** replace OpenClaw for v0.0.3 with the frozen per-PE A2A framework, compatible agent service, governance/audit, conformance, packaging and operator migration (K1–K14). `docs/OWASP_ACS_ROADMAP.md:248–279` defines K12–K14; `docs/A2A_PHASE3_HANDOFF.md:11–32` details PE implementation requirements.

**Evidence:** `docs/ReleaseRoadmap.md:1098–1099` records V8 frozen and V9 landed in six PEs, naming CPP#243, LSP#238, Scala#256, Rust#104, GO#60 and Manager#403, and reports release-probe 5-of-5 success. This is recorded historical evidence, not a probe repeated here. `startUniverse.sh:3071` implements LangChain service startup; `scripts/regression-test.sh:2990–2992` invokes the A2A stage and `:3236` schedules it. `conformance/a2a/harness/driver.py:301–329` supplies offline checks.

**Test/result:** `python3 conformance/a2a/harness/driver.py --self-test --offline` PASS: 6 schemas, 5 golden vectors, 11 negative vectors. An initial plain `--self-test` attempted a mock loopback bind and failed with sandbox `PermissionError` before a listener started; no retry with elevated permissions. Offline vectors do not establish live PE parity.

**Remaining / recommendation: close after named checks.** Match the original issue checklist against the local K1–K14 scope; attach the existing release `acs-a2a` receipt with commit provenance, five voters and TS follower disposition, compatible localLangChainStack service, and K14 clone-agent/operator migration evidence. Those implementations live in sibling PE, Manager and agent-service repositories and were not inspected. Resolve the K14 documentation conflict described under #928. Legacy OpenClaw support alone is not evidence that the selected v0.0.3 path fails migration.

## #850 — inbound MCP admission proxy

**Requirement:** reject inadmissible inbound MCP before dispatch, enforce caller and tool/resource/frame policies, fail closed on Guardian failure, and expose a verifiable admission/refusal audit chain.

**Evidence:** `mcp/src/admission-proxy.js:121–142` configures enforcement, caller requirement, mutation and allow/deny rules; `:145–217` gates on Guardian decisions and handles unavailable Guardian; `:35–95` implements audit append/verification. `mcp/src/http-server.js:18–27` instantiates the proxy, `:54–55` exposes `/audit`, and `:68` evaluates requests before dispatch. Caller enforcement is configurable (`RE_MCP_REQUIRE_CALLER`), not unconditionally enabled; audit is in-memory. `mcp/test/admission-proxy.test.js:180–249` covers missing caller, denied tool/resource, cross-frame refusal, Guardian failure, admitted frame read and audit integrity. Tests at `:252` and `:378` cover HTTPS/mTLS and smoke integration but start processes/listeners and were excluded.

**Test/result:** `node --test --test-name-pattern='^createAdmissionProxy' mcp/test/admission-proxy.test.js` BLOCKED at module load: `ERR_MODULE_NOT_FOUND`, missing `zod` imported by `mcp/src/tools.js`. No assertions executed; no dependency installation attempted.

**Remaining / recommendation: close after named check.** In the normal dependency-provisioned workflow, rerun the named pure unit test and compare the original issue checklist with this implementation. Confirm release configuration enables the intended caller/Guardian policy; optional caller identity and optional external Guardian must not be described as mandatory defaults. Transport integration evidence requires the existing HTTPS/mTLS tests in a separately authorized lane. Local source supports implementation completion but this run supplies no passing MCP test receipt.

## #928 — ACS Guardian epic

**Requirement:** v0.1.5 Core + Audit for v0.0.3, folded into in-process A2A K7/K8, with K14 prohibiting a Manager-hosted ACS endpoint/orchestrator (`docs/ReleaseRoadmap.md:1045–1050`; `docs/OWASP_ACS_ROADMAP.md:410`). Keep v0.2.0 separate.

**Evidence:** `docs/A2A_PHASE3_HANDOFF.md:22–32` specifies policy, signing and dispatch hooks in every PE. `docs/ACS_CONFORMANCE_CLAIM.md:3–23` self-attests Core/Audit/Signing and identifies CI MCP plus sibling Manager/localAIStack implementations. However, its Manager endpoint/orchestrator description conflicts with K14. The attestation matrix still describes three-instance determinism, whereas `docs/ReleaseRoadmap.md:1099` reports the later five-voter release probe. These claims require reconciliation before treating the epic as closed.

**Test/result:** `node --test --test-name-pattern='^(ACS v|reference adapter|3 heterogeneous)' scripts/tests/acs-conformance.test.mjs` PASS, 5 tests, 0 failures: behavioral vectors (`:234`), three reference adapters (`:294`) and deterministic signed decisions/split denial (`:345`). These exercise the self-contained test model; they do not prove deployed PE integration. The sibling compiled-Manager check (`:397`) was deliberately excluded.

**Remaining / recommendation: keep open** until the claim matches the accepted per-PE K7/K8 architecture and K14 boundary, and named sibling evidence confirms hooks, GOV07 distinct approver, bounded DEFER, wrapped MCP, signed verdicts and five-voter agreement. Reported Wave 2 completion is not independently verified here. Compare the epic's original child checklist and attach the existing release receipts rather than infer closure from model tests.

**Move to v0.0.4 as v0.2.0:** async/composition, streaming, batching, recursive ASK, quorum semantics, multi-tenant isolation, Cedar binding, AgBOM federation and upstream negative conformance vectors (`docs/owasp_acs.md:49–50`). This is the documented upstream deferral list, not verification of the epic's exact future checklist. Preserve current v0.1.5 deterministic voting and existing negative vectors; do not defer v0.0.3 K7/K8/K14 obligations. The upstream reserved A2A wrapping noted in `docs/OWASP_ACS_ROADMAP.md:381` is distinct from this suite's already-required A2A framework.
