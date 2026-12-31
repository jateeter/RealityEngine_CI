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

Offline verification: Manager backend **197/197**, frontend **287/287** and
both builds PASS. MCP **43/43** PASS, including recursive audit canonicalization.
Generated manifest/OpenAI profile/ACS policy, insecure-transport, signature policy,
transport inventory (36), BOM (4) and signature regressions (16) PASS.

**Live qualification PASS, MacBook RELEASED.** Final `live-03` exercised actual
C++/LSP/Scala RE+PE, Manager, private registry, certificate-authenticated MCP,
signed ACS with a distinct approver, and Chrome. All 11 MCP wire checks and the
18.3-second two-context browser case passed. The latter includes a same-instance
twin, local switching, exact RE/PE headers and streams, persistence, actual native
stop/removal, legacy unbound routing, last-viewer closure and an observed empty
registry poll. All task children stopped. [Portable proof](live-proof.json) pins
the tested sources/artifacts, verifies the audit chain and correlates its one
control reservation with Manager's successful bound native PE push.

The empty-registry guard from `a00debf` is retained with unit and live regressions;
a bare empty snapshot preserves known-good inventory. Nonempty removal/stopped
tombstones still refuse explicit routing. The initial live-01 readiness failure
and passing live-02 are preserved and committed by hash in the proof.
The proposed transport row remains in `transport-planned.json`, outside active
release inventory until a full probe; no inherited mTLS/compliance claim.

Runbook: [Manager MCP](../../MANAGER_MCP.md). Manager counterpart:
`RealityEngine_Manager/docs/PER_WINDOW_ENGINE_BINDING.md`.

Task-local raw logs/native reuse provenance are under
`.ei-task-runs/manager-494-20261230T230259Z` in the workspace parent, outside source
repositories. Preserve failed attempts. Copy only sanitized proof/provenance into
this handoff folder after the live run; never publish fixture keys, enabled policy,
raw session headers or audit credentials. Independent review by Claude remains
pending at the final corrected heads.

Remaining acceptance work:

1. Claude reviews the corrected heads/delta, including preserved empty-registry
   semantics, observed-poll fixture and recursive audit canonicalization.
2. Require hosted checks to pass; merge through the approved process. Any source
   delta beyond the tested runtime code needs appropriate new validation.
3. Clean only task-owned resources after merge. Wider rollout, production identities,
   five-voter parity and full transport probes remain distinct. MQTT production
   execution remains on owner hold.
