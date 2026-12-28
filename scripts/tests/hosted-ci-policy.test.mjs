import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const workflow = fs.readFileSync(new URL('../../.github/workflows/e2e-tests.yml', import.meta.url), 'utf8');
const parityJob = 'multi-engine-and-parity-tests';
const staticJobs = ['shellcheck', 'dockerfile-security', 'surface-spec-drift',
  'corpus-gates', 'scripts-unit-tests', 'dry-run-validate'];

function jobSource(name) {
  const start = workflow.indexOf(`  ${name}:\n`);
  assert.notEqual(start, -1, `missing job ${name}`);
  const rest = workflow.slice(start + 1);
  const next = rest.search(/^  [a-zA-Z0-9_-]+:\n/m);
  return workflow.slice(start, next < 0 ? undefined : start + 1 + next);
}

// Execute the actual github-script body. No duplicated summary implementation,
// external dependencies, live runtimes, downloads or GitHub writes are involved.
function summarySource(needs) {
  const summary = jobSource('test-summary');
  const marker = '          script: |\n';
  const start = summary.indexOf(marker);
  assert.notEqual(start, -1);
  const lines = [];
  for (const line of summary.slice(start + marker.length).split('\n')) {
    if (line.trim() && !line.startsWith('            ')) break;
    lines.push(line.slice(12));
  }
  const source = lines.join('\n').replace('${{ toJSON(needs) }}', JSON.stringify(needs));
  assert.ok(!source.includes('${{'), 'unexpected unresolved workflow expression');
  return source;
}

function needsFor(event, changes = {}) {
  return Object.fromEntries([...staticJobs.map(name => [name, { result: 'success' }]),
    [parityJob, { result: event === 'workflow_dispatch' ? 'success' : 'skipped' }],
    ...Object.entries(changes).map(([name, result]) => [name, { result }])]);
}

async function runSummary(event, { changes, needs, artifact = true, results,
  rawResults } = {}) {
  const outcome = { markdown: '', failures: [], existsChecks: 0, reads: 0, written: false };
  const core = {
    setFailed(message) { outcome.failures.push(message); },
    summary: {
      addRaw(value) { outcome.markdown += value; return this; },
      async write() { outcome.written = true; },
    },
  };
  const mockFs = {
    existsSync(path) {
      assert.equal(path, 'parity-results/tri-runtime-results.json');
      outcome.existsChecks++;
      return artifact;
    },
    readFileSync(path, encoding) {
      assert.equal(path, 'parity-results/tri-runtime-results.json');
      assert.equal(encoding, 'utf8');
      outcome.reads++;
      return rawResults ?? JSON.stringify(results ?? {
        stats: { expected: 1, unexpected: 0, skipped: 0, flaky: 0, duration: 1000 },
      });
    },
  };
  const source = summarySource(needs ?? needsFor(event, changes));
  await new vm.Script(`(async () => {\n${source}\n})()`).runInNewContext({
    core, process: { env: { GITHUB_EVENT_NAME: event } },
    require(name) { assert.equal(name, 'fs'); return mockFs; },
  });
  assert.equal(outcome.written, true);
  return outcome;
}

test('only explicit dispatch can schedule the runtime parity job', () => {
  assert.match(workflow, /^  pull_request:/m);
  assert.match(workflow, /^  push:/m);
  assert.match(workflow, /^  workflow_dispatch:/m);
  assert.match(jobSource(parityJob), /^    if: github\.event_name == 'workflow_dispatch'$/m);
  for (const name of staticJobs) {
    assert.doesNotMatch(jobSource(name).split('    steps:')[0], /^    if:/m,
      `${name} must remain automatic`);
  }
  assert.match(jobSource('test-summary'), /^    if: always\(\)$/m);
  assert.match(jobSource('test-summary'), /needs:.*multi-engine-and-parity-tests/);
});

test('automatic runs do not download runtime artifacts; manual download matches the producer', () => {
  const summary = jobSource('test-summary');
  assert.match(summary, /name: Download test results\n        if: github\.event_name == 'workflow_dispatch'/);
  const artifact = jobSource(parityJob).match(/name: Upload all-voter parity result[\s\S]*?name: ([^\n]+)/)?.[1];
  assert.equal(artifact, 'all-voter-parity-result');
  assert.ok(summary.includes(`name: ${artifact}`));
  assert.match(summary, /name: all-voter-parity-result\n          path: parity-results/);
  assert.match(jobSource(parityJob), /name: all-voter-parity-result\n          path: RealityEngine_CI\/tri-runtime-results.json\n          if-no-files-found: error/);
  assert.ok(jobSource(parityJob).includes('RealityEngine_CI/tri-runtime-results.json'));
});

for (const event of ['pull_request', 'push']) {
  test(`${event}: intentional runtime skip passes without claiming a parity result`, async () => {
    const result = await runSummary(event, { artifact: false });
    assert.deepEqual(result.failures, []);
    assert.match(result.markdown, /not requested \(on demand\)/);
    assert.match(result.markdown, /No parity pass or spec count is claimed/);
    assert.equal(result.existsChecks, 0);
    assert.equal(result.reads, 0);
    assert.doesNotMatch(result.markdown, /artifact.*missing|did not run to completion/i);
  });
}

test('automatic runs ignore stale runtime artifacts', async () => {
  const result = await runSummary('pull_request', { rawResults: 'stale invalid JSON' });
  assert.deepEqual(result.failures, []);
  assert.equal(result.existsChecks, 0);
});

for (const status of ['failure', 'cancelled', 'skipped']) {
  test(`automatic ${status} of a static check is never waived`, async () => {
    const result = await runSummary('pull_request', { changes: { shellcheck: status } });
    assert.match(result.failures.join('\n'), /shellcheck/);
  });
}

test('manual dispatch consumes actual results after successful upstream jobs', async () => {
  const result = await runSummary('workflow_dispatch');
  assert.deepEqual(result.failures, []);
  assert.equal(result.reads, 1);
  assert.match(result.markdown, /\| Passed \| 1 \|/);
});

for (const status of ['failure', 'cancelled', 'skipped']) {
  test(`manual parity ${status} fails the summary`, async () => {
    const result = await runSummary('workflow_dispatch', { changes: { [parityJob]: status } });
    assert.match(result.failures.join('\n'), /multi-engine-and-parity-tests/);
  });
}

test('manual dispatch with a missing parity conclusion cannot pass', async () => {
  const needs = needsFor('workflow_dispatch');
  delete needs[parityJob];
  const result = await runSummary('workflow_dispatch', { needs });
  assert.match(result.failures.join('\n'), /no reported conclusion/);
});

test('manual dispatch without its result artifact cannot pass', async () => {
  const result = await runSummary('workflow_dispatch', { artifact: false });
  assert.match(result.failures.join('\n'), /results artifact is missing/);
});

test('failed specs cannot hide behind successful upstream jobs', async () => {
  const result = await runSummary('workflow_dispatch', {
    results: { stats: { expected: 0, unexpected: 1, skipped: 0, flaky: 0 } },
  });
  assert.match(result.failures.join('\n'), /parity execution\(s\) failed/);
});

test('malformed manual results fail rather than producing a green summary', async () => {
  await assert.rejects(runSummary('workflow_dispatch', { rawResults: 'not JSON' }), { name: 'SyntaxError' });
});

test('an unexpected automatic parity run is reported as a policy violation', async () => {
  const result = await runSummary('pull_request', { changes: { [parityJob]: 'success' } });
  assert.match(result.failures.join('\n'), /did not honor the on-demand policy/);
});

for (const stats of [
  { expected: 1, unexpected: 0, skipped: 1, flaky: 0 },
  { expected: 1, unexpected: 0, skipped: 0, flaky: 1 },
  { expected: 0, unexpected: 0, skipped: 0, flaky: 0 },
]) {
  test(`manual parity requires positive, skip/flake-free execution: ${JSON.stringify(stats)}`, async () => {
    const result = await runSummary('workflow_dispatch', { results: { stats } });
    assert.match(result.failures.join('\n'), /parity execution\(s\)/);
  });
}

test('missing execution statistics cannot be interpreted as a zero-test success', async () => {
  await assert.rejects(runSummary('workflow_dispatch', { results: {} }), /Invalid all-voter parity execution statistics/);
});
