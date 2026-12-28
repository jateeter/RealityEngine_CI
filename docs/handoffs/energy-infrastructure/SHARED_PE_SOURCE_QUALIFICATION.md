# V0.0.4 shared-PE Source/TTL/restart qualification

The native shared-PE successor passed **141 checks**: 28 on each of C++, Lisp,
Scala, Rust and Go, plus matrix completion. All **25 numeric input/output/cache/
cursor measures** agreed unanimously. The receiver did not globally reset the
PE, push the RE, replay sensor ingress or restore operating authority.

[The contract](../../contracts/SHARED_PE_SOURCE_RETIREMENT_V1.md) defines the
opt-in native PATCH extension and the shared receiver policy.
[The evidence index](shared-source-qualification/evidence.json) provides exact
source/artifact/executed-code pins, public raw observations and historical
attempts. These results supplement [PR #1180's exclusive-PE
qualification](NATIVE_SOURCE_QUALIFICATION.md); its packets remain unchanged.
V0.0.3 stays CLOSED. All this work is V0.0.4.

## Implemented boundary

All five native PEs now implement `reconcileExpired` compare-and-retire under
their existing state lock or actor. The operation requires the exact original
sensor configuration and last observation, expired native TTL, and an exclusive
Source region/sensor ID without a current OSRE owner. It pauses only that Source,
clears only its cached region, retains its original observation and fences late
RE echoes in those cells. Other cached cells, Sources, contention, playback,
globalStep and lastPush remain intact. Existing PATCH requests are unchanged.

The cache fence is intentionally stronger than a pause: inactive retired input
cells remain fenced for the PE process lifetime, while live Sources and current
OSRE-owned cells compose normally. Arbitrary cell reassignment is not qualified.
The action is not a new zero-valued sensor observation, and clearing cached input
must not be interpreted as a physical zero-power measurement.

The receiver binds `native-shared-source-retirement` into its original SQLite
identity. It refuses fixture/exclusive-policy reopening and the global-reset
entry point, checks owned leases and conflicts, requires the versioned native
ACKs and independent inactive and zero-cell readback, then commits quarantine/receipt together.
ACK digests and Source readback bind the receipt. READY only enables validation
of new telemetry. Source stores and the inbox remain separate transactions;
partial completion stays HOLD, never command replay or distributed atomicity.

## Qualification that executed

The task-owned native pairs used free loopback endpoints, pinned TLS 1.3/mTLS,
private PKI, distinct PE/RE participant identities and a separate authenticated
foreign producer. Build freshness was checked before launch. The canonical voter
set and numeric-agreement judge were used; a missing, failed, skipped or duplicated
case cannot qualify. All task-owned child processes stopped after the final run.

All 49 energy Sources were enrolled, with one representative normalized PCC
observation driven into the native RE. Three unrelated foreign Sources supplied:

- a live observation, including concurrent ingress during scoped reconciliation;
- a deliberately paused cached value in another region, which a global reset
  would have destroyed;
- a looping test sequence whose cursor and global progression must not rewind.

The run verified live-lease refusal, native OSRE/region/sensor-alias conflict
refusal without state mutation, retained foreign values/cursors/history, actual
committed RE input after retirement, new owned observations, durable replay
refusal, an interrupted native write, interrupted partial retirement, quarantine
without sensor replay, continued foreign ingress, real PE SIGKILL/restart,
original-scope HOLD, independent foreign-owner recovery and explicit successor
scope rejecting the old session/epoch. Readback is from the native PE and the RE's
committed step-numbered ISRE/OSRE pair, rather than an ACK or debug projection.

The historical case label `PARTIAL_RETIREMENT_LOST_REPLY_HOLD` denotes a controlled
exception **after the native retirement ACK**, before receiver reconciliation
commit, followed by database reopen. It is not presented as a literal dropped
HTTP packet. A receiver unit separately injects a ConnectionError after the native
mutation. The PE crash is an actual process SIGKILL; the receiver does not itself
restart a shared service or enroll another owner's objects.

Existing Scala create semantics deduplicate a sensor ID. The alias probe therefore
first checks the actual creation readback, then uses a unique creation followed
by its existing explicit sensor-ID patch when necessary. Every native retirement
verdict is tested against an actually installed alias. The original failed probe
is preserved; existing Source registration semantics are not silently changed
or declared universally equivalent by this result.

## Repository verification

- C++: `make all` and final `make test` passed; the new regression is wired into
  the normal test target. The initial sandboxed four-assertion MQTT fixture
  failure is retained, followed by successful tests with loopback access.
- Lisp: saved-image build and core tests passed, including the new late-reply
  fence regression. A new-test list/vector assertion error and its correction
  are retained. The existing oracle-parity stage explicitly skipped because the
  isolated checkout has no oracle set; it is not counted as a pass.
- Scala: both native assemblies built; all 254 PE tests passed, including the
  new late-reply/cache-preservation regression.
- Rust: required R0/R1 passed: rustfmt, clippy, 124 unit tests, release build,
  surface probes and corpus conformance. R1 had 65 declared-oracle passes and
  30 cases not compared because they lack an oracle; zero unexpected failures.
- Go: pinned toolchain vet, all-package race tests and both builds passed,
  including the new late-reply/cache-preservation regression.
- CI receiver: eight new shared-policy tests, 20 existing durable receiver tests,
  two shared matrix-completeness guards and the unchanged transport/voter-set
  checks passed. The new hosted workflow runs policy/matrix guards, not five
  native binaries. Native execution is separately source-pinned in this packet.

All five core suites include a direct late-reply regression: retire, adopt an old
RE vector, verify the owned region stays zero and foreign cache stays unchanged.
The native HTTP lane separately admits fresh owned data and qualifies the actual
shared workflow. No full-domain or full-corpus acceptance is inferred.

## Publication and remaining work

The integration requires the five native implementation PRs listed in
[the evidence index](shared-source-qualification/evidence.json). Review them with
the CI PR; merge native implementations before deploying the shared policy.
An older peer without the versioned ACK leaves the receiver HOLD. No fallback to
the exclusive/global-reset path is permitted. Publication of a review branch is
not integration into main or independent organizational certification.

Still OPEN: production principal-scoped Source and allocator authorization,
arbitrary region/mapping reassignment, remote-clock qualification, host/power-loss
recovery, every asset point's operating behavior, full energy corpus and acceptance
case closure, other Mosquitto/deployed-retirement work, independent certification
and domain admission. Existing Source API credentials remain broadly trusted;
matching expected metadata is a compare condition, not proof of entitlement.
No new broker/radio/physical-device or electricity-carbon-intensity qualification
is claimed. CI #1066/#1092 remain open; V0.0.3 is not reopened.

## Reproduce

From the CI checkout, use five pinned, built native checkouts that implement the
extension and the current Machines checkout. The runner refuses dirty/stale
native source, uses a new private output directory and requires 1 GiB free for
this bounded native-only fixture. It installs nothing and downloads no models.

```bash
ei_workspace=/absolute/path/to/workspace
ei_builds=/absolute/path/to/pinned-built-checkouts
ei_shared_parent=$(mktemp -d)
RE_FREE_PORTS=true python3 scripts/test-energy-shared-source.py \
  --output "$ei_shared_parent/run" \
  --machines "$ei_workspace/RealityEngine_Machines" \
  --cpp "$ei_builds/RealityEngine_CPP" \
  --lsp "$ei_builds/RealityEngine_LSP" \
  --scala "$ei_builds/RealityEngine_Scala" \
  --rust "$ei_builds/RealityEngine_Rust" \
  --go "$ei_builds/RealityEngine_GO"
python3 scripts/tests/test-energy-shared-reconciliation.py \
  --machines "$ei_workspace/RealityEngine_Machines"
python3 scripts/tests/test-energy-shared-lane.py
```

Public synthetic observations, receipts and executed-source snapshots are tracked.
Private PKI, original SQLite state, build outputs and raw process logs remain in
the protected task directory. Unknown worktrees, foreign services and off-host
deployments were not audited or modified.

## Review successor

The original packet above remains historical. See [review remediation](shared-source-review-remediation/README.md) for the seven findings, fixes and fresh qualification/review disposition.
