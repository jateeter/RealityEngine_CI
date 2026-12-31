/**
 * The declared parity surface, tested against the payloads that produced #321.
 *
 * The fixtures are the real bodies captured by the failing hosted run
 * (E2E Tests 34249753784, job 102151603962), trimmed to the fields under test.
 * A rule that classified those two responses correctly by accident — because a
 * hand-written fixture happened to be shaped conveniently — would be worth
 * nothing, so the shapes here are the ones the runtimes actually emitted.
 *
 * Run: node --test scripts/tests/parity-surface.test.mjs
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';

import {
  compareSurface,
  isDeclared,
  project,
  ruleFor,
  shapeOnlyKeys,
  unanimousSilence,
  DEFAULT_RULE,
  RUNTIMES,
} from '../../e2e/lib/parity-surface.ts';

/** A capture as the spec builds one, from a JSON literal. */
function capture(value, status = 200) {
  const body = Buffer.from(typeof value === 'string' ? value : JSON.stringify(value), 'utf8');
  return { status, body, sha256: crypto.createHash('sha256').update(body).digest('hex') };
}

function agreeing(value) {
  return Object.fromEntries(RUNTIMES.map(r => [r, capture(value)]));
}

test('the voting set is the five voters, 5-of-5 (QUORUM_CONTRACT.md section 1)', () => {
  assert.deepEqual([...RUNTIMES].sort(), ['cpp', 'go', 'lsp', 'rust', 'scala']);
});

test('control-plane routes are observed, never compared', () => {
  for (const signature of [
    'GET /api/engines',
    'GET /api/engines/lsp-1/health',
    'POST /api/engines/active',
    // Explicit instance probes (Manager#494): the path names an instance.
    'GET /api/engine/cpp-1/health',
    'GET /api/engine/go-1/clock',
  ]) {
    assert.equal(ruleFor(signature).compare, 'observed', signature);
  }

  // Observed means observed even when the payloads plainly differ: these vary
  // by selected instance by design.
  const finding = compareSurface('GET /api/engines', {
    lsp: capture({ active: 'lsp-1' }),
    scala: capture({ active: 'scala-1' }),
    cpp: capture({ active: 'cpp-1' }),
    rust: capture({ active: 'rust-1' }),
    go: capture({ active: 'go-1' }),
  });
  assert.equal(finding, null);
});

test('an undeclared surface is byte-compared, not waved through', () => {
  const signature = 'GET /api/some/route/nobody/classified';
  assert.equal(isDeclared(signature), false);
  assert.equal(ruleFor(signature), DEFAULT_RULE);
  assert.equal(ruleFor(signature).compare, 'bytes');

  assert.equal(compareSurface(signature, agreeing({ a: 1 })), null);

  const finding = compareSurface(signature, {
    lsp: capture({ a: 1 }),
    scala: capture({ a: 2 }),
    cpp: capture({ a: 1 }),
    rust: capture({ a: 1 }),
    go: capture({ a: 1 }),
  });
  assert.ok(finding, 'a differing undeclared surface must still fail');
  assert.equal(finding.undeclared, true);
});

test('bytes surfaces catch presentation differences, not only value ones', () => {
  // Same content, different key order. Uniform presentation is part of the API,
  // so this is a divergence and must be reported as one.
  const finding = compareSurface('GET /api/pe/sources', {
    lsp: capture('{"a":1,"b":2}'),
    scala: capture('{"b":2,"a":1}'),
    cpp: capture('{"a":1,"b":2}'),
    rust: capture('{"a":1,"b":2}'),
    go: capture('{"a":1,"b":2}'),
  });
  assert.ok(finding);
  assert.equal(finding.compare, 'bytes');
});

test('#321: bootstrap-from-machines agrees once the history-dependent counters are dropped', () => {
  const signature = 'POST /api/pe/sources/bootstrap-from-machines';
  assert.equal(ruleFor(signature).compare, 'projection');

  // Verbatim from the failed run: lsp created what cpp and scala skipped,
  // because lsp's reset discards its sources and cpp's keeps them (#163).
  const lsp = capture({ created: 17, errors: [], machinesSeen: 17, skipped: 0, success: true });
  const settled = capture({ created: 0, errors: [], machinesSeen: 17, skipped: 17, success: true });

  assert.equal(compareSurface(signature, { lsp, scala: settled, cpp: settled, rust: settled, go: settled }), null);
});

test('the bootstrap allowance drops the counters and nothing else', () => {
  const signature = 'POST /api/pe/sources/bootstrap-from-machines';
  const rule = ruleFor(signature);

  assert.deepEqual(rule.historyDependent, ['created', 'skipped']);
  assert.equal(
    project(capture({ created: 1, machinesSeen: 17, skipped: 0, success: true }).body, rule).text,
    JSON.stringify({ machinesSeen: 17, success: true }),
  );

  // A real disagreement on the surface those counters sit beside still fails:
  // the allowance is two named keys, not the response.
  const finding = compareSurface(signature, {
    lsp: capture({ created: 17, errors: [], machinesSeen: 17, skipped: 0, success: true }),
    scala: capture({ created: 0, errors: [], machinesSeen: 16, skipped: 16, success: true }),
    cpp: capture({ created: 0, errors: [], machinesSeen: 17, skipped: 17, success: true }),
    rust: capture({ created: 0, errors: [], machinesSeen: 17, skipped: 17, success: true }),
    go: capture({ created: 0, errors: [], machinesSeen: 17, skipped: 17, success: true }),
  });
  assert.ok(finding, 'a machinesSeen disagreement must survive the allowance');
  assert.deepEqual(finding.allowances, ['created', 'skipped']);
});

test('#321: /api/machines fails on a dropped initialEventIds, and names the key', () => {
  const signature = 'GET /api/machines';
  const rule = ruleFor(signature);

  // Not an allowance. The Scala PE reads this key off this route for
  // provenance(), so filtering it would hide a gap that has a consumer.
  // CPP#91 and LSP#105 closed the original divergence; this fixture is the
  // regression guard, holding the #321 payloads so a rule change that would
  // re-hide the key fails here.
  assert.equal(rule.boundaryFiltered, undefined);
  assert.equal(rule.historyDependent, undefined);

  const summary = { machines: [{ name: 'Arbitration Reader', sequences: [{ id: 'arb-c', name: 'C' }] }] };
  const withIds = {
    machines: [
      {
        name: 'Arbitration Reader',
        sequences: [{ id: 'arb-c', name: 'C', initialEventIds: ['arb-c-event-zero'] }],
      },
    ],
  };

  const finding = compareSurface(signature, {
    lsp: capture(summary),
    scala: capture(withIds),
    cpp: capture(summary),
    rust: capture(summary),
    go: capture(summary),
  });
  assert.ok(finding, 'a runtime dropping the key must fail');
  assert.deepEqual(finding.shapeOnly, {
    scala: ['machines[].sequences[].initialEventIds'],
  });

  // And it passes now that cpp and lsp emit the key, which is the live state.
  assert.equal(compareSurface(signature, agreeing(withIds)), null);
});

test('shape-only keys are found below the top level', () => {
  // The bug this guards is #281: a top-level-only walk reported nothing while
  // the divergent key sat one level down.
  assert.deepEqual(
    shapeOnlyKeys({
      lsp: { step: { mergeBatch: [{ values: [1] }] } },
      scala: { step: { mergeBatch: [{ values: [1], valuesPacked: 'AA==' }] } },
    }),
    { scala: ['step.mergeBatch[].valuesPacked'] },
  );
});

test('a projection rule on a non-JSON body falls back to bytes', () => {
  const signature = 'GET /api/machines';
  const finding = compareSurface(signature, {
    lsp: capture('not json'),
    scala: capture('not json either'),
    cpp: capture('not json'),
    rust: capture('not json'),
    go: capture('not json'),
  });
  assert.ok(finding, 'an unparseable body must compare as bytes, not as nothing');
});

// ---------------------------------------------------------------------------
// Quorum is N-of-N over the voters (5-of-5) — docs/QUORUM_CONTRACT.md
// ---------------------------------------------------------------------------

test('one dissenter among five is a finding, not a majority with an outlier', () => {
  // The #349 shape, at 5-of-5: four runtimes agree, one does not. Under a
  // majority rule this reads as consensus with a deviant. It must read as a
  // disagreement, and the finding must carry every emission — not four
  // measured against a designated reference.
  const finding = compareSurface('GET /api/machine-graph', {
    lsp: capture({ edges: ['a->b', 'b->c'] }),
    scala: capture({ edges: ['a->b', 'b->c'] }),
    cpp: capture({ edges: ['b->c', 'a->b'] }),
    rust: capture({ edges: ['a->b', 'b->c'] }),
    go: capture({ edges: ['a->b', 'b->c'] }),
  });

  assert.ok(finding, 'a 4-1 split must produce a finding');
  // Every runtime is represented. Nothing in the record names a reference,
  // a baseline, a majority or a divergent party.
  for (const runtime of RUNTIMES) {
    assert.ok(finding.sha256[runtime], `${runtime} must be in the record`);
    assert.ok(finding.byteLength[runtime] > 0, `${runtime} byte length`);
  }
  const serialized = JSON.stringify(finding);
  for (const banned of ['baseline', 'reference', 'majority', 'divergent']) {
    assert.ok(
      !serialized.toLowerCase().includes(banned),
      `the finding must not frame the split in terms of "${banned}"`,
    );
  }
});

test('a split is reported identically whichever runtime is the odd one out', () => {
  // Symmetry is the property, and it is the one a designated baseline breaks.
  // Each voter in turn dissents, the promoted ones included.
  const odd = dissenter => JSON.stringify(compareSurface('GET /api/machine-graph',
    Object.fromEntries(RUNTIMES.map(r => [r, capture({ e: r === dissenter ? 2 : 1 })])))?.status);
  const verdicts = RUNTIMES.map(odd);
  assert.ok(verdicts.every(v => v !== undefined), 'every single dissent is a finding');
  assert.equal(new Set(verdicts).size, 1, 'the verdict must not depend on which runtime dissents');
});

test('unanimous refusal is a reportable result, not a quiet pass', () => {
  const captures = Object.fromEntries(RUNTIMES.map(r => [r, capture({ error: 'not found' }, 404)]));

  // The comparison is right to find nothing: they agree.
  assert.equal(compareSurface('GET /api/scxml/export', captures), null);

  // But the agreement means "nobody implements this shape", and that is the
  // information worth keeping (QUORUM_CONTRACT §3).
  const silence = unanimousSilence('GET /api/scxml/export', captures);
  assert.ok(silence, 'unanimous non-2xx must be surfaced');
  assert.equal(silence.status, 404);
  assert.equal(silence.signature, 'GET /api/scxml/export');
});

test('unanimous success is not silence, and a split refusal is not unanimous', () => {
  assert.equal(unanimousSilence('GET /api/machines', agreeing({ machines: [] })), null);
  assert.equal(
    unanimousSilence('GET /api/machines', {
      lsp: capture({}, 404),
      scala: capture({}, 404),
      cpp: capture({}, 200),
      rust: capture({}, 404),
      go: capture({}, 404),
    }),
    null,
    'a split status is a disagreement for compareSurface to report, not silence',
  );
});

test('#610: health endpoints compare status while ignoring per-call timestamp and per-runtime version', () => {
  for (const sig of ['GET /api/health', 'GET /api/pe/health']) {
    assert.equal(ruleFor(sig).compare, 'projection', sig);
    assert.deepEqual(ruleFor(sig).historyDependent, ['timestamp', 'version'], sig);
    const ok = compareSurface(sig, {
      lsp: capture({ status: 'healthy', timestamp: 1748000000001, version: '0.1.0' }),
      scala: capture({ status: 'healthy', timestamp: 1748000000002, version: '1.0.0' }),
      cpp: capture({ status: 'healthy', timestamp: 1748000000003, version: '1.0.0' }),
      rust: capture({ status: 'healthy', timestamp: 1748000000004, version: '0.1.0' }),
      go: capture({ status: 'healthy', timestamp: 1748000000005, version: '0.0.3-dev' }),
    });
    assert.equal(ok, null, `${sig}: agreeing status with differing timestamp/version should pass`);

    const split = compareSurface(sig, {
      lsp: capture({ status: 'healthy', timestamp: 1, version: '0.1.0' }),
      scala: capture({ status: 'degraded', timestamp: 2, version: '1.0.0' }),
      cpp: capture({ status: 'healthy', timestamp: 3, version: '1.0.0' }),
      rust: capture({ status: 'healthy', timestamp: 4, version: '0.1.0' }),
      go: capture({ status: 'healthy', timestamp: 5, version: '0.0.3-dev' }),
    });
    assert.ok(split, `${sig}: differing status must still fail`);
  }
});

// Exact response bodies from the failed all-voter run, preserved with hashes.
const captured52134625132 = (name) => fs.readFileSync(
  new URL(`./fixtures/shared-core-52134625132/${name}.json`, import.meta.url));

test('#1185: active events agree as a multiset on the captured five-voter failure', () => {
  const a = captured52134625132('lsp-engine_active');
  const b = captured52134625132('rust-engine_active');
  assert.notDeepEqual(a, b, 'the original wire responses differ');
  const bodies = agreeing(JSON.parse(a));
  bodies.rust = capture(b.toString());
  bodies.go = capture(b.toString());
  assert.equal(compareSurface('GET /api/engine/active', bodies), null);
  assert.deepEqual(ruleFor('GET /api/engine/active').unorderedArrays, ['activeEvents']);
  for (const mutate of [
    x => x.activeEvents.pop(),
    x => x.activeEvents.push(x.activeEvents[0]),
    x => { x.activeEvents[0].vector.id = 'changed-corpus-event'; },
    x => { x.activeEvents[0].vector.elements[0].value = 0.75; },
    x => { x.activeEvents[0].vector.elements.reverse(); },
  ]) {
    const changed = JSON.parse(b);
    mutate(changed);
    assert.ok(compareSurface('GET /api/engine/active', { ...bodies, go: capture(changed) }),
      'membership, multiplicity, identity, values and nested order must still fail');
  }
});

test('#1185: PE dimensions and trailing zero cells remain strictly compared', () => {
  const a = JSON.parse(captured52134625132('lsp-pe_state'));
  const b = JSON.parse(captured52134625132('rust-pe_state'));
  assert.equal(a.perceptionDimension, 16942);
  assert.equal(b.perceptionDimension, 18993);
  assert.equal(ruleFor('GET /api/pe/state').compare, 'bytes');
  assert.ok(compareSurface('GET /api/pe/state', { ...agreeing(a), rust: capture(b) }));
});

// #1226: the A2A and integrations status routes are compared (owner ruling,
// 2026-12-29). Bodies captured by run 52405991237, preserved with hashes.
const captured52405991237 = (name) => fs.readFileSync(
  new URL(`./fixtures/shared-core-52405991237/${name}.json`, import.meta.url));

test('#1226: fixture bodies match their recorded provenance', () => {
  const prov = JSON.parse(captured52405991237('provenance'));
  for (const f of prov.files) {
    const body = captured52405991237(f.file.replace(/\.json$/, ''));
    assert.equal(crypto.createHash('sha256').update(body).digest('hex'), f.sha256, f.file);
  }
});

test('#1226: a2a/status is compared, allowing only instanceUuid; integrations/status is bytes', () => {
  const a2a = ruleFor('GET /api/pe/integrations/a2a/status');
  assert.equal(a2a.compare, 'projection');
  assert.deepEqual(a2a.historyDependent, ['instanceUuid']);
  assert.equal(a2a.boundaryFiltered, undefined);
  assert.ok(isDeclared('GET /api/pe/integrations/a2a/status'));
  assert.equal(ruleFor('GET /api/pe/integrations/status').compare, 'bytes');
  assert.ok(isDeclared('GET /api/pe/integrations/status'));
});

test('#1226: the captured 2-3 split fails, naming the digest split and the shape gaps', () => {
  const captures = Object.fromEntries(RUNTIMES.map(r => [r, {
    status: 200,
    body: captured52405991237(`a2a-status-${r}`),
    sha256: '',
  }]));
  const finding = compareSurface('GET /api/pe/integrations/a2a/status', captures);
  assert.ok(finding, 'the captured split must be a finding');
  assert.deepEqual(finding.allowances, ['instanceUuid']);
  assert.ok(finding.shapeOnly.rust.includes('policyError'), JSON.stringify(finding.shapeOnly));
  assert.ok(finding.shapeOnly.cpp.includes('agbom.boundaryTlsProfile'), JSON.stringify(finding.shapeOnly));
  assert.ok(finding.shapeOnly.scala.includes('telemetry.ingressTotal'), JSON.stringify(finding.shapeOnly));
});

/** The SURFACE_SPEC shape: the union of today's fields, built from the captures. */
function conformingA2aStatus(runtime) {
  const cpp = JSON.parse(captured52405991237('a2a-status-cpp'));
  const go = JSON.parse(captured52405991237('a2a-status-go'));
  const own = JSON.parse(captured52405991237(`a2a-status-${runtime}`));
  const sorted = (o) => Object.fromEntries(Object.keys(o).sort().map(k => [k, o[k]]));
  return sorted({
    ...go,
    instanceUuid: own.instanceUuid,
    policyDigest: 'f01637e5cc69704e65bab224499794708f55abb727ef1cdb955190055963d348',
    agbom: sorted({ ...cpp.agbom, ...go.agbom,
      policyDigest: 'f01637e5cc69704e65bab224499794708f55abb727ef1cdb955190055963d348' }),
    telemetry: sorted({ ...cpp.telemetry, ...go.telemetry }),
  });
}

test('#1226: conforming bodies agree although each instance has its own instanceUuid', () => {
  const captures = Object.fromEntries(RUNTIMES.map(r => [r, capture(conformingA2aStatus(r))]));
  for (const r of RUNTIMES) assert.notEqual(JSON.parse(captures[r].body).instanceUuid, undefined, r);
  assert.equal(new Set(RUNTIMES.map(r => JSON.parse(captures[r].body).instanceUuid)).size, RUNTIMES.length);
  assert.equal(compareSurface('GET /api/pe/integrations/a2a/status', captures), null);
});

test('#1226: one voter on another default policy is a finding, and so is a counter', () => {
  for (const mutate of [
    (b) => ({ ...b, policyDigest: '280b06ae8cefb1d30603c535b08ce135e167ba7436828ad740e56f1ea21f1cff' }),
    (b) => ({ ...b, telemetry: { ...b.telemetry, decisionsAsk: 1 } }),
  ]) {
    const captures = Object.fromEntries(RUNTIMES.map(r => [r,
      capture(r === 'go' ? mutate(conformingA2aStatus(r)) : conformingA2aStatus(r))]));
    assert.ok(compareSurface('GET /api/pe/integrations/a2a/status', captures));
  }
});
