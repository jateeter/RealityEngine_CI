# Phase 3 Unblocking Handoff: A2A Framework in Every PE (`V9`, `K4–K11`)

With **V8 (`re-a2a-v0.1`)** frozen in `docs/A2A_FRAMEWORK_SPEC.md`, `SURFACE_SPEC.md` (K2),
and `conformance/a2a/` (K12), Phase 3 PE runner implementations are unblocked across
all six PEs:

- **Voting PEs (implement first for 3-of-3 parity):** `RealityEngine_CPP`, `RealityEngine_LSP`, `RealityEngine_Scala`
- **Follower PEs (must agree under `CI#842`):** `RealityEngine_Rust`, `RealityEngine_GO`, `RealityEngine_Manager` (TS PE)

## 1. Implementation Order Inside Each PE

1. **Resolution document (`docs/A2A_FRAMEWORK.md`, A10):**
   Copy the template in § 4 below into `<repo>/docs/A2A_FRAMEWORK.md` and link it from `<repo>/CLAUDE.md` and `<repo>/AGENTS.md`.
2. **K2 Routes & Ledger Statuses (`SURFACE_SPEC.md`):**
   - Serve `GET /.well-known/agent-card.json` (per-instance UUID, declaring `https://github.com/jateeter/RealityEngine_CI/blob/re-a2a-v0.1/docs/A2A_FRAMEWORK_SPEC.md` with `required: true`).
   - Serve `POST /a2a` (A2A v1.0.1 JSON-RPC 2.0 ingress under lane mTLS / TLS + auth).
   - Serve `GET /api/integrations/a2a/status`, `GET /api/integrations/a2a/asks`, `POST /api/integrations/a2a/asks/:id` (distinct approver `approver != preparer`).
   - Extend `PATCH /api/dispatch/records/:id` to accept `parked` and `unparked`.
   - Answer `501` with `participation: "unsupported"` until routes are implemented.
3. **K6 Agent Directory & K3 Extension Builder:**
   - Resolve `agentBinding` against `RE_A2A_DIRECTORY_PATH` (`config/integrations.json`) + instance registry.
   - Build exact JCS-canonical `extension` object (`dispatch`, `context` scopes `frame|continuation|span|dispatch`, and `frame` copied verbatim without bearer token leakage `[V-X1..V-X7]`).
4. **K7 Governance Port & Policy Evaluator:**
   - Implement exact table evaluator of `docs/A2A_FRAMEWORK_SPEC.md` § 7.1 (`re-a2a-policy-v0.1`): first-match rule order, `all`/`any`/`not`, `eq`/`ne`/`in`/`notIn`/`prefix`/`exists`/`absent`, fail-closed startup & runtime (`on_decision_failure: deny`), replay cache (`requestId`, `nonce`, `timestampMs`), forbidden fields check (`triggerConfig`, `severity`, `paging`, `runbook`, `sla`, `slaSeconds`), and `modify_unsupported` on `steps/memoryStore`.
   - Keep `conformance/a2a/harness/policy_eval.py` as the reference oracle during testing.
5. **K8 ContextEntry Chain & Signing:**
   - Implement RFC 8785 JCS serializer (`conformance/a2a/harness/jcs.py` is the reference), per-session HKDF-SHA256 (`info = "re-a2a-v0.1:session:" + sessionId`) from `RE_A2A_SIGNING_KEY_FILE`, ContextEntry § 8.2/§ 8.6 chaining (`seq`, `prevHash`, `requestHash`, `chainHash`), and CI#929 instance verdict signing.
6. **K4 Dispatch Runner & K5 Ingress Handler:**
   - Run egress hooks (`sessionStart` → `agentTrigger` → `userMessage` → `turnStart` → `toolCallRequest` → `toolCallResult` → `agentResponse` → `memoryStore` → `turnEnd` → `sessionEnd`) in-process on the PE worker (`POST /a2a` or outbound A2A client), verifying `generation`, `documents[]`/`upstreamRefs[]` pins, `resumableBy`, and `echo` byte equality on return.

## 2. Verification Commands per PE

```bash
# 1. Verify kit schemas and golden/negative vectors locally
python3 ../RealityEngine_CI/conformance/a2a/harness/driver.py --self-test

# 2. Verify live PE K2 surface against the frozen harness (run with RE_TLS env on lane)
python3 ../RealityEngine_CI/conformance/a2a/harness/driver.py --pe-url https://127.0.0.1:5300

# 3. Run cross-engine acs-a2a comparison stage
python3 ../RealityEngine_CI/scripts/regression-acs-a2a.py --registry /path/to/registry.json --out /tmp/acs-a2a.json
```

## 3. Ready-to-File Phase 3 Issues (`V9`, `release-v0.0.3`)

File one tracking issue per runtime referencing `RealityEngine_CI#841` and `RealityEngine_CI#928` (and fold each repo's verdict-signing issue into it):

| Repository | Scope | Existing child issue(s) |
|---|---|---|
| `RealityEngine_CPP` | K2, K3, K4–K9, K10–K11 in C++20 PE | `CPP#224` (verdict signing) |
| `RealityEngine_LSP` | K2, K3, K4–K9, K10–K11 in Common Lisp PE | `LSP#218` (verdict signing) |
| `RealityEngine_Scala` | K2, K3, K4–K9, K10–K11 in Scala/Akka PE | `Scala#237` (verdict signing) |
| `RealityEngine_Rust` | Follower alignment for K2/K4–K9 in Rust PE | `Rust#94`, `Rust#81` |
| `RealityEngine_GO` | Follower alignment for K2/K4–K9 in Go PE (behind TLS front) | `Go#49`, `Go#2`, `Go#9` |
| `RealityEngine_Manager` | TypeScript PE runner/ingress + K14 asks observer UI | `Manager#388` (asks/dispositions; `#382/#385` re-homed) |

## 4. Resolution Document Template (`docs/A2A_FRAMEWORK.md`)

```markdown
> Authority: RealityEngine_CI `docs/A2A_FRAMEWORK_SPEC.md`, version
> `re-a2a-v0.1`. Where this document and the specification differ, the
> specification wins, and the difference is a defect here.

# <Repo Name> A2A Framework Resolution

- **Pinned Versions:** `re-a2a-v0.1` | A2A `1.0.1` | OWASP ACS `0.1.5` | RFC 8785 JCS
- **Conformance Verification:** `python3 ../RealityEngine_CI/conformance/a2a/harness/driver.py --pe-url <pe_url>`

## In-Process Interface Mapping (§ 3)
- Agent directory (`resolve`): ...
- Dispatch runner (`dispatch`): ...
- Ingress handler (`accept`): ...
- Governance port (`decide`): ...
- Audit (`open`/`append`/`seal` + verdict sign): ...
- Telemetry (`span`/`event`/`metric`): ...

## Recorded Deviations (if any)
- None.
```
