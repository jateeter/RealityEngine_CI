# MQTT client/session ownership — CI #1280, V0.0.4

Implementation and offline tests are complete; **Linux/musl artifact build and
approved live qualification remain pending**. The accepted `b2c86f6` run and its
frozen packet/evidence are unchanged. This work does not close #1280 or reopen
V0.0.3. No new broker, PKI, certificate, credential or production deployment was
created/changed. Task-owned inventory, package-download and signature-check containers used the
cached image; they did not run a broker or install packages.

## Why the authentication gate is at CONNECT

The pinned Mosquitto2.1.4 source `d69b6b757d05857fc54fd3c12628f22cf4b1540d`
checks authentication before it disconnects a duplicate client ID in
`src/handle_connect.c`. Its `MOSQ_EVT_CONNECT` event is later and cannot prevent
takeover. `use_identity_as_username=true` also bypasses the BASIC_AUTH callback.
The generated configuration therefore uses `require_certificate=true`,
`use_identity_as_username=false` and the v5 authentication plugin. The client
sends a bounded MQTT username; the plugin independently derives the verified
TLS certificate CN and DER SHA-256 and requires an exact CN/username/leaf/clientID
grant. A self-asserted MQTT username never establishes identity.

Reference: [pinned broker source](https://github.com/eclipse-mosquitto/mosquitto/blob/d69b6b757d05857fc54fd3c12628f22cf4b1540d/src/handle_connect.c).
Public declarations and archive/header hashes are in
`plugins/mqtt-session-gate/build-inputs.json`; no upstream broker code is executed
by the native callback test.

## Grant and recovery behavior

Each principal has distinct primary and negative-control client IDs, explicitly
bound to CN/session/purpose. Negative-control grants allow a connection but have
**zero publish/subscribe data rights**; they cannot become another telemetry
writer. Primary rights still depend on the exact topic ACL.

The C gate locks a private per-deployment journal. ADMIT is fsynced before auth
success; a live duplicate cannot evict the owner. Clean disconnect is separately
recorded. Abrupt disconnect, crash residue and consumed grants do not regrant
permission. Restart keeps them blocked. A new owner-approved policy must name
an exact successor generation, exact predecessor and fresh operation ID; no
operation-ID reuse, generation skip or CN reassignment. Policies expire within
one day: data ACL checks fail after expiry/clock rollback and the broker tick
kicks remaining sessions. This is not a physical timing guarantee.

The policy file and persistent journal root are protected deployment inputs,
frozen by the new approval packet. Moving/erasing the journal or changing policy
requires accountable owner approval/migration. The gate is not tamper-proof
against a privileged operator who can replace the broker/config/state. A private
file/operation label does not create independent organizational authority. The
proposal CLI issues no authority and edits no journal, broker or PKI.

## Denials and teardown

The runner enables bounded debug/notice logging and stores the decoded raw PUBACK
body with its packet ID, topic and client ID. Success requires one exact matching
broker denial line. Missing, duplicate or wrong-topic/client/ID corroboration
fails closed. Distinct negative IDs plus four marker probes prove positive
session continuity without reconnecting primaries. Cross-principal CONNECT,
live duplicate and consumed-grant reuse must receive exact CONNACK135 plus broker
corroboration. The new fixture has not yet been run against the broker.

The shared Python client sends MQTT DISCONNECT and TLS close_notify on valid
normal/denied sessions; protocol/transport faults abort. A rejected CONNECT has
TLS-only teardown, with no invented MQTT session. Teardown returns evidence
rather than masking the original denial/failure. The runner fails clean-teardown
qualification if positive/publish-denial shutdown is uncertain. The optional CN
username leaves legacy CONNECT bytes unchanged when absent.

## Validation actually performed

[Offline report](offline-validation.json): **166 unit/regression tests PASS**,
including20 native C lifecycle/concurrency/journal tests. Separate adapter checks
with actual OpenSSL certificate parsing and mocked Mosquitto callbacks passed
under address/undefined-behavior sanitizers. API objects and a macOS ARM64 library
compile against the pinned official declarations. [Host build metadata](host-api-build.json)
is explicitly **not Linux broker qualification**. The runtime refuses macOS,
glibc and wrong-architecture plugin shapes and cannot reuse the old packet.
Signature/insecure-transport guards pass. Historical native/shared165-case and
other saved packets are checked for consistency, not rerun or promoted.

CI includes the new offline guards and exact-header adapter test. The header
fetcher downloads only checksum-verified public declarations and installs nothing.

### First hosted correction

Hosted run [53053866547](https://github.com/jateeter/RealityEngine_CI/actions/runs/53053866547)
failed before gate tests executed: GCC rejected a compact early-return line as
misleading indentation. The corrected guard uses explicit braces. A new regression
checks that null, zero-token and foreign-token retirements cannot release the live
owner. All **21 gate tests** and the adapter ASAN/UBSAN check pass locally.
[Correction record](hosted-correction-01.json) preserves this failed-run context;
[successor host build](host-api-build-correction-01.json) records the corrected
Darwin API artifact without replacing the previous build metadata. This is still
not a Linux broker test.

GitGuardian incidents 46003318 and 46003319 identify public upstream header
SHA-256 values in `build-inputs.json` (the password and connect declaration
headers). They are integrity checksums, not credentials. The checksum lock is
unchanged; the findings require reviewer adjudication, and no scanner suppression
or secret rotation has been performed.

## Build environment direction

The owner directed reuse of existing local-repository environments rather than
introducing another stack. The [recorded direction](build-environment-direction.json)
supersedes the standalone compiler-helper proposal below, which remains retained
as historical preparation and was never built. Keep Mosquitto in the existing
CI-owned `docker/energy-mosquitto` image and integrate a build-only compiler stage
there. This follows the existing multi-stage pattern in localAIStack; Alpine
is also already used by localAssetStorageStack. Match the pinned broker ABI and
keep compilers out of the runtime image. No new repository or running service is
needed. The owner subsequently requested implementation and qualification of that
existing image build. That work is completed within the image-only scope below;
it does not authorize an operational MQTT run.

## Integrated image build and loader qualification

The existing `docker/energy-mosquitto/Dockerfile` now has a build-only compiler
stage and a runtime stage. Both inherit the same previously qualified broker
digest `9ed886a5…72da6f`, preserving the runtime's BusyBox/SQLite fixes. Only the
plugin and build evidence enter the final image; runtime packages equal the base,
compiler commands are absent, and actual UID/GID remain **1883/1883**.

[Qualification](integrated-image-qualification.json) passes for the locally built
image `sha256:8a44b4202bf873903c48f2d195fedd29f434ca15aec9f3e6edbd60d2b8e87da5`,
built from `5af3dfa742471a70038216600d8e2b1edd8103b7`. The Linux ARM64/musl plugin
SHA-256 is `d09bcc183a7e9cc12d9879c94a5277cd6bffacd8acd930a8d26c0271a60a3a26`.
The actual Mosquitto 2.1.4 loader loads its symbols, then refuses missing private
policy with exit 11 **before opening a listener**. Default startup also still
refuses missing explicit configuration. Thirteen network-disabled, read-only
qualification containers exited and were removed; no host ports, certificates,
grants, production services or published image tags changed. This is component
build/loader qualification, **not session-wire or production qualification**.

[Fresh offline validation](integrated-offline-validation.json): **179 tests PASS**
across 14 suites. Earlier 166-test and Darwin build reports remain historical.
The [loader log](integrated-loader.log), [ELF details](integrated-elf.txt),
[source hashes](integrated-source-sha256.txt), runtime/builder inventories and
[raw build commitments](integrated-build-commitments.json) retain the evidence.
The first build attempted disabled repository lookups and received DNS warnings;
the successor explicitly uses `/dev/null` for package repositories and completes
without those attempts. Both builds and their logs remain retained.

Reproduce using a new task directory outside source repositories:

```bash
python3 scripts/prepare-mqtt-gate-build-inputs.py --output "$TASK_ROOT/inputs"
docker build --pull=false --network=none --platform linux/arm64 \
  --build-context "mqtt_gate_inputs=$TASK_ROOT/inputs" \
  --build-arg "CI_REVISION=$(git rev-parse HEAD)" \
  --iidfile "$TASK_ROOT/image-id.txt" -f docker/energy-mosquitto/Dockerfile .
python3 scripts/qualify-mqtt-gate-image.py \
  --image "$(cat "$TASK_ROOT/image-id.txt")" --out "$TASK_ROOT/qualification"
```

The preparation command downloads only public hash-locked inputs; optional
`--apk-cache` and `--headers-cache` consume previously downloaded verified files.
The build checks pinned manifest hashes, all package/header hashes and package
signatures, with network disabled. Dockerfile-specific context exclusions prevent
unrelated workspace state from entering the build. ARM64 scan/publication jobs
stage these same inputs and retain qualification artifacts. No separate stack,
helper image publication or additional repository is introduced.

Current gates: Claude's corrected-head non-author review, GitGuardian checksum
false-positive adjudication and hosted checks; then a separately reviewed frozen
packet and explicit owner approval for session-wire qualification. No new local
vulnerability rescan or GHCR publication is claimed by this image-only evidence.
Existing other Mosquitto work remains open; V0.0.3 stays closed.

[Hosted candidate evidence](hosted-candidate-validation.json) from run
[53057818094](https://github.com/jateeter/RealityEngine_CI/actions/runs/53057818094)
at `5af3dfa` separately passes the full package scan with zero reported findings,
30 existing MQTT TLS checks and 19 synthetic ChirpStack MQTT checks. The downloaded
scan report hash and exact image join were independently verified. Those checks
apply to the **hosted candidate**, not the different local image, and use the
existing fixtures without activating the session gate. They do not qualify its
new session ownership, denial corroboration or teardown behavior on the wire.

## Superseded standalone build proposal (not executed)

The broker is Linux ARM64/Alpine/musl; a macOS API library cannot load there.
[Build proposal](isolated-build-proposal.json) defines a new local compiler helper
image `ei-mqtt-session-gate-builder:1280-20261231`, based on the already-cached
qualified broker digest. Its context contains only28 downloaded APKs (89,178,508
compressed bytes) and SHA256SUMS. All28 signatures were verified using the cached
image's existing package trust; every filename/version/hash is frozen in
`plugins/mqtt-session-gate/builder-apks.lock.json`.

The helper's Dockerfile verifies all hashes and installs those exact files with
network disabled. It changes only a new local builder image/cache; it does not
replace an existing image/tag/service or change host tools, PKI or trust. The
build has **not** been executed. Workspace installation guidance requires direct
owner approval first. Additional disk budget is capped in the proposal at1GiB;
actual use must be measured, and no global prune is authorized.

After approval, compile with the locked headers in a network-disabled builder,
record the actual Linux/musl artifact hash/provenance, and prepare a new frozen
packet containing that binary, session policy/material hashes, current code,
expiry, operation IDs, journal root, exact scope and window. Obtain non-author
review and owner live approval before a broker run. The old accepted packet is
not permission to execute changed code. Retain existing negative-subscription
and lifecycle-signature-list limitations until separately qualified. Native PE,
BACnet actuation/readback, five-voter, radio and domain admission remain outside
this component qualification.
