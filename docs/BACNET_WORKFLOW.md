# BACnet observation, dispatch and readback workflow

This describes the implemented **TEST_ONLY simulated BACnet loop**. Live
specialists, organization design, A2A/bidirectional MCP decisions and additional
durability work remain outside this increment. The existing scripted MCP client
is a test transport; it does not settle those integration choices.

## Normal path

```mermaid
flowchart LR
    A[Simulated assets] --> B[BACnet SC read]
    B --> C[Qualify and normalize]
    C --> D[Allocated PE Sources]
    D --> E[Check signed dispatch]
    E --> F[Reserve intent]
    F --> G[Simulator checks and actuation]
    G --> H[Pending readback]
    H --> I[Separate fresh BACnet SC read]
    I --> J{Intent and effects match?}
    J -->|Yes| K[Acknowledge intent]
    J -->|No| H
```

1. Provision only explicitly allocated sensor identities and cells, initially
   inactive. Never derive an allocation from a BACnet object number.
2. Read values, units, reliability and out-of-service flags through native SC
   ReadPropertyMultiple. Qualify the complete batch before delivery. Preserve
   engineering values in receipts and normalize PE values explicitly into [0,1].
3. Confirm fresh Source identity, region, TTL and value before admitting a signed
   dispatch bound to the caller, run, collector epoch and observation revision.
4. Reserve the existing single-use command intent before calling the simulator.
   Its independent checks cover the command's scope, deadline, envelope and
   protection state. No automatic retry or second command is admitted into the
   consumed intent slot, including if execution or its response is uncertain.
5. A successful actuation call returns **PENDING_BACNET_READBACK**. It is not
   completion and cannot acknowledge itself.
6. Collect a separate qualified SC read that started after actuation. Require a
   later collector sequence and matching battery/PCC effects for the exact
   pending intent. The trusted dispatch context supplies expected values; the
   caller cannot supply a completion value.
7. Only matching readback produces **ACKNOWLEDGED_BY_BACNET_READBACK**. Repeating
   dispatch or confirmation cannot reopen that terminal command slot.

The current receipt clocks and sequences belong to the collector. They do not
claim device event timestamps or BACnet change-of-value notification coverage.
Acknowledgement confirms the checked observation, not indefinite plant stability.

## Failure and reconciliation paths

| Trigger | Required workflow result | Allowed next action |
| --- | --- | --- |
| Bad signature, peer or observation revision before reservation | Reject; do not actuate | Obtain a separately authorized request against fresh observations |
| Actuator refusal or interrupted execution after reservation | Intent remains PENDING; no retry | Inspect/reconcile the consumed intent; do not assume no effect |
| Unreachable BACnet device during readback | PENDING; invalidate every owned Source; retain no fresh batch | Restore the read route, then collect a new read for the same intent |
| Wrong intent ID | Refuse confirmation; retain PENDING | Read/confirm the actual pending intent |
| Fresh read with mismatched battery/PCC effects | Retain PENDING | Investigate the difference; a later matching read may confirm within the same process |
| Expired or unhealthy observation | Source inactive/invalid; no qualified control observation | Obtain a new qualified sample |
| Repeated dispatch before or after acknowledgement | Refuse reapplication | Inspect the existing intent/receipt |
| Repeated acknowledgement | Refuse another acknowledgement transition | Inspect the existing receipt; ordinary observation can still refresh Sources |
| Process restarted without in-memory dispatch context | Refuse confirmation/resubmission | Manual reconciliation; automatic context reconstruction is not implemented |

Read-route restoration is not an actuator retry. Reconciliation uses the
original command and trusted expected effects. No new command or authority is
minted to make a mismatch pass. Source updates are separate PE requests;
fail-closed invalidation and TTL are used, without claiming cross-service atomicity.

## Verification

`scripts/test-bacnet-source-readback.py` executes **21 named integrated cases**
against an actual native BACnet/SC hub/device, an existing hashed C++ PE binary,
a fresh private CA and a scripted authenticated caller. The same run also executes
the original eight SC component checks. The report gate requires the complete
ordered case manifest with every result PASS; a repeated case cannot replace a
missing test merely by preserving the count.

Three actuator-refusal cases exercise an expired command, an excessive battery
setpoint and an active protection hold after intent reservation. Each confirms
that the plant command state and actuator receipts are unchanged, readback cannot
produce completion, and even a newly signed safe request against a fresh
observation cannot reuse the consumed slot. Separate existing intent stores are
used for each fixture; no authority or durability behavior is added.

The unreachable-device case routes one actual native SC read to a deliberately
absent device in the isolated hub. The read fails, all owned Sources become
inactive, the intent stays PENDING and replay is refused. The route is restored;
a deliberately mismatched actual read still cannot complete the command, and a
subsequent matching read acknowledges it. Actuator receipts remain unchanged
through fault handling, reconciliation and terminal replay checks.

The reference physical values are 3 kW PCC import, -2 kW PV active power and 0 kW
battery active power before dispatch; 0/-2/-3 kW after a 3 kW battery discharge.
The explicit fixture normalization is `(kW * .05) + .5`, yielding PE vectors
`[.65,.4,.5]` and `[.5,.4,.35]`. Matching tolerance is .001 kW.

This remains a reduced-order simulation component, not a fresh native engine
build, RE perception-push test, required-engine/follower parity result, accepted
domain allocation, operating-service integration or full FSGIM qualification.
No formal Energy/BSAC case or domain admission is promoted. The earlier fork's
14-case evidence is retained as historical evidence for its source revision.

See [build, isolation and run instructions](BACNET_INTEGRATION.md).

See the [remaining BACnet work and explicit holds](BACNET_REMAINING_WORK.md).
