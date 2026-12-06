# RealityEngine A2A Conformance Kit (`re-a2a-v0.1`, Task K12)

Executable specification kit for **`re-a2a-v0.1`** (`docs/A2A_FRAMEWORK_SPEC.md`).

- **Pinned A2A:** `1.0.1` (`JSON-RPC 2.0`, `A2A-Version: 1.0`, `A2A-Extensions`)
- **Pinned OWASP ACS:** `0.1.5` (ACS-Core + ACS-Audit, fail-closed Guardian folded into K7/K8)
- **Canonical JSON:** RFC 8785 (JCS)

## Layout

- `schemas/`: Draft 2020-12 JSON Schemas for the extension, return payload, K7 policy, decision record, ContextEntry audit record, and K2 route responses.
- `vectors/golden/`: Positive conformance vectors (`V-D*`, `V-X1/X3/X7`, `V-C*`, `V-G2`, `V-I4`, `V-A1/A3/A4`).
- `vectors/negative/`: Negative conformance vectors (`V-X2/X4/X5/X6`, `V-I1/I2/I3`, `V-G1/G3/G4/G5`, `V-A2`).
- `harness/`: Self-contained Python 3 library and runner:
  - `jcs.py`: RFC 8785 JCS serializer, SHA-256 digests, HKDF-SHA256 / HMAC-SHA256 signing, verdict signing, parity masking, and ContextEntry audit chain verification.
  - `policy_eval.py`: Normative K7 policy validator & evaluator (exact across all 6 PEs).
  - `mock_agent.py`: Scripted deterministic A2A v1.0.1 test agent (`/.well-known/agent-card.json` + `/a2a`).
  - `test_caller.py`: Live K2 + A2A ingress probe client (uses lane mTLS via `scripts/lib/re_tls.py`).
  - `driver.py`: Kit verification CLI.

## Commands

```bash
# Self-test all schemas, 5 golden vectors, 11 negative vectors, and mock-agent roundtrip
python3 conformance/a2a/harness/driver.py --self-test

# Check a live PE (exits 3 when routes return 501 participation="unsupported")
python3 conformance/a2a/harness/driver.py --pe-url https://127.0.0.1:5300

# Check a compatible A2A service (e.g. localLangChainStack)
python3 conformance/a2a/harness/driver.py --service-url https://127.0.0.1:8090
```

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Aligned — all applicable vectors passed |
| `1` | Conformance failure — divergence or contract violation |
| `2` | Invalid arguments or broken kit fixture |
| `3` | `unsupported` (`501 participation: "unsupported"`) or target unavailable |
