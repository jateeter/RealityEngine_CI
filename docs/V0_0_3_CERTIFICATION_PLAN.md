# v0.0.3 blocker fixes and coordinated certification

The owner requires preserving the active universe and confirming the run window
directly before either lane starts. No certification launch is authorized by
this document. Run preparation and component verification use isolated worktrees.

## Completed and prepared

- CI #1144 merged as `24baf19`; CI #1145 merged as `e0bddf2`. Both verified
  reports are now on main; #1145's common report index conflict was resolved.
- Manager #472 preserves ASK using the disposition/rule binding already signed
  by all five engines. Build and all 157 backend tests pass. Six of eight new
  cases fail on the preceding code. Pending merge/certification, this fixes
  the ASK-to-DENY implementation gap without changing the signed engine payload.
- The release Compose file forwards `RE_ACS_VOTE_ORCHESTRATOR`, default `off`.
  Set it to `on` in the operator environment for both certification commands.
  The configuration test renders and checks both modes.
- Generated lifecycle trust accepts a matching five-signature entry vote and
  rejects an invalid signature. Lifecycle fixture keys and per-instance engine
  keys serve distinct paths and are preserved; no keys are rotated or unified.
  These are bounded configuration/policy tests, not a live release vote.
- The existing local-lane `acs-a2a` stage now also verifies actual engine votes.
  Every golden example has the same vote ID/context across voters, is evaluated
  against the deployment's policy and UUID-to-key map, and must reproduce the
  exact signed response. All three decisions (allow, deny, ask) must be covered.
  The receipt records signatures and committing counters, never signing keys.
  `step` and `commit` must be unchanged; Lamport reads may advance themselves.
  A vote failure fails the stage even if K2 surfaces pass. Hosted surface-only
  tests remain available and do not claim local certification.

Component checks: 231 release-init assertions, 143 release-manifest assertions,
six vote-receipt tests, existing A2A conformance/aggregation tests, and shell
lint pass. These checks do not close the release acceptance gates.

## Before asking the owner to start

1. Merge and verify the Manager and CI blocker fixes. Record current main SHAs
   across every participating repository. Avoid sibling merges between lanes:
   both run manifests must pin the same tested sources, or repeat certification.
2. Re-inventory the live instance registry, processes and Docker projects. An
   absent registry/process is not authorization to start. Confirm with the owner
   that no other operator will start a universe during the window. Do not stop
   a foreign service or use `RE_CONTAINERIZED_STOP_NATIVE=true` to take it over.
3. Recheck free disk, Docker health, model availability and published ports.
   The last inventory showed about 30 GiB free; that may change. Do not prune
   ambiguous images, volumes or retained run/K-line history to make room.
4. Confirm the iPhone is connected, unlocked and ready for the configured
   HealthKit/PIM device checks. HealthKit is required by the release manifest;
   an old or standalone device receipt cannot make a failed whole run green.
5. Agree with the owner on the runtime transition and restoration. Archive
   before any teardown. Only stop the certification's own native universe when
   moving to the release install; preserve all foreign services and retained
   data. Use unique run IDs and keep all failed attempts.

## Commands after owner confirmation

Run from the canonical CI checkout after the prerequisite merges. Both commands
create run-local cold-start worktrees and build from origin/main. Export the
existing secrets home; do not print its contents or bypass provenance gates.

```bash
export RE_FREE_PORTS=true
export RE_TLS=on
export RE_ACS_VOTE_ORCHESTRATOR=on
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
native_id="v003-native-$stamp"
release_id="v003-release-$stamp"

caffeinate -dims /opt/homebrew/bin/bash scripts/regression-test.sh \
  --execute --profile local --no-openclaw \
  --engines cpp:1,lsp:1,scala:1,rust:1,go:1 \
  --run-id "$native_id" --keep-runs 0

# After verifying the native result and the agreed transition to the release
# install. Never run this concurrently with the native/foreign universe.
caffeinate -dims /opt/homebrew/bin/bash scripts/regression-test.sh \
  --execute --profile local-containerized --no-openclaw \
  --engines cpp:1,lsp:1,scala:1,rust:1,go:1 \
  --run-id "$release_id" --keep-runs 0
```

`RE_FREE_PORTS=true` is set for the workflow; release-published ports continue
to follow the release contract. Do not silently remap Go's reserved release
ports. No stage omission other than the documented OpenClaw sunset is implied.
Follow the current TypeScript PE disposition and configured follower lane;
TypeScript is never promoted to a voter.

## Required outcome and remaining blockers

- Both run manifests must finish `completed` at matching source pins. Separate
  recovery passes do not erase a failed run. Record the compatible agent
  service, MCP, signed engine votes, frame starter, lifecycle asset chain,
  transport, PIM and device results in the canonical receipts.
- Verify the deployed Manager's orchestrator is on and receives real calls;
  direct signed-vote probes alone do not prove MCP-to-Guardian integration.
- Retain the rendered release trust/mount configuration and runtime receipts.
  The prior missing-key and frame-refusal failures predate the merged fixes.
- Use the current canonical transport exceptions; do not manufacture fresh
  owner approvals or change inventory flags to turn a failed link green.
- Check the release manifest with the native and release directories and
  `<release-run>/reports/images.json`. It must refuse missing required stages,
  images without valid digests/provenance, incompatible source pins and any
  unresolved configured follower verdict. Document OpenClaw's omission.
- #928 and #668 remain evidence/closure obligations. #847 also requires the
  installer cut. #839/#842 contain historical wording; reconcile them against
  the current five-voter contract and actual configured follower receipts.
- Only after successful certification and candidate publication update the five
  certified pins at the top of `install.sh` (tag, installer commit/hash and
  image-file commit/hash). They still describe v0.0.2 deliberately; do not invent
  v0.0.3 digests or point users at an unpublished candidate.

Dynamic domain loading, relocation and context simulation remain v0.0.4 work.
