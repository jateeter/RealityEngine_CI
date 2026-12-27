# V0.0.4 opt-in shared-PE Source retirement, version 1

This is a native five-voter extension of the existing Source PATCH request.
It changes no existing request, route table or default Source behavior. Its
success acknowledgement is mandatory: an older implementation that ignores the
field is unsupported and cannot grant a reconciliation receipt. The base
SURFACE_SPEC copies remain unchanged. This extension does not qualify Manager's
TypeScript follower or provide per-principal Source authorization.

## Request and response

Call `PATCH /api/sources/{id}` with exactly one top-level key,
`reconcileExpired`. Its value is an object containing exactly nine fields copied
from the original native Source snapshot:

`id`, `sensorId`, `name`, `type`, `origin`, `ttlMs`, `region`, `lastUpdated`,
`lastValue`.

The random original enrollment marker in `name` and the other configuration
fields are compared along with the observation. `active` is deliberately not
part of the comparison: its reported value can change merely because TTL elapsed.
Only explicitly attributed sensor Sources are supported.

Success returns the unchanged existing Source shape, with stored `active=false`,
and this exact additional acknowledgement:

```json
{"reconciliation":{"version":1,"scope":"SOURCE_REGION","cacheFence":true,"sensorWritesReplayed":0}}
```

The full response also contains `source`. A missing Source returns the existing
404. A valid JSON request that fails the extension's schema or preconditions
returns 409 with `{"error":"Source reconciliation precondition failed"}`.
No Source or cached cell changes on that refusal.

## Atomic native operation

Under the same native PE lock/actor that serializes Source ingress and assembly:

1. Require the exact original configuration and last observation. Require a
   bounded, positive-length region inside the existing vector and positive TTL.
2. Require the native PE's own wall clock to be strictly past the last sample's
   TTL. A sample-less Source is eligible only when lastUpdated is null and its
   lastValue is empty. Negative timestamps and live/future samples are refused.
3. Refuse overlapping regions from **any** other Source, including paused ones,
   duplicate sensor IDs, malformed negative foreign regions, and cells currently
   owned by the OSRE fold. No foreign
   cell, contributor or counter is removed to make a request succeed.
4. Zero only this region's cached cells, install the scoped cache fence and set
   this Source inactive. Keep original sample values/timestamps/configuration,
   membership, cursors, globalStep, lastPush, contention and unrelated cached
   regions. No global reset, RE step, sensor ingress or actuation occurs.

The fence suppresses cached echoes in its retired cells, including values from a
pre-retirement RE request that returns late. It is scoped to cells and remains
for this PE process lifetime; fresh live Sources still compose normally, and a
cell currently owned by a subsequent OSRE contribution keeps that contribution.
Consequently an inactive retired input region remains fenced rather than
retaining a later paused sample as feedback. Do not treat this action as an
ordinary pause. Reassignment of these regions requires accountable mapping and
ownership review; arbitrary mapping changes are not qualified by this profile.

The new primitive does not make a group of Source retirements atomic. A receiver
may be interrupted after one succeeds. It stays HOLD, retains PREPARED intents
and consumed cursors, and requires explicit reconciliation of the original
bindings. Repeating retirement against an unchanged expired Source is safe;
replaying sensor ingress is not. Quarantine and the receiver receipt commit
separately from Source operations. No distributed transaction is claimed.

## Shared receiver integration

Use `DurableReceiver(..., reconciliation_policy='native-shared-source-retirement')`
from initial enrollment, then explicit `reconcile_shared(...)`. The policy is
bound into the original database identity. Fixture/exclusive-policy reopening
and the global-reset entry point are refused for a shared binding.

The caller must quiesce its **own** producer and provide a justified same-host
clock bound. The receiver checks leases conservatively, verifies configuration,
region and sensor-ID exclusivity, issues native compare-and-retire requests and
requires both the versioned acknowledgements and independent inactive and zero-cell readback.
Only then does it commit quarantine/receipts and enable new validated telemetry.
Unrelated producers may continue. Native validation checks expiry again under
its own clock and lock, so a refreshed observation cannot be retired from an old
snapshot. The successful acknowledgement hashes are bound into the receipt.

Missing/replaced Sources or an ambiguous partial result stay HOLD. A PE process
crash does not authorize a receiver to restart that shared service, recreate
missing Sources, restore old scope or enroll another owner's objects. Independent
owners re-establish their own bindings; successor scopes require explicit new
session/epoch/enrollment and fresh observations. No command replay or restoration
of operational authority follows from READY.

## Trust and acceptance boundary

The Source API uses authenticated, pinned TLS 1.3 transport in this lane. Existing
Source API credentials remain broadly trusted; expected metadata is a compare
condition, not proof of entitlement. Production deployment still needs principal-
scoped ownership, allocator/region fencing, clock and mapping-change policy,
and independent review. This profile is synthetic, same-host workflow proof;
it is not full-corpus acceptance, physical protection, broker/radio qualification,
independent certification, electricity-carbon attribution or domain admission.
