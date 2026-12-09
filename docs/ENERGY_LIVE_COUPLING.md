# Live energy advisory-to-control coupling

`scripts/test-energy-live-coupling.py` composes the existing domain A2A adapters
with the opt-in per-asset MCP/native BACnet fixture. It uses authenticated,
certificate-pinned assistant identities and the installed universe model. It
creates isolated native synthetic assets and PE Sources; it does not adopt an
existing universe or control field equipment.

The planner sees actual native BACnet observations and an independently selected
battery envelope of 1–2 kW. Its exact typed reply is checked against the task,
evidence hash, role, principal, expiry, asset, operation, unit and fixed envelope.
The fixture owner retains the signing secret outside the model and A2A service.
Native observations are refreshed after inference and the configured capability
policy checks storage/inverter/energy limits before the exact native grant is
signed. The existing Guardian, peer pin, grant expiry, epoch/sequence checks and
native journal remain authoritative.

Dispatch is working, never completed. Completion requires the existing exact
intent/command/capability/native ACK join and fresh BACnet readback. Only then is
the assurance analyst asked to explain the actual receipt. Its text cannot
replace the receipt or grant authority. Other seven actuator operations in the
fixture remain scripted regression checks, not live-agent coverage.

Run with Python 3.15, `RE_FREE_PORTS=true` and `caffeinate -dims`. Required arguments
are `--repo` (BACnet fork), `--build` (approved existing native build), `--cpp`,
`--machines`, `--bindings` (private assistant bindings), `--material` (private
canonical client TLS material) and `--output` (new task-owned private directory).
No task or actuation is automatically resent. Preserve failed runs. Private
keys, grants, model captures and runtime databases stay outside source control;
a sanitized receipt with hashes belongs in the tracked energy handoff.

This qualifies a TEST_ONLY deterministic authorization and fixture-owner signing
path. It does not establish an independently operated production authorization
service, organizational capability certification, framed workflow security,
all-engine parity, physical performance, standards conformance or AC01 admission.

## Historical wire work retention

Owner instruction (2026-12-09): retain the historical SOAP/WSDL worktree assets
and `RealityEngine_Machines` branch `ei/oasis-wire-contract`, currently at
`4d9053cf38a29ca40a1b536f60896ad0e8afadd1`. This coupling neither merges nor removes
that branch. Its historical wire-qualification experiments do not override the
owner-selected MCP/A2A specialist integration delivery path.

The first passing coupling run qualified assurance response shape and receipt-hash
reference only: its text was “carbon intensity is uncomputed.” A substantive
readback explanation remains future specialist-behavior work, not a prerequisite
substitute for the independently checked native ACK.
