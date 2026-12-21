# Issue #839 audit

## Changed
Updated current startup examples and corpus-parity-loop default to all five voters; updated architecture introduction, current regression-stage descriptions, and Grafana runtime choices. No sibling changes or GitHub writes. Full regression was not run.

## Remaining work and closure evidence
- Part 2 cannot be closed from this repository: sibling implementations and their current tests require independent evidence.
- Part 3 cannot be closed: no new live certification was performed. Five-voter defaults and unit checks establish wiring, not live certification.
- Part 4 has repository evidence for closure: QUORUM_CONTRACT.md lines 188-190 records the December 9 live re-record and byte-identical results. Committed shard metadata is summarized below. This is historical repository evidence, not a new live verification.
- Full-corpus loader and hosted full-corpus-cycle remain limited: per-runtime start.sh, port maps, build/install prerequisites need verified Rust/Go adapters. Adding names alone would fail or misrepresent coverage.
- OpenAPI generation/serving/audit retain three overlays; Rust/Go overlays and route correctness need verification.
- sandbox.py runtime choices and release CLI support restrictions remain implementation boundaries requiring verified startup/export/import behavior.
- Historical releases, dated measurements, old implementation records, and deliberate three-runtime negative tests remain unchanged to preserve evidence. Other current three-runtime claims in the inventory remain unverified documentation debt; they must not be treated as five-voter certification. Superset matches already containing Rust/Go are included for audit completeness, not defects.

## Certifying command
Run from this repository on an otherwise available owner-controlled host (starts/stops services):

```bash
RE_FREE_PORTS=true /opt/homebrew/bin/bash scripts/regression-test.sh --profile local --engines cpp:1,lsp:1,scala:1,rust:1,go:1
```

Require completed live stages and no skipped required checks; command invocation alone is not certification. Review the resulting run manifest and parity results.

## Shard metadata
- `config/ces-contracts/domain-built-space.json`: `5-of-5`
- `config/ces-contracts/domain-ifrs-accounting.json`: `5-of-5`
- `config/ces-contracts/corpus-regression.json`: `5-of-5`
- `config/ces-contracts/corpus-standard-deployment.json`: `5-of-5`
- `config/ces-contracts/domain-threat-dynamics.json`: `5-of-5`
- `config/ces-contracts/domain-legal-services.json`: `5-of-5`
- `config/ces-contracts/domain-data-center.json`: `5-of-5`
- `config/ces-contracts/domain-health-personal.json`: `5-of-5`
- `config/ces-contracts/domain-community-services.json`: `5-of-5`
- `config/ces-contracts/domain-ai-services.json`: `5-of-5`
- `config/ces-contracts/factory-threat-dynamics.json`: `5-of-5`
- `config/ces-contracts/corpus-ifrs-accounting.json`: `5-of-5`
- `config/ces-contracts/factory-ai-governance-regime.json`: `5-of-5`
- `config/ces-contracts/domain-ai-governance-regime.json`: `5-of-5`
- `config/ces-contracts/domain-agriculture.json`: `5-of-5`
- `config/ces-contracts/domain-digital-logic.json`: `5-of-5`
- `config/ces-contracts/factory-energyInfrastructure.json`: `5-of-5`
- `config/ces-contracts/corpus-standard-deployment-plus-ring.json`: `5-of-5`
- `config/ces-contracts/domain-life-balance.json`: `5-of-5`
- `config/ces-contracts/corpus-arbiter-fixture.json`: `5-of-5`
- `config/ces-contracts/domain-transportation.json`: `5-of-5`
- `config/ces-contracts/domain-health-services.json`: `5-of-5`
- `config/ces-contracts/domain-energy.json`: `5-of-5`
- `config/ces-contracts/corpus-extension.json`: `5-of-5`

## Reference inventory

[QUORUM_REFERENCE_AUDIT.md](QUORUM_REFERENCE_AUDIT.md) lists every lexical candidate with file and line, including historical and already-correct supersets.

## Checks

Bash syntax check passed for the changed corpus loop; dashboard JSON parsed; all 24 committed CES shards declare `5-of-5`; `git diff --check` passed. No live services started.
