# Selected ChirpStack application-uplink MQTT component

Owner choice: **LoRaWAN through a ChirpStack MQTT integration**. [Machines PR #583](https://github.com/jateeter/RealityEngine_Machines/pull/583) pins the upstream schema and implements the synthetic profile. [Portable evidence](mqtt-v004-chirpstack-evidence.json) records **16 passing checks** from actual MQTT TLS delivery of simulated application uplinks, with exact script/base-harness/parser/image/log bindings. This does not run ChirpStack or a radio and adds zero domain acceptance cases.

The new runner reuses the approved isolated fixture and ownership/evidence guards; it does not pull another image or install ChirpStack. It extends only its own exact topic ACL to the selected application/device `event/up` topic. Producer/consumer certificates stay scoped to a task CA/internal network; no host ports, global trust or operator signing keys are used. Broker downlink-topic publishing is explicitly denied with MQTT reason 135.

Observed: exact envelope and independent project-codec energy decoding; original device/gateway/event-time lineage; duplicate/counter-reset/wrong-device/wrong-gateway/encrypted-context/stale/retained refusal before cursor advancement; owned retained-message deletion with absence readback; fresh uplink after refusals; no remaining labeled containers or networks. These 16 component checks are distinct from the earlier 27 generic MQTT checks and from the domain's 43 integrated acceptance cases. Do not conflate them.

```bash
python3 scripts/verify-energy-chirpstack-component.py
python3 scripts/test-energy-chirpstack-mqtt.py --run-dir /absolute/new/empty/task-directory --machines /absolute/RealityEngine_Machines
```

The input is the ChirpStack application JSON uplink, not a Gateway Bridge packet. The compact nine-byte energy codec is project-specific; 1 W/1 Wh quantization is not a physical uncertainty budget. Original event time is preserved and is not asserted to be device-capture time. Session/meter epochs are explicit; no join, reset, downlink or broker delivery ACK authorizes actuation. Encrypted application contexts are refused rather than interpreted as plaintext metrics.

Remaining: a pinned/approved genuine ChirpStack runtime, selected simulated gateway/region settings, network-server/gateway identities, real collector/Source mapping, durable session/counter recovery, native Source retirement and independent actuation/readback. Docker Scout login remains unavailable, so image vulnerability scanning is not passed. No regional radio, MIC/join, network-key, physical equipment, independent certification or domain-admission claim is made. [CI #1066](https://github.com/jateeter/RealityEngine_CI/issues/1066) and [Machines #547](https://github.com/jateeter/RealityEngine_Machines/issues/547) remain open on V0.0.4. V0.0.3 remains closed.
