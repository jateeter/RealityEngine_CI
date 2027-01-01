# Session-wire qualification, 2027-01-01

V0.0.4 only; V0.0.3 remains closed. CI #1282 merged at `e2df5bb` from
Claude-approved `3235135` with `--match-head-commit`. History and build evidence
remain retained. The two non-blocking review notes remain open: persistent
sessions and failed expiry-ABORT journaling. This run uses only the exact MQTT5
clean-start/expiry-zero clients and does not exercise those two cases.

The owner authorized the isolated MacBook run in chat. This is operational
permission for the scoped simulation, not signed certification or domain
admission. Claude's exact-head/packet review and window agreement are required
before execution. Later dispositions refer to this frozen request's SHA-256;
the request itself is never rewritten to record approval.

## Frozen request

- [Packet](run-packet.json), SHA-256
  `e2234875fd2f12306398649d3a0afae3bc7c85c364dd6fa784181ccfb37e845a`.
- Proposed window: **2027-01-01 05:15–05:45 UTC**, replacing the earlier unapproved
  06:00–07:00 proposal. Maximum operation 300 seconds plus 60 seconds for cleanup.
- Qualified cached image:
  `sha256:8a44b4202bf873903c48f2d195fedd29f434ca15aec9f3e6edbd60d2b8e87da5`.
- Bundled plugin SHA-256:
  `d09bcc183a7e9cc12d9879c94a5277cd6bffacd8acd930a8d26c0271a60a3a26`.
- Existing canonical profile:
  `807a26e5aedfc193d9d32175db955f934b5f61a6c46c34ab3118c547dc644089`.
- New private policy: four primary/negative grants, generation 1/prior 0, fresh
  operation IDs and a fresh run-owned journal. The grant file remains protected
  outside Git; its hash is in the packet. Policy expires at 05:55 UTC.

The runner requires an approved content-addressed image and verifies its bundled
plugin before starting the broker. No external plugin overlay is mounted. It
checks the packet root hash, exact run directory, approved window and execution/
cleanup margin. A process-local deadline interrupts through accountable cleanup.
Information logging explicitly retains the actual broker running line.

The packet's `command` array is the exact executable argv. Complete it only with
`--expected-packet-sha256` and the hash above. Plan-only verification removes
`--execute` and starts no Docker resource. Protected material paths are specific
to this authorized MacBook; changed host/material/window requires a new packet.

## Evidence and limits

Required evidence: 49 exact synthetic Source-labelled observations; two raw
PUBACK-135/broker-log joins; four primary continuity probes; cross-principal,
live-duplicate and consumed-grant CONNECT refusals; clean MQTT DISCONNECT/TLS
close-notify; bounded journal readback; and verified owned cleanup.

Existing MQTT CA/CRL and three leaves only. No PKI issuance/revocation, trust or
private-key edits, pulls/builds, existing service changes, native PE writes or
physical actuation. Only localhost:38883 is published. Native shared PEs, BACnet
readback, radio ingress, restart/recovery, negative subscriptions and domain
acceptance remain separate. Broker signature-algorithm-list enforcement retains
the previously disclosed isolated-loopback limitation.

[Offline validation](offline-validation.json) records actual checks. The first
missing-sibling failure is retained separately, not counted as runtime evidence.
Historical packet
`a7cc1111f05ab82266b6663963c442fe1c3a3ac57450a9753bb50c031d1b3438`
and its Dec 31 run are unchanged. Live results will be appended with exact packet,
command, image and source joins, never inferred from these tests.

## Observed run (review pending)

The exact owner-authorized, Claude-reviewed packet executed at source `571933d`
from **05:16:25.959 to 05:16:32.164 UTC**, exit 0. [Proof](proof.json),
[redacted result](observed-result.json), [execution receipt](execution-receipt.json)
and [operator raw-output rechecks](post-run-checks.json) record 49 observations,
two broker/PUBACK joins, three CONNECT refusals, four continuity probes, eight
clean TLS closures and four ADMIT/four CLEAN journal events. No takeover occurred.
Owned containers/networks and the port-38883 listener were absent afterward;
public PKI files and private-key metadata were unchanged. The MacBook slot was
RELEASED at 05:17:26 UTC, freeing Claude to run the #393 universe test.

Claude security approval is recorded at
[the packet review](https://github.com/jateeter/RealityEngine_CI/pull/1284#issuecomment-8273740373).
It carries one further non-blocking timer/cleanup interruption note; no timeout
occurred in this six-second run. Independent non-author **evidence review remains
pending**, separate from that earlier code review. Raw summary and journal include
private grant rows, so only redacted outputs and commitments are published.
Original raw files remain protected on the approved host; an authorized reviewer
needs access to them for full verification. No claim of broader recovery, native
PE, physical actuation, production deployment or domain admission is made.

## Non-author evidence disposition

Claude subsequently reviewed the protected raw evidence and independently checked
journal joins, refusal/teardown records and resource absence. His verdict is that
the evidence **supports the packet expected results for the isolated scope**;
[the separate disposition](review-disposition.json) retains his exact review and
the hash of the observed proof without rewriting it. His payload limitation is
retained: raw payload bytes were not saved, only hashes. The deterministic payload
generator at executed `571933d` permits expected-hash comparison, as performed in
the operator recheck; it does not recreate a raw packet capture. No expanded
production, recovery, native integration or domain-admission claim follows.
