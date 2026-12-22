# V0.0.4 historical Mosquitto finding reconciliation

This is a new, candidate-scoped disposition overlay. The original findings,
reports, failed attempts and DS-0002 closeout remain byte-for-byte unchanged.
Earlier statements that all other findings remained OPEN describe their original
disposition; this record changes only the findings verified below.

## Exact replacement and evidence

The replacement is image **ID**
`sha256:cae1fd5469edb7eba955f571d6237000a83d169f70d2f8f32a567b989b213001`,
linux/arm64. This is an image/config identity, not a pullable registry reference.
It is not the separately published `ei-energy` image, whose MQTT service remains
external. No replacement was rebuilt or silently substituted for this review.

Original successful [run 50693519407](https://github.com/jateeter/RealityEngine_CI/actions/runs/50693519407)
executed commit `ea0c55400ece71774d24b0ab816fefa0432a543f`. Its retained artifact
17393705334 has archive SHA-256
`14f1529756d4eed6c941d9fb1b2d87395678b37d5846337b821866fe814742a4`.
Selected original artifact bytes are now persisted in
[`mosquitto-reconciliation-evidence/`](mosquitto-reconciliation-evidence/manifest.json),
including the complete scanner report, image inspection, package inventory,
scanner log and both runtime summaries. They remain reproducible evidence after
hosted artifact expiration.

The raw report's SHA-256 exactly matches the previously committed DS-0002 record:
`9cf093f6b09d313dbd958cb8856c31014dcbf292adc74a623619da8c31961826`.
Scan target, report ImageID, image inspection and prior closeout all identify the
same image. Root filesystem layer identities also match. All **35** packages in
the raw scanner report match the independently captured runtime APK inventory.
The completed scan recorded zero package vulnerabilities on 20 December 2026;
this reconciliation is not a fresh vulnerability-database scan.

## Finding dispositions

The original scan contains 56 package/CVE findings (32 distinct CVEs); the early
patched scan contains 16 overlapping findings (six distinct CVEs). All **72
historical observations**, representing **56 distinct package/CVE pairs and 32
distinct CVEs**, meet the package-level remediation checks for this exact tested
replacement. Each is recorded as **CLOSED_REMEDIATED_IN_TESTED_REPLACEMENT** in the
[`per-finding ledger`](mosquitto-finding-dispositions.json).

| Packages | Replacement version | Historical fixed versions covered |
|---|---|---|
| busybox, busybox-binsh, ssl_client | 1.37.0-r35 | 1.37.0-r32 through r35 |
| gnutls | 3.8.14-r0 | 3.8.14-r0 |
| libcrypto3, libssl3 | 3.5.10-r0 | 3.5.9-r1/r2 and 3.5.10-r0 |
| sqlite-libs | 3.54.1-r1 | 3.54.1-r0/r1 |

Every ledger row retains the original report, row index, image identity, installed
version, CVE, severity and fixed version alongside the actual replacement version.
Closure requires matching evidence hashes, complete same-image scan coverage,
matching complete package inventories, a supported numeric version at or above
the reported fix, no remaining scanner detection for that package/CVE, and the
same-image MQTT28/ChirpStack17 passing runtime evidence. Missing packages,
unsupported version expressions, lower versions or surviving detections remain
OPEN; missing, changed or mismatched evidence prevents reconciliation altogether.
The version comparator is intentionally limited to these numeric version forms;
it is not a general implementation of Alpine version semantics.

## What remains OPEN

- Deployment inventory and retirement of older vulnerable image IDs are not
  verified. Those images retain their historical vulnerability findings; no
  fleet-wide or production remediation is asserted.
- The Dockerfile's live `apk upgrade` repository is not an immutable delivery pin.
  A rebuild produces a new candidate and requires its own inventory, scan and
  runtime qualification. No registry-pinned replacement broker is published by
  this reconciliation.
- The package scan does not qualify the manually compiled Mosquitto binary,
  establish current absence of vulnerabilities, or certify production security.
- Broader CI #1092/#1066 integration, production binding and domain acceptance
  remain open and separate. DS-0002 remains resolved within its existing scope.

There is no risk waiver, finding suppression or assumption of old-image
supersession. No command replay, Source activation, authority restoration, shared
runtime change or production deployment occurs. V0.0.3/CI #1087 remains CLOSED;
all new records and work belong to **release-v0.0.4**.

## Reproduce

```bash
python3 scripts/reconcile-mosquitto-findings.py
python3 scripts/tests/test-mosquitto-reconciliation.py
```

The default command checks the tracked ledger against frozen evidence without
modifying it. `--write` regenerates only the additive disposition ledger; neither
mode edits historical inputs. Dedicated hosted checks repeat verification and
negative tests without pulling images or installing system dependencies.
