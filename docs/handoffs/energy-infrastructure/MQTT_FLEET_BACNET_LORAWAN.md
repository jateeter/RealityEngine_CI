Current owner disposition: [production MQTT blanket hold removed](MQTT_PRODUCTION_AUTHORIZATION.md). Historical HOLD records remain preserved; exact-run readiness and coordination still apply. V0.0.3 remains closed.

# Mosquitto backlog 5 and 6: scoped retirement and observation joins

V0.0.4 only. V0.0.3 remains CLOSED. Production MQTT remains HOLD. The owner
selected **Mac Studio** as the off-host retirement target. This is an additive
successor; earlier reports/scans/source pins are preserved.

## 5 — Mac Studio retirement inventory

The read-only inventory now accepts `--host-id` and a fresh 64-hex `--challenge`
together. Existing local output and historical packet semantics are preserved.
New output files are exclusive, owner-private and never replace evidence.

`collect-mosquitto-remote.py` runs the reviewed collector from JSON stdin over the
existing SSH host trust. It writes no remote file, installs nothing, makes no
credential/certificate/trust changes and never stops or replaces a service. It
requires BatchMode and StrictHostKeyChecking=yes, records the authenticated SSH
host-key fingerprint and transcript/source/output hashes, then independently
checks the returned scope details. A failed SSH connection or incomplete Docker,
process, listener or required-repository inspection stays OPEN, never “zero brokers.”
The exported SSH-channel receipt is **not** a standalone host signature.

Example after the existing connection is available (coordinate with Claude):

```bash
python3 scripts/collect-mosquitto-remote.py \
  --target johnt@Johns-Mac-Studio.local \
  --identity /absolute/existing/owner-private-ssh-key \
  --workspace /Users/johnt/workspace/GitHub \
  --host-id mac-studio --challenge '<fresh 64 lowercase hex>' \
  --out /absolute/new/private/studio-collection.json
```

The default SSH identity failed initially. Selecting the existing named identity
resolved it without credential/trust changes. The first authenticated attempt
correctly remained incomplete because the non-login PATH lacked macOS `lsof`;
the process-local PATH was corrected, and Rust/Go refs were added explicitly.
The canonical and nightly workspace collections both now report
**OBSERVED_DECLARED_HOST_SCOPE_CLEAR**: two Docker contexts are aliases of the
same 15 unique containers, no obsolete running broker/native process/common
broker listener, and no active obsolete or unreviewed image refs. Thirteen and
twelve recorded source repositories were read completely, respectively; absent
BACnet alias/checkouts are disclosed, not invented. All five voters are covered.

The exact seven Compose files advertised by those containers were independently
read for image declarations only: 16 declarations, no candidate MQTT/Mosquitto
image references. No .env files or credential fields were read. The known
`~/RealityEngine` directory contains only install/uninstall logs at its root;
those logs were not read. No obsolete instance was observed requiring replacement,
so no service/image/configuration was changed or deleted.

[Portable retirement proof](mqtt-fleet-interop-20261231/studio-retirement-proof.json)
and [configuration proof](mqtt-fleet-interop-20261231/studio-install-config-proof.json)
pin the raw receipts and executed checker. These are SSH-channel collection
observations, not standalone host signatures or external certification. Additional
unregistered workspaces, embedded/custom-port brokers and other hosts remain
outside this bounded scope. Earlier failed/incomplete attempts are retained.

For inventories transferred outside that authenticated collection, the separate
`verify-mosquitto-fleet.py` verifies operator-signed report bytes. Copy
`config/energy-mosquitto-fleet.DISABLED.json` outside Git, set the named owner,
explicit inspection scopes, challenge and trusted public key, then enable it and
chmod 0600. The selected receipt profile is ECDSA P-384/SHA-384 via established
OpenSSL. Public-key fingerprint means SHA-256 of DER SubjectPublicKeyInfo, not
PEM text or a certificate fingerprint:

```bash
openssl pkey -pubin -in inventory-public.pem -outform DER | openssl dgst -sha256
# The accountable operator signs on the host; never transfer a private key:
openssl dgst -sha384 -sign /private/operator-key.pem \
  -out /private/receipts/mac-studio.sig /private/receipts/mac-studio.json
python3 scripts/verify-mosquitto-fleet.py --policy /private/fleet-policy.json \
  --receipts /private/receipts --out /private/new-fleet-review.json
```

No signer/key/authority is created or enrolled automatically. The verifier checks
signatures over the same bounded immutable snapshots it parses, duplicate fields,
key pin/profile, host/challenge/image/release binding, freshness, required scopes,
actual nested findings and missing reports. A declared roster can be observed
clear while **unregistered fleet retirement remains OPEN**. Fixture signatures in
tests have no production authority. Signed owner assertions are not hardware
attestation or independent certification.

If a live obsolete instance is found, retain a hashed before-inventory and produce
an owner-reviewed replacement plan: exact image/config/ACLs/identity/storage,
maintenance window, rollback, health/TLS/topic/Source readback and after-inventory.
Replacement/restart remains blocked by production HOLD; this tool never performs it.
Preserve old reports and stopped historical images unless deletion is separately
authorized. An image scan does not prove deployment retirement.

## 6 — BACnet tee architecture and ChirpStack correlation

Selected boundary: **BACnet remains the sole native Source writer**. Its validated
SourceFleet snapshot can be teed through MQTT as observation-only telemetry.
MQTT PUBACK never becomes actuation authority, durable native delivery, a second
Source allocation or independent actuation readback. Existing governed agentic
actuation and BACnet readback remain separate.

`energy_mqtt_interop.BacnetTelemetryWrapper` checks every device/member/epoch,
quality, units and value join before publishing through the existing canonical
telemetry codec. All messages retain the **earliest member receipt timestamp**;
fleet completion, broker arrival and backhaul delay cannot renew TTL. Local
monotonic read/age budgets are checked separately from wall timestamps. A partial,
expired or ambiguous publication enters HOLD, keeps its bounded receipt and
refuses automatic replay. Restart adoption/durable reconciliation remain the
existing collector authority's responsibility; no new durability claim is made.

The shared verified mTLS MQTT client now has an exact-topic non-retained QoS1
publisher; subscriber defaults are unchanged. Packet IDs/PUBACK are validated,
network failures close the connection, and no automatic reconnect/replay is added.
Reason 16 is a broker receipt without matching subscribers, not delivery proof.

The selected ChirpStack gateway/app interfaces are distinct: gateway backhaul uses
region/gateway events; application uplinks use application/device event topics.
[Gateway MQTT docs](https://www.chirpstack.io/docs/chirpstack-gateway-bridge/integrations/mqtt.html)
and [application MQTT docs](https://www.chirpstack.io/docs/chirpstack/integrations/mqtt.html)
are guidance; their wildcard debugging examples are not authority grants.
`ChirpStackGatewaySession` models bounded pending gateway transactions and joins
application metrics only to the exact gateway/uplink ID, session/device, event
counter and expiry. Gateway and application publisher roles have separate exact
ACLs. The existing nine-byte project energy codec/FPort 10 is retained explicitly.

**The PHYPayload is opaque input from a separate device/MAC implementation.**
Gateway JSON framing/correlation does not implement or prove LoRaWAN MIC, OTAA,
session-key derivation, a functioning ChirpStack network server or radio behavior.
The fixture's network-sim is a scripted application-event publisher, not an upstream
network server. JSON must be explicitly selected at a peer that supports it;
[Gateway Bridge configuration](https://www.chirpstack.io/docs/chirpstack-gateway-bridge/configuration.html)
provides JSON/Protobuf choices. No default UDP or plaintext fallback is introduced.
Current source integration remains pinned to upstream v4.20.2 in
`integrations/chirpstack-secure`; framing tests do not expand its API/storage-mode
qualification to full network-server operation.

## Evidence and remaining gates

New pure/security regressions cover fleet receipt signatures/refusals, remote SSH
command safety, complete 49-point codec roundtrip, oldest-member TTL, partial
publication HOLD/no replay, exact QoS1 framing, gateway transaction/session/counter
refusals and explicit non-authority. Existing fixture, retirement and supervisor
regressions are rerun. Hosted CI includes the new tests; heavy native execution
remains on demand.

The native component lane is `scripts/test-energy-bacnet-mqtt-interop.py`. It uses
an already approved cached broker and explicit cached Python image, no pulls,
private fixture PKI, loopback BACnet/PE and an internal-only Docker network. No
host broker port is published. It reads 49 actual SC properties across 16 model
kinds into the existing isolated C++ Source fixture, then independently verifies
the MQTT tee. The MQTT receiver itself does **not** write those Sources. Native
asset checks and new checks are distinct component cases, not EI/AC dispositions.
[Final live proof](mqtt-fleet-interop-20261231/interop-proof.json) records 20 wire/ownership checks plus the separate seven-case native asset suite, exact source/binary/image hashes and actual TLS1.3/AES256-GCM peer metadata. Security refusals must match PUBACK135, revoked/unknown-CA TLS alerts or the exact pin mismatch; generic setup errors cannot pass as authentication proof. Earlier pass/failure packets remain scoped to their own revisions.

Earlier startup failures are retained: missing task TLS-profile directory; Docker
29 assigning no published host port to an internal network (both ephemeral and
explicit-port attempts refused safely). The corrected fixture keeps the network
internal and uses cached container clients. The optional old OpenSSL probe image
is not pulled or silently described as exercised. The full prior transport suite
still requires that probe; this new lane records its actual TLS checks separately.

Mac Studio observed-scope retirement is verified; broader item 5 and full item 6
remain OPEN. Required next gates are:

1. Obtain review of the captured Mac Studio scope. No obsolete deployment was
   found requiring replacement. If any future finding needs a production change,
   obtain explicit permission and capture after-evidence before retiring it.
2. Review the single-writer BACnet tee and per-property time/quality mappings with
   Antigravity; Claude independently reviews the corrected source/evidence heads.
3. Select/source-pin a maintained device/MAC simulator and genuine upstream gateway
   backend; qualify actual network-server enrollment, uplink authentication/counters
   and application delivery over the reviewed secure MQTT deployment. Additional
   images/dependencies require their own installation authorization.
4. Qualify any selected downlink as a separate governed operation with independent
   BACnet/plant readback. ACKs and observation delivery grant no control authority.
5. Review actual deployment identities, checkpoint/restore and full transport probes,
   then update only the acceptance cases their evidence actually satisfies.

Review tightening: malformed application/rxInfo objects are refused without consuming the pending transaction or counter. A separate regression uses a new gateway uplink with a reused application counter/deduplication ID. The opaque PHY hash commits only to simulated gateway/uplink provenance; it does not establish AppSKey decryption equivalence with application data. These post-live changes have unit evidence; the retained live packet remains pinned to its executed source.

### Corrected receipt diagnostics and scope

Following Claude's review, SSH client diagnostics use OpenSSH `-E` into a private
local temporary log, separate from remote stderr. The host-key pin comes from
anchored client records; every observed pin must agree. Remote stderr is hashed
separately and cannot supply authentication or fingerprint evidence. Malformed
inventory shapes produce OPEN per-host results rather than aborting aggregation.
Eight collector and twelve signed-fleet tests pass, including forged remote
stderr, conflicting client pins, null bindings and malformed containers. These
are three additional regressions beyond the previous 88-test total.

Earlier Studio receipts retain the original collector and mixed-transcript hash;
they were not reissued or relabeled after this fix. A fresh corrected collector
capture is pending an available read-only Studio slot; the current owner #916
proof takes precedence. The default minimum required repository set is CI plus
the five native voters. Manager and Machines are still inventoried when present,
but are not required for this bounded engine-host scope; their absence is not
proof of complete application-fleet retirement. The historical BACnet spelling
alias is inspected for detection only, never selected as canonical.
