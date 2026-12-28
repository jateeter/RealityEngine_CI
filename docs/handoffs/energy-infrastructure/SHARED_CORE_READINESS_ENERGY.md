# Shared-core Loki readiness and energy addressing — V0.0.4

V0.0.3 remains closed. Remaining Mosquitto work stays open. These are readiness
and accepted-corpus addressing checks, not domain admission, certification,
physical-device performance or full observability ingestion/durability proof.

## Preserved baseline

[Run 52175894284](https://github.com/jateeter/RealityEngine_CI/actions/runs/52175894284),
CI head `77310cc71c586ebcea7fb47bc9e30edf9a54d464`, remains a scoped parity pass:
its dedicated test executed with zero skips/flakes/failures and all five PE
widths were 16942. It also recorded a Loki unhealthy startup warning and skipped
the nested energy identity case in both contract and addressing invocations.
Those historical bytes and dispositions are unchanged. Its archive SHA-256 is
`248dac30e8ea63d1ebd94dc6689c541fb70ffd693fdbc5246df19a10fddcc03d`.

## Loki diagnosis and repair

The 3.5.10 image's BusyBox wget rejects the suite's P-384 certificate with
`not RSA or ECDSA cert` and resets the connection. HTTPS readiness is available
to a capable certificate-verifying client, so Docker health and application
readiness disagreed. P-384, TLS and the trust requirements are retained.

The base and future release compose process checks now use the same loopback
TCP probe as the existing mTLS overlay. **A listening port is not application
readiness.** Startup retains its existing HTTPS /ready fence, and hosted
shared-core adds `scripts/verify-shared-core-readiness.py` before any suites:

- Require Loki's running/healthy process and a certificate-verified HTTPS 200
  with body `ready`, using the configured CA and hostname verification.
- Require Prometheus/Grafana running/healthy processes, successful startup
  records and real readiness responses; require Grafana's database `ok`.
- Require Promtail running normally. No ingestion or retention claim is made.
- Use launched endpoints from the universe manifest. Correct its dev Loki URL
  to HTTPS, because the base listener already always serves TLS.
- Missing state, bad TLS, wrong body, failed startup, unhealthy processes and
  unavailable endpoints refuse qualification and publish a REFUSED receipt.

Local isolated evidence is in `scripts/tests/fixtures/loki-p384-health/`, with
SHA-256 provenance. The exact existing mirror image was
`sha256:38f083d60b5fe84d79af9521ff5ee6ef0ab7bba429faddf6ad13bafd01fb43b8`
(ARM64). Original wget health is unhealthy; corrected TCP health is healthy;
real P-384 HTTPS readiness passes with the fixture CA and fails without it.
A closed TCP port refuses the probe. Keys/certificates are not included.
Both diagnostic processes were stopped; the shared regression stack was not
modified. The hosted runner independently qualifies its own image/runtime.

## Energy skip repair

The regression selection contained no `domains/energy/` file. Add the existing
accepted `ENX001_rooftop-solar-fleet-availability-monitor.json` and regenerate
the extension selection from its source manifest. Offline materialization
produces 29 machines including that file. No factory candidate is copied into
the accepted corpus and no energyInfrastructure admission is implied.

Both contract and corpus-addressing invocations now save JSON reports, preserve
the Playwright exit code, require actual successful records with zero skips or
flakes, and explicitly require the nested energy identity test title. A deleted,
renamed, missing or skipped target cannot disappear behind other passing tests.
That test loads the real selected machine by basename on every running voter
and compares its corpus identity; it is not all-asset operational qualification.

## Validation and next evidence

Local checks cover real isolated Loki HTTPS/process behavior; nine readiness
regressions including bad/untrusted/unavailable application evidence; nine
execution/topology regressions including missing required titles; actual
29-file materialization; the 25 parity tests; three shared-seed tests; and
17 corpus-dimension cases, including the current local corpus. Fresh hosted
shared-core execution is required and its exact-head result belongs in PR #1185
and CI #1066. No successful rerun is preclaimed here. Fresh non-author review
is required after these changes; no merge is part of this repair.

Other excluded AI/full-corpus cases remain separately disclosed. Historical
findings and all prior evidence are retained; current work stays V0.0.4.

### First successor attempt retained

[Run 52187376551](https://github.com/jateeter/RealityEngine_CI/actions/runs/52187376551)
at `21bea88c1d5b59e4a64162088c7f06f61566e445` stopped before shared-core
startup: the transport gate counted three plaintext literals in a new mocked
readiness test. That attempt did not qualify live readiness or energy coverage.
The corrected positive fixtures use HTTPS and reserved `.invalid` hosts; the
one intentional rejected HTTP case uses the checker's existing documented
negative-test marker. A regression asserts the whole test file adds no insecure
occurrences. The transport checker, baseline and accepted deficiencies are
unchanged. The failed run/log remains historical evidence; a fresh exact-head
run is required.
