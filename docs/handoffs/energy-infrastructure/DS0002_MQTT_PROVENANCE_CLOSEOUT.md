Current V0.0.4 disposition: [Mosquitto Dockerfile DS-0002 resolved for the new non-root candidate](MOSQUITTO_DS0002_CLOSEOUT.md). Default UID/GID1883, live TLS broker UID1001, scanner negative controls and fresh MQTT28/ChirpStack17 passed; repository Dockerfile scanning is now green. Other Mosquitto findings remain OPEN; historical evidence is unchanged and V0.0.3 remains closed. Earlier open-DS-0002 statements below are historical.

# V0.0.4 ChirpStack DS-0002 and MQTT provenance closeout

Both requested blockers are resolved at tested commit `dc61cce276345a97d05ef13ba7d45ba5971d60d0`. [Targeted scanner/provenance run](https://github.com/jateeter/RealityEngine_CI/actions/runs/50669953466), [native runtime run](https://github.com/jateeter/RealityEngine_CI/actions/runs/50669953279), and [fresh MQTT run](https://github.com/jateeter/RealityEngine_CI/actions/runs/50669953303) passed. The actual [shared Scripts Unit Tests gate](https://github.com/jateeter/RealityEngine_CI/actions/runs/50669953278) now passes. [Machine-readable evidence](ds0002-mqtt-provenance-review.json) preserves exact source/packet hashes, UID checks and fresh results.

## ChirpStack image

The image now declares `USER 65532:65532`. A real default-user probe reported effective UID65532; normal qualification services ran as UID1001 with capability drops, read-only filesystem and owner-private fixture mounts. No private key/config permission was weakened. Deployments must provision their own config/PKI for the selected service UID.

Pinned Trivy reported **zero HIGH/CRITICAL misconfigurations** for the current ChirpStack Dockerfile. The retained root negative control produced DS-0002, demonstrating that the check was active rather than ignored. Same-image regressions passed: native37, storage56, outbox47, governance60 and publication69. The three added UID checks are shared setup checks; these overlapping suites are not new domain acceptance cases.

## Historical MQTT provenance

The original 27-check MQTT and 16-check ChirpStack-profile packets are **byte-identical** to their pre-fix versions. Their source digests, results, failed attempts and qualification limits were not rewritten. Exact matching source bytes were recovered from Git, checked against the original packet SHA-256 and Git blob identity, and retained as non-executable `.py.txt` archives under `executed-sources/`.

The sidecar [source bindings](executed-source-provenance.json) pins packet bytes, every recorded runner/base harness and its archive. Its Git revision identifies a matching source blob; it does not invent the original run's Git HEAD. The verifier reads archives as data and never imports them. Active runner changes or removal do not invalidate retained historical execution; archive/packet/binding tampering still refuses. All nine tests passed. Historical verification explicitly does not infer current equivalence, rerun, production security or admission.

Current compatibility was verified separately: fresh MQTT27 and ChirpStack-profile16 tests passed using the current runners and a newly identified task-owned image. These results have their own current source/image hashes; they do not replace the historical packets.

## Remaining findings and release boundary

The repository-wide scanner remains **failed on Mosquitto's unchanged Dockerfile DS-0002 HIGH** (`USER root`). It reports zero ChirpStack Dockerfile findings. No ignore entry or scanner waiver was added. The newest package scan reported zero vulnerabilities for its particular fresh candidate; this does not authorize closing retained findings against earlier images or the current Mosquitto Dockerfile finding. **All Mosquitto finding dispositions remain OPEN** as instructed; earlier reports remain preserved.

This resolves only the two requested blockers, not the complete PR/release/domain gate. Production identity/endpoint bindings remain disabled, normal review is still required, and PR #1094 remains a draft. V0.0.3/CI #1087 remains **CLOSED**; all new implementation, evidence and remaining work stay V0.0.4.
