# ei-energy V0.0.4 component publication

Published component tag: `ghcr.io/jateeter/ei-energy:v0.0.4` (linux/arm64).

Pinned registry reference:
`ghcr.io/jateeter/ei-energy@sha256:930b549b9a464459436f05d80473beea453e7dcf75535b1676bf0716a52b0ea3`.
The version tag resolves to that same index digest; use the digest for pinning.

Source: [PR #1146](https://github.com/jateeter/RealityEngine_CI/pull/1146), V0.0.4.
Build source `8cee966625c551c6a26e544fef36eba4d661062b`.
Successful qualification run: [50938509428](https://github.com/jateeter/RealityEngine_CI/actions/runs/50938509428).
The [image guide](../../../docker/ei-energy/README.md) defines the boundary,
commands, dependencies and source/export policy.

## Publication and registry qualification

The build-stage restricted container passed 17 tests, zero failures/errors/skips.
A fresh ARM64 runner then pulled the actual registry digest and independently
reran the same 17 tests with zero failures/errors/skips. Only then did the workflow
assign `v0.0.4`, pull that version tag, and verify its package manifest matched the
tested digest. Both jobs succeeded. Registry inspection confirmed actual SPDX and
SLSA v1 provenance attestations. Anonymous manifest access independently returned
the exact pinned digest; package visibility is public at this verification.

The default/effective test identity is UID/GID 65532. Tests ran without external
network access, with a read-only root filesystem, dropped capabilities,
no-new-privileges, bounded memory/CPU/processes and task-private temporary state.
These results qualify packaging and the stated nominal local workflows; they do
not extend the prior native API/database/broker qualification boundaries.

The first additional local Docker Desktop run pulled the exact digest and ran all
17 tests in 282.102 seconds. Sixteen passed; the post-commit crash subcase failed
because the review/proposal freshness gate refused commitment. The captured
exception was `Review capture or proposal expired before commit`, not an
unexpected successful mutation. This local run is retained as failed. The hosted
runs took 99.304 and 100.134 seconds respectively. A fresh local four-CPU run passed all 17 tests in 87.093 seconds, with zero
failures/errors/skips. Neither the 30-second review-capture rule nor the published
image changed. This is an observed resource-profile result, not a general timing
guarantee. Both task-owned local containers exited and were automatically removed.
The original failed local evidence remains preserved.

The portable [publication record](ei-energy-v004-publication.json) retains package
pins, all four test summaries, attestation types, anonymous access verification
and SHA-256 hashes of the raw evidence. Complete build/test logs and manifests
remain in the linked workflow artifacts and the task-owned local evidence folder.

This publishes a single component, not a complete V0.0.4 suite release. The
packaging source PR follows the normal separate review process. The existing
`re-*` release catalog and V0.0.3 release bookkeeping are unchanged.

## Historical build results

- Run [50934876395](https://github.com/jateeter/RealityEngine_CI/actions/runs/50934876395)
  was canceled before publication after the PR's Node pin check rejected a literal
  workflow version. The workflow now reads the repository's `.nvmrc`.
- Run [50935762881](https://github.com/jateeter/RealityEngine_CI/actions/runs/50935762881)
  was canceled before publication to match the existing named setup-node step
  contract. The complete local Node contract then passed 11 checks.
- Run [50936007081](https://github.com/jateeter/RealityEngine_CI/actions/runs/50936007081)
  built the image but failed the pre-publication execution gate: Node could not
  load `libatomic.so.1`. No candidate or version tag was pushed by that run. The
  corrected bundle includes the library, package version, SHA-256 and license.
- Five local promotion tests passed: identical-digest idempotence, refusal to
  overwrite another digest, creation only after a manifest 404, refusal on
  missing/invalid digests, and refusal on 401/403/429/500/503. These use isolated
  synthetic registry responses; actual GHCR behavior is qualified separately.

## Continuing boundaries

V0.0.3/CI #1087 remains CLOSED. CI #1092 and #1066 remain OPEN in V0.0.4.
Other Mosquitto findings remain OPEN. Historical qualification packets are
unchanged. The image does not deploy production identities, grant domain
admission, qualify physical equipment or establish independent certification.
PostgreSQL, Redis and MQTT are external dependencies. Nominal image tests use
synthetic review/Source histories and fresh TEST_ONLY credentials; they do not
assert full MQTT/LoRaWAN radio or production connector qualification.
