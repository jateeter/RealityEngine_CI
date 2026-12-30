# Manager #494 and secure MCP handoff

V0.0.4 only. V0.0.3 stays closed. MQTT production execution stays on owner hold.

Implemented in linked Manager/CI feature branches:

- Per-window URL/sessionStorage instance routing, paired RE/PE headers, local switch,
  instance-specific layout/selection, reference-counted SSE and stale-frame fencing.
- Dedicated MCP profile with actual client-certificate capabilities, exact instances,
  signed ACS/mutation checks, separate approver and certificate-bound sessions.
- Durable ingress/prepared/outcome SQLite audit, response hashes, restart-persistent
  operation reservations, scoped remote inspection and local checkpoint/export CLI.
- Private on-demand native+Chrome test lane; no install/global trust changes.

Offline verification: Manager backend 195 tests, frontend 287 tests and both builds
passed. MCP suite passes (latest exact count is in the PR validation report).
Generated manifest/OpenAI profile/ACS policy and insecure-transport gate pass.
The proposed transport row is retained in `transport-planned.json`, outside the
active inventory: no mTLS/compliance claim is admitted before an actual probe.
An initial unprobed inventory attempt failed correctly and its log is preserved.

**Live qualification is pending, not passed.** Claude currently owns this MacBook's
asset-workflow universe. The coordination request is recorded in
`/tmp/v004-coordination.md`; wait for release/ACK before starting native test pairs.
The new live lane has not yet executed; any fixture failures must be retained and
corrected before claiming Manager #494 acceptance or production readiness.

Runbook: [Manager MCP](../../MANAGER_MCP.md). Manager counterpart:
`RealityEngine_Manager/docs/PER_WINDOW_ENGINE_BINDING.md`.

Task-local raw logs/native reuse provenance are under
`.ei-task-runs/manager-494-20261230T230259Z` in the workspace parent, outside source
repositories. Preserve failed attempts. Copy only sanitized proof/provenance into
this handoff folder after the live run; never publish fixture keys, enabled policy,
raw session headers or audit credentials. Independent review by Claude remains
pending at the final corrected heads.

Remaining acceptance work:

1. Obtain Claude's live slot, run `scripts/test-manager-window-binding.py` with
   `RE_FREE_PORTS=true` using current committed Manager/CI source and provenance-
   verified C++/LSP/Scala native artifacts. Keep all state private/task-owned.
2. Correct any live TLS/ACS, REST/SSE or browser findings with regressions, rerun into
   a new evidence directory, and publish normalized evidence/source hashes.
3. Obtain non-author review of both final PR heads and require checks to pass.
4. Merge only through the approved process, then clean only task-owned resources.
   Wider rollout, production identities and full transport probes remain distinct.
