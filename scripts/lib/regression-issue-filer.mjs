import fs from 'node:fs';
import path from 'node:path';

// Pure helpers used by the "Create or update regression failure issue" step
// in .github/workflows/regression-tests.yml. Kept out of the inline
// github-script so the dedup logic can be unit tested with `node --test`
// (see scripts/tests/regression-issue-filer.test.mjs).
//
// The auto-filer used to key the issue title on the run id
// (`gha-<runId>-<attempt>`), which is unique on every run, so `existing` in
// the workflow's issue search never matched and every failing nightly opened
// a new issue (#229). Keying on the set of failing stage labels instead
// means a recurring failure updates one issue and a different failure opens
// a new one.

// Order matches the "## Results" section emitted by
// scripts/regression-report.py::summary_markdown, which is what the
// workflow step reads to build the notification.
const STAGE_SLUGS = {
  'Build': 'build',
  'Service readiness': 'service-readiness',
  'ISRE/OSRE trajectory parity': 'trajectory-parity',
  'Universal vectors (contract)': 'universal-vectors',
  'MQTT Yuma': 'mqtt',
  'MCP': 'mcp',
  'Arbiter conformance': 'arbiter',
  'OpenClaw': 'openclaw',
  'Deployment suite': 'deployment',
};

const FOLLOWER_REPOS = {
  rust: 'RealityEngine_Rust',
  go: 'RealityEngine_GO',
};

const MAX_ISSUE_BODY_CHARS = 60000;

function followerRepoFor(followerId) {
  const raw = String(followerId || '').trim().toLowerCase();
  const runtime = raw.split('-')[0];
  return FOLLOWER_REPOS[runtime] || null;
}

function truncateText(text, maxChars, fromEnd = false) {
  const str = String(text || '').trim();
  if (!str) return '';
  if (str.length <= maxChars) return str;
  const marker = '\n... [truncated] ...\n';
  const budget = Math.max(0, maxChars - marker.length);
  return fromEnd
    ? `[truncated] ...\n${str.slice(str.length - budget)}`
    : `${str.slice(0, budget)}\n... [truncated]`;
}

function readEmissionSource(reportDir, stage, side, maxChars) {
  const jsonFile = `${stage}.${side}.json`;
  const logFile = `${stage}.${side}.log`;
  const jsonPath = path.join(reportDir, jsonFile);
  if (fs.existsSync(jsonPath)) {
    const raw = fs.readFileSync(jsonPath, 'utf8').trim();
    if (raw) {
      return {
        source: jsonFile,
        lang: 'json',
        content: truncateText(raw, maxChars, false),
      };
    }
  }
  const logPath = path.join(reportDir, logFile);
  if (fs.existsSync(logPath)) {
    const raw = fs.readFileSync(logPath, 'utf8').trim();
    if (raw) {
      return {
        source: logFile,
        lang: 'text',
        content: truncateText(raw, maxChars, true),
      };
    }
  }
  return {
    source: `${stage}.${side}`,
    lang: 'text',
    content: '(not captured)',
  };
}

function readDiffExcerpt(reportDir, stage, maxLines) {
  const logPath = path.join(reportDir, `${stage}.joint.log`);
  if (!fs.existsSync(logPath)) return '';
  const lines = fs.readFileSync(logPath, 'utf8')
    .split('\n')
    .filter((line) => /FAIL|✗|diff|mismatch/i.test(line))
    .slice(0, maxLines);
  return lines.join('\n').trim();
}

function collectFollowerDiffs(runDir, { maxEmissionChars = 6000, maxDiffLines = 40 } = {}) {
  const reportsDir = path.join(String(runDir || ''), 'reports');
  if (!reportsDir || !fs.existsSync(reportsDir)) return [];
  const entries = fs.readdirSync(reportsDir, { withFileTypes: true })
    .filter((d) => d.isDirectory() && d.name.startsWith('follower-'))
    .sort((a, b) => a.name.localeCompare(b.name));

  const out = [];
  for (const entry of entries) {
    const reportDir = path.join(reportsDir, entry.name);
    const summaryPath = path.join(reportDir, 'summary.json');
    if (!fs.existsSync(summaryPath)) continue;
    let doc;
    try {
      doc = JSON.parse(fs.readFileSync(summaryPath, 'utf8'));
    } catch {
      continue;
    }
    if (!doc || typeof doc !== 'object') continue;
    const followerId = String(doc.follower || entry.name.replace(/^follower-/, '') || entry.name);
    const stagesObj = doc.stages && typeof doc.stages === 'object' ? doc.stages : {};
    const differingStages = Object.entries(stagesObj)
      .filter(([, verdict]) => verdict === 'differs')
      .map(([stage]) => stage)
      .sort();
    if (!differingStages.length) continue;

    const emissions = differingStages.map((stage) => {
      const voters = readEmissionSource(reportDir, stage, 'voters', maxEmissionChars);
      const joint = readEmissionSource(reportDir, stage, 'joint', maxEmissionChars);
      return {
        stage,
        votersEmission: voters.content,
        votersSource: voters.source,
        votersLang: voters.lang,
        jointEmission: joint.content,
        jointSource: joint.source,
        jointLang: joint.lang,
        diffExcerpt: readDiffExcerpt(reportDir, stage, maxDiffLines),
      };
    });

    out.push({
      followerId,
      repo: followerRepoFor(followerId),
      differingStages,
      reportDir,
      emissions,
    });
  }
  return out;
}

function followerDiffTitle(followerId, differingStages) {
  return `Follower conformance differs (${followerId}): ${failureSignature(differingStages)}`;
}

function renderFollowerEmissionsSection(emissions) {
  const lines = [];
  for (const item of emissions || []) {
    lines.push(`### Stage \`${item.stage}\``);
    lines.push('');
    lines.push(`**Voters' agreed emission** (\`${item.votersSource}\`):`);
    lines.push('');
    lines.push(`\`\`\`${item.votersLang || 'json'}`);
    lines.push(item.votersEmission || '(not captured)');
    lines.push('```');
    lines.push('');
    lines.push(`**Follower / joint emission** (\`${item.jointSource}\`):`);
    lines.push('');
    lines.push(`\`\`\`${item.jointLang || 'json'}`);
    lines.push(item.jointEmission || '(not captured)');
    lines.push('```');
    lines.push('');
    if (item.diffExcerpt) {
      lines.push('**Diff highlights:**');
      lines.push('');
      lines.push('```text');
      lines.push(item.diffExcerpt);
      lines.push('```');
      lines.push('');
    }
  }
  return lines.join('\n');
}

function renderFollowerDiffBody({ followerId, differingStages, emissions, runId, runUrl, timestamp, previousBody }) {
  const signature = failureSignature(differingStages);
  const priorOccurrences = extractOccurrenceLines(previousBody);
  const totalCount = extractOccurrenceTotal(previousBody) + 1;
  const newOccurrence = `- \`${runId}\` — ${runUrl} — ${timestamp}`;
  const occurrences = [newOccurrence, ...priorOccurrences].slice(0, MAX_OCCURRENCES_SHOWN);
  const heading = occurrences.length < totalCount
    ? `## Occurrences (${totalCount} total, showing latest ${occurrences.length})`
    : `## Occurrences (${totalCount})`;

  const headerLines = [
    `Follower \`${followerId}\` differed from the voters' agreed behavior (#842).`,
    `Failure signature: \`${signature}\``,
    '',
    OCCURRENCES_START,
    heading,
    '',
    ...occurrences,
    OCCURRENCES_END,
    '',
    `## Differing stages (\`${runId}\`)`,
    '',
    `Actions run: ${runUrl}`,
    '',
  ];
  const header = headerLines.join('\n');
  const details = renderFollowerEmissionsSection(emissions);
  const remainingBudget = Math.max(500, MAX_ISSUE_BODY_CHARS - header.length);
  const cappedDetails = details.length > remainingBudget
    ? `${details.slice(0, remainingBudget - 24)}\n\`\`\`\n\n... [truncated]`
    : details;
  return `${header}${cappedDetails}`;
}

function renderFollowerDiffComment({ runId, runUrl, timestamp, emissions }) {
  const header = [
    `Still differing on \`${runId}\` (${timestamp}).`,
    `Actions run: ${runUrl}`,
    '',
  ].join('\n');
  const details = renderFollowerEmissionsSection(emissions);
  const remainingBudget = Math.max(500, MAX_ISSUE_BODY_CHARS - header.length);
  const cappedDetails = details.length > remainingBudget
    ? `${details.slice(0, remainingBudget - 24)}\n\`\`\`\n\n... [truncated]`
    : details;
  return `${header}${cappedDetails}`;
}

function partitionFailingStages(stages, filedFollowerIds) {
  const filedSlugs = new Set((filedFollowerIds || []).map((fid) => `follower-${slugify(fid)}`));
  return (Array.isArray(stages) ? stages : []).filter((stage) => !filedSlugs.has(stage));
}

const OCCURRENCES_START = '<!-- regression-occurrences:start -->';
const OCCURRENCES_END = '<!-- regression-occurrences:end -->';
// Cap how many occurrence lines are kept in the body so a long-lived
// recurring failure issue does not grow without bound (GitHub caps issue
// body size). The true total count is preserved in the heading even once
// the list itself is trimmed.
const MAX_OCCURRENCES_SHOWN = 20;

function slugify(label) {
  return String(label)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

// Scans a `summary.md` produced by regression-report.py for result lines of
// the form "- <label>: `<status>`" and returns the sorted, deduplicated list
// of stage slugs whose status is `failed`.
function parseFailingStages(summaryMarkdown) {
  const text = String(summaryMarkdown || '');
  // Restrict to the "## Results" section so top-matter like "- Status:
  // `failed`" (the overall run status, not a stage) is not picked up.
  const startIdx = text.indexOf('## Results');
  let section = '';
  if (startIdx !== -1) {
    const rest = text.slice(startIdx + '## Results'.length);
    const nextHeadingIdx = rest.indexOf('\n## ');
    section = nextHeadingIdx === -1 ? rest : rest.slice(0, nextHeadingIdx);
  }
  const lineRe = /^-\s+(.+?):\s+`([a-z-]+)`\s*$/gm;
  const failing = new Set();
  let match;
  while ((match = lineRe.exec(section)) !== null) {
    const [, label, status] = match;
    if (status !== 'failed') continue;
    failing.add(STAGE_SLUGS[label] || slugify(label));
  }
  return Array.from(failing).sort();
}

// The failure signature is the stable, run-independent key used to
// deduplicate issues: two runs failing the same set of stages share a
// signature (and therefore an issue); a run failing a different set of
// stages is treated as a different failure and gets its own issue.
function failureSignature(stages) {
  const list = Array.isArray(stages) ? stages : [];
  return list.length ? list.slice().sort().join(', ') : 'unspecified';
}

function issueTitle(signature) {
  return `Regression failure: ${signature}`;
}

function extractOccurrenceLines(body) {
  if (!body) return [];
  const startIdx = body.indexOf(OCCURRENCES_START);
  const endIdx = body.indexOf(OCCURRENCES_END);
  if (startIdx === -1 || endIdx === -1 || endIdx < startIdx) return [];
  return body
    .slice(startIdx + OCCURRENCES_START.length, endIdx)
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line.startsWith('- '));
}

// The heading records the true total, which keeps counting up even after
// the displayed occurrence list has been trimmed to MAX_OCCURRENCES_SHOWN.
function extractOccurrenceTotal(body) {
  if (!body) return 0;
  const match = body.match(/## Occurrences \((\d+)(?:\s|\))/);
  if (match) return Number(match[1]);
  return extractOccurrenceLines(body).length;
}

// Builds the full issue body. When `previousBody` is provided (the update
// path) any occurrences already recorded in it are carried forward, so the
// recurrence history (which runs, and how many) accumulates on the issue
// instead of being discarded on every `issues.update` the way a plain
// body replacement would.
function renderIssueBody({ signature, runId, runUrl, timestamp, summary, previousBody }) {
  const priorOccurrences = extractOccurrenceLines(previousBody);
  const totalCount = extractOccurrenceTotal(previousBody) + 1;
  const newOccurrence = `- \`${runId}\` — ${runUrl} — ${timestamp}`;
  const occurrences = [newOccurrence, ...priorOccurrences].slice(0, MAX_OCCURRENCES_SHOWN);
  const heading = occurrences.length < totalCount
    ? `## Occurrences (${totalCount} total, showing latest ${occurrences.length})`
    : `## Occurrences (${totalCount})`;
  const lines = [
    `Failure signature: \`${signature}\``,
    '',
    OCCURRENCES_START,
    heading,
    '',
    ...occurrences,
    OCCURRENCES_END,
    '',
    `## Latest summary (\`${runId}\`)`,
    '',
    `Actions run: ${runUrl}`,
    '',
    '```markdown',
    summary,
    '```',
    '',
  ];
  return lines.join('\n');
}

export {
  STAGE_SLUGS,
  FOLLOWER_REPOS,
  slugify,
  followerRepoFor,
  parseFailingStages,
  failureSignature,
  issueTitle,
  extractOccurrenceLines,
  extractOccurrenceTotal,
  renderIssueBody,
  collectFollowerDiffs,
  followerDiffTitle,
  renderFollowerDiffBody,
  renderFollowerDiffComment,
  partitionFailingStages,
};
