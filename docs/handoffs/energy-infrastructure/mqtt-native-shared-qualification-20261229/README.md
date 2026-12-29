# Secure MQTT to native shared PEs — 29 December 2026

The fresh bounded synthetic run joins MQTT5/mTLS publishing and subscription to
the durable receiver, pinned HTTPS native Source API, PE push and actual
committed RE input/output across the five exact merged engine heads in
[pins.json](pins.json). The compiled engines' legacy MQTT clients are disabled;
this qualifies the secure Source-adapter path. It is not all-point behavior or
production deployment qualification.

## Observed result

- **166 native checks PASS**, with 33 required cases per voter plus completion.
- **20 wire guards PASS**: committed payload/readback join and duplicate,
  retained and foreign-owner refusal on every voter.
- **22 broker checks PASS**, including actual MQTT authorization outcomes,
  permitted TLS suites/groups, refused TLS1.2/AES128/P521, hostname/client
  identity/revocation controls, package floors, non-root UID and owned cleanup.
- **25 numerical measures agree 5-of-5**, with declared output oracles retained.
- **50 broker deliveries**, including intentional refusals/interrupted writes;
  **20 committed native readbacks** match the actual subscribed payload digests.
- All native children, owned broker/client containers and the network stopped.
  All **372 indexed files** across the four older qualification packets remain
  unchanged.

[Wire summary](fresh-run/wire-summary.json), [native summary](fresh-run/summary.json),
[committed receipts](fresh-run/wire-receipts.json), [broker observations](fresh-run/broker/summary.json)
and [hash index](evidence.json) retain the actual observations. The selected
positive telemetry is the synthetic PCC net-import Source; foreign native
live/cached/cursor Sources provide preservation controls. No message is retimed
to force acceptance and there is no direct-delivery fallback or automatic retry.

The broker image is the exact existing qualified GHCR digest. No new image was
built or substituted and no fresh CVE scan is claimed. [Index](broker-index.json)
and [ARM64 manifest](broker-platform.json) demonstrate its relationship to the
historical config ID: Docker's containerd store exposes the index as its image
ID, while the classic store exposes the config ID. Both exact representations
are tested; repository digest, platform and source revision must still match.

## Preserved failures and supporting checks

[Four earlier attempts](retained-failures/index.json) retain their actual source
snapshots, failures and available summaries. They cover a missing private TLS
profile parent, the Docker image-ID representation, unavailable published ports
on an internal network, and a hostname diagnostic printed on stdout. None is
counted as a successful native/wire qualification. Broker probes now remain
entirely inside the owned internal network, without a host-published broker port
or an additional probe image.

All five engines were freshly built using existing toolchains/caches under CI
control. [Build commands and log hashes](build-results.json) retain the two
independent Scala assemblies and source pins; Rust and sbt resolution was offline.
Eight new wire guards, eleven receiver and three existing matrix/oracle tests
pass. Eleven MQTT fixture and 36 transport-inventory tests also pass; the release
transport gate passes without new waivers. This is not every repository's full
unit suite or a complete release regression.

## Reproduce and verify

The [wire guide](../SECURE_MQTT_NATIVE_SHARED.md) gives the opt-in command and
limits. Use a new private output directory, the pinned clean native builds,
RE_FREE_PORTS=true, the recorded JDK and the already approved cached broker
digest. The normal source/artifact provenance gate remains enabled. Executed
source snapshots are non-executable evidence, not a second maintained toolchain.

From a full CI checkout:

    python3 docs/handoffs/energy-infrastructure/mqtt-native-shared-qualification-20261229/verify.py

This checks byte integrity, complete voter/case matrices, receipt joins, the
image index/platform/config chain, cleanup observations and historical hashes.
Integrity is not independent certification. Private CA/key material, raw SQLite
stores, binaries and unrestricted process/build logs remain outside Git.

## Continuing boundaries

V0.0.3 remains CLOSED; all new work is V0.0.4. Remaining
[Mosquitto work](../MOSQUITTO_REMAINING_V004.md) stays OPEN: supervised production
collection and identities, principal/region authorization, arbitrary remapping,
remote clocks, host/storage-loss recovery, compiled-binary advisory maintenance,
off-host retirement, complete BACnet/LoRaWAN behavior and final acceptance.
The broker's persistence is disabled in this transport fixture; PUBACK is not a
durable-operation receipt. No physical-radio, carbon-intensity, full-corpus,
independent certification or domain-admission claim is made. Review of this new
evidence and code remains pending.
