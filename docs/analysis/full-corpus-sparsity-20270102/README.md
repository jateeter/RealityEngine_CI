# Full-corpus ISRE/OSRE sparsity — initial measurement, 2 January 2027

**Scope: V0.0.4 analysis only. V0.0.3 remains closed. CI #1267 remains ON HOLD, its ten findings remain open, and the owner-held specification/YAML are unchanged.** No dynamic allocator or compact corpus was implemented.

The measured corpus has substantial structural and observed sparsity. A static pre-packager is worth investigating before resuming dynamic allocation. The machine-only address gaps permit a hypothetical **37.1%** reduction; retaining declared non-clone infrastructure reduces that estimate to **24.4%**. Neither figure is a proven deployable saving: external references must be audited and remapped, and behavior must be compared before packaging is accepted.

## Corpus and runtime scope

The complete canonical `RealityEngine_Machines/machines/` tree contains **1,582 machines** across its domain directories. The separately owned `localAIStack/data/machines/` tree adds **21 definitions**. Factory candidates outside those roots are excluded. Every measured file has a relative-path/name/SHA-256 entry in [declared-coverage.json](declared-coverage.json).

Only **go-1** was used for the full load and evaluation. It initially held 49 machines; their exports and retained histories were preserved locally. Existing names were skipped rather than replaced. All 1,556 missing definitions loaded without error in 9.41 seconds. All 1,603 expected names were present afterward, together with two pre-existing runtime topology machines (`localai/agent_topology` and `localai/rag_topology`), for **1,605 loaded machines**. Their extra cells are included in the actual-runtime row below.

The runtime dimension grew from 16,944 to **20,206**. No other engine was loaded, advanced, reset or reconfigured by the study. A pre-scope read of the C++ metadata route returned 404 and made no state change; after the owner's go-1 instruction, engine requests targeted go-1 alone. Runtime endpoints were discovered from the existing instance registry. No universe was started or restarted. Source activation and agent dispatch APIs were not invoked by the study. The PE automatic loop was already stopped and was left stopped.

## Declared coverage

All counts below use the actual required span **[0,20206)** and count the union of windows, not the sum of their lengths. Overlapping cells are counted once. Every declared window is retained, including constant and don't-care positions.

| Scope | Machines | Input-covered cells | Output-covered cells | Combined cells | Neither input nor output | Combined gap |
|---|---:|---:|---:|---:|---:|---:|
| Canonical corpus | 1,582 | 9,734 | 5,776 | 12,708 | 7,498 | 37.11% |
| Canonical + localAI definitions | 1,603 | 9,830 | 5,864 | 12,868 | 7,338 | 36.32% |
| Actual go-1 loaded set, including two retained topology machines | 1,605 | 9,838 | 5,872 | 12,880 | 7,326 | 36.26% |

For the canonical corpus, **51.83% of input-side positions** and **71.41% of output-side positions** lie outside that side's machine windows. Those percentages cannot simply be added or used as independent packing savings: the same address space supports cross-side overlaps and held contributions. A common coordinate map is the initial estimate here.

The canonical input windows sum to 10,602 cells and output windows to 6,374 cells before overlap elimination. There are 2,802 coordinates covered by both sides. The largest combined address gaps are `[16944,19456)` (2,512 cells), `[10700,13000)` (2,300), `[7440,8000)` (560), `[4990,5500)` (510), and `[5507,6000)` (493). **These are machine-window gaps, not evidence of unused infrastructure:** the first includes the reserved mutation-notification band, and the third includes localAI ownership.

An additional scan of offset/length objects inside the measured machine JSON found no references outside the actual loaded-set combined windows. This does not audit scalar coordinates, external configurations, saved histories or provider contracts.

## Bounded observed activity

The study submitted **79 synthetic composite inputs** to go-1's RE only, yielding consecutive committed steps **31–109** in **11.90 seconds**. All 1,605 machines remained loaded. Inputs came from the checked-in `inputSequences` of all 1,603 file-backed definitions: each machine's sequences were concatenated, aligned by sample number, and padded with zero when exhausted. The first writer in canonical-path then localAI-path order won conflicting input coordinates. **150 coordinates had conflicting values** at some point. This is an explicitly defined observation workload, not proof that every machine's individual scenario passed.

Paired ISRE/OSRE records were retained for every sample. Activity totals were independently recalculated from the saved records.

| Metric | ISRE | OSRE |
|---|---:|---:|
| Cells changing value between observed consecutive steps | 5,907 | 5,691 |
| Cells without an observed value change | 14,299 (70.77%) | 14,515 (71.84%) |
| Union of nonzero cells, including legal `-1` states | 5,908 | 5,693 |
| Peak nonzero occupancy, including legal `-1` states | 3,849 | 5,082 |
| Union of nonzero cells excluding `-1` | 5,908 | 5,001 |
| Peak nonzero occupancy excluding `-1` | 3,849 | 1,446 |

OSRE `-1` appeared at 4,981 distinct coordinates. It is a legal unlatching/read-state value, so treating every nonzero as an asserted useful output would substantially overstate activity. Conversely, zero-valued writes are meaningful and are missed by a nonzero-only metric. Explicit merge-batch entries covered **5,806 output coordinates**, including zero values, from **1,566 distinct machine writers**. These are observed pre-global-arbitration merged-write coordinates, not proof of winning assertions at every coordinate.

**“No change observed” is not “never mutated.”** The first sample is not compared with an assumed zero baseline. This is 78 observed transitions, not lifetime telemetry. Constant inputs, held state, initial conditions, zero assertions and paths not exercised by this short composite workload may all be necessary. No cell is authorized for removal from these observations.

**Final PE cross-check:** its automatic loop remained stopped, but its dimension was still **16,944**, and its Source inventory changed from 55 to 73 between the preflight and final reads. The study issued no PE write calls; the cause of that inventory change was not traced. The 79-step sampler targeted the RE directly with full-width inputs. This report therefore establishes full-corpus **RE** observations, not qualification of full-corpus PE assembly, provider isolation or an end-to-end RE/PE loop.

## Potential static pre-packaging savings

Use one order-preserving map for both sides, preserving every retained coordinate and its original overlaps. The analyzer verified that every declared input/output window remains contiguous and retains its length under this hypothetical map. It did not rewrite the corpus, external providers, histories or engine implementation.

| Packaging scope | Cells retained per shared space | Removed from comparison span | Conditional reduction |
|---|---:|---:|---:|
| Canonical machine windows only | 12,708 | 7,498 of 20,206 | 37.11% |
| Canonical + localAI machine windows | 12,868 | 7,338 of 20,206 | 36.32% |
| Actual loaded machine windows | 12,880 | 7,326 of 20,206 | 36.26% |
| Also preserve the complete declared non-clone reserved bands and service lanes | 15,279 | 4,927 of 20,206 | **24.38%** |

At eight bytes per numeric cell, a dense ISRE/OSRE pair of 20,206 cells per side is **323,296 bytes**. The canonical machine-only map would be **203,328 bytes**, a difference of **119,968 bytes per pair**. The non-clone infrastructure-aware map would be **244,464 bytes**, a difference of **78,832 bytes per pair**. These are arithmetic payload estimates, not measured process RSS, CPU, compressed-wire or runtime-performance improvements.

The 65,536-cell clone reservation starts at 20,480 and extends to 86,016. It is a separate capacity scenario, **not the current runtime's 20,206-cell dense allocation**; no clones were active at the preflight. If that entire pool and all infrastructure must be retained and relocated, 80,815 coordinates remain against a hypothetical dense 86,016-cell span: only 6.05% savings. If high-address infrastructure is fixed and must remain addressable in one dense vector, removing lower holes alone yields **no dense-length saving**. A sparse representation or a complete translation boundary would then be needed.

## Recommendation and next decision

Keep #1267 on hold. The initial numbers justify a **closed-corpus static packaging experiment**, without first adopting the dynamic epoch/protocol changes.

1. Choose the package envelope: canonical corpus, localAI definitions, provider lanes, notification band, and an explicit clone policy. The 24.38% scenario is the narrower initial estimate, subject to external reference audit.
2. Inventory every reference: machine windows, Sources, buses, arbitration cells, provider mappings, projections, clone layouts, transport/dense dimensions, snapshots and K-lines. Fixed-address consumers must be translated or retained. Do not remove a referenced cell because it was unchanged in this run.
3. Generate a versioned original-to-packed map and inverse, corpus and configuration hashes, and a package manifest. Preserve original definitions and historical coordinate maps. Package only a named closed corpus; reject incompatible loads instead of silently extending or misinterpreting it.
4. Run the same full-corpus input schedule through original and packed forms on **go-1**, comparing outputs, matching events, arbitration, assertion/held state, provenance and history after inverse mapping. Run broader/adversarial schedules before making any claim of unused semantic cells.
5. Measure actual memory, wire size and step timing. Only then decide whether savings justify a production pre-packager or further longitudinal instrumentation.

This report does not approve that implementation, modify the owner-held spec, close the ten allocator findings, certify five-voter parity or reopen V0.0.3.

## Reproduction and evidence

From the CI repository root, the static analyzer is dependency-free and read-only:

```sh
python3 scripts/analysis/corpus-sparsity.py \
  --canonical ../RealityEngine_Machines/machines \
  --extra ../localAIStack/data/machines \
  --allocation ../RealityEngine_Machines/domains/region-allocation.json \
  --out /tmp/full-corpus-declared-coverage.json
```

The live sampler is [observe-go1-sparsity.py](../../../scripts/analysis/observe-go1-sparsity.py). It requires an already fully loaded go-1, a coordinated live window, and explicit `--execute`; it advances RE state and writes raw runtime records into a new task-owned directory. It does not load machines or start PE Sources. Use `--help` before any rerun. The initial executed sampler and load log are preserved with the historical raw evidence; the portable CLI is a parameterized successor, not a claim that a second live run occurred.

Portable results: [declared coverage and all source hashes](declared-coverage.json), [bounded observation aggregates](bounded-observations.json), and [source revisions/raw-evidence commitments](evidence-index.json). Independent interval-sweep calculations verified all six canonical/canonical+localAI coverage totals. Saved-pair replay independently verified the observation totals and contiguous step range. Owner spec/YAML hashes matched the pre-study baseline afterward.

Raw machine exports, PE state, execution logs and paired runtime records remain locally retained under `.ei-task-runs/full-corpus-sparsity-20270102`; raw runtime state is **not published**. The evidence index commits to those bytes but does not make them remotely accessible. Source checkout revisions are recorded; the live Go binary was not independently build-attested. This limits independent reproduction of the exact observed runtime, not the static measurement from the hashed corpus.

The full corpus remains loaded on go-1 after the study, with its resulting step state and histories retained. No reset, unload or restoration was performed. The runtime slot is released for coordinated follow-up; the automatic PE loop remains stopped as found.
