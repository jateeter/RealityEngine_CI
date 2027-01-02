#!/usr/bin/env python3
"""Read-only declared-coverage measurement; no loader or mutation inference.

Outputs coordinate unions, holes and hypothetical order-preserving packing.
Every declared window is retained, including don't-care/constant cells.
Run against the full canonical corpus; --extra adds separately owned machines.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path


def runs(cells):
    result = []
    for x in sorted(cells):
        if result and x == result[-1][0] + result[-1][1]:
            result[-1][1] += 1
        else:
            result.append([x, 1])
    return result


def measure(records, infrastructure):
    sides = {side: set() for side in ('input', 'output')}
    totals = Counter()
    per_domain = {}
    duplicates = Counter(r['machine']['name'] for r in records)
    declared_outputs = set()
    varying_outputs = set()
    all_values = {}
    for record in records:
        m = record['machine']
        domain = record['domain']
        ds = per_domain.setdefault(domain, {'machines': 0, 'input': set(), 'output': set()})
        ds['machines'] += 1
        for side in sides:
            region = m['perceptualMapping'][side]
            offset, length = region['offset'], region['length']
            assert type(offset) is int and type(length) is int and offset >= 0 and length > 0
            cells = set(range(offset, offset + length))
            sides[side].update(cells)
            totals[side] += length
            ds[side].update(cells)
        region = m['perceptualMapping']['output']
        values = {}
        for sequence in m['sequences']:
            for event in sequence['events']:
                for out in event.get('outputEvents', []):
                    vector = out['vector']
                    assert len(vector) == region['length'], record['path']
                    for i, value in enumerate(vector):
                        values.setdefault(i, set()).add(json.dumps(value, sort_keys=True))
        for i, vals in values.items():
            cell = region['offset'] + i
            declared_outputs.add(cell)
            all_values.setdefault(cell, set()).update(vals)
            if len(vals) > 1:
                varying_outputs.add(cell)
    union = sides['input'] | sides['output']
    dimension = max(7680, max(union, default=-1) + 1)
    def stats(cells):
        holes = set(range(dimension)) - cells
        return {'coveredCells': len(cells), 'holeCells': len(holes),
                'holePercent': round(100 * len(holes) / dimension, 4),
                'ranges': runs(cells), 'holes': runs(holes)}
    infra_cells = set()
    infra_ranges = []
    for r in infrastructure:
        cells = set(range(r['offset'], r['offset'] + r['length']))
        infra_cells |= cells
        infra_ranges.append(r)
    retained = union | infra_cells
    conservative_dimension = max(dimension, max(retained, default=-1) + 1)
    nonclone = set()
    for r in infrastructure:
        if r['id'] != 'engine-clone-space':
            nonclone.update(range(r['offset'], r['offset'] + r['length']))
    nonclone_retained = union | nonclone
    longest = sorted(runs(set(range(dimension)) - union), key=lambda r: (-r[1], r[0]))[:12]
    # A single monotonic coordinate map preserves existing interval overlaps.
    mapping = {old: new for new, old in enumerate(sorted(union))}
    for record in records:
        for region in record['machine']['perceptualMapping'].values():
            if isinstance(region, dict) and 'offset' in region and 'length' in region:
                xs = [mapping[x] for x in range(region['offset'], region['offset'] + region['length'])]
                assert xs == list(range(xs[0], xs[0] + len(xs)))
    return {'machineCount': len(records), 'duplicateNames': {k:v for k,v in duplicates.items() if v > 1},
            'denseDimensionFloor7680': dimension,
            'input': stats(sides['input']), 'output': stats(sides['output']),
            'combined': stats(union), 'largestCombinedHoles': longest,
            'summedWindowLengths': dict(totals),
            'crossSideOverlapCells': len(sides['input'] & sides['output']),
            'outputDeclarations': {'withLiteralOutputs': len(declared_outputs),
                'varyingWithinAtLeastOneMachine': len(varying_outputs),
                'varyingAcrossAnyWriter': sum(len(v) > 1 for v in all_values.values()),
                'limitation': 'Static output alphabets only; not reachability, observed writes or mutations.'},
            'packing': {'sameMapBothSidesCells': len(union),
                'sameMapBothSidesSavingsPercent': round(100*(dimension-len(union))/dimension,4),
                'engineFloorRetainedCells': max(7680,len(union)),
                'engineFloorSavingsPercent': round(100*(dimension-max(7680,len(union)))/dimension,4),
                'sharedMapVerifiedEachDeclaredWindowContiguous': True,
                'float64BytesPerDensePair': 2*dimension*8,
                'hypotheticalFloat64BytesPerPackedPair': 2*len(union)*8,
                'allInfrastructureRelocatableCells': len(retained),
                'allInfrastructureRelocatableSavingsPercent': round(100*(conservative_dimension-len(retained))/conservative_dimension,4),
                'infrastructureHighWaterDimension': conservative_dimension,
                'noncloneInfrastructureRetainedCells': len(nonclone_retained),
                'noncloneInfrastructureSavingsCells': dimension-len(nonclone_retained),
                'noncloneInfrastructureSavingsPercent': round(100*(dimension-len(nonclone_retained))/dimension,4),
                'fixedInfrastructureDenseSavingsCells': 0,
                'infrastructureRanges': infra_ranges,
                'limitation': 'Hypothetical coordinate packing, not deployed savings. All references must be rewritten; fixed high-address infrastructure prevents shrinking a dense vector.'},
            'perDomain': {k:{'machines':v['machines'], 'inputCells':len(v['input']), 'outputCells':len(v['output']), 'combinedCells':len(v['input']|v['output'])} for k,v in sorted(per_domain.items())}}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--canonical', type=Path, required=True)
    ap.add_argument('--extra', type=Path)
    ap.add_argument('--allocation', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    records = []
    manifest = []
    canonical_count = 0
    for label, root in [('canonical', args.canonical), ('localAI', args.extra)]:
        if root is None:
            continue
        for path in sorted(root.rglob('*.json')):
            raw = path.read_bytes()
            doc = json.loads(raw)
            m = doc['machine']
            rel = path.relative_to(root).as_posix()
            domain = rel.split('/')[1] if label == 'canonical' and rel.startswith('domains/') else label
            records.append({'path': str(path), 'machine':m, 'domain':domain})
            manifest.append({'scope':label, 'path':rel, 'sha256':hashlib.sha256(raw).hexdigest(), 'name':m['name']})
        if label == 'canonical':
            canonical_count = len(records)
    allocation = json.loads(args.allocation.read_bytes())
    infrastructure = allocation['reservedBands'] + allocation['serviceLanes']
    result = {'schemaVersion':1, 'measurement':'FULL_CORPUS_STATIC_DECLARED_COVERAGE',
              'scope':'V0.0.4; V0.0.3 closed; #1267 on hold',
              'canonical':measure(records[:canonical_count], infrastructure),
              'canonicalPlusLocalAI':measure(records, infrastructure),
              'inputManifest':manifest, 'inputManifestSHA256': hashlib.sha256(json.dumps(manifest,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
              'observedMutationCoverage':'NOT_MEASURED_BY_THIS_STATIC_ANALYZER',
              'safeRemovalAuthorization':False}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:{x:v[x] for x in ('machineCount','denseDimensionFloor7680','packing')} for k,v in result.items() if k in ('canonical','canonicalPlusLocalAI')},indent=2))


if __name__ == '__main__':
    main()
