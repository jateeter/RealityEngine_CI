# Production MQTT binding preparation — V0.0.4

**Current:** the owner directly approved MQTT-only issuance; it is complete.
[Bound profile](production-mqtt-bindings-20261231/profile.BOUND.json),
[actual certificate preflight](production-mqtt-bindings-20261231/certificate-preflight.json)
and [generated exact ACL](production-mqtt-bindings-20261231/acl.BOUND.txt) are
available for Claude’s corrected-head review. The remaining sections preserve
the earlier draft/approval chronology; unresolved-certificate statements there
are historical, not the current pin status. No runtime has started.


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

## Owner decisions relayed by Claude and issuance gate

Claude recorded the owner's choices at 06:08:40 UTC: isolated production-configured
MacBook simulation, identity authority/on-call `owner`, operator `codex`, security
reviewer `claude`, and a new MQTT-only CA through `re_pki.py`. The current draft
now records those labels, dated deployment/session, exact 49-Source nominal
manifest and deterministic candidate CN/topic bindings. These role labels alone
are not cryptographic identity evidence. Earlier unresolved-role text records the
pre-decision preparation; the packet JSON is the current field disposition.

The loopback endpoint `mqtts://localhost:38883` is proposed, not reserved or live.
Certificate fingerprints remain UNASSIGNED. Automatic approval review rejected
the attempted persistent CA/three-leaf creation because the owner approval was
relayed through an assistant record, rather than directly supplied here. The
command did not execute; no keys/certificates or runtime changes occurred.
Direct owner approval is needed for the new MQTT lane and three issuances. Do
not work around the rejection, substitute fixture keys, or change other lanes.

The candidate ACL is for review only and grants producer write/collector read
on the same 49 exact topics; it has not been generated as an approved validated
operating bundle or deployed. Profile validation still refuses the missing pins.
Once direct issuance approval and actual material are available, replace only
those pins with DER certificate SHA-256 values, then run offline validation and
fresh CRL/unique-CN inventory checks before exact-run approval. No run begins in
the reserved window while these requirements remain unresolved.

## Direct approval fulfilled: actual public bindings

The owner directly approved the MQTT-only CA, CRL and three 30-day leaves in this
chat. `re_pki.py` created only the new `$HOME/.reality-engine/pki/mqtt` lane with
ECDSA P-384 / SHA-384. All 764 inspected existing files in other PKI lanes were
unchanged; all four private keys are mode 0600. System trust was not modified.
The original approval rejection remains in history; it was followed by direct
approval rather than bypassed.

`profile.BOUND.json` contains the actual CA/server/producer/collector DER
certificate SHA-256 pins. Canonical profile SHA-256:
`807a26e5aedfc193d9d32175db955f934b5f61a6c46c34ab3118c547dc644089`.
The file-byte hash is separately recorded in `packet.json`.

Offline `prepare` and `certificates` passed: server hostname `localhost`, chain,
CRL freshness, matching DER pins, exact active CN/serial and 30-day leaf lifetime.
All four certificate public keys were checked as P-384. The ACL has 98 exact
rules, producer write and collector read across the same 49 nominal Sources.
Public preparation/issuance receipts are committed. The unchanged UNASSIGNED
draft and candidate ACL are retained as historical preparation artifacts.

Private operating material remains outside source repositories in
`.ei-task-runs/mqtt-production-profile-20261231/private-bindings`; certificate/key
files remain in the MQTT lane. No private keys, secret credentials or PEM key
bytes are published. Claude may independently rerun the offline certificate
check using `profile.json` and `material.json` from that private directory.

This resolves profile/identity preparation only. No live TLS delivery, live
revocation/session fencing, Source lease/registry join, production qualification
or run permission is claimed. Before executing, obtain Claude’s current-material
review and the owner's exact-packet approval (including lifetime/monitoring
policy), confirm a fresh runtime slot/port, and ensure the runner consumes these
bindings rather than silently issuing/substituting fixture identities. The
reserved slot has begun as preparation only; no runtime was started. Arrange a
new executable start with Claude after these gates are complete.
