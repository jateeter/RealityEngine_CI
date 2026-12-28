# AAuth Conformance & Mission Preview (`conformance/aauth/`)

Local AAuth draft 00 preview artifacts for `release-v0.0.4` (claim boundary: **"conformant to AAuth draft 00 (self-tested)"**, never "AAuth certified").

## Mission Preview & Audit Export (`AAUTH-19`, [RealityEngine_CI#1122](https://github.com/jateeter/RealityEngine_CI/issues/1122))

- [`schemas/mission-preview.schema.json`](schemas/mission-preview.schema.json) (`re-aauth-mission-v0.1`) — deterministic projection of a `re-a2a-v0.1` `extension` (`dispatch` + `context` + optional `frame`) into a canonical mission JSON object. `missionId` maps to `dispatch.dispatchId` (owner decision D4); document and upstream references are sorted deterministically by `(uri, revision, sha256)`; `mission_s256` is the unpadded base64url SHA-256 digest of `RFC 8785 JCS(mission)`.
- [`schemas/aauth-audit-record.schema.json`](schemas/aauth-audit-record.schema.json) (`re-aauth-audit-v0.1`) — deterministic AAuth audit export derived from a verified K8 `ContextEntry` audit chain (`conformance/a2a/harness/jcs.py`) bound to `mission_s256`, `policyDigest`, and `headChainHash`.
- [`mission_export.py`](mission_export.py) — canonical library and CLI (`mission`, `audit`, `compare`) with fail-closed chain verification, secret-leak refusal, and 5-voter masked parity comparison (`mask_export_for_parity` / `compare_exports_parity`).

Person-Server mission approval and Supervision binding are deferred to `release-v0.0.5` (`AAUTH-27`, `AAUTH-28`).
