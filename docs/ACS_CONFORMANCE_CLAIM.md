# OWASP ACS v0.1.5 Conformance Claim (Self-Attested)

This document records RealityEngine's self-attested conformance claim against **OWASP Agent Control Standard (ACS) v0.1.5** (`ACS-Core`, `Audit`, and `Signing` profiles), completing `RealityEngine_CI#933` (`CI#928`).

## Scope & Implementation

- **In-Process PE Governance Port (`K7`/`K8`/`K14`, all six PEs)**:
  - Per `docs/OWASP_ACS_ROADMAP.md` (A15, K7, K8, K14) and `docs/A2A_PHASE3_HANDOFF.md`, live governed A2A dispatch, policy evaluation, RFC 8785 JCS/HMAC verdict signing (`CI#929`), and hash-chained audit live in-process inside each PE (`CPP#243`, `LSP#238`, `Scala#256`, `Rust#104`, `GO#60`, `Manager#403`), verified 5-of-5 via `scripts/regression-acs-a2a.py`. Manager does **not** host an external ACS orchestrator or ACS runtime service in the A2A dispatch path (K14).
- **ACS Protocol Reference Library & Conformance Harness (`RealityEngine_Manager/visualizer/backend/src/acs/`)**:
  - `endpoint.ts`: JSON-RPC 2.0 protocol reference implementation (`handshake/hello`, `system/ping`, 22 Core + AgBOM hooks, 8 `protocols/MCP/*` methods), §17.1 error code registry, fail-closed timeout & startup posture (`on_decision_failure: deny`, `startup_posture: refuse`).
  - `http.ts` & `stdio.ts`: Local test/conformance routes (`/api/acs`, `/api/acs/status`, `/api/acs/asks`, `/api/acs/asks/:id`, `/api/acs/incidents`, `/api/acs/latency`, `/api/acs/audit/:sessionId`) and stdio JSON-RPC 2.0 transport.
  - `replay.ts`: Per-session `request_id` / `nonce` deduplication (`-32002`) and timestamp skew window (`-32003`).
  - `crypto.ts`: RFC 8785 JCS canonicalization, RFC 5869 HKDF-SHA256 per-session key derivation (zero salt, `info = session_id`), HMAC-SHA256 signing across every response (including `ServerHello` and errors), `ContextEntry` hash chain with `KlineHeaderRef` linkage, and `CI#929` per-instance verdict signing.
  - `dispositions.ts`: GOV07 distinct-approver `ASK` resolution (`403`/`409`), `DEFER` bounded by per-session exposure budget (`timeout_decision: deny`), and `MODIFY` -> `DENY` (`modify_unsupported`).
  - `isre-hooks.ts`: `CI#931` mappings to Lifecycle (`toolCallRequest`, `sessionStart`, `sessionEnd`), Sources verify-then-fold (`toolCallResult`), A2A ingress (`agentTrigger` `a2a_inbound`), Dispatch lineage (`subagentStart`/`subagentStop`), and ISRE stores (`userMessage`/`agentResponse`).
  - `orchestrator.ts`: voting-set quorum reference verifier: one running instance of each voting runtime (`5-of-5` verified agreement since #839; a pool missing a voter is refused with `instance_unverified`; fail-closed `DENY` on split or unverified instance) + warm-pool latency guard.
- **Wrapped MCP & Inbound Admission (`RealityEngine_CI`, `localAIStack`)**:
  - `mcp/src/admission-proxy.js` & `mcp/src/http-server.js`: Fail-closed inbound MCP admission proxy with RFC 8785 JCS SHA-256 audit chain (`GET /audit`), frame-scoped `assetId` enforcement (`re.frame_*`), and upstream ACS Guardian gating (`RE_MCP_ACS_URL`).
  - `localAIStack/services/api/core/acs_mcp_wrapper.py`: Fail-closed wrapper across all 8 `protocols/MCP/*` methods.

## Conformance Verification

Run locally or in CI (`E2E Tests / Scripts Unit Tests`):

```bash
bash scripts/tests/test-acs-conformance.sh
cd mcp && npm test
```

Manager Guardian unit & TLS tests:

```bash
cd ../RealityEngine_Manager/visualizer/backend && npm run build && npm test
```

## Profile Attestation Matrix

| Profile / Requirement | Status | Evidence |
|---|---|---|
| `ACS-Core` (JSON-RPC 2.0, `handshake/hello`, `system/ping`, 22 hooks + MCP) | Conformant | `acsGuardianProtocol.test.ts`, `acs-conformance.test.mjs` |
| Fail-closed startup & timeout (`refuse` / `deny`) | Conformant | `acsGuardianProtocol.test.ts`, `endpoint.ts` |
| `Audit` (`ContextEntry` hash chain, `chain_hash`, `request_hash`, K-line linkage) | Conformant | `acsIsreHooks.test.ts`, `GET /api/acs/audit/:sessionId` |
| `Signing` (RFC 8785 JCS + HKDF-SHA256 + HMAC-SHA256 + `CI#929` vote signing) | Conformant | `acsOrchestrator.test.ts`, `acs-conformance.test.mjs` |
| Replay & Clock Window (`request_id`, `nonce`, timestamp skew) | Conformant | `acsGuardianProtocol.test.ts`, `replay.ts` |
| Dispositions (`ASK` GOV07, `DEFER` exposure cap, `MODIFY` deny) | Conformant | `acsGuardianProtocol.test.ts`, `dispositions.ts` |
| Reference Adapters (`claude-code`, `cursor`, `nvidia-nat`) | Conformant | `acs-conformance.test.mjs` |
| 5-Voter Byte-Identical Decision Determinism (`cpp-1`, `lsp-1`, `scala-1`, `rust-1`, `go-1`) | Conformant | `acs-conformance.test.mjs`, `acs-a2a.json` |
