# V0.0.4 BusyBox active-path correction

The earlier replacement already had BusyBox family 1.37.0-r35 and its historical
findings were reconciled in PR #1147. The active-path gap was different: the build
did not enforce a fixed-version floor, and a standalone MQTT fixture could fall
back to the original vulnerable upstream image.

The Mosquitto Dockerfile now requires `busybox`, `busybox-binsh` and `ssl_client`
at **1.37.0-r35 or newer**. Using minimum constraints preserves newer repository
security updates rather than downgrading them to an older exact package pin.
The live APK repository still means each build is a new candidate; immutable
broker delivery remains a separate open task.

The MQTT fixture now requires explicit content-addressed `ENERGY_MQTT_IMAGE`.
It captures the installed APK inventory and verifies all three packages meet the
floor before creating PKI, starting a broker or sending traffic. Missing, old,
duplicated or unsupported versions fail closed. The new successful result is
`BUSYBOX_FIXED_PACKAGE_FLOOR`, with the actual three installed versions.
The synthetic ChirpStack fixture inherits the same guard.

The image-scan lane runs the guard tests, builds an exact candidate, scans that
candidate and refuses any BusyBox-family scanner finding before live MQTT tests.
It then runs MQTT/TLS and synthetic ChirpStack regressions using that exact image.
This raises current component counts by one; historical MQTT28/ChirpStack17 and
older packets remain unchanged and retain their original executed-source hashes.

Eight fixture guard tests cover fixed/newer versions, old/missing/duplicate/
unsupported packages, absent explicit image selection, refusal before PKI/broker
startup, fresh-evidence protection and foreign-resource cleanup refusal. Existing
historical provenance and finding reconciliation remain independently verified.

The floor addresses the recorded BusyBox CVEs, not unknown future vulnerabilities.
The scan is still package coverage, not qualification of the manually compiled
Mosquitto binary. The scanner's original-image default remains an audit target,
not an operating broker fallback. No shared service, private installation trust,
production image or live deployment is replaced by this change.

Old-image retirement/deployment inventory, immutable broker publication, binary/
production security qualification and broader Mosquitto integration remain OPEN.
V0.0.3/CI #1087 remains CLOSED. All work remains **release-v0.0.4**.

## Observed qualification

[Hosted ARM64 run 51217567132](https://github.com/jateeter/RealityEngine_CI/actions/runs/51217567132)
passed at source `f4a679a18dcd07524bef695dc0367e3b1db5fa48`. Exact candidate image ID
`sha256:6dc89c0e15f32b976f4786ae00175c58b5b52d85fccee974cb73b68528e6a803`
contained all three BusyBox-family packages at 1.37.0-r35. The completed
exact-candidate scan reported zero package vulnerabilities. Actual MQTT **29/29**
and synthetic ChirpStack **18/18** checks passed on that same image, including
`BUSYBOX_FIXED_PACKAGE_FLOOR` and non-root identity.

The [qualification record](busybox-active-path-qualification.json) retains exact
source/image/scanner/report identities, observed versions, test counts and hashes
of original evidence. Raw downloaded logs/reports remain in
`.ei-task-runs/mosquitto-busybox-evidence`. This does not change the earlier
reconciliation candidate or assert old-image retirement/production rollout.
