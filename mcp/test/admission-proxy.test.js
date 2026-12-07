import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';

import { createAdmissionProxy } from '../src/admission-proxy.js';

const here = dirname(fileURLToPath(import.meta.url));
const gatewayEntry = resolve(here, '../src/http-server.js');

function listen(server) {
  return new Promise((res) => server.listen(0, '127.0.0.1', () => res(server.address().port)));
}

function parseSseOrJson(text) {
  for (const line of text.split('\n')) {
    if (line.startsWith('data:')) {
      try {
        return JSON.parse(line.slice(5).trim());
      } catch {
        /* continue */
      }
    }
  }
  return JSON.parse(text);
}

async function startHttpGateway(env = {}) {
  const probe = createServer();
  const port = await listen(probe);
  probe.close();
  await once(probe, 'close');

  const child = spawn(process.execPath, [gatewayEntry], {
    env: {
      ...process.env,
      RE_MCP_UNIVERSE_FILE: 'off',
      RE_REGISTRY_URL: '',
      RE_MCP_HTTP_HOST: '127.0.0.1',
      RE_MCP_HTTP_PORT: String(port),
      ...env,
    },
    stdio: ['ignore', 'ignore', 'pipe'],
  });
  child.stderr.resume();
  const baseUrl = `http://127.0.0.1:${port}`;
  for (let i = 0; i < 40; i += 1) {
    try {
      const r = await fetch(`${baseUrl}/healthz`);
      if (r.ok) return { child, baseUrl };
    } catch {
      /* waiting */
    }
    await new Promise((r) => setTimeout(r, 100));
  }
  child.kill('SIGKILL');
  throw new Error('MCP gateway failed health check');
}

async function postMcp(baseUrl, headers, payload) {
  const res = await fetch(`${baseUrl}/mcp`, {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      accept: 'application/json, text/event-stream',
      ...headers,
    },
    body: JSON.stringify(payload),
  });
  const body = parseSseOrJson(await res.text());
  return { status: res.status, headers: res.headers, body };
}

test('createAdmissionProxy enforces fail-closed policy and intact hash chain', async () => {
  const proxy = createAdmissionProxy({
    requireCaller: true,
    deniedTools: ['pe.push_signal'],
    deniedResources: ['secret://'],
    guardianEvaluator: async ({ method, params }) => {
      if (method === 'tools/call' && params.name === 're.list_machines') {
        throw new Error('upstream guardian offline');
      }
      return { disposition: 'allow', reason_code: 'allow', reason: 'ok' };
    },
  });

  const missingCaller = await proxy.evaluate(
    { headers: {} },
    { jsonrpc: '2.0', id: 1, method: 'tools/list', params: {} },
  );
  assert.equal(missingCaller.allowed, false);
  assert.equal(missingCaller.reasonCode, 'missing_caller_identity');

  const deniedTool = await proxy.evaluate(
    { headers: { 'x-acs-agent-id': 'agent-a', 'mcp-session-id': 's1' } },
    { jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: 'pe.push_signal', arguments: {} } },
  );
  assert.equal(deniedTool.allowed, false);
  assert.equal(deniedTool.reasonCode, 'tool_denied_by_policy');

  const deniedRes = await proxy.evaluate(
    { headers: { 'x-acs-agent-id': 'agent-a', 'mcp-session-id': 's1' } },
    { jsonrpc: '2.0', id: 3, method: 'resources/read', params: { uri: 'secret://master' } },
  );
  assert.equal(deniedRes.allowed, false);
  assert.equal(deniedRes.reasonCode, 'resource_denied_by_policy');

  const crossFrame = await proxy.evaluate(
    { headers: { 'x-acs-agent-id': 'agent-a', 'mcp-session-id': 's1', 'x-acs-frame-id': 'frame-1' } },
    {
      jsonrpc: '2.0',
      id: 4,
      method: 'tools/call',
      params: { name: 're.frame_read_document', arguments: { assetId: 'frame-2', docPath: 'notes.md' } },
    },
  );
  assert.equal(crossFrame.allowed, false);
  assert.equal(crossFrame.reasonCode, 'frame_scope_mismatch');

  const guardianDown = await proxy.evaluate(
    { headers: { 'x-acs-agent-id': 'agent-a', 'mcp-session-id': 's1' } },
    { jsonrpc: '2.0', id: 5, method: 'tools/call', params: { name: 're.list_machines', arguments: {} } },
  );
  assert.equal(guardianDown.allowed, false);
  assert.equal(guardianDown.code, -32005);
  assert.equal(guardianDown.reasonCode, 'guardian_unavailable');

  const okRead = await proxy.evaluate(
    { headers: { 'x-acs-agent-id': 'agent-a', 'mcp-session-id': 's1', 'x-acs-frame-id': 'frame-1' } },
    {
      jsonrpc: '2.0',
      id: 6,
      method: 'tools/call',
      params: { name: 're.frame_read_document', arguments: { assetId: 'frame-1', docPath: 'notes.md' } },
    },
  );
  assert.equal(okRead.allowed, true);

  const bundle = proxy.auditBundle();
  assert.equal(bundle.count, 6);
  assert.equal(bundle.verified, true);
  proxy.auditChain.items[2].disposition = 'allow';
  assert.equal(proxy.auditBundle().verified, false);
});

test('HTTP admission proxy blocks refused MCP calls before reaching stub server (#850, #714)', async () => {
  const lifecycleCalls = [];
  const lifecycleStub = createServer((req, res) => {
    const u = new URL(req.url, 'http://lifecycle.local');
    let raw = '';
    req.on('data', (c) => { raw += c; });
    req.on('end', () => {
      lifecycleCalls.push({ method: req.method, path: u.pathname, body: raw });
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ frameDoc: true, path: u.pathname }));
    });
  });
  const lifecyclePort = await listen(lifecycleStub);

  const reStub = createServer((req, res) => {
    lifecycleCalls.push({ method: req.method, path: req.url });
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify({ ok: true }));
  });
  const rePort = await listen(reStub);

  const gw = await startHttpGateway({
    RE_URL: `http://127.0.0.1:${rePort}`,
    PE_URL: `http://127.0.0.1:${rePort}`,
    LIFECYCLE_URL: `http://127.0.0.1:${lifecyclePort}`,
    RE_MCP_DENIED_TOOLS: 're.list_machines',
    RE_MCP_DENIED_RESOURCES: 'realityengine://instances',
  });

  try {
    const init = await postMcp(
      gw.baseUrl,
      { 'x-acs-agent-id': 'worker-1' },
      {
        jsonrpc: '2.0',
        id: 1,
        method: 'initialize',
        params: {
          protocolVersion: '2025-03-26',
          capabilities: {},
          clientInfo: { name: 'proxy-test', version: '1.0' },
        },
      },
    );
    const sid = init.headers.get('mcp-session-id');
    assert.ok(sid);

    // 1. Denied tool call NEVER reaches stub RE
    const denied = await postMcp(
      gw.baseUrl,
      { 'mcp-session-id': sid, 'x-acs-agent-id': 'worker-1' },
      { jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: 're.list_machines', arguments: {} } },
    );
    assert.equal(denied.body.error?.code, -32008);
    assert.equal(denied.body.error?.data?.reason_code, 'tool_denied_by_policy');
    assert.equal(lifecycleCalls.length, 0);

    // 2. Denied resource read NEVER reaches server
    const deniedRes = await postMcp(
      gw.baseUrl,
      { 'mcp-session-id': sid, 'x-acs-agent-id': 'worker-1' },
      { jsonrpc: '2.0', id: 3, method: 'resources/read', params: { uri: 'realityengine://instances' } },
    );
    assert.equal(deniedRes.body.error?.data?.reason_code, 'resource_denied_by_policy');
    assert.equal(lifecycleCalls.length, 0);

    // 3. Cross-frame frame-scoped call NEVER reaches lifecycle stub
    const crossFrame = await postMcp(
      gw.baseUrl,
      { 'mcp-session-id': sid, 'x-acs-agent-id': 'worker-1', 'x-acs-frame-id': 'frame-A' },
      {
        jsonrpc: '2.0',
        id: 4,
        method: 'tools/call',
        params: { name: 're.frame_list_documents', arguments: { assetId: 'frame-B' } },
      },
    );
    assert.equal(crossFrame.body.error?.data?.reason_code, 'frame_scope_mismatch');
    assert.equal(lifecycleCalls.length, 0);

    // 4. Matching frame-scoped call DOES reach lifecycle stub
    const okFrame = await postMcp(
      gw.baseUrl,
      { 'mcp-session-id': sid, 'x-acs-agent-id': 'worker-1', 'x-acs-frame-id': 'frame-A' },
      {
        jsonrpc: '2.0',
        id: 5,
        method: 'tools/call',
        params: { name: 're.frame_list_documents', arguments: { assetId: 'frame-A' } },
      },
    );
    assert.equal(okFrame.body.result?.isError, undefined);
    assert.equal(lifecycleCalls.length, 1);
    assert.equal(lifecycleCalls[0].path, '/frames/frame-A/documents');

    const auditResp = await fetch(`${gw.baseUrl}/audit`);
    const auditJson = await auditResp.json();
    assert.equal(auditJson.verified, true);
    assert.equal(auditJson.count, 5);
  } finally {
    gw.child.kill('SIGKILL');
    lifecycleStub.close();
    reStub.close();
  }
});
