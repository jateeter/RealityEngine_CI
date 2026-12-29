# Secure MQTT to native shared PEs (V0.0.4)

The opt-in qualifier scripts/test-energy-mqtt-native-shared.py joins MQTT5/mTLS
publisher → pinned Mosquitto broker → MQTT subscriber → DurableReceiver →
CA/hostname/leaf-pinned HTTPS native Source API → PE push → committed RE pair.
The compiled engines' separate legacy MQTT clients stay disabled in this fixture;
this tests the secure Source-adapter integration path, not a TLS retrofit of those
clients. All five native implementations are required. No direct-input fallback,
message timestamp rewriting or automatic retry is permitted.

The qualifier uses only the exact locally cached config/energy-mosquitto-image.json
binding, task-owned non-root containers/internal network/private PKI and dynamic
native-loopback ports. The broker has no host-published port. It installs/pulls
nothing itself. Broker-image MQTT clients use isolated OpenSSL offer profiles
for real protocol probes; no separate probe image is needed. Start with RE_FREE_PORTS=true.
The native build/provenance and argument requirements match the
[shared-PE qualification guide](SHARED_PE_SOURCE_QUALIFICATION.md#reproduce).

The complete 33-case native matrix per voter is retained, with separate MQTT
transport/ACL probes and per-voter replay, retained-message and foreign-owner
refusals. Every successful durable receipt must join the subscribed payload digest
to its native Source readback; actual committed RE input/output remains required.
Negative controls use deliberately unauthorized fixture identities, not production
credentials. Broker persistence is disabled here; the earlier broker durability
qualification is separate. Fresh execution evidence is pending at this source revision.

V0.0.3 stays CLOSED; all work is V0.0.4 and remaining Mosquitto work stays OPEN.
No production principal authorization, radio/device interoperability, arbitrary
remapping, host/power-loss durability, all-asset behavior, full-corpus acceptance,
independent certification or domain admission is inferred from this fixture.
