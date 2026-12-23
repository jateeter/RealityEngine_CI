Current local successor: [local pull/run and bounded retirement verified](MOSQUITTO_LOCAL_RESUME.md). This later evidence resolves the local Docker-read blocker below; off-host/unregistered retirement remains OPEN. The original packet and earlier failure snapshots are preserved. V0.0.3 remains CLOSED; all work is V0.0.4.

# V0.0.4 broker publication and bounded old-image retirement

Published ARM64 broker: **`ghcr.io/jateeter/ei-mosquitto:v0.0.4`**.
Immutable runtime reference:

```text
ghcr.io/jateeter/ei-mosquitto@sha256:9ed886a56cea251900e5e5b3b495a5127d98c6b592502b19a293a2c7d872da6f
```

Config/image ID:
`sha256:6028f095374021c7be69a2c2129789119a9af0341d381d0eb538fcdc2e7a4fcb`.
This broker is separate from `ei-energy`; neither package's existing version was
overwritten. The workflow refuses an existing different version digest.

## Actual publication qualification

[Run 51229527780](https://github.com/jateeter/RealityEngine_CI/actions/runs/51229527780)
passed at source `efe71b1b787cda158ea643385b7b150a99ec1f0f`. It built and qualified
a new candidate from the reviewed recipe, then published that same config with
SPDX SBOM and SLSA v1 provenance. It did not rename or pretend to reconstruct the
older historical image IDs.

Both the build runner and an independent fresh registry-pull runner verified:

- Actual default UID/GID **1883**, linux/arm64, and configured non-root user.
- Default broker startup **refused missing explicit configuration**. The image
  no longer starts the upstream anonymous listener by default.
- Exact-image package scan: **zero reported vulnerabilities**, with BusyBox and
  SQLite floors exercised by actual installed inventory checks.
- Actual MQTT/TLS **30/30** and synthetic ChirpStack **19/19** checks passed.

Before promotion, an actual digest pull independently matched the config/image ID
to the locally qualified image. After the fresh-runner qualification, the same
index digest was assigned `v0.0.4`; a tag pull matched the tested image ID.
Anonymous registry access, the exact index hash and both attestation predicates
were independently verified through the registry API. Attestations are not a
claim of independent security certification or externally signed admission.

Selected original report/inventory/index/qualification bytes are permanently
retained in [`mosquitto-publication-evidence/`](mosquitto-publication-evidence/registry-qualification.json).
The [portable status record](mosquitto-publication-retirement.json) pins their
hashes and distinguishes delivery, source-reference replacement and runtime
retirement dispositions. Raw original downloads remain in
`.ei-task-runs/mosquitto-publish-evidence`.

Historical failures are retained: run 51228987621 was canceled after the shell
assignment lint finding; run 51229085942 qualified and pushed only a unique
candidate but stopped before version promotion because Buildx omitted an optional
config-digest metadata field. The corrected check uses actual pull/inspection;
no identity check was waived. All previous Mosquitto/BusyBox/SQLite packets and
their finding dispositions remain byte-identical.

## Reference replacement

The public, exact replacement binding is
[`config/energy-mosquitto-image.json`](../../../config/energy-mosquitto-image.json).
Use the digest rather than a floating tag:

```bash
python3 scripts/inventory-mosquitto-retirement.py --print-image
# Supply the printed immutable reference explicitly to the operating fixture:
export ENERGY_MQTT_IMAGE='<printed digest reference>'
```

The before-inventory found **one obsolete active default**, the image scanner's
original-image fallback. That fallback is removed: scans now require `--image`
explicitly. Guard tests were updated to continue exercising the real disk/fresh
directory guards, rather than merely failing argument parsing. The after source
inventory found **zero obsolete active references and zero unreviewed other image
references** across the recorded repository refs. These source changes are on
the PR branch pending normal review/merge; no foreign checkout was rewritten.

The original upstream digest remains in the reviewed Dockerfile and its build
input pull. The resulting runtime filesystem is patched, floor-checked, scanned
and qualified before publication. These are build provenance, not deployments of
the old runtime. Archived reports, negative controls, approved historical plans
and test references are retained rather than rewritten to conceal old findings.

## Runtime retirement is not complete

The initial container listing showed no named Mosquitto container, and host
process/common-port inspection found no native broker or listener. However, the
subsequent detailed reads of both `default` and `desktop-linux` Docker contexts
timed out. During this attempt observed host free space fell to **146 MiB**. The
task-owned stalled local pull was interrupted; no Docker restart, foreign
container stop, image prune, installation or trust-store change was attempted.

Therefore local Docker runtime retirement remains **OPEN/UNVERIFIED**, not zero
deployments proved. The source-only after snapshot explicitly reports deferred
Docker inspection and `observedScopesClear: false`. No runtime was migrated and
no image or evidence was deleted. Hosted pull/run success does not prove local
deployment retirement, and off-host/unregistered fleets remain unverified.

After restoring capacity and reliable Docker reads, run a fresh, read-only audit:

```bash
python3 scripts/inventory-mosquitto-retirement.py \
  --workspace /path/to/GitHub --out /task-owned/fresh-retirement.json
```

The audit enumerates Docker contexts, exact image/config references, broker
process names, Compose ownership/config provenance, native process names/common
ports and recorded source refs. It never stops or replaces containers itself.
Any unqualified deployed broker requires an ownership/configuration review,
replacement with the published digest, and new before/after health/TLS/readback
evidence before its retirement can be closed. Keep earlier failed/incomplete
snapshots; do not relabel them as successful verification.

## Boundaries

Immutable ARM64 broker **delivery is verified**. Local/remote deployment
retirement remains **OPEN**. Compiled broker/production security qualification and
broader Source/BACnet/LoRaWAN integration remain **OPEN** under CI #1092/#1066.
No production identity, private config or authority was invented. A production
operator must supply reviewed TLS1.3/mTLS configuration and private mounts/ACLs;
the mounted profile, persistence and operational recovery require their own
qualification. No production deployment, domain admission or certification is
asserted. V0.0.3/CI #1087 remains **CLOSED**; all changes are **release-v0.0.4**.
