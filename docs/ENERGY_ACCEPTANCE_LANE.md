# Bounded Energy Infrastructure acceptance entrypoint

CI owns orchestration; Machines owns the versioned domain models, profiles, oracles and low-level fixture runners. `scripts/energy-acceptance.py` executes package integrity, current completion diagnostics, the bounded dated advisory gate and actual simulated accounting/provider integration in order. It retains every stdout/stderr and source hash in a new private external directory. It does not start/reset a shared universe, Docker service, device, installation, volume or trust store.

```bash
python3 scripts/energy-acceptance.py --test-only \
  --workspace /Users/johnt/workspace/GitHub \
  --output /tmp/energy-acceptance-new-run
```

The output path must not exist or resolve into a source checkout. The required Machines implementation is main after source integration PR #413 (including the former #412 stack); the fixture cleanup is #414. CI's own isolated PKI/profile and the explicitly selected workspace's localAI TLS code are passed to the domain helper. No sibling is cloned or installed automatically.

Exit 1 means a failed integrity/execution stage, changed captured source, forged/missing case coverage or executed case failure. Exit 2 means the bounded execution is incomplete and requires remaining cases, security/profile review and authentic independent admission. This entrypoint deliberately cannot return a domain admission pass. The original 43 required cases remain in scope, including blocked cases. Stage package PASS and pending-review software results must not be read as release approval.

The accounting/provider stage runs actual Node simulated hardware/accounting and pinned-mTLS Python endpoints; independent Python checks verify expected quantities. At this stage it supports candidate AC26, AC27, AC28, AC29 and AC33. The directed AC28 model is explicitly no-storage/no-loss, not a transient solver or full regional inventory. Unsupported scenarios remain blocked rather than replaced by component tests. Legacy failed evidence remains outside new run directories and is never overwritten.

Native three-voter supporting evidence is separately published in the Machines execution index: 102 classifier and 26 validity cases, plus authenticated worker negatives. This entrypoint does not claim a newly deployed quorum, follower parity or full corpus regression from those historical supporting receipts. Admission, full-conduit commissioning and independent approval remain separate obligations.

Known gates: dated OpenSSL matches and pending Node disclosure (Machines #406); release OpenPGP verification; full dependency review; actual factor-provider transport-negative/inventory commissioning; complete simulated hardware/profile coverage; remaining integrated cases; independent engineering/security/admission review. An advisory exit 2 is preserved as QUALIFICATION_BLOCKED, not suppressed or retried. The loopback test workload is not physical certification.

## Measured first execution

At CI source `ccc595eba0fac0eda208fe1dea01bd67c73ffd17` with Machines source `eba6fe68a9db7a11efb4c369719d3e66dc2c9381`, package/completion stages and actual accounting execution passed; advisory returned QUALIFICATION_BLOCKED. Candidate counts were 5 pending-review passes, no failures and 38 blocked. The wrapper returned expected exit 2 (incomplete), not release approval. Raw evidence remains at `/tmp/ei-ci-acceptance.DaxrLC/run/report.json`, SHA256 `00b0a9846380aede10b8c6c06c05dfca1ac85b446973c90cdf0f32cce4345b9a`. Two focused orchestration boundary tests passed. No active universe, shared service or installation changed.

## Factor-provider gate and coordinator correction

The lane now checks transport inventory and BOM with an explicit sibling workspace before live factor-provider negatives and accounting. Inventory covers 65 links/40 components with no unresolved BOM entries; existing accepted deficiencies and 11 unpinned images remain unchanged in scope. The provider passed nine negative transport/identity probes and a fresh approved-client read after the refusals. These are isolated conduit measurements, not all-conduit AC40 or vulnerability clearance.

An initial expanded-lane execution failed before accounting due to an accidental tuple script key. Its raw stdout/stderr and stage files remain retained at `/tmp/ei-ci-factor-acceptance.zJRGWx`. The source was corrected; four coordinator tests now include the full subprocess stage sequence with explicit fixture helpers and transport-failure gating. Fixture counts are never acceptance evidence.

A separate corrected actual run at CI source `65b4e707d572bd606e7c36e626f91aae62d4499c` returned expected exit 2: package, completion, inventory, BOM, factor transport and accounting passed; the advisory stage remained QUALIFICATION_BLOCKED. Accounting retained five candidate passes, no failures and 38 blocked cases. Its raw report is `/tmp/ei-ci-factor-corrected.6kzQab/run/report.json`, SHA256 `2910845c1b51efc91e2effa0821e62ce6a8fcc710c24357fc4087145a644366a`. No failed evidence was erased or silently retried. Receipt checks also require the explicit candidate kind, source/manifest commitments and unmodified admission baseline.

## Combined source verification

The clean CI integration branch starts at freshly fetched main and has the same runtime tree as the reviewed source stack before subsequent map/test documentation changes. Coordinator tests: 4 passed. Transport inventory tests: 36 passed. Transport probe tests: 13 passed outside the restricted socket sandbox. BOM tests: 4 passed with the explicit sibling workspace. The earlier restricted-context probe run could not bind loopback sockets (3 passed/10 failed); its log is retained at `/tmp/ei-ci-combined-probe-tests.log`, and the separately authorized network-capable run is `/tmp/ei-ci-combined-probe-tests-unsandboxed.log`. No protocol constraint was relaxed.

A fresh clean-integration run at CI source `13c9730bf8a75a94ddb5876cba7607171b8fbce2` against Machines main `d8d9e094370df8afde3631671975f9127c4278b5` again passed package/completion/inventory/BOM/provider-transport/accounting stages and preserved advisory blocking. Its report is `/tmp/ei-main-source-acceptance.gKOL0W/run/report.json`, SHA256 `6b7d14a881e777d4e3e7de1c5235a6ffb6d95004cc46058c807b462e76bf3691`. Counts remain 5 pending-review passes, no failures and 38 blocked; expected lane exit 2.

The lifecycle supporting stage requires Machines PR #418 or its merged successor. It runs the local lifecycle/delayed-PCC/durable-relay composition, validates all eight distinct scenario identities and successful boolean checks, binds retained trace bytes to their hashes, and verifies the exact source/profile hashes against the selected workspace. It cannot add those scenarios to the 43 full acceptance cases: its separate `supportingLifecycle` summary always records zero full cases and no admission authority. Missing, changed or authority-inflating evidence fails the lane. The accounting stage remains independently executable after a supporting lifecycle failure so its evidence is still retained.

Actual lifecycle-enabled run: CI source `f6771cf64c6211333c054edd129eaf8dc52f9c64`, Machines source `22e18ddc623ed67f9a36d2d91e9d699fbb6aae8c`; all functional stages passed, eight supporting lifecycle scenarios passed, advisory qualification stayed blocked, and accounting retained five candidate passes / zero failures / 38 blocked. Expected exit was 2. Raw report: `/tmp/ei-ci-lifecycle-acceptance.Rq1GDm/run/report.json`, SHA256 `873af9d9044222fda9799c88fcdcee1d46cbbdcf075d004423f621b11dd6c56e`. No admission or full lifecycle-case claim.

The first hosted #966 workflow failed its cross-repository plaintext-transport guard on the catalog builder's bare legacy-scheme literals. The original failed job/log remains retained. Machines #419 corrected source-declared catalog identity handling without changing that guard or its baseline. A separate actual lane execution against Machines `3f4381998ed45fe64ad1aec2e424fb0f62bcc76c` and CI `15c3e6f13a65f2c98847ca1df3dc2683ee9d671e` again passed every functional stage, retained eight supporting lifecycle scenarios and five candidate passes / zero failures / 38 blocked, and returned expected incomplete exit 2 with advisory qualification blocked. Raw report `/tmp/ei-ci-lifecycle-corrected.oXFF7L/run/report.json`, SHA256 `0e93e5c92f1eb29c846c482157c8f2d3aeb7d0a1d5f5de9fa4b34c39ee685235`. The corrected workspace transport scan reports no new occurrences.
