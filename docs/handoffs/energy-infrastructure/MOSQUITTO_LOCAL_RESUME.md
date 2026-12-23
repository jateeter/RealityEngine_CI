# Local Mosquitto pull/run and bounded retirement successor

The local Docker recovery blocker is resolved. The exact published V0.0.4 ARM64 broker pulled and ran locally: **30/30 MQTT/TLS** and **19/19 synthetic ChirpStack** checks passed. The default process is UID/GID 1883 and refuses startup without explicit configuration. No production service was deployed or granted authority.

The [portable successor record](mosquitto-local-resume.json) and [final inventory](mosquitto-local-resume-evidence/retirement-final.json) capture the actual scope and hashes. All eight retirement, six publication and three resource-guard tests passed. Guard refusals are expected negative controls.

## Image identity

Docker Desktop's containerd image store reports the OCI index digest as its image ID, whereas the hosted classic image store reported the config digest. The [local verification](mosquitto-local-resume-evidence/pull-run.json) independently checked the immutable index, ARM64 manifest and config bytes against their SHA-256 digests, then compared local filesystem diff IDs and runtime configuration with the public config. Both identities remain explicit; no identity check was waived. The reproduction helper is archived as non-executable evidence; it needs the same pinned image already pulled and public GHCR read access.

## Local retirement disposition

Both Docker contexts (`default` and `desktop-linux`, aliases of the same daemon) were fully inspected: **16 unique existing containers**, including process-name inspection of running workloads. No active obsolete broker, host-native Mosquitto process or listener on 1883/8883 was observed. The recorded repository refs contain zero obsolete active references and zero unreviewed other broker image references. The CI source-reference cleanup remains on PR #1151 pending non-author review/merge; this does not certify that every main checkout already has the change.

No deployed obsolete broker was found requiring replacement in these enumerated scopes. All 16 original container IDs were preserved, all 15 running services remained running and configured health checks were healthy. The old stopped energy A2A container was preserved. Fixture containers/networks were removed using exact ownership labels. No cached image, volume, historical evidence or foreign container was deleted.

The first resumed audit is preserved: Docker required a PID column in its process output and rejected the old comm-only request. That audit correctly remained incomplete. The corrected audit asks for PID plus command and retains only process names. A regression proves renamed-broker detection, and another checks exact pinned index identity versus an unqualified image. Final retirement evidence was captured after both test fixtures cleaned up.

## Preserved limits and remaining work

**Local observed-scope retirement is verified; remote/unregistered fleet retirement remains OPEN/UNVERIFIED.** Process-name/common-port inspection cannot prove the absence of embedded implementations, custom ports or undiscovered hosts. Fleet owners must supply their deployment/configuration inventory before broader closure.

The former timeout and disk-pressure evidence, publication packet and all six historical finding/qualification packets remain byte-identical; this is an additive successor. No fresh local vulnerability scan was run. The earlier exact-image hosted package scan remains historical evidence and is not described as a new assessment.

Production identity, reviewed TLS/mTLS/ACL configuration, persistence/recovery, compiled-broker security qualification and broader Source/BACnet/LoRaWAN integration remain OPEN. These component tests do not establish physical-radio performance, production actuation, independent BACnet readback, domain admission or certification. V0.0.3/CI #1087 remains CLOSED; all work stays in release-v0.0.4/CI #1092.

Reproduce the final read-only audit from this PR:

```bash
python3 scripts/inventory-mosquitto-retirement.py --workspace /path/to/GitHub --out /fresh/task-owned/retirement.json
```

Use the image digest in `config/energy-mosquitto-image.json` for `ENERGY_MQTT_IMAGE`, with fresh task-owned run directories for `scripts/test-energy-mqtt-tls.py` and `scripts/test-energy-chirpstack-mqtt.py`. Private fixture keys remain outside tracked evidence.
