# OWASP ACS v0.1.5 Conformance Claim (Self-Attested)

This document records RealityEngine's self-attested conformance claim against **OWASP Agent Control Standard (ACS) v0.1.5** (`ACS-Core`, `Audit`, and `Signing` profiles), completing `RealityEngine_CI#933` (`CI#928`).

## Scope & Implementation

- **Mounted ACS Guardian Endpoint & 5-of-5 Vote Orchestrator (`RealityEngine_Manager/visualizer/backend/src/acs/`)**:
  - Per the owner's endpoint-equals-orchestrator decision, the mounted Manager ACS Guardian endpoint (`/api/acs`) **is** the 5-of-5 quorum vote orchestrator (`mountAcsGuardian` wires `evaluatorFromOrchestrator` by default in `server.ts` and `http.ts`). When no orchestrator or explicit evaluator is configured, `AcsGuardianEndpoint`'s fallback evaluator fails closed (`disposition: "deny"`, `reason_code: "no_evaluator_configured"`).
  - `endpoint.ts`: JSON-RPC 2.0 protocol implementation (`handshake/hello`, `system/ping`, 22 Core + AgBOM hooks, 8 `protocols/MCP/*` methods), §17.1 error code registry, fail-closed timeout & startup posture (`on_decision_failure: deny`, `startup_posture: refuse`).
  - `http.ts` & `stdio.ts`: Guardian routes (`/api/acs`, `/api/acs/status`, `/api/acs/asks`, `/api/acs/asks/:id`, `/api/acs/incidents`, `/api/acs/latency`, `/api/acs/audit/:sessionId`) and stdio JSON-RPC 2.0 transport.
  - `replay.ts`: Per-session `request_id` / `nonce` deduplication (`-32002`) and 30 s timestamp skew window (`-32003`).
  - `crypto.ts`: RFC 8785 JCS canonicalization, RFC 5869 HKDF-SHA256 per-session key derivation (zero 32-byte salt, `info = session_id`), HMAC-SHA256 signing across every response (including `ServerHello`, errors, and `system/ping`), `ContextEntry` hash chain with `KlineHeaderRef` linkage, and `CI#929` per-instance verdict signing.
  - `dispositions.ts`: GOV07 distinct-approver `ASK` resolution (`403`/`409`), `DEFER` bounded by per-session exposure budget (`timeout_decision: deny`), and `MODIFY` -> `DENY` (`modify_unsupported`).
  - `isre-hooks.ts`: `CI#931` mappings to Lifecycle (`toolCallRequest`, `sessionStart`, `sessionEnd`), Sources verify-then-fold (`toolCallResult`), A2A ingress (`agentTrigger` `a2a_inbound`), Dispatch lineage (`subagentStart`/`subagentStop`), and ISRE stores (`userMessage`/`agentResponse`).
  - `orchestrator.ts`: 5-of-5 voting-set quorum orchestrator (`cpp`, `lsp`, `scala`, `rust`, `go`, `QUORUM_CONTRACT.md` v2.0 / `#839`; no majority rule; a pool missing a voter or carrying an unverified signature is denied with `instance_unverified`, and any split is denied with `engine_disagreement`) + warm-pool latency guard.
- **In-Process PE Governance Port (`K7`/`K8`, all six PEs)**:
  - Each PE (`cpp`, `lsp`, `scala`, `rust`, `go`, and Manager's TypeScript PE `ts`) enforces `re-a2a-v0.1` K7 policy evaluation, RFC 8785 JCS/HMAC verdict signing (`CI#929`), and hash-chained audit in-process on the PE → A2A boundary (`CPP#243`, `LSP#238`, `Scala#256`, `Rust#104`, `GO#60`, `Manager#403`), verified on live native `RE_TLS=on` runs via `scripts/regression-acs-a2a.py` (5-of-5 voters + `ts-1` follower).
- **Deterministic Frame Entry Gate (`localAssetStorageStack`)**:
  - `lifecycle/policy/acs_frame_gate.rego` (pure deterministic Rego v1: no `http.send`, no `time.now_ns`, no `opa.runtime`, no `rand.intn`) and its 1:1 JS mirror `lifecycle/src/frame-policy.js` fail closed on `POST /frames`: missing `entryVote` (`missing_entry_vote`), missing disposition (`missing_vote_disposition`), unknown disposition such as `defer` (`unknown_vote_disposition`), quorum below 5-of-5 (`insufficient_quorum`, always enforced), and cryptographic verification of `CI#929` HMAC-SHA256 voter verdict signatures (`split_or_unverifiable_vote` — caller-asserted `verified`/`quorumAgreed` booleans never bypass signature verification).
- **Wrapped MCP & Inbound Admission (`RealityEngine_CI`, `localAIStack`)**:
  - `mcp/src/admission-proxy.js` & `mcp/src/http-server.js`: Fail-closed inbound MCP admission proxy that refuses to start without `RE_MCP_ACS_URL`, mints a unique UUID `request_id` per request (avoiding content-hash replay collisions on legitimate repeats), verifies every Guardian HMAC-SHA256 response envelope signature before admitting, enforces frame-scoped `assetId` (`re.frame_*`), and maintains an RFC 8785 JCS SHA-256 audit chain (`GET /audit`).
  - `localAIStack/services/api/core/acs_mcp_wrapper.py`: Fail-closed wrapper across all 8 `protocols/MCP/*` methods that refuses to start without `LOCALAI_ACS_URL`, verifies Guardian HMAC-SHA256 signatures, and sends unique per-request `request_id`s.

## Conformance Verification

Run locally or in CI (`E2E Tests / Scripts Unit Tests`):

```bash
bash scripts/tests/test-acs-conformance.sh
cd mcp && npm test
```

Manager Guardian, frame gate, and localAI wrapper suites:

```bash
cd ../RealityEngine_Manager/visualizer/backend && npm run build && npm test
cd ../localAssetStorageStack/lifecycle && npm test
cd ../localAIStack && PYTHONPATH=services/api pytest services/api/tests/test_acs_mcp_wrapper.py
```

Live in-process PE governance verification (`RE_TLS=on`, requires a running 5-voter universe on the host):

```bash
python3 scripts/regression-acs-a2a.py --registry /tmp/re-registry/re-registry.json --out /tmp/acs-a2a.json
```

## Profile Attestation Matrix

| Profile / Requirement | Status | Evidence |
|---|---|---|
| `ACS-Core` (JSON-RPC 2.0, `handshake/hello`, `system/ping`, 22 hooks + 8 MCP methods) | Conformant | `acsGuardianProtocol.test.ts`, `acs-conformance.test.mjs` |
| Fail-closed startup, timeout, and default-deny fallback (`refuse` / `deny`) | Conformant | `acsGuardianProtocol.test.ts`, `endpoint.ts`, `http.ts`, `server.ts` |
| `Audit` (`ContextEntry` hash chain, `chain_hash`, `request_hash`, K-line linkage) | Conformant | `acsIsreHooks.test.ts`, `GET /api/acs/audit/:sessionId` |
| `Signing` (RFC 8785 JCS + HKDF-SHA256 + HMAC-SHA256 + `CI#929` vote signing) | Conformant | `acsOrchestrator.test.ts`, `acs-conformance.test.mjs` |
| Replay & Clock Window (`request_id`, `nonce`, 30 s timestamp skew) | Conformant | `acsGuardianProtocol.test.ts`, `replay.ts` |
| Dispositions (`ASK` GOV07, `DEFER` exposure cap, `MODIFY` deny) | Conformant | `acsGuardianProtocol.test.ts`, `dispositions.ts` |
| Wrapped MCP fail-closed startup & signature verification (`RE_MCP_ACS_URL`, `LOCALAI_ACS_URL`) | Conformant | `mcp/test/admission-proxy.test.js`, `test_acs_mcp_wrapper.py` |
| Deterministic frame entry gate (`acs_frame_gate.rego` + JS parity + `CI#929` sig verify) | Conformant | `localAssetStorageStack/lifecycle/test/frame-policy.test.js` |
| Reference Adapters (`claude-code`, `cursor`, `nvidia-nat`) | Conformant | `acs-conformance.test.mjs` |
| Decision Determinism (CES finite-state regular expressions; no nondeterministic builtins) | Conformant | `acs_frame_gate.rego`, `frame-policy.test.js`, CES automata semantics |
| 5-of-5 Cross-Engine Parity (`cpp-1`, `lsp-1`, `scala-1`, `rust-1`, `go-1`; split -> `deny`) | Conformant | `acs-conformance.test.mjs` (5-voter test), `acsOrchestrator.test.ts`; live PE path verified via `regression-acs-a2a.py` on native lane |
