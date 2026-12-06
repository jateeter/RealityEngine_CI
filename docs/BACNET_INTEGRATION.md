# BACnet behind-the-meter universe provider

The owner-selected `localBACnetStack` is the existing sibling fork `localBACnetSstack` (`jateeter/localBACnetSstack`). Both checkout spellings are recognized; `--bacnet-repo=PATH` overrides discovery. The fork is independent, not a CI submodule. CI owns orchestration/build/test decisions; the fork owns its BACnet simulated plant and protocol implementation; Machines owns semantic contracts, Source allocation and admission.

The required architecture is **simulated behind-meter asset → BACnet/SC Source → RealityEngine → governed agentic dispatch → authorized simulator actuation → BACnet readback**. ASHRAE FSGIM is the umbrella; retain OPC UA DI and BEDES/BuildingSync mappings. Full behind-meter asset and operation coverage is the target. A generic scalar object, MCP capability response or signed test receipt cannot establish that coverage.

## Universe selection

```bash
RE_FREE_PORTS=true ./startUniverse.sh --engines=cpp:1,lsp:1,scala:1 --bacnet --dry-run
# Optional, independently owned agent-control endpoint:
BACNET_CA_FILE=/private/ca.pem BACNET_CLIENT_CERT_FILE=/private/client.pem BACNET_CLIENT_KEY_FILE=/private/client.key \
RE_FREE_PORTS=true ./startUniverse.sh --engines=cpp:1,lsp:1,scala:1 --bacnet-url=https://HOST:PORT/mcp
```

`--bacnet` registers the provider selection and reports REGISTERED_NOT_RUNNING without a live endpoint; it does not pretend to start a full plant or provision native Sources. `--no-bacnet` opts out. The optional control endpoint uses TLS1.3/mTLS MCP initialization/tools discovery before attachment. No tools are invoked by discovery; default allowedTools is empty. Only a probed URL is published as `services.bacnet-agent-control` in the instance registry. Existing MQTT behavior remains unchanged.

This follows MQTT's separately owned provider and explicit mapping pattern. BACnet source identities must bind device/object/property, unit, sign/scale, precision, quality, timestamps, epoch/sequence and TTL to an existing authorized native Source allocation. There is no implicit mapping or vector allocation. Agent control and Source ingestion are separate paths: nativeSourceDeliveryVerified and actuationVerified remain false until their own end-to-end evidence exists. An attached MCP endpoint does not make them true.

The provider is externally owned, like the MQTT broker. Universe stop does not kill it or delete its data. Managed plant/source-collector lifecycle is still part of the fork's BNS roadmap; the explicit isolated runner starts/stops only its own children. No existing universe is stopped or altered to execute the component test.

## Approved isolated build and real SC component test

The task-owned toolchain pins CMake3.31.10, pkgconf3.0.11 and libwebsockets4.3.10 (`2288cf200bc1c28680765bd4f07e437356106c2d`), built with LWS_MAX_SMP=32, against existing OpenSSL. Acquisition hashes, logs and receipts remain in the private task evidence directory. No global installation or trust-store change is needed.

```bash
python3 scripts/build-bacnet-stack.py --source ../localBACnetSstack --output /private/new-build --prefix /private/toolchain-prefix --cmake /private/venv/bin/cmake --openssl /existing/openssl
python3 scripts/test-bacnet-btm.py --repo ../localBACnetSstack --build /private/new-build --output /private/new-run
python3 scripts/tests/test-bacnet-provider.py
```

The native test builds/uses actual BACnet/SC hub, read-only BTM publisher and read/write clients. It issues a task CA and distinct hub/plant/observer certificates, starts a loopback-only topology, reads 3kW import, applies a signed-harness storage dispatch and reads 0kW through SC. It tests remote write denial with unchanged readback, stale publisher reliability, unsafe certificate-bypass refusal, TLS1.3 acceptance and TLS1.2 refusal. Earlier failed datalink-selection and sandbox-relative-PKI attempts remain retained; core file-access protections were preserved.

This is actual native protocol/component evidence for three Analog Inputs, not real PE ingestion, live agentic dispatch, full FSGIM simulation, physical qualification or Energy AC01–AC43 acceptance. Complete fork BNS07/BNS11/BNS12 and domain EI04/EI05/EI09/EI10/EI12/EI18 integration/coverage requirements before promoting those claims. A2A/MCP operational dispatch must traverse independent native authorization and safety, then correlate command acknowledgment with actual BACnet readback. No private certificate key belongs in receipts or source.
