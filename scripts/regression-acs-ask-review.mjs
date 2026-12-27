#!/usr/bin/env node
// The ACS ask, end to end on a running universe (RealityEngine_CI#1187;
// localAssetStorageStack#77): a mutating MCP call gets `ask`, the ask appears as
// a lifecycle review item, a reviewer signed in with Solid-OIDC approves it, and
// the retried call is admitted exactly once. A retry with other arguments is
// refused, and so is a second use of the approval.
//
// The call is integrations.completion with ttlMs -1. The Guardian decides by
// the tool, so it asks; once the retry is admitted, the tool's own schema
// refuses the argument, so the stage writes nothing to any engine. What it
// proves is admission: the admitted retry reaches the tool, and the refused
// ones stop at the proxy with the Guardian's -32008.
//
// Usage:
//   node scripts/regression-acs-ask-review.mjs --mcp-url URL --lass DIR [--manager-url URL] [--out FILE]
// Env: RE_TLS_CERT/KEY/CA (the harness certificate, for the MCP gateway and
// Manager); RE_HARNESS_TLS_* and NODE_EXTRA_CA_CERTS for the lifecycle checks
// (localAssetStorageStack scripts/lib/universe.js); RE_SECRETS_DIR.
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { laneFetch } from '../mcp/src/lane-tls.js';

const GUARDIAN_REFUSED = -32008;

function parseArgs(argv) {
  const a = { mcpUrl: '', lass: '', managerUrl: 'https://localhost:3001', out: '' };
  for (let i = 0; i < argv.length; i += 1) {
    const k = argv[i];
    const v = () => argv[++i];
    if (k === '--mcp-url') a.mcpUrl = v();
    else if (k === '--lass') a.lass = v();
    else if (k === '--manager-url') a.managerUrl = v();
    else if (k === '--out') a.out = v();
    else throw new Error(`unknown argument ${k}`);
  }
  if (!a.mcpUrl || !a.lass) throw new Error('--mcp-url and --lass are required');
  return a;
}

const args = parseArgs(process.argv.slice(2));
const lassLib = await import(pathToFileURL(join(args.lass, 'scripts', 'lib', 'universe.js')).href);
const { verifyReceipt } = await import(pathToFileURL(join(args.lass, 'lifecycle', 'src', 'integrity.js')).href);
const { config, person, lifecycle, request, checks } = lassLib;
const t = checks('acs-ask-review');
const cfg = config();
const lc = lifecycle(cfg);

function parseBody(text) {
  if (!text) return null;
  try { return JSON.parse(text); } catch {
    const data = text.split(/\r?\n/).filter((l) => l.startsWith('data:')).map((l) => l.slice(5).trim()).filter(Boolean);
    try { return data.length ? JSON.parse(data[data.length - 1]) : null; } catch { return null; }
  }
}
async function mcp(payload, sessionId, extra = {}) {
  const headers = { accept: 'application/json, text/event-stream', 'content-type': 'application/json', 'x-acs-agent-id': 'acs-ask-review', ...extra };
  if (sessionId) headers['mcp-session-id'] = sessionId;
  const r = await laneFetch(`${args.mcpUrl.replace(/\/$/, '')}/mcp`, { method: 'POST', headers, body: JSON.stringify(payload) });
  return { status: r.status, headers: Object.fromEntries(r.headers.entries()), body: parseBody(await r.text()) };
}
async function manager(path) {
  const r = await laneFetch(new URL(path, args.managerUrl).href, { headers: { accept: 'application/json' } });
  return { status: r.status, body: parseBody(await r.text()) };
}

let id = 0;
const call = (argsOverride, sessionId, askId) => mcp({ jsonrpc: '2.0', id: ++id, method: 'tools/call', params: {
  name: 'integrations.completion',
  arguments: { provider: 'acs-ask-review', agent: 'ask-review', values: [0, 0, 0, 0], sensorId: 'acs.ask.review',
    region: { offset: 4200, length: 4 }, triggerPush: false, ttlMs: -1, ...argsOverride } } },
sessionId, askId ? { 'x-acs-ask-id': askId } : {});
const refusal = (r) => (r.body?.error?.code === GUARDIAN_REFUSED ? r.body.error.data : null);

let askId = '';
try {
  // Manager's Guardian is wired to the lifecycle review.
  const status = await manager('/api/acs/status');
  t.check('Manager\'s Guardian hosts its asks in the lifecycle review', status.body?.ask_review?.host === 'lifecycle',
    JSON.stringify(status.body?.ask_review ?? status.status));
  t.check('and persists them in its ask ledger', typeof status.body?.ask_ledger === 'string', status.body?.ask_ledger);

  const init = await mcp({ jsonrpc: '2.0', id: ++id, method: 'initialize', params: {
    protocolVersion: '2025-03-26', capabilities: {}, clientInfo: { name: 'acs-ask-review', version: '1' } } }, '');
  const session = init.headers['mcp-session-id'] || '';
  t.check('an MCP session', init.status === 200 && session, init.status);
  await mcp({ jsonrpc: '2.0', method: 'notifications/initialized' }, session);

  // 1. The mutating call: the Guardian asks, and the proxy says which ask.
  const first = refusal(await call({}, session));
  askId = first?.ask_id || '';
  t.check('a mutating MCP call is refused with the Guardian\'s ask and its ask_id', first?.guardian_disposition === 'ask' && /^acs-ask-/.test(askId),
    JSON.stringify(first));

  // 2. The lifecycle holds it as a review item, bound to the request.
  const roles = JSON.parse(readFileSync(join(args.lass, 'runtime', 'roles.json'), 'utf8')).roles;
  const podOf = (webId) => webId.replace(/^https:\/\/[^/]+\//, '').replace(/\/profile\/card#me$/, '');
  const reviewerPod = Object.entries(roles).filter(([, rs]) => rs.includes('reviewer')).map(([w]) => podOf(w)).find((p) => cfg.accounts[p]);
  const otherPod = Object.entries(roles).filter(([, rs]) => !rs.includes('reviewer')).map(([w]) => podOf(w)).find((p) => cfg.accounts[p]);
  t.check('the stack has a reviewer and a person who is not one', reviewerPod && otherPod, `${reviewerPod} / ${otherPod}`);
  const reviewer = await person(cfg, reviewerPod);
  const other = await person(cfg, otherPod);
  const item = await lc('GET', `/asks/${encodeURIComponent(askId)}`, reviewer);
  t.check('the ask is a pending lifecycle review item with its request digest, and no call content',
    item.status === 200 && item.body?.status === 'pending' && /^[0-9a-f]{64}$/.test(item.body?.requestS256 || '')
      && item.body?.preparer === 'acs-ask-review' && !JSON.stringify(item.body).includes('acs.ask.review'),
    `${item.status} ${item.body?.status} preparer=${item.body?.preparer}`);

  // 3. Before a decision, the retry is held.
  t.check('a retry before the review is refused (ask_pending)', refusal(await call({}, session, askId))?.reason_code === 'ask_pending');

  // 4. Who may decide.
  const notReviewer = await lc('POST', `/asks/${encodeURIComponent(askId)}/decision`, other, { decision: 'approve' });
  t.check('a signed-in person without the reviewer role cannot decide (403)', notReviewer.status === 403, notReviewer.status);
  const named = await lc('POST', `/asks/${encodeURIComponent(askId)}/decision`, reviewer, { decision: 'approve', approver: other.webId });
  t.check('a body naming the approver is refused (403)', named.status === 403, named.body?.error);
  const decided = await lc('POST', `/asks/${encodeURIComponent(askId)}/decision`, reviewer, { decision: 'approve', reason: 'regression' });
  t.check('the reviewer approves (200), recorded under their WebID', decided.status === 200 && decided.body?.approver === reviewer.webId,
    `${decided.status} ${decided.body?.approver}`);
  const keys = (await request('GET', new URL('/keys', cfg.lifecycleUrl).href)).body;
  const receipt = decided.body?.receipt;
  t.check('the ask-decided receipt verifies with /keys alone and binds the request',
    verifyReceipt(receipt, keys) && receipt?.askId === askId && receipt?.requestS256 === item.body?.requestS256 && receipt?.decision === 'approve',
    receipt?.id);
  const again = await lc('POST', `/asks/${encodeURIComponent(askId)}/decision`, reviewer, { decision: 'deny' });
  t.check('a second decision is refused (409)', again.status === 409, again.status);

  // 5. The retries.
  const changed = refusal(await call({ values: [0, 0, 0, 1] }, session, askId));
  t.check('a retry with other arguments is refused (ask_request_mismatch)', changed?.reason_code === 'ask_request_mismatch', JSON.stringify(changed));
  const admitted = await call({}, session, askId);
  const code = admitted.body?.error?.code;
  t.check('the approved retry is admitted: it reaches the tool, whose schema refuses ttlMs -1, so nothing is written',
    code !== GUARDIAN_REFUSED && code !== -32005 && (code === -32602 || admitted.body?.result?.isError === true),
    JSON.stringify(admitted.body?.error ?? admitted.body?.result)?.slice(0, 200));
  const replay = refusal(await call({}, session, askId));
  t.check('the approval admits one call only (ask_already_used)', replay?.reason_code === 'ask_already_used', JSON.stringify(replay));

  // 6. Manager's record.
  const asks = await manager('/api/acs/asks');
  const rec = (asks.body?.asks || []).find((a) => a.askId === askId);
  t.check('Manager records the approval, its approver and its single use', rec?.status === 'approved' && rec?.approver === reviewer.webId
    && typeof rec?.consumedAt === 'number', JSON.stringify(rec));
} catch (err) {
  t.check('the stage ran to the end', false, err.stack || err.message);
}
const failed = t.report(args.out, { askId });
process.exit(failed ? 1 : 0);
