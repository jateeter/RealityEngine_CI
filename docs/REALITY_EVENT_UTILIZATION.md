# Reality Event utilization: the baseline

Plan item A1, step 1 (CI#1076): how much of the Reality Event space the corpus
uses under today's static layout. The dynamic ISRE/OSRE allocator (the owner's
draft, CI#1267) is judged against these figures.

Measured 2026-12-31 at CI `0d03f790bcfd`, RealityEngine_Machines `52893f295324`
and localAIStack `a1e0129abc34`. The numbers are a dated measurement, not
constants: re-run the script to get today's.

```bash
python3 scripts/measure-reality-event-utilization.py \
  --machines ../RealityEngine_Machines/machines \
  --extra-dir ../localAIStack/data/machines \
  --manifest config/regression-corpus.txt \
  --manifest config/standard-deployment-corpus.txt \
  --json utilization.json
```

## What is measured

For the ISRE (machine input regions) and the OSRE (machine output regions):

| level | meaning |
|---|---|
| **extent** | the space a static layout needs: `max(offset + length)` over every region. This is the width the engines grow to (`GET /api/config` `eventDimension`; the regression corpus gives 16942/16944, matching the engines). |
| **reserved** | cells inside some machine's region: what static allocation holds for the corpus. |
| **tested** (ISRE) | cells some CES element tests, with a value other than the don't-care `-1` (SURFACE_SPEC 1.6.2). |
| **written** (OSRE) | cells some output event's vector writes, with a value other than `-1`. |
| **shared** | cells inside more than one machine's region. |
| **span** (per domain) | `max - min + 1` over a domain's reserved cells: what that domain occupies today. |

A domain is its corpus directory, `machines/domains/<name>/`. A machine's
metadata category is a finer label than its domain.

## Results

### By corpus

| corpus | machines | ISRE extent | ISRE reserved | ISRE tested | OSRE extent | OSRE reserved / written | shared (ISRE / OSRE) |
|---|---:|---:|---:|---:|---:|---:|---:|
| full corpus (`machines/`) | 1582 | 20203 | 9734 (48.2%) | 8384 (41.5%) | 20206 | 5776 (28.6%) | 448 / 270 |
| regression (`config/regression-corpus.txt`) | 29 | 16942 | 162 (0.96%) | 150 (0.89%) | 16944 | 86 (0.51%) | 0 / 2 |
| standard deployment (`config/standard-deployment-corpus.txt`) | 12 | 14384 | 86 (0.60%) | 86 (0.60%) | 14388 | 36 (0.25%) | 0 / 0 |

The regression manifest names three localAI machines (`rag_corrective_cycle`,
`session_rag_context`, `session_agent_context`), which live in
`localAIStack/data/machines`; `--extra-dir` resolves them.

### By domain, full corpus

| domain | machines | ISRE reserved | ISRE tested | ISRE span (from) | OSRE reserved | OSRE span |
|---|---:|---:|---:|---:|---:|---:|
| ifrs-accounting | 225 | 1800 | **450** | 2696 (8000) | 900 | 2692 |
| energy | 187 | 1221 | 1221 | 10810 (6000) | 748 | 10810 |
| transportation | 165 | 1038 | 1038 | 13263 (3243) | 660 | 13263 |
| built-space | 165 | 1022 | 1022 | 13438 (316) | 660 | 13438 |
| health-services | 220 | 840 | 840 | 13925 (1731) | 320 | 13929 |
| community-services | 113 | 729 | 729 | 13180 (920) | 452 | 13152 |
| legal-services | 110 | 700 | 700 | 13953 (2043) | 416 | 13949 |
| life-balance | 110 | 700 | 700 | 2113 (2843) | 440 | 4519 |
| agriculture | 71 | 436 | 436 | 13216 (0) | 280 | 13200 |
| health-personal | 43 | 403 | 403 | 14985 (1931) | 181 | 14979 |
| digital-logic | 69 | 343 | 343 | 15373 (1569) | 150 | 15371 |
| data-center | 65 | 342 | 342 | 12949 (1344) | 252 | 12944 |
| ai-governance-regime | 18 | 189 | 189 | 466 (19456) | 174 | 198 |
| ai-services | 10 | 74 | 74 | 16260 (256) | 60 | 16242 |
| threat-dynamics | 11 | 60 | 60 | 267 (19936) | 83 | 110 |

## What the figures say

1. **A deployment corpus uses under 1% of the space it occupies.** The
   regression corpus's 162 input cells sit across a 16942-cell extent, and the
   standard deployment's 86 across 14384. Packing them would shrink the ISRE by
   105x and 167x, and the OSRE by 197x and 400x. This is the owner's "under 2%"
   estimate (2026-12-28), and it is the gain dynamic allocation is for.
2. **The full corpus is not sparse.** All 1582 machines reserve 48% of a
   20203-cell extent. Packing everything resident gains about 2x on the ISRE and
   3.5x on the OSRE, not 100x. The gain comes from loading less, which is
   dynamic load and unload, not from the packing itself.
3. **Domains are scattered, not banded.** Ten of the 15 domains span more than
   10000 cells to hold at most 1221. A domain loaded alone today drags its whole
   span into the extent: the 12 standard-deployment machines need a
   14384-cell space because `digital-logic` and `data-center` each span about
   12800. Domain-relative addressing, a per-load relocation map, packs each
   domain to its reserved count. The three most recent domains
   (`ai-governance-regime`, `threat-dynamics`, `life-balance`) are already
   compact.
4. **IFRS tests a quarter of what it reserves.** Its CESs test 450 of 1800
   input cells; the rest are don't-care in every element. A packer working at
   region granularity keeps all 1800; one that packs only tested cells needs
   CES-relative addressing, which the draft does not propose. Every other
   domain tests every cell it reserves.
5. **Shared cells are real wiring.** The full corpus has 448 ISRE cells and
   270 OSRE cells inside more than one machine's region; the deployment
   corpora have almost none. This is the population Machines#557's "declared
   buses only" classifies; the draft's implicit overlap edges would make every
   one of them a live link (review on CI#1267, item A4). These counts are
   region overlap, so they are not directly the #557 review's 195-cell figure.

## Not measured here

- **Source lanes.** PE sources write cells no machine region holds, such as the
  service lanes in `RealityEngine_Machines/domains/region-allocation.json`
  (HealthKit 4300-4343, agent completion 4200, 4210). They are part of the ISRE
  the PE presents, and the allocator spec allocates them per `sourceMappingId`.
- **Clones, A2A lanes and TopK blocks.** All of these are allocated at run time.
- **Run-time density.** How many reserved cells carry a non-zero value per
  step. That needs a live drive, for example from the K-line store, and is the
  natural second measurement once the allocator exists.
- **Bus edges.** Which shared cells are declared buses and which are accidental
  overlaps; that is Machines#557's classification.
