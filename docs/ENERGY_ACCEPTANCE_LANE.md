# Bounded Energy Infrastructure acceptance entrypoint

CI owns orchestration; Machines owns the versioned domain models, profiles, oracles and low-level fixture runners. `scripts/energy-acceptance.py` executes package integrity, current completion diagnostics, the bounded dated advisory gate and actual simulated accounting/provider integration in order. It retains every stdout/stderr and source hash in a new private external directory. It does not start/reset a shared universe, Docker service, device, installation, volume or trust store.

```bash
python3 scripts/energy-acceptance.py --test-only \
  --workspace /Users/johnt/workspace/GitHub \
  --output /tmp/energy-acceptance-new-run
```

The output path must not exist or resolve into a source checkout. The required Machines implementation is the `feat/energy-execution-progress-diagnostics` stack (Machines PR #411 and its parents). CI's own isolated PKI/profile and the explicitly selected workspace's localAI TLS code are passed to the domain helper. No sibling is cloned or installed automatically.

Exit 1 means a failed integrity/execution stage, changed captured source, forged/missing case coverage or executed case failure. Exit 2 means the bounded execution is incomplete and requires remaining cases, security/profile review and authentic independent admission. This entrypoint deliberately cannot return a domain admission pass. The original 43 required cases remain in scope, including blocked cases. Stage package PASS and pending-review software results must not be read as release approval.

The accounting/provider stage runs actual Node simulated hardware/accounting and pinned-mTLS Python endpoints; independent Python checks verify expected quantities. At this stage it supports candidate AC26, AC27, AC28, AC29 and AC33. The directed AC28 model is explicitly no-storage/no-loss, not a transient solver or full regional inventory. Unsupported scenarios remain blocked rather than replaced by component tests. Legacy failed evidence remains outside new run directories and is never overwritten.

Native three-voter supporting evidence is separately published in the Machines execution index: 102 classifier and 26 validity cases, plus authenticated worker negatives. This entrypoint does not claim a newly deployed quorum, follower parity or full corpus regression from those historical supporting receipts. Admission, full-conduit commissioning and independent approval remain separate obligations.

Known gates: dated OpenSSL matches and pending Node disclosure (Machines #406); release OpenPGP verification; full dependency review; actual factor-provider transport-negative/inventory commissioning; complete simulated hardware/profile coverage; remaining integrated cases; independent engineering/security/admission review. An advisory exit 2 is preserved as QUALIFICATION_BLOCKED, not suppressed or retried. The loopback test workload is not physical certification.

## Measured first execution

At CI source `ccc595eba0fac0eda208fe1dea01bd67c73ffd17` with Machines source `eba6fe68a9db7a11efb4c369719d3e66dc2c9381`, package/completion stages and actual accounting execution passed; advisory returned QUALIFICATION_BLOCKED. Candidate counts were 5 pending-review passes, no failures and 38 blocked. The wrapper returned expected exit 2 (incomplete), not release approval. Raw evidence remains at `/tmp/ei-ci-acceptance.DaxrLC/run/report.json`, SHA256 `00b0a9846380aede10b8c6c06c05dfca1ac85b446973c90cdf0f32cce4345b9a`. Two focused orchestration boundary tests passed. No active universe, shared service or installation changed.
