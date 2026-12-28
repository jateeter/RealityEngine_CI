# V0.0.3 RC2: clean-Mac deployment corrections

This candidate addresses RealityEngine_CI #1206, #1207 and #1208, reported by
Antigravity's clean-Mac deployment on 2026-12-28. The published V0.0.3 and RC1
assets, source tags, image tags, image digests and certification receipts stay
unchanged. RC2 is a new candidate, not permission to replace the published GA.

## Corrections

- #1206: persist the requested engine specification separately from the effective
  target specification and the temporarily dropped instances. Restore requested
  instances when the target supports them again; explicit `--engines` replaces
  the request. Preserve instance UUIDs, clocks and volumes. Warn if a five-voter
  release is configured without a voter. Previously lost intent cannot be
  inferred: an old four-engine configuration receives the explicit recovery
  command rather than silently acquiring a new operator-selected specification.
- #1207: resolve a supplied catalog from the caller's directory, copy it into the
  install, save its absolute owned path, quote saved shell values, and handle
  repeated `up` without copying a file onto itself. Resolve legacy relative
  saved paths from the install directory.
- #1208: explicitly stop/remove the profile-disabled browser when configuring
  OpenClaw off; include every Compose profile in `down` and `uninstall`. Refuse
  a successful-uninstall claim when teardown fails. Non-purge teardown preserves
  configuration and volumes. Cleanup remains scoped to this Compose project.
- Rollback UI: advertise LangChain only when the target actually supplies it;
  refuse an unavailable required legacy gateway instead of calling it optional.
- Candidate builds can write only their new candidate image tags, leaving
  pre-existing source-SHA aliases untouched (`--candidate-only-tags`).

## Frozen source boundary

The RC2 release branch is a backport onto certified CI commit
`b0a18d8d59439008a16c247ba9a4da5200f7dd36`, containing only these deployment
corrections, regressions, candidate-build protection and this plan. The other
13 repositories remain pinned to `releases/release-v0.0.3.json`. All workflow
inputs name exact commits; an omitted component pin is not acceptable. The
main-branch PR carries the same fix without moving the shared checkout.
V0.0.4 energy/Mosquitto work is excluded from the RC2 source branch.

## Verification and remaining gates

Local checks exercise actual CLI parsing, configuration and command dispatch,
with host/Docker doubles: rollback/upgrade restoration, an explicit reduced
spec, catalog persistence across working directories (including spaces), legacy
relative configuration, inactive-profile teardown, failure reporting, and
candidate-tag isolation. Hosted script tests run the same regression file.

A separate live Compose test uses an already-cached immutable image and a unique
project, no host ports, no model downloads or host updates. It checks the actual
configure/up browser retirement, down, and uninstall with an inactive profile,
and verifies that no test containers or networks remain. This is a synthetic
Compose lifecycle test, not a clean-Mac application certification.

Commands:

```bash
python3 scripts/tests/test-release-clean-mac.py
python3 scripts/tests/test-release-clean-mac-compose.py --image <cached-image-ID-or-digest>
/bin/bash scripts/tests/test-host-preflight.sh
/bin/bash scripts/tests/test-free-ports.sh
/bin/bash scripts/tests/test-install-sh.sh
```

RC2 completion requires:

1. Non-author review and hosted checks for the fix; preserve failed attempts.
2. Build the 18-image `release-v0.0.3-rc2` catalog with frozen pins, SBOM and
   provenance and candidate-only tags. Preserve the resulting digest file.
3. Commit the exact image catalog; prepare a candidate-specific installer with
   its own installer/catalog commits and SHA-256 values. Do not change the GA
   bootstrap's default or falsify a digest before the build exists.
4. Coordinate the native and containerized certification window with the owner.
   Run the candidate images using `--images` and `RE_FREE_PORTS=true`; compare
   lanes at the same source pins. Historical RC1 receipts are baseline evidence,
   not certification of changed RC2 code.
5. Repeat clean-Mac install, rollback to V0.0.2 with its required gateway,
   upgrade to RC2, `up` from another directory, then non-purge uninstall. Verify
   five voters, stable instance UUIDs/data, no inactive browser and no surviving
   project containers/networks. Record exact catalog/CLI hashes and observations.
6. Generate an eligible manifest from genuine new evidence, record omissions
   explicitly, and prepare the RC2 prerelease assets/checksums. Do not publish a
   certified claim while these gates remain pending. Replacing GA V0.0.3 remains
   a separate release/version decision because its immutable tags already exist.

No new live certification or clean-Mac installation is started by this plan.
The remaining energy-infrastructure/Mosquitto backlog stays in V0.0.4.
