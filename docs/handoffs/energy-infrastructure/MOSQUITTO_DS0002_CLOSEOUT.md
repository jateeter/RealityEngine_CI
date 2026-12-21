# V0.0.4 Mosquitto Dockerfile DS-0002 closeout

The Mosquitto Dockerfile DS-0002 finding is resolved for the new candidate at tested commit `ea0c55400ece71774d24b0ab816fefa0432a543f`. [Targeted scanner/provenance](https://github.com/jateeter/RealityEngine_CI/actions/runs/50693519652) and [default identity/current MQTT qualification](https://github.com/jateeter/RealityEngine_CI/actions/runs/50693519407) passed. The actual [repository Dockerfile Lint & Scan job and shared Scripts Unit Tests](https://github.com/jateeter/RealityEngine_CI/actions/runs/50693519375) also pass. [Machine-readable evidence](mosquitto-ds0002-resolution.json) preserves source/image hashes and all current component results.

## Change and measured verification

The image retains root only during package installation and ends with **USER mosquitto:mosquitto**. An actual default-user probe reported **UID/GID1883**, user mosquitto. The live isolated TLS broker's `/proc/1/status` reported **UID1001**, matching its assigned fixture user; private config/key permissions were not weakened. Operators must provision production mounts for the chosen service UID. No production endpoint or private installation trust was changed.

Pinned Trivy reported zero HIGH/CRITICAL misconfigurations for both current energy Dockerfiles. The previous Mosquitto Dockerfile, preserved byte-for-byte as non-executable data under `container-historical-sources/`, still triggers DS-0002 in the negative control. The original ChirpStack root negative control also triggers. No ignore rule, waiver or scanner suppression was added.

Fresh current MQTT **28** and synthetic ChirpStack-profile **17** checks passed. Each now includes the broker process UID check; the earlier 27/16 historical results retain their original counts and bytes. Successful authenticated TLS/ACL/retained/duplicate/expiry/refusal tests remain component proof, not physical-radio, native Source ingress or domain acceptance.

The same-source [native regression run](https://github.com/jateeter/RealityEngine_CI/actions/runs/50693519370) also passed: native37, storage56, outbox47, governance60 and publication69. These overlapping component suites do not add domain acceptance cases.

## Historical preservation and remaining findings

`mosquitto-patched-review.json`, `mosquitto-hosted-scan-findings.json`, both original MQTT/ChirpStack evidence packets and their source archives are unchanged. The prior Dockerfile has a matching commit reference and exact digest. Old observations remain facts about their original candidates; none were edited to appear newly scanned or passed.

**Only the current Dockerfile DS-0002 disposition is resolved. All other Mosquitto findings remain OPEN and unchanged.** The new candidate's package scan reported zero vulnerabilities for its exact image/database snapshot, which does not authorize closure of prior-image findings, risk acceptance or production security certification.

Production bindings and the normal review/admission process remain separate; PR #1094 is not automatically merged. V0.0.3/CI #1087 remains **CLOSED**. All new changes, evidence and remaining work stay **V0.0.4**.
