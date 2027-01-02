# Dynamic ISRE/OSRE Allocator Specification (v3)

The RealityEngine Suite currently relies on pre-built perceptual vector layouts where machine JSON definitions declare static global coordinates and deployments enforce a dense `VECTOR_DIMENSION=7680` compatibility floor. While `VECTOR_MANAGEMENT.md` establishes the philosophy of a sparse, dynamically expandable logical address space and `localAssetStorageStack` demonstrates runtime cell allocation for frame clones, the hot-path execution loop still projects sparse signals into statically positioned arrays. This specification defines the derived architecture for dynamically packed Input-Side Reality Events (**ISRE**) and Output-Side Reality Events (**OSRE**) operated on directly by deterministic finite automata (`CriticalEventSequence`s), driven by the active machine corpus and configured external integrations, and bounded by a strict single-tick reallocation guarantee.

## 1. Governance, Scope, and Normative Precedence

Governance across the RealityEngine Suite follows a single-master model hosted in `RealityEngine_CI`, as established in `INTEGRATED_SPECIFICATION.md` and `ARBITER_ARCHITECTURE.md`. Rather than duplicating architectural definitions across engine repositories—which leads to silent specification drift—`RealityEngine_CI` owns the authoritative master document while runtime repositories (`RealityEngine_CPP`, `RealityEngine_Scala`, `RealityEngine_LSP`, `RealityEngine_Rust`, `RealityEngine_GO`, and `RealityEngine_Manager`) maintain short pointer files verified by `scripts/check-surface-specs.sh`.

This specification extends and binds the existing authoritative contract stack without altering the core separation of responsibilities defined in `REALITY_PERCEPTION_OPERATIONS.md`:

* **RealityEngine_CI/DEPLOYMENT_CONTRACT.md**: Retains ownership of port bands, runtime pairs, and environment variable names; `VECTOR_DIMENSION` is preserved solely as a legacy compatibility floor when dynamic packing is disabled via `RE_DYNAMIC_PACKING=off`.
* **RealityEngine_CI/SURFACE_SPEC.md**: Extended with epoch-versioned `/api/perceive`, `/api/push`, `/api/state`, `/api/health`, `/api/machines`, `/api/runtime/metrics`, and allocator telemetry fields while maintaining backward-compatible dense projection support during migration.
* **RealityEngine_CI/ARBITER_ARCHITECTURE.md**: Preserves the three distinct arbitration axes—per-machine `arbiterRule`, `outputMergeTransformation`, and the cell arbitration registry—applying them over packed OSRE frames rather than sparse global offsets.
* **RealityEngine_Machines/docs/REALITY_PERCEPTION_OPERATIONS.md**: Retains the strict RE/PE boundary in which the Reality Engine (RE) evaluates `CriticalEventSequence`s deterministically and never invokes external AI, HealthKit, MQTT, or ACP/A2A systems directly, while the Perception Engine (PE) owns all external sources, normalization, provider dispatch, and completion write-back.
* **RealityEngine_CPP/docs/VECTOR_MANAGEMENT.md**: Promoted from maintenance-window compaction to continuous, single-tick shadow-epoch packing while preserving complete isolation between operational Reality Event vectors and `localAIStack` semantic embedding collections in Qdrant.

## 2. Normative Single-Tick Reallocation Requirement

Any structural change to the active machine corpus or configured integrations—including loading or unloading machines, cloning or deleting frame lanes, registering or expiring external sources, binding or completing A2A dispatches, or attaching LLM TopK neuralese nodes—must reconfigure the packed perceptual layout without stalling the simulation loop.

> **Normative Rule (Single-Tick Reallocation Bound):** On any instance or pair of instances of the Perception Engine (PE) and Reality Engine (RE), any allocation, deallocation, or repacking of ISRE and OSRE lanes **must complete in at most one ($\le 1$) clock tick** (one perceive-and-simulate cycle).

To enforce this bound without compromising determinism, three invariants apply to every tick:

1. **Epoch Immutability Within a Tick**: A single clock tick must never evaluate `CriticalEventSequence`s against a partially migrated layout. Every snapshot read, CES evaluation, `OutputArbiter` fold, and `mergeBatch` write within tick $t$ executes against a single, immutable `spaceVersion` epoch.
2. **Off-Tick Staging**: All layout computation, conflict validation, and gather/scatter table compilation for a pending `Epoch N+1` occur off the critical tick path. The hot path executes only an atomic descriptor swap and a single linear migration pass for persistent state.
3. **Five-of-Five Voting Quorum Parity**: Under `RealityEngine_CI/docs/QUORUM_CONTRACT.md`, all five voting runtimes—`cpp-1` (5300/5301), `scala-1` (5000/5001), `lsp-1` (5600/5601), `rust-1` (5800/5801), and `go-1` (5850/5851)—along with the TypeScript PE non-voting conformance follower in `RealityEngine_Manager`, must derive identical packed layouts from the same active corpus and integration configuration and commit the epoch transition on the exact same clock tick.

## 3. Packed Reality Event Model (ISRE and OSRE)

Replacing fixed-dimension global arrays on the hot path requires separating perceptual inputs from machine-asserted outputs into two compact, epoch-tagged frames. Both frames leverage the Option A1 narrow-cell `pack/unpack` primitives already implemented in `RealityEngine_CPP`, ensuring that only active, owned signal lanes consume space and bandwidth.

The **Input-Side Reality Event (ISRE)** carries the complete perceptual state presented to RE for evaluation in tick $t$. Its frame header contains `{ frameFormat, spaceVersion, epochTick, activeCellCount, layoutChecksum }`, followed by a contiguous payload containing only the cells currently allocated to loaded machines' `input` windows, active PE `Sources`, inbound `A2A` / `ACP` completion lanes, and active `LLM TopK` neuralese interconnect lanes. When `MachineLoader` ingests machine JSON from `MACHINES_DIR`, it applies a two-step load rule: first, it uses the JSON's legacy `perceptualMapping.input` and `perceptualMapping.output` coordinates **once at corpus-load time** to derive implicit `OSREToISRE` interconnect edges between `(producerMachineId, outPortId)` and `(consumerMachineId, inPortId)` wherever static coordinate ranges overlap; second, it treats those coordinates as symbolic port identifiers `(machineId, portId)` and hands the symbolic ports plus all explicit and derived `OSREToISRE` edges to `VectorSpaceRegistry`, which resolves each symbolic port to a packed slice `[isreOffset, length)` for the active `spaceVersion`.

The **Output-Side Reality Event (OSRE)** captures the deterministic results of RE execution for tick $t$. Its frame header contains `{ frameFormat, spaceVersion, epochTick, assertedCount, layoutChecksum }`, followed by the packed cells written by `OutputArbiter`-selected machine outputs, outbound `compose` event-bus writes, outbound `A2A` / `ACP` terminal trigger descriptors, and outbound `LLM TopK` steering signals. Inside `PerceptualSpaceSimulator`, the loop executes `snapshot(ISRE) -> parallel CES process -> OutputArbiter fold -> deterministic merge(OSRE)`, sorting `mergeBatch` entries by `(machineId, sequenceId, outputIndex)` using byte-wise lexicographical order to preserve byte-identical consensus across all five voting runtimes.

### Unasserted Cells: the `-1` Seed *(owner, 2027-01-01; RealityEngine_CI#1289)*

A cell that nothing asserts holds the don't-care symbol **`-1`**, not `0`. This supersedes SURFACE_SPEC 1.6.2 ("`-1` never appears in an ISRE; a cell every contribution abstains from presents `0`"), the `VECTOR_MANAGEMENT.md` zero-fill invariant, and the zero-fill in owner ruling D5. `0` is an assertion ("off"); `-1` is the absence of one.

* **What is unasserted.** A cell is `-1` at a tick unless a contribution writes it at that tick, or it holds a latched value. That covers:
  * the whole ISRE and OSRE at boot and at reset;
  * every newly allocated cell, including the cells a resize adds (§4.2);
  * a machine's input region at the ticks where no active test source writes it, for example after its interned sequence has ended;
  * a cell of a live source's lane that the source does not write at that tick;
  * a cell whose every contribution abstains in the fold or the cell arbiter.

  A test source's or live source's explicit `0` stays `0`. Only the background becomes `-1`.
* **Matching a presented `-1`.** When the value presented for a cell is `-1`, the cell matches **only** a don't-care element (`{"value": -1}`). Every letter fails against it, `0` included. This is decided before any comparator, `matchAlgorithm` or runtime override, exactly as the don't-care element itself is, so no threshold or `gte` ever reads `-1` as a number. An event whose cells are all don't-care still matches every tick. An event that requires "off" matches only where something asserts `0`.
* **No coercion.** No stage reads `-1` as `0`: not the RE stepping without a new ISRE, not the PE assembling the next ISRE, and not the fold or the arbiter. A `-1` cell stays `-1` until a contribution writes it.
* **Still not a letter.** `-1` remains outside every input and output alphabet. A critical event's letters and an `outputEvents` vector never hold it, and the interning rules for `{"value": -1}` are unchanged.
* **The OSRE.** Its `-1` cells follow the rules above and SURFACE_SPEC 1.6.3: an unlatched output cell goes to `-1` on the tick after the one that presented it; a latched cell holds. `assertedCount` in the OSRE header counts the cells that are not `-1`. The ISRE header carries the same count as `assertedCount`, beside `activeCellCount` (the allocated cells).
* **The layout is unaffected.** `layoutChecksum` is computed over reservations and edges, not cell values, so the seed does not change any layout or checksum.
* **Encoding.** A dense packed frame carries `-1` as the `float64` value `-1.0`.
* **Run-length form (`packed-isre-rle-v1`, `packed-osre-rle-v1`).** Because unasserted cells dominate a sparse space, a frame may also be carried as its asserted runs:

  ```json
  { "frameFormat": "packed-isre-rle-v1", "spaceVersion": 7, "activeCellCount": 12,
    "runs": [ { "offset": 0, "values": [1, 0] }, { "offset": 5, "values": [1] } ] }
  ```

  * A run is a maximal block of consecutive cells whose values are not `-1`, and `offset` is its first cell.
  * Runs are sorted by `offset` and never touch: two runs separated by no `-1` cell are one run.
  * Every cell outside a run is `-1`, and no run holds `-1`.
  * An empty space is `"runs": []`.

  These rules make the form canonical: one frame has exactly one run-length form. It is lossless both ways: expanding it gives the dense packed frame byte for byte. Step records that list a frame's cells (SURFACE_SPEC's `nonZero`) list its asserted runs in this form, not its non-zero cells, since under the `-1` seed `0` is asserted and `-1` is the background.

### Canonical `layoutChecksum` Digest and Wire Format Negotiation

To guarantee byte-identical layout verification across all five voting runtimes and the TypeScript PE conformance follower:

* **Deterministic `layoutChecksum` Algorithm**: `layoutChecksum` is a single **combined ISRE+OSRE** digest carried identically in both ISRE and OSRE frame headers, computed as the lowercase 64-character hexadecimal **SHA-256** digest over the canonical UTF-8 serialization of the active epoch's sorted reservation tables. Serialization uses LF (`\n`) line endings with no trailing whitespace: an `ISRE` header line followed by all ISRE reservations formatted as `<ownerKind>|<ownerId>|<portId>|<offset>|<length>`, then an `OSRE` header line followed by all OSRE reservations in the same format. Within each section, lines are sorted in ascending byte-wise lexicographical order by `(ownerKind, ownerId, portId)`, `<offset>` and `<length>` are base-10 integers with no leading zeros, and `<ownerKind>` is locked to the exact lowercase enum `"machine" | "clone" | "source" | "a2a" | "topk"`.
* **Wire Format Discriminator (`frameFormat`)**: `POST /api/perceive` and `POST /api/push` negotiate frame encoding explicitly via the header `X-RE-Frame-Format` and JSON body field `frameFormat`, taking values `"packed-isre-v1"` (default when `RE_DYNAMIC_PACKING=on`) or `"dense-compat"` (legacy dense `number[]` projection). If omitted on a packed-enabled endpoint, `"dense-compat"` is assumed for backward compatibility with legacy callers, projecting into the active epoch's packed arena at the HTTP edge.

Consistent with `VECTOR_MANAGEMENT.md`, operational ISRE and OSRE vectors remain strictly isolated from `localAIStack` semantic embedding stores. If operational snapshots are persisted to Qdrant (`http://localhost:4333`), they use RE-owned collections (such as `reality-events` or versioned `reality_events_v<spaceVersion>_<dimension>`) and never trigger migrations in `localai_docs` (`embeddinggemma-2:270m`, 768-dim).

## 4. Shadow-Epoch Atomic Swap Between the OSRE-to-ISRE Fold

The most delicate phase of dynamic reallocation is transitioning from `Epoch N` to `Epoch N+1` without losing in-flight machine state or breaking consensus across heterogeneous PE implementations. Placing the swap *during* CES evaluation would corrupt active input windows; placing it *after* PE begins assembling the next ISRE would split sensor writes across two coordinate spaces. Therefore, the atomic swap is anchored strictly **between the OSRE-to-ISRE fold**.

### 4.1 Exact Tick-Boundary Placement

Within a single perceive-and-simulate cycle, execution proceeds through five ordered stages, with the shadow-epoch swap occurring exclusively at Stage 3:

1. **RE Evaluation (`Epoch N`)**: RE receives ISRE($N$), evaluates all `CriticalEventSequence`s, applies per-machine `arbiterRule` and `outputMergeTransformation`, sorts `mergeBatch` lexicographically, and produces OSRE($N$) alongside updated latched bits, deferred successor activations, and `compose` bus writes.
2. **OSRE Return**: RE returns OSRE($N$) and the transition/state delta to PE. At this instant, tick $t$ evaluation is complete and no CES graph is mid-transition.
3. **Shadow-Epoch Atomic Swap (`Epoch N -> Epoch N+1`)**: If a staged `Epoch N+1` layout is pending in `VectorSpaceRegistry`, PE and RE commit an atomic pointer/descriptor swap from `Epoch N` to `Epoch N+1` before any Stage 4 assembly begins.
4. **OSRE-to-ISRE Fold (`Epoch N+1`)**: PE folds persistent state, OSRE($N$) `compose` bus writes, latched bits, and active external sources into ISRE($N+1$) using the newly committed `Epoch N+1` routing tables.
5. **Next Tick Dispatch**: PE stamps ISRE($N+1$) with `spaceVersion = N+1` and pushes it to `POST /api/perceive` for tick $t+1$.

### 4.2 Honoring Current Transitions, Latched Bits, and Compose Writes

A critical requirement of the Stage 3 swap is that **every active transition in tick $t$ must be honored in tick $t+1$** under the new packed coordinates. Because `VectorSpaceRegistry` computes `Epoch N+1` off-tick in a shadow buffer, it simultaneously pre-compiles a deterministic **State Migration Map** `Migrate[N -> N+1]`. During the atomic swap at Stage 3, four classes of in-flight state are preserved in a single $O(\text{activeCells})$ pass:

* **Deferred Successor Activations**: In `CriticalEventSequence` graphs, a transition fired in tick $t$ activates successor states for tick $t+1$. Because CES state machines are keyed by `(machineId, sequenceId)` rather than raw vector offset, deferred activations remain intact across the swap and bind immediately to the machine's new `[isreOffset, length)` slice in `Epoch N+1`.
* **Latched Bits and Persistent Vector Base**: Any cell that remains owned across both `Epoch N` and `Epoch N+1` (identified by canonical key `(ownerKind, ownerId, portId)`) has its latched value copied from its `Epoch N` offset to its `Epoch N+1` offset via `Migrate[N -> N+1]`. Newly allocated cells in `Epoch N+1` not present in `Epoch N`, including the cells a resize adds beyond the copied overlap, are **unasserted: filled with `-1`** (§3, "Unasserted Cells"), not zero-filled. This supersedes `VECTOR_MANAGEMENT.md`'s zero-fill invariant and the zero-fill in ruling D5; the overlap copy of D5 is unchanged. Cells belonging to unloaded machines or expired sources are omitted, achieving zero-overhead deallocation.
* **`compose` Event-Bus Overlaps**: Downstream machines reading upstream outputs via explicit `compose` metadata or load-time-derived static overlap edges have their `OSREToISRE` scatter entries re-indexed during shadow staging. When Stage 4 folds OSRE($N$) into ISRE($N+1$), `compose` writes from tick $t$ land directly in the downstream machine's `Epoch N+1` input window.
* **Pending Async Completions**: In-flight `A2A` and `ACP` dispatches recorded in `GET /api/dispatch/ledger` reference a logical `sourceMappingId` rather than a hard offset, so completions arriving after the swap resolve automatically to the `Epoch N+1` ISRE lane.

### 4.3 Cross-Runtime PE Determinism and Dual-Epoch Wire Handoff

To guarantee that C++, Scala, Common Lisp, Rust, Go, and the TypeScript conformance follower execute the swap identically:

* **Canonical Packing Order**: All runtimes sort active reservations by `(ownerKind, ownerId, portId)` using byte-wise lexicographical comparison before assigning contiguous ISRE and OSRE offsets. Given identical machine corpora and `INTEGRATIONS_CONFIG`, every runtime computes the exact same `layoutChecksum` and offset table without central coordination.
* **PE-Proposed `activationTick` Handshake & Mismatch Gate**: **PE is the sole authority for proposing `activationTick`** when corpus, clone, or integration mutations occur. PE includes `{ pendingSpaceVersion: N+1, targetActivationTick: t+1, pendingLayoutChecksum }` in its Stage 5 `POST /api/perceive` request while `Epoch N` executes on tick $t$. RE stages `Epoch N+1` off-tick and returns `{ stagedSpaceVersion: N+1, stagedLayoutChecksum }` in its OSRE($N$) response. Stage 3 commits **only** when `stagedSpaceVersion == pendingSpaceVersion` **and** `stagedLayoutChecksum == pendingLayoutChecksum`. If any voting runtime reports a `stagedLayoutChecksum` mismatch, that voter is quarantined/failed rather than committing a split epoch. If staging is not ready by Stage 2, PE holds `Epoch N` and re-proposes `targetActivationTick: t+2`—preserving the invariant that the swap itself, once committed, executes in $\le 1$ clock tick.
* **Single-Tick Dual-Epoch Guard & Stale-Epoch Rejection**: Over HTTP (`POST /api/perceive`), the dual-epoch grace window is bound strictly to **`epochTick == targetActivationTick`** (`transitionGraceTicks: 1`). Only during that single transition tick immediately following RE's swap to `N+1` may RE accept an inbound frame stamped `spaceVersion = N`, translate it once through `Migrate[N -> N+1]` (filling any newly allocated `N+1` cells with `-1`), and return `spaceVersion = N+1` and `layoutChecksum` in the response header. Any inbound payload stamped with `spaceVersion < N`, **or** stamped with `spaceVersion == N` after the single transition tick has elapsed (`epochTick > targetActivationTick`), is **rejected with HTTP `409 Conflict`** returning `{ error: "stale_epoch", currentSpaceVersion, layoutChecksum }`.

## 5. Subsystem Dynamic Allocation and Deallocation Rules

Dynamic packing unifies four previously distinct allocation mechanisms under a single `VectorSpaceRegistry` contract—building on the existing dynamic clone-band precedent in `localAssetStorageStack` (`POST /frames/:id/clones` and `DELETE /frames/:id/clones/:cloneId`), the `re-a2a-v0.1` (`K2`, `K4`–`K11`) and `localLangChainStack` (`http://127.0.0.1:8090`) A2A surfaces, and `localOpenClawStack` ACP dispatches. Whenever any subsystem registers or releases an entity, the registry marks `Epoch N+1` dirty for off-tick staging and schedules the Stage 3 swap for the next tick boundary.

The table below summarizes how each subsystem triggers lane allocation, binds into packed ISRE and OSRE frames, and releases lanes upon teardown.

| Subsystem | Allocation Trigger | Packed ISRE / OSRE Binding | Deallocation Trigger |
| :--- | :--- | :--- | :--- |
| **Machine Corpus & Frame Clones** | Machine JSON loaded from `MACHINES_DIR` or `POST /frames/:id/clones` | Allocates ISRE `input`, OSRE `output`, and `compose` bus lanes; binds CES descriptors to packed offsets | Machine unloaded/deprecated or `DELETE /frames/:id/clones/:cloneId` |
| **External Sources & Bridges** | `INTEGRATIONS_CONFIG`, MQTT `MappingRegistry` rule, HealthKit/CareKit/BACnet bridge active | Allocates ISRE lane per `sourceMappingId`; normalizes incoming payloads directly into packed slice | Source TTL expiry or integration disabled/removed |
| **A2A & ACP Dispatches** | Machine metadata declares `agentBinding` or `dispatch` (`re-a2a-v0.1` / `localOpenClawStack` / `localLangChainStack`) | Allocates OSRE trigger lane (`ces.terminal.event`) and ISRE completion lane (`sourceMappingId`) | Dispatch ledger completion plus TTL, or agent unbound |
| **Neuralese / LLM TopK Interconnects** | TopK node registered in `localAIStack` / PE integration config | Allocates packed ISRE sparse TopK block ($2K$ cells) and OSRE steering/context block ($M$ cells) | TopK node deregistered or model session closed |

> **Normative Rule (Life-Safety `RE_STRICT_STA` Drain Gate):** When `RE_STRICT_STA=1` is active (enforcing the Single Transition Assumption on life-safety machines), unloading or deallocating a machine **must wait for the machine's deprecation and drain lifecycle (`PagingDecision` / active CES sequence completion)** before `VectorSpaceRegistry` schedules removal of its ISRE/OSRE lanes in `Epoch N+1`.

## 6. TopK Algorithm and Neuralese Interconnect (Shared-Memory Simulation)

Integrating large language models into a deterministic finite-automata loop requires bridging continuous, high-dimensional neural representations with discrete, coordinate-addressed Reality Events without breaking 5-of-5 voting consensus or RE/PE isolation.

### 6.1 Deterministic TopK Selection and Tie-Breaking

When an LLM or embedding node in `localAIStack` (via Ollama at `http://localhost:11434` or FastAPI at `http://localhost:4000`) emits candidate activations or retrieval scores over a vocabulary or concept space of size $V$, transmitting all $V$ dimensions into ISRE would reintroduce dense vector bloat. Instead, the proposed PE-hosted `TopKInterconnectAdapter` reduces the signal to the $K$ highest-scoring activations before packing ISRE.

For all five voting runtimes to remain black-box equivalent, TopK selection must be **strictly deterministic**, even across differing floating-point hardware or native partial-sort implementations:

1. **Fixed-Precision Normalization**: Raw activation scores $s_i$ from the provider are normalized in PE to IEEE-754 `float64`, canonicalizing `-0.0` to `+0.0` and rejecting `NaN` or non-finite values at ingress.
2. **Total-Order Comparator**: Candidate pairs `(nodeId, score)` are ordered by descending `score`, with ties broken deterministically by **ascending byte-wise lexicographical `nodeId`** (or ascending integer `index` when numeric). This eliminates unstable-partition divergence across runtimes.
3. **Packed Option A1 Encoding & Sentinel Padding**: The selected $K$ pairs are packed into $2K$ contiguous ISRE cells as alternating `(nodeIndex_j, normalizedScore_j)` for $j \in \{0, \dots, K-1\}$. The default activation threshold is `score >= 0.0` (or `-inf` when explicitly unconfigured), ensuring valid `0.0` candidates are retained unless a higher `minScore` is configured. When fewer than $K$ candidates exceed the threshold, unused slots are **unasserted: both cells are `-1`** (`(nodeIndex_j = -1.0, normalizedScore_j = -1.0)`), as every cell nothing asserts is (§3). An empty slot therefore never collides with a valid `nodeIndex == 0` or a valid score of `0.0`, and, because a presented `-1` matches only a don't-care element, no CES letter can match an empty rank.
4. **Vocabulary / Model Digest Binding**: `TopKNode` registration metadata must include `{ modelId, vocabularyVersion }`. Any change to `OLLAMA_MODEL`, `EMBED_MODEL`, or `vocabularyVersion` automatically invalidates the node's current `Epoch N` reservation and triggers a Stage 3 epoch bump so `nodeIndex_j` is never silently misinterpreted across model swaps.

### 6.2 Neuralese Interconnect Architecture

In this architecture, the **neuralese interconnect** is the bidirectional, low-latency channel linking dFSA symbolic state transitions with LLM latent or activation spaces—without allowing RE to make external network calls.

* **Inbound Path (LLM $\to$ PE $\to$ ISRE $\to$ dFSA)**: PE's `TopKInterconnectAdapter` receives TopK sparse activations from `localAIStack` / Ollama, validates them against the registered `TopKNode` schema, and writes the $2K$ packed cells into the node's allocated ISRE slice during Stage 4. Downstream dFSA machines observe these TopK cells through standard `CriticalEventSequence` comparators, treating neural activations identically to physical sensor readings.
* **Outbound Path (dFSA $\to$ OSRE $\to$ PE $\to$ LLM)**: When a dFSA machine reaches a terminal state or asserts steering context, it writes a packed $M$-cell steering vector into its OSRE output slice. During Stage 4, PE reads those OSRE cells and dispatches them asynchronously to `localAIStack` (`/graphql` or OpenAI-compatible `/v1/responses`), recording the handoff in `GET /api/dispatch/ledger` so the next LLM inference step incorporates the dFSA's symbolic state.

### 6.3 Shared-Memory-Equivalent Simulation Across All Engines

To achieve near-zero-overhead neuralese interconnection while preserving cross-language parity and clean HTTP boundaries between PE and RE, all five engines implement a **shared-memory-equivalent simulation** over contiguous packed arenas:

* **Contiguous Arena Model**: Each runtime allocates ISRE and OSRE as flat, contiguous `float64` / `double` buffers (contiguous array/arena in C++, slice in Rust and Go, primitive `Array[Double]` or `ByteBuffer` in Scala, `(simple-array double-float (*))` in Common Lisp). Within a single native RE/PE pair or co-located simulator, `ISREToCES[]` and `OSREToISRE[]` routing tables operate as direct index-offset views into the arena—simulating shared-memory neuralese registers without pointer aliasing or lock contention.
* **Deterministic Fold Instead of Lock-Free Races**: True OS shared memory with concurrent writers would introduce non-deterministic race conditions that break 5-of-5 voting. Instead, the Stage 1–5 loop simulates shared-memory visibility *deterministically*: parallel CES workers read an immutable `snapshot(ISRE)` and emit sparse `(machineId, sequenceId, outputIndex, value)` tuples, which are folded in canonical byte-wise lex order into OSRE before the Stage 3 atomic swap exposes them to the next ISRE.
* **Transport Symmetry**: When PE and RE run as separate HTTP processes (`POST /api/perceive`), the exact same contiguous arena bytes are serialized using Option A1 packing, guaranteeing identical behavior between in-process shared-memory simulation and multi-process HTTP deployments.

## 7. Cross-Repository Contract Updates, Telemetry, and Deployment Gates

Adopting the dynamic ISRE/OSRE allocator requires coordinated updates across the `RealityEngine_CI` contract stack and runtime observability surfaces:

1. **Contract Amendments**: Update `SURFACE_SPEC.md` for the `-1` seed (§3, "Unasserted Cells"; RealityEngine_CI#1289): the 1.6.2 rule is replaced, the RE and PE no longer read `-1` as `0`, the match contract gains the presented-`-1` rule, and step records carry asserted runs. Update `VECTOR_MANAGEMENT.md` to mandate shadow-epoch ISRE/OSRE packing as the primary mode (`RE_DYNAMIC_PACKING=on` default), retaining `VECTOR_DIMENSION=7680` in `DEPLOYMENT_CONTRACT.md` strictly as a legacy fallback flag (`RE_DYNAMIC_PACKING=off`). Update `REALITY_PERCEPTION_OPERATIONS.md` and `SURFACE_SPEC.md` so `/api/perceive`, `/api/push`, `/api/health`, `/api/state`, `/api/machines`, and `/api/runtime/metrics` expose `frameFormat`, `spaceVersion`, `epochTick`, `isrePackedCells`, `osrePackedCells`, and `layoutChecksum`.
2. **Prometheus Telemetry (`/api/metrics`)**: Every voting runtime must export uniform Prometheus metrics (with `runtime="<name>"` labels) for `re_allocator_repack_ticks` (histogram/gauge asserting $\le 1$ tick), `re_isre_packed_cells`, `re_osre_packed_cells`, `re_epoch_version`, and `re_topk_interconnect_latency_ms`.
3. **CI Deployment Gates**: Extend `RealityEngine_CI` multi-engine conformance (`--engines=cpp:1,lsp:1,scala:1,rust:1,go:1`) alongside `bash scripts/check-surface-specs.sh` (`RealityEngine_CI`) and `bash scripts/validate-corpus.sh` (`RealityEngine_Machines`) with a dynamic-reallocation regression suite that loads/unloads frame clones, toggles MQTT/HealthKit/A2A bindings, and injects TopK neuralese vectors mid-stream, asserting 5-of-5 byte-identical `mergeBatch` and `layoutChecksum` agreement across all ticks and zero stalls exceeding one clock tick.
