# ei-energy V0.0.4 component image

This is the ARM64 Energy Infrastructure integration/qualification bundle, not a
complete RealityEngine universe or a declaration of domain acceptance. It includes
the exact-source patched ChirpStack native API/audit adapter, operational
reconciliation/publication tools, and the pinned Machines nominal simulator.
PostgreSQL, Redis and MQTT remain separately configured services. Production
identity templates remain disabled and require explicitly appointed identities.

The dedicated `ei-energy-image.yml` workflow builds and tests on a hosted ARM64
runner, publishes a unique candidate with SBOM/provenance, then pulls its registry
digest on a fresh runner and reruns the image tests. Only a successful result may
receive the write-once component tag `ghcr.io/jateeter/ei-energy:v0.0.4`. Promotion
fails on registry errors or an existing different digest. Record and use the
resulting `@sha256:…` reference for reproducibility. The tag does not issue the
entire suite's V0.0.4 release. GHCR package visibility is not assumed public:
authenticated publication/pull uses repository-scoped Actions credentials.

```bash
docker pull --platform linux/arm64 ghcr.io/jateeter/ei-energy:v0.0.4
docker run --rm --network none --read-only --cap-drop ALL \
  --security-opt no-new-privileges ghcr.io/jateeter/ei-energy:v0.0.4 info
docker run --rm --network none --read-only --cap-drop ALL \
  --security-opt no-new-privileges --pids-limit 128 --memory 2g --cpus 2 \
  --tmpfs /tmp:rw,noexec,nosuid,size=256m \
  ghcr.io/jateeter/ei-energy:v0.0.4 self-test
```

The default command is `info`: no listener, enrollment, authority issuance or
actuation starts. `self-test` creates disposable TEST_ONLY identities and fresh
local state and tests mTLS identity and nominal retirement/reconciliation; its
GitHub reviews and native Source histories are synthetic. It does not qualify
real LoRaWAN radios, MQTT wire behavior, independent reviewers or physical assets.
`native --help` exposes the native CLI. Secure API/storage runtime configuration
and service qualification remain governed by
[`integrations/chirpstack-secure`](../../integrations/chirpstack-secure/README.md).
`operational --help` exposes the existing reconciliation CLI with the packaged
Machines path. Same-host/boot/process recovery restrictions still apply: the image
cannot migrate an original host checkpoint into a new recovery context.

The image runs as UID/GID 65532. Source is exported from tracked Git archives;
neither `.git` credentials nor host state/private keys are copied. Component
revisions and binary hashes are in `/opt/ei-energy/manifest.json`; upstream license
and dependency lock files are included. Existing release image catalog contracts
(`re-*` suite images) are unchanged; this domain component uses a separate workflow.

V0.0.3 remains closed. Other Mosquitto findings remain OPEN. Prior qualification
packets are preserved without modification. No physical-equipment qualification,
domain admission, production binding or independent certification is asserted.
