import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

import {
  collectFollowerDiffs,
  extractOccurrenceLines,
  failureSignature,
  followerDiffTitle,
  followerRepoFor,
  issueTitle,
  parseFailingStages,
  partitionFailingStages,
  renderFollowerDiffBody,
  renderFollowerDiffComment,
  renderIssueBody,
} from '../lib/regression-issue-filer.mjs';

const SAMPLE_SUMMARY = [
  '# Regression Test Run gha-1-1',
  '',
  '- Status: `failed`',
  '',
  '## Results',
  '',
  '- Build: `passed`',
  '- Service readiness: `passed`',
  '- ISRE/OSRE trajectory parity: `failed`',
  '  - Failures: 2',
  '- Universal vectors (contract): `failed`',
  '  - Failures: 5',
  '- MQTT Yuma: `passed`',
  '- MCP: `passed`',
  '- Arbiter conformance: `not-run`',
  '- OpenClaw: `passed`',
  '- Deployment suite: `not-run`',
  '',
].join('\n');

test('parseFailingStages extracts only failed stages as stable slugs', () => {
  assert.deepEqual(
    parseFailingStages(SAMPLE_SUMMARY),
    ['trajectory-parity', 'universal-vectors']
  );
});

test('parseFailingStages returns an empty list when nothing failed', () => {
  const passing = SAMPLE_SUMMARY
    .replace('- ISRE/OSRE trajectory parity: `failed`', '- ISRE/OSRE trajectory parity: `passed`')
    .replace('- Universal vectors (contract): `failed`', '- Universal vectors (contract): `passed`');
  assert.deepEqual(parseFailingStages(passing), []);
});

test('failureSignature is stable regardless of input order and falls back when empty', () => {
  assert.equal(failureSignature(['universal-vectors', 'trajectory-parity']), 'trajectory-parity, universal-vectors');
  assert.equal(failureSignature(['trajectory-parity', 'universal-vectors']), 'trajectory-parity, universal-vectors');
  assert.equal(failureSignature([]), 'unspecified');
});

test('issueTitle keys the title on the failure signature, not a run id', () => {
  assert.equal(
    issueTitle(failureSignature(parseFailingStages(SAMPLE_SUMMARY))),
    'Regression failure: trajectory-parity, universal-vectors'
  );
});

test('two runs with the same failing stages produce the same title (dedup works)', () => {
  const firstRunSummary = SAMPLE_SUMMARY;
  const secondRunSummary = SAMPLE_SUMMARY.replace('gha-1-1', 'gha-2-1');
  const firstTitle = issueTitle(failureSignature(parseFailingStages(firstRunSummary)));
  const secondTitle = issueTitle(failureSignature(parseFailingStages(secondRunSummary)));
  assert.equal(firstTitle, secondTitle);
});

test('a run with a different failing stage set produces a different title', () => {
  const differentFailure = SAMPLE_SUMMARY
    .replace('- Universal vectors (contract): `failed`', '- Universal vectors (contract): `passed`')
    .replace('- MCP: `passed`', '- MCP: `failed`');
  const originalTitle = issueTitle(failureSignature(parseFailingStages(SAMPLE_SUMMARY)));
  const newTitle = issueTitle(failureSignature(parseFailingStages(differentFailure)));
  assert.notEqual(originalTitle, newTitle);
  assert.equal(newTitle, 'Regression failure: mcp, trajectory-parity');
});

test('renderIssueBody starts a single occurrence when there is no previous body', () => {
  const body = renderIssueBody({
    signature: 'trajectory-parity, universal-vectors',
    runId: 'gha-1-1',
    runUrl: 'https://example.test/runs/1',
    timestamp: '2026-09-03T00:00:00.000Z',
    summary: 'summary contents',
  });
  assert.match(body, /## Occurrences \(1\)/);
  assert.match(body, /- `gha-1-1` — https:\/\/example\.test\/runs\/1 — 2026-09-03T00:00:00\.000Z/);
  assert.equal(extractOccurrenceLines(body).length, 1);
});

test('renderIssueBody accumulates occurrences across updates instead of discarding history', () => {
  const first = renderIssueBody({
    signature: 'trajectory-parity, universal-vectors',
    runId: 'gha-1-1',
    runUrl: 'https://example.test/runs/1',
    timestamp: '2026-09-03T00:00:00.000Z',
    summary: 'first summary',
  });
  const second = renderIssueBody({
    signature: 'trajectory-parity, universal-vectors',
    runId: 'gha-2-1',
    runUrl: 'https://example.test/runs/2',
    timestamp: '2026-09-04T00:00:00.000Z',
    summary: 'second summary',
    previousBody: first,
  });
  assert.match(second, /## Occurrences \(2\)/);
  const occurrences = extractOccurrenceLines(second);
  assert.equal(occurrences.length, 2);
  assert.match(occurrences[0], /gha-2-1/);
  assert.match(occurrences[1], /gha-1-1/);
  assert.match(second, /second summary/);
  assert.doesNotMatch(second, /first summary/);

  const third = renderIssueBody({
    signature: 'trajectory-parity, universal-vectors',
    runId: 'gha-3-1',
    runUrl: 'https://example.test/runs/3',
    timestamp: '2026-09-05T00:00:00.000Z',
    summary: 'third summary',
    previousBody: second,
  });
  assert.match(third, /## Occurrences \(3\)/);
  assert.equal(extractOccurrenceLines(third).length, 3);
});

test('renderIssueBody caps the displayed occurrence list but keeps the true total in the heading', () => {
  let body;
  for (let i = 1; i <= 25; i += 1) {
    body = renderIssueBody({
      signature: 'trajectory-parity, universal-vectors',
      runId: `gha-${i}-1`,
      runUrl: `https://example.test/runs/${i}`,
      timestamp: `2026-09-${String(i).padStart(2, '0')}T00:00:00.000Z`,
      summary: `summary ${i}`,
      previousBody: body,
    });
  }
  assert.match(body, /## Occurrences \(25 total, showing latest 20\)/);
  const occurrences = extractOccurrenceLines(body);
  assert.equal(occurrences.length, 20);
  assert.match(occurrences[0], /gha-25-1/);
  assert.match(occurrences[occurrences.length - 1], /gha-6-1/);
  assert.doesNotMatch(body, /gha-1-1`/);
});

test('followerRepoFor maps rust and go follower ids to their repositories', () => {
  assert.equal(followerRepoFor('rust-1'), 'RealityEngine_Rust');
  assert.equal(followerRepoFor('go-1'), 'RealityEngine_GO');
  assert.equal(followerRepoFor('Rust-2'), 'RealityEngine_Rust');
  assert.equal(followerRepoFor('unknown-1'), null);
});

test('collectFollowerDiffs extracts only differing stages with voters and joint emissions', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'filer-diff-'));
  try {
    const rustDir = path.join(tmp, 'reports', 'follower-rust');
    const goDir = path.join(tmp, 'reports', 'follower-go');
    fs.mkdirSync(rustDir, { recursive: true });
    fs.mkdirSync(goDir, { recursive: true });

    fs.writeFileSync(
      path.join(rustDir, 'summary.json'),
      JSON.stringify({
        follower: 'rust-1',
        stages: {
          trajectory: 'differs',
          'metrics-parity': 'differs',
          export: 'agrees',
          arbiter: 'unsupported',
          mqtt: 'not-compared',
        },
      })
    );
    fs.writeFileSync(
      path.join(goDir, 'summary.json'),
      JSON.stringify({
        follower: 'go-1',
        stages: {
          trajectory: 'agrees',
          export: 'unsupported',
        },
      })
    );

    fs.writeFileSync(path.join(rustDir, 'trajectory.voters.json'), JSON.stringify({ status: 'passed', steps: [1, 2] }));
    fs.writeFileSync(path.join(rustDir, 'trajectory.joint.json'), JSON.stringify({ status: 'failed', diff: 'rust-1 step 2' }));
    fs.writeFileSync(path.join(rustDir, 'trajectory.joint.log'), 'ok step 1\nFAIL step 2 rust-1 output differs\n');
    fs.writeFileSync(path.join(rustDir, 'metrics-parity.voters.log'), 'metric_a=1\n');
    fs.writeFileSync(path.join(rustDir, 'metrics-parity.joint.log'), 'metric_a=1\nFAIL rust-1 metric_a=2\n');

    const diffs = collectFollowerDiffs(tmp);
    assert.equal(diffs.length, 1);
    assert.equal(diffs[0].followerId, 'rust-1');
    assert.equal(diffs[0].repo, 'RealityEngine_Rust');
    assert.deepEqual(diffs[0].differingStages, ['metrics-parity', 'trajectory']);

    const byStage = Object.fromEntries(diffs[0].emissions.map((e) => [e.stage, e]));
    assert.equal(byStage.trajectory.votersSource, 'trajectory.voters.json');
    assert.equal(byStage.trajectory.jointSource, 'trajectory.joint.json');
    assert.match(byStage.trajectory.votersEmission, /"status":"passed"/);
    assert.match(byStage.trajectory.jointEmission, /"diff":"rust-1 step 2"/);
    assert.match(byStage.trajectory.diffExcerpt, /FAIL step 2 rust-1 output differs/);

    assert.equal(byStage['metrics-parity'].votersSource, 'metrics-parity.voters.log');
    assert.equal(byStage['metrics-parity'].jointSource, 'metrics-parity.joint.log');
    assert.match(byStage['metrics-parity'].votersEmission, /metric_a=1/);
    assert.match(byStage['metrics-parity'].jointEmission, /FAIL rust-1 metric_a=2/);
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});

test('followerDiffTitle deduplicates per follower and differing stage signature', () => {
  const t1 = followerDiffTitle('rust-1', ['trajectory', 'export']);
  const t2 = followerDiffTitle('rust-1', ['export', 'trajectory']);
  assert.equal(t1, t2);
  assert.equal(t1, 'Follower conformance differs (rust-1): export, trajectory');
});

test('renderFollowerDiffBody embeds both emissions and accumulates occurrences under body cap', () => {
  const emissions = [
    {
      stage: 'trajectory',
      votersSource: 'trajectory.voters.json',
      votersLang: 'json',
      votersEmission: '{"agreed":true}',
      jointSource: 'trajectory.joint.json',
      jointLang: 'json',
      jointEmission: '{"agreed":false,"follower":"rust-1"}',
      diffExcerpt: 'FAIL step 2 mismatch',
    },
  ];
  const first = renderFollowerDiffBody({
    followerId: 'rust-1',
    differingStages: ['trajectory'],
    emissions,
    runId: 'gha-10-1',
    runUrl: 'https://example.test/runs/10',
    timestamp: '2026-12-06T00:00:00Z',
  });
  assert.match(first, /## Occurrences \(1\)/);
  assert.match(first, /Voters' agreed emission/);
  assert.match(first, /\{"agreed":true\}/);
  assert.match(first, /Follower \/ joint emission/);
  assert.match(first, /\{"agreed":false,"follower":"rust-1"\}/);
  assert.match(first, /FAIL step 2 mismatch/);

  const second = renderFollowerDiffBody({
    followerId: 'rust-1',
    differingStages: ['trajectory'],
    emissions,
    runId: 'gha-11-1',
    runUrl: 'https://example.test/runs/11',
    timestamp: '2026-12-07T00:00:00Z',
    previousBody: first,
  });
  assert.match(second, /## Occurrences \(2\)/);

  const huge = renderFollowerDiffBody({
    followerId: 'rust-1',
    differingStages: ['trajectory'],
    emissions: [{ ...emissions[0], votersEmission: 'x'.repeat(70000) }],
    runId: 'gha-12-1',
    runUrl: 'https://example.test/runs/12',
    timestamp: '2026-12-08T00:00:00Z',
  });
  assert.ok(huge.length <= 60000);

  const comment = renderFollowerDiffComment({
    runId: 'gha-12-1',
    runUrl: 'https://example.test/runs/12',
    timestamp: '2026-12-08T00:00:00Z',
    emissions,
  });
  assert.match(comment, /Still differing on `gha-12-1`/);
  assert.match(comment, /Voters' agreed emission/);
  assert.match(comment, /Follower \/ joint emission/);
});

test('partitionFailingStages drops only cross-repo filed followers', () => {
  const remaining = partitionFailingStages(
    ['follower-go-1', 'follower-rust-1', 'trajectory-parity'],
    ['rust-1']
  );
  assert.deepEqual(remaining, ['follower-go-1', 'trajectory-parity']);
});
