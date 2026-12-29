// AAUTH-18 (RealityEngine_CI#1121; AAUTH_PROFILE.md §6.1):
// Deferred 202 Accepted responses for ACS `ask` on the MCP HTTP boundary,
// canonical AAuth-Requirement header formatting/parsing (graded against
// vendor/aauth-go-v0.3.0/requirement.json), polling GET /mcp/deferred/:askId,
// and single-use retry admission once a distinct reviewer approves.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer, request as httpsRequest } from 'node:https';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

import {
  createDeferredAskStore,
  formatAAuthRequirement,
  parseAAuthRequirement,
} from '../src/aauth-deferred.js';
import { createAdmissionProxy } from '../src/admission-proxy.js';
import { createMcpHttpHandler } from '../src/http-server.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const REQ_VECTORS_PATH = join(
  HERE,
  '../../conformance/aauth/vendor/aauth-go-v0.3.0/requirement.json',
);

function makeTlsMaterial() {
  const dir = mkdtempSync(join(tmpdir(), 'mcp-deferred-tls-'));
  const file = (name) => join(dir, name);
  const ossl = (...args) => execFileSync('openssl', args, { cwd: dir, stdio: 'ignore' });
  ossl('ecparam', '-name', 'secp384r1', '-genkey', '-noout', '-out', 'ca.key');
  ossl('req', '-x509', '-new', '-key', 'ca.key', '-sha384', '-days', '1', '-subj', '/CN=deferred-ca',
    '-addext', 'basicConstraints=critical,CA:TRUE', '-out', 'ca.crt');
  ossl('ecparam', '-name', 'secp384r1', '-genkey', '-noout', '-out', 'srv.key');
  ossl('req', '-new', '-key', 'srv.key', '-subj', '/CN=localhost', '-out', 'srv.csr');
  writeFileSync(file('srv.ext'), 'basicConstraints=critical,CA:FALSE\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n');
  ossl('x509', '-req', '-in', 'srv.csr', '-CA', 'ca.crt', '-CAkey', 'ca.key', '-CAcreateserial',
    '-sha384', '-days', '1', '-extfile', 'srv.ext', '-out', 'srv.crt');
  return {
    ca: readFileSync(file('ca.crt')),
    cert: readFileSync(file('srv.crt')),
    key: readFileSync(file('srv.key')),
    cleanup: () => rmSync(dir, { recursive: true, force: true }),
  };
}

function callHttps(port, ca, { method = 'GET', path = '/', headers = {}, body = null }) {
  const payload = body === null ? null : Buffer.from(JSON.stringify(body), 'utf8');
  return new Promise((resolve, reject) => {
    const req = httpsRequest(
      {
        host: '127.0.0.1',
        port,
        path,
        method,
        servername: 'localhost',
        ca,
        minVersion: 'TLSv1.3',
        headers: {
          ...(payload ? { 'content-type': 'application/json', 'content-length': payload.length } : {}),
          ...headers,
        },
      },
      (res) => {
        const chunks = [];
        res.on('data', (c) => chunks.push(c));
        res.on('end', () => {
          const text = Buffer.concat(chunks).toString('utf8');
          resolve({ status: res.statusCode, headers: res.headers, body: text ? JSON.parse(text) : null });
        });
      },
    );
    req.on('error', reject);
    if (payload) req.end(payload);
    else req.end();
  });
}

test('AAUTH-18: AAuth-Requirement parser & formatter pass all vendored aauth-go-v0.3.0 vectors', () => {
  const doc = JSON.parse(readFileSync(REQ_VECTORS_PATH, 'utf8'));
  assert.ok(doc.cases.length >= 8);
  for (const c of doc.cases) {
    const parsed = parseAAuthRequirement(c.header);
    assert.deepEqual(parsed, c.parsed, `parse mismatch for ${c.header}`);
    if (c.canonical) {
      const params = {};
      if (parsed.URL !== undefined) params.url = parsed.URL;
      if (parsed.Code !== undefined) params.code = parsed.Code;
      if (parsed.ResourceToken !== undefined) params['resource-token'] = parsed.ResourceToken;
      assert.equal(formatAAuthRequirement(parsed.Requirement, params), c.header);
    }
  }
  assert.throws(() => formatAAuthRequirement('approval', { url: 'https://bad.example\r\nX-Inject: 1' }));
  assert.throws(() => parseAAuthRequirement('other=value'));
});

test('AAUTH-18: ACS ask returns 202 + AAuth-Requirement, polls until approved, admits single retry, and handles deny/expire', async () => {
  const tls = makeTlsMaterial();
  let clock = 1_800_000_000_000;
  const askStates = new Map();
  let consumedAsk = false;

  const admissionProxy = createAdmissionProxy({
    guardianEvaluator: ({ params, askId }) => {
      const toolName = params?.name;
      if (toolName === 're.deny_tool') {
        return { disposition: 'deny', reason_code: 'policy_denied', reason: 'explicitly denied' };
      }
      if (toolName === 're.write_expire') {
        return { disposition: 'ask', reason_code: 'requires_approval', reason: 'expiring ask', ask_id: 'ask-exp-1' };
      }
      if (toolName === 're.write_deny') {
        return { disposition: 'ask', reason_code: 'requires_approval', reason: 'deniable ask', ask_id: 'ask-deny-1' };
      }
      if (!askId) {
        return { disposition: 'ask', reason_code: 'requires_approval', reason: 'mutating tool requires reviewer', ask_id: 'ask-approve-1' };
      }
      if (askId === 'ask-approve-1' && askStates.get(askId)?.status === 'approved' && !consumedAsk) {
        consumedAsk = true;
        return { disposition: 'allow', reason_code: 'ask_approved', reason: 'approved by distinct reviewer', ask_id: askId };
      }
      return { disposition: 'deny', reason_code: 'ask_already_used', reason: 'ask already consumed', ask_id: askId };
    },
  });

  const deferredStore = createDeferredAskStore({
    ttlMs: 10_000,
    defaultRetryAfterSeconds: 3,
    interactionUrl: 'https://manager.local:8443/asks',
    now: () => clock,
  });

  const handler = createMcpHttpHandler({
    admissionProxy,
    deferredStore,
    askStatusResolver: async (askId) => askStates.get(askId) || { status: 'pending' },
    onAdmittedPost: async (_req, res, body) => {
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ jsonrpc: '2.0', id: body.id, result: { ok: true, tool: body.params.name } }));
    },
  });

  const server = createServer({ cert: tls.cert, key: tls.key, minVersion: 'TLSv1.3' }, handler);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();

  try {
    const callerHeaders = { 'x-acs-agent-id': 'aauth:steward@agents.realityengine.local', 'mcp-session-id': 'sess-1' };
    const callBody = { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 're.write', arguments: { x: 1 } } };

    // 1. Initial call triggers ACS ask -> 202 Accepted + canonical AAuth-Requirement + Location + Retry-After
    const askRes = await callHttps(port, tls.ca, { method: 'POST', path: '/mcp', headers: callerHeaders, body: callBody });
    assert.equal(askRes.status, 202);
    assert.equal(
      askRes.headers['aauth-requirement'],
      'requirement=interaction; url="https://manager.local:8443/asks"; code="ask-approve-1"',
    );
    assert.equal(askRes.headers.location, '/mcp/deferred/ask-approve-1');
    assert.equal(askRes.headers['retry-after'], '3');
    assert.equal(askRes.body.deferred.ask_id, 'ask-approve-1');
    assert.equal(askRes.body.deferred.status, 'pending');
    assert.equal(askRes.body.error.data.guardian_disposition, 'ask');
    assert.equal(askRes.body.error.data.ask_id, 'ask-approve-1');

    // 2. Poll while pending -> 202 Accepted; wrong caller -> 403; unknown -> 404; bad id -> 400
    const pollPending = await callHttps(port, tls.ca, { path: '/mcp/deferred/ask-approve-1', headers: callerHeaders });
    assert.equal(pollPending.status, 202);
    assert.equal(pollPending.body.status, 'pending');
    assert.equal(
      pollPending.headers['aauth-requirement'],
      'requirement=interaction; url="https://manager.local:8443/asks"; code="ask-approve-1"',
    );

    const wrongCaller = await callHttps(port, tls.ca, {
      path: '/mcp/deferred/ask-approve-1',
      headers: { 'x-acs-agent-id': 'aauth:other@agents.realityengine.local' },
    });
    assert.equal(wrongCaller.status, 403);

    const unknownPoll = await callHttps(port, tls.ca, { path: '/mcp/deferred/no-such-ask', headers: callerHeaders });
    assert.equal(unknownPoll.status, 404);

    const badIdPoll = await callHttps(port, tls.ca, { path: '/mcp/deferred/..%2Fetc', headers: callerHeaders });
    assert.equal(badIdPoll.status, 400);

    // 3. Reviewer approves ask -> GET /mcp/deferred/:askId returns 200 approved with retry hint
    askStates.set('ask-approve-1', { status: 'approved', decision: 'approve', receiptId: 'rcpt-42' });
    const pollApproved = await callHttps(port, tls.ca, { path: '/mcp/deferred/ask-approve-1', headers: callerHeaders });
    assert.equal(pollApproved.status, 200);
    assert.equal(pollApproved.body.status, 'approved');
    assert.equal(pollApproved.body.receipt_id, 'rcpt-42');
    assert.equal(pollApproved.body.retry_header, 'x-acs-ask-id');
    assert.equal(pollApproved.body.retry_value, 'ask-approve-1');

    // 4. Retry POST /mcp with x-acs-ask-id -> 200 admitted, deferred marked consumed, replay denied (not 202)
    const retried = await callHttps(port, tls.ca, {
      method: 'POST',
      path: '/mcp',
      headers: { ...callerHeaders, 'x-acs-ask-id': 'ask-approve-1' },
      body: callBody,
    });
    assert.equal(retried.status, 200);
    assert.equal(retried.body.result.ok, true);

    const pollConsumed = await callHttps(port, tls.ca, { path: '/mcp/deferred/ask-approve-1', headers: callerHeaders });
    assert.equal(pollConsumed.status, 200);
    assert.equal(pollConsumed.body.status, 'consumed');

    const replayRetry = await callHttps(port, tls.ca, {
      method: 'POST',
      path: '/mcp',
      headers: { ...callerHeaders, 'x-acs-ask-id': 'ask-approve-1' },
      body: callBody,
    });
    assert.equal(replayRetry.status, 200);
    assert.equal(replayRetry.body.error.data.reason_code, 'ask_already_used');

    // 5. Denied ask -> GET /mcp/deferred/:askId returns 403 denied
    const denyAsk = await callHttps(port, tls.ca, {
      method: 'POST',
      path: '/mcp',
      headers: callerHeaders,
      body: { jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: 're.write_deny', arguments: {} } },
    });
    assert.equal(denyAsk.status, 202);
    askStates.set('ask-deny-1', { status: 'denied', decision: 'deny', reason: 'reviewer rejected' });
    const pollDenied = await callHttps(port, tls.ca, { path: '/mcp/deferred/ask-deny-1', headers: callerHeaders });
    assert.equal(pollDenied.status, 403);
    assert.equal(pollDenied.body.status, 'denied');

    // 6. Expired ask -> GET /mcp/deferred/:askId returns 410 Gone
    const expAsk = await callHttps(port, tls.ca, {
      method: 'POST',
      path: '/mcp',
      headers: callerHeaders,
      body: { jsonrpc: '2.0', id: 3, method: 'tools/call', params: { name: 're.write_expire', arguments: {} } },
    });
    assert.equal(expAsk.status, 202);
    clock += 15_000;
    const pollExpired = await callHttps(port, tls.ca, { path: '/mcp/deferred/ask-exp-1', headers: callerHeaders });
    assert.equal(pollExpired.status, 410);
    assert.equal(pollExpired.body.status, 'expired');

    // 7. Plain Guardian deny (non-ask) returns standard JSON-RPC -32008, NOT 202
    const plainDeny = await callHttps(port, tls.ca, {
      method: 'POST',
      path: '/mcp',
      headers: callerHeaders,
      body: { jsonrpc: '2.0', id: 4, method: 'tools/call', params: { name: 're.deny_tool', arguments: {} } },
    });
    assert.equal(plainDeny.status, 200);
    assert.equal(plainDeny.headers['aauth-requirement'], undefined);
    assert.equal(plainDeny.body.error.code, -32008);
    assert.equal(plainDeny.body.error.data.reason_code, 'policy_denied');
  } finally {
    server.close();
    tls.cleanup();
  }
});

test('AAUTH-18: without RE_AAUTH_INTERACTION_URL, deferred 202 emits canonical requirement=approval', () => {
  const store = createDeferredAskStore({ interactionUrl: '' });
  const entry = store.recordAsk({ askId: 'ask-bare-1', requestHash: 'abc123' });
  const headers = store.buildDeferredHeaders(entry);
  assert.equal(headers['aauth-requirement'], 'requirement=approval');
  assert.equal(headers.location, '/mcp/deferred/ask-bare-1');
  assert.deepEqual(parseAAuthRequirement(headers['aauth-requirement']), { Requirement: 'approval' });
});
