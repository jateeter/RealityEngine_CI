# Production MQTT binding preparation — V0.0.4

PR #1268 is merged at `0aead3d7b3694da5a60d7b5c96f201eca8121c0c` after both
Claude and Antigravity approved `7ab8908` and all 11 executed hosted checks passed.
On-demand shared-core parity was skipped. Its clean owned worktree and branches
are removed. Raw evidence and the source-history bundle remain in the original
`mqtt-fleet-bacnet-20261231` task directory; public evidence remains in Git.

The owner removed the blanket production MQTT hold. Claude acknowledged the
60-minute MacBook handoff; the reserved slot is December 31, 06:15–07:15 UTC,
conditional on completing the exact-run packet. The Studio remains the owner's
#916 proof. No runtime is started by this preparation. If bindings remain missing
at the start, arrange a later executable slot; elapsed time does not fill them.

[packet.json](production-mqtt-bindings-20261231/packet.json) enumerates unresolved
bindings, the merged implementation and candidate qualified broker digest.
[profile.DRAFT.json](production-mqtt-bindings-20261231/profile.DRAFT.json) is the
ready-to-fill operating profile. It deliberately fails validation until appointed
identities, real pins, endpoint and exact Source scope are supplied. It is not an
approved production profile. The existing template's lifetime/monitoring defaults
are retained for review, not represented as an approved production policy.

## Binding evidence to supply

| Binding | Required evidence |
| --- | --- |
| Target/deployment | Owner chooses isolated production-configured simulation or a named existing deployment; broker owner, endpoint and deployment ID |
| Identity authority | Accountable principal, appointment, issuer CA provenance and DER certificate SHA-256 |
| Security reviewer | Appointed principal distinct from authority and operator, competence/conflict record and public identity verification |
| Operator/on-call | Accountable principal(s), availability, monitoring and rollback acknowledgment |
| Broker | Exact `mqtts` URL, server leaf DER SHA-256, matching hostname/SAN and CA/CRL checks |
| Producer/collector | Distinct active CNs, actual leaf DER SHA-256, public issuer inventory, exact owner/session/Source IDs |
| Native engine binding | Registry-backed PE/cell/Source identities and explicit writer/lease ownership; broker ACK alone is not native delivery |
| Topics | Deterministic exact scopes derived from joined owner/session/Source IDs; producer write and collector read only |

Agentic roles may be used, with accountable appointments and authenticated public
identities. Do not reuse historical fixture credentials as production credentials
or infer reviewer independence from a different agent name. Existing non-author
validation identities from governance/threat-dynamics may be nominated, but their
actual appointments, public trust and scoped MQTT binding must be evidenced.
Certificate issuance/rotation is a separate scoped action; private keys stay out
of Git and are never requested in chat.

## Finalize without deploying

After the owner and Claude resolve the packet's fields, copy the draft profile to
a new owner-private directory outside source repositories. Populate actual public
pins and appointed identities. Use the existing offline preparation command:

```sh
python3 scripts/energy-mqtt-operations.py prepare \
  --profile /absolute/private/profile.json \
  --output /absolute/private/new-preparation-bundle
```

This generates the exact ACL and readiness checklist; it issues no authority and
does not install/configure a broker. Then inspect the actual certificate/CRL
inventory using the existing `certificates` operation, review issuer uniqueness,
and bind monitoring, cleanup and rollback to the exact run packet. Record the
profile hash and public validation results, not secrets, before execution.

V0.0.3 remains closed; all remaining work belongs to V0.0.4. Historical evidence
and earlier HOLD statements remain unchanged and superseded by the owner disposition.
