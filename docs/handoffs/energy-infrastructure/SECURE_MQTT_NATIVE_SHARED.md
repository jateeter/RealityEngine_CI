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
qualification is separate. The fresh run passes **166 native checks**, **20 wire guards** and **22 broker
checks**, with **25 numerical measures agreeing 5-of-5**. It observed **50 broker
deliveries** and **20 committed native readbacks** whose payload digests join the
actual subscription to the durable receipt. Other deliveries intentionally
exercise validation/replay refusals or interrupted native writes. All native
children and owned broker/client/network resources stopped. The selected positive
telemetry Source is the synthetic PCC net-import point; foreign live/cached/cursor
Sources are native HTTP controls. This is not all-point MQTT behavior coverage.

[Portable evidence](mqtt-native-shared-qualification-20261229/README.md) records
exact source/image pins, observations, executed source and the four retained
pre-success harness attempts. The failures cover a missing profile directory,
Docker containerd index-ID representation, internal-network host-port assumptions
and a client diagnostic printed on stdout. They are not silently relabeled as
successful execution. The original qualified image binding is unchanged.

V0.0.3 stays CLOSED; all work is V0.0.4 and remaining Mosquitto work stays OPEN.
No production principal authorization, radio/device interoperability, arbitrary
remapping, host/power-loss durability, all-asset behavior, full-corpus acceptance,
independent certification or domain admission is inferred from this fixture.

## Reproduce

Build the five pinned native repositories and use a new private output directory.
The exact approved broker digest must already be cached; this command pulls no
image and changes no installation or global trust store.

    RE_FREE_PORTS=true python3 scripts/test-energy-mqtt-native-shared.py \
      --output /absolute/new/private-run --machines /absolute/RealityEngine_Machines \
      --cpp /absolute/RealityEngine_CPP --lsp /absolute/RealityEngine_LSP \
      --scala /absolute/RealityEngine_Scala --rust /absolute/RealityEngine_Rust \
      --go /absolute/RealityEngine_GO

Select the pinned JDK and installed OpenSSL before launch. The fixture creates a
private profile before re-execution, applies broker/client profiles inside the
internal Docker network, and keeps the ordinary native provenance gate enabled.
Broker QoS1 ACKs are transport outcomes; a separate Source readback receipt and
committed RE pair are required. Production durability/identity/authorization and
all remaining inventory items stay OPEN. Independent review of this new packet
remains pending.
