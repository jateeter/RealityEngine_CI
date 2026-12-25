import assert from 'node:assert/strict';
import { execFile, execFileSync, spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer, request as httpsRequestRaw } from 'node:https';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';

import { createAdmissionProxy, deriveAcsSessionKey, signAcsEnvelope } from '../src/admission-proxy.js';

const TEST_ACS_MASTER_KEY_HEX = '6b'.repeat(32);
const TEST_ACS_MASTER_KEY = Buffer.from(TEST_ACS_MASTER_KEY_HEX, 'hex');

function createSignedGuardianStub(stubTls, { tamperNext = () => false, onHook = null } = {}) {
  const seenRequestIds = new Set();
  const server = createServer(stubTls, (req, res) => {
    let raw = '';
    req.on('data', (c) => { raw += c; });
    req.on('end', () => {
      const body = JSON.parse(raw || '{}');
      const params = body.params || {};
      const sid = params.session_id || params.metadata?.session_id || 'mcp-http';
      const sk = deriveAcsSessionKey(TEST_ACS_MASTER_KEY, sid);
      let reply;
      if (body.method === 'handshake/hello') {
        reply = signAcsEnvelope(sk, {
          jsonrpc: '2.0',
          id: body.id ?? null,
          result: { server_hello: { acs_version: '0.1.5', session_id: sid } },
        });
      } else {
        const reqId = String(params.request_id || '');
        if (!reqId || seenRequestIds.has(reqId)) {
          reply = signAcsEnvelope(sk, {
            jsonrpc: '2.0',
            id: body.id ?? null,
            error: { code: -32002, message: `Replay detected for request_id=${reqId}` },
          });
        } else {
          seenRequestIds.add(reqId);
          if (onHook) onHook(body, reqId);
          reply = signAcsEnvelope(sk, {
            jsonrpc: '2.0',
            id: body.id ?? null,
            result: { disposition: 'allow', reason_code: 'allow', reason: 'guardian-ok' },
          });
        }
        if (tamperNext()) {
          reply = { ...reply, signature: '0'.repeat(64) };
        }
      }
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify(reply));
    });
  });
  return { server, seenRequestIds };
}

const here = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(here, '../..');
const gatewayEntry = resolve(here, '../src/http-server.js');
const smokeScript = resolve(here, '../../scripts/regression-mcp-smoke.mjs');

function listen(server) {
  return new Promise((res) => server.listen(0, '127.0.0.1', () => res(server.address().port)));
}

function makePki() {
  const dir = mkdtempSync(join(tmpdir(), 'mcp-admission-tls-'));
  const file = (name) => join(dir, name);
  const ossl = (...args) => execFileSync('openssl', args, { cwd: dir, stdio: 'ignore' });

  ossl('ecparam', '-name', 'secp384r1', '-genkey', '-noout', '-out', 'ca.key');
  ossl(
    'req',
    '-x509',
    '-new',
    '-key',
    'ca.key',
    '-sha384',
    '-days',
    '2',
    '-subj',
    '/CN=admission-test-ca',
    '-addext',
    'basicConstraints=critical,CA:TRUE',
    '-addext',
    'keyUsage=critical,keyCertSign,cRLSign',
    '-out',
    'ca.crt',
  );

  for (const name of ['gateway', 'stub', 'client']) {
    ossl('ecparam', '-name', 'secp384r1', '-genkey', '-noout', '-out', `${name}.key`);
    ossl('req', '-new', '-key', `${name}.key`, '-subj', `/CN=${name}`, '-out', `${name}.csr`);
    writeFileSync(
      file(`${name}.ext`),
      'basicConstraints=critical,CA:FALSE\n' +
        'keyUsage=critical,digitalSignature\n' +
        'extendedKeyUsage=serverAuth,clientAuth\n' +
        'subjectAltName=DNS:localhost,IP:127.0.0.1\n',
    );
    ossl(
      'x509',
      '-req',
      '-in',
      `${name}.csr`,
      '-CA',
      'ca.crt',
      '-CAkey',
      'ca.key',
      '-CAcreateserial',
      '-sha384',
      '-days',
      '2',
      '-extfile',
      `${name}.ext`,
      '-out',
      `${name}.crt`,
    );
    writeFileSync(file(`${name}.chain`), readFileSync(file(`${name}.crt`)) + readFileSync(file('ca.crt')));
  }

  return {
    file,
    cleanup: () => rmSync(dir, { recursive: true, force: true }),
  };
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

// The gateway binds port 0 and logs the port the OS gave it. Probing a free
// port, closing it and handing the number over raced every other process on
// the host: a hosted regression run lost the port in between (EADDRINUSE,
// RealityEngine_CI#1030).
const boundPort = (log) => Number((/listening on https?:\/\/[^\s/]+:(\d+)\/mcp/.exec(log) || [])[1]);

async function startHttpsGateway(pki, env = {}) {
  const child = spawn(process.execPath, [gatewayEntry], {
    env: {
      ...process.env,
      RE_MCP_UNIVERSE_FILE: 'off',
      RE_REGISTRY_URL: '',
      RE_MCP_HTTP_HOST: '127.0.0.1',
      RE_MCP_HTTP_PORT: '0',
      RE_TLS_CERT: pki.file('gateway.chain'),
      RE_TLS_KEY: pki.file('gateway.key'),
      RE_TLS_CA: pki.file('ca.crt'),
      ...env,
    },
    stdio: ['ignore', 'ignore', 'pipe'],
  });
  let log = '';
  child.stderr.on('data', (d) => {
    log += d;
  });

  const deadline = Date.now() + 15000;
  while (Date.now() < deadline && !log.includes('listening on https://')) {
    await new Promise((r) => setTimeout(r, 100));
  }
  if (!log.includes('listening on https://')) {
    child.kill('SIGKILL');
    throw new Error(`MCP gateway failed TLS startup: ${log}`);
  }
  const port = boundPort(log);
  return { child, port };
}

function httpsRequest(pki, port, { method = 'GET', path = '/', headers = {}, body } = {}) {
  return new Promise((resolvePromise, reject) => {
    const req = httpsRequestRaw(
      {
        host: '127.0.0.1',
        port,
        path,
        method,
        headers,
        servername: 'localhost',
        ca: readFileSync(pki.file('ca.crt')),
        cert: readFileSync(pki.file('client.chain')),
        key: readFileSync(pki.file('client.key')),
      },
      (res) => {
        let text = '';
        res.on('data', (c) => {
          text += c;
        });
        res.on('end', () => resolvePromise({ status: res.statusCode ?? 0, headers: res.headers, text }));
        res.on('error', reject);
      },
    );
    req.on('error', reject);
    if (body !== undefined) req.write(body);
    req.end();
  });
}

async function postMcp(pki, port, headers, payload) {
  const body = JSON.stringify(payload);
  const res = await httpsRequest(pki, port, {
    method: 'POST',
    path: '/mcp',
    headers: {
      'content-type': 'application/json',
      accept: 'application/json, text/event-stream',
      'content-length': String(Buffer.byteLength(body)),
      ...headers,
    },
    body,
  });
  return { status: res.status, headers: res.headers, body: parseSseOrJson(res.text) };
}

test('createAdmissionProxy and http-server refuse to start without RE_MCP_ACS_URL (fail-closed)', async () => {
  const saved = process.env.RE_MCP_ACS_URL;
  delete process.env.RE_MCP_ACS_URL;
  try {
    assert.throws(() => createAdmissionProxy(), /RE_MCP_ACS_URL is required/);
  } finally {
    if (saved !== undefined) process.env.RE_MCP_ACS_URL = saved;
  }

  const pki = makePki();
  try {
    const child = spawn(process.execPath, [gatewayEntry], {
      env: {
        ...process.env,
        RE_MCP_UNIVERSE_FILE: 'off',
        RE_REGISTRY_URL: '',
        RE_MCP_ACS_URL: '',
        RE_MCP_HTTP_HOST: '127.0.0.1',
        RE_MCP_HTTP_PORT: '0',
        RE_TLS_CERT: pki.file('gateway.chain'),
        RE_TLS_KEY: pki.file('gateway.key'),
        RE_TLS_CA: pki.file('ca.crt'),
      },
      stdio: ['ignore', 'ignore', 'pipe'],
    });
    let stderr = '';
    child.stderr.on('data', (d) => { stderr += d; });
    const [code] = await once(child, 'exit');
    assert.notEqual(code, 0, 'MCP gateway must exit non-zero when RE_MCP_ACS_URL is unset');
    assert.match(stderr, /RE_MCP_ACS_URL is required/);
  } finally {
    pki.cleanup();
  }
});

test('admission proxy verifies Guardian HMAC signatures and mints unique request_id on identical repeats', async () => {
  const pki = makePki();
  const stubTls = {
    cert: readFileSync(pki.file('stub.chain')),
    key: readFileSync(pki.file('stub.key')),
    ca: readFileSync(pki.file('ca.crt')),
    requestCert: true,
    rejectUnauthorized: true,
    minVersion: 'TLSv1.3',
  };
  let tamper = false;
  const seenIds = [];
  const guardian = createSignedGuardianStub(stubTls, {
    tamperNext: () => tamper,
    onHook: (_body, reqId) => seenIds.push(reqId),
  });
  const savedTls = {
    cert: process.env.RE_TLS_CERT,
    key: process.env.RE_TLS_KEY,
    ca: process.env.RE_TLS_CA,
  };
  process.env.RE_TLS_CERT = pki.file('gateway.chain');
  process.env.RE_TLS_KEY = pki.file('gateway.key');
  process.env.RE_TLS_CA = pki.file('ca.crt');
  try {
    const gPort = await listen(guardian.server);
    const proxy = createAdmissionProxy({
      acsUrl: `https://127.0.0.1:${gPort}/api/acs`,
      acsMasterKey: TEST_ACS_MASTER_KEY_HEX,
    });
    const req = { headers: { 'x-acs-agent-id': 'agent-repeat', 'mcp-session-id': 'sess-repeat' } };
    const body = { jsonrpc: '2.0', id: 1, method: 'tools/list', params: {} };

    // Identical legitimate repeats must both pass (distinct UUID request_id, no replay collision).
    const r1 = await proxy.evaluate(req, body);
    const r2 = await proxy.evaluate(req, body);
    assert.equal(r1.allowed, true);
    assert.equal(r2.allowed, true);
    assert.equal(seenIds.length, 2);
    assert.notEqual(seenIds[0], seenIds[1], 'identical MCP requests must carry unique request_ids');

    // Tampered Guardian signature must be refused fail-closed.
    tamper = true;
    const r3 = await proxy.evaluate(req, body);
    assert.equal(r3.allowed, false);
    assert.equal(r3.code, -32005);
    assert.equal(r3.reasonCode, 'guardian_signature_invalid');
  } finally {
    for (const [k, envKey] of [['cert', 'RE_TLS_CERT'], ['key', 'RE_TLS_KEY'], ['ca', 'RE_TLS_CA']]) {
      if (savedTls[k] === undefined) delete process.env[envKey];
      else process.env[envKey] = savedTls[k];
    }
    guardian.server.close();
    pki.cleanup();
  }
});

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

test('HTTPS mTLS admission proxy blocks refused MCP calls before reaching stub server (#850, #714)', async () => {
  const pki = makePki();
  const stubTls = {
    cert: readFileSync(pki.file('stub.chain')),
    key: readFileSync(pki.file('stub.key')),
    ca: readFileSync(pki.file('ca.crt')),
    requestCert: true,
    rejectUnauthorized: true,
    minVersion: 'TLSv1.3',
  };

  const lifecycleCalls = [];
  const lifecycleStub = createServer(stubTls, (req, res) => {
    const u = new URL(req.url, 'https://lifecycle.invalid');
    let raw = '';
    req.on('data', (c) => { raw += c; });
    req.on('end', () => {
      lifecycleCalls.push({ method: req.method, path: u.pathname, body: raw });
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ frameDoc: true, path: u.pathname }));
    });
  });

  const reStub = createServer(stubTls, (req, res) => {
    lifecycleCalls.push({ method: req.method, path: req.url });
    req.resume();
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify({ ok: true }));
  });
  const guardian = createSignedGuardianStub(stubTls);

  let gw;
  try {
    const lifecyclePort = await listen(lifecycleStub);
    const rePort = await listen(reStub);
    const guardianPort = await listen(guardian.server);

    gw = await startHttpsGateway(pki, {
      RE_URL: `https://127.0.0.1:${rePort}`,
      PE_URL: `https://127.0.0.1:${rePort}`,
      LIFECYCLE_URL: `https://127.0.0.1:${lifecyclePort}`,
      RE_MCP_ACS_URL: `https://127.0.0.1:${guardianPort}/api/acs`,
      RE_ACS_MASTER_KEY: TEST_ACS_MASTER_KEY_HEX,
      RE_MCP_DENIED_TOOLS: 're.list_machines',
      RE_MCP_DENIED_RESOURCES: 'realityengine://instances',
    });

    const init = await postMcp(
      pki,
      gw.port,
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
    const sid = init.headers['mcp-session-id'];
    assert.ok(sid);

    // 1. Denied tool call NEVER reaches stub RE
    const denied = await postMcp(
      pki,
      gw.port,
      { 'mcp-session-id': sid, 'x-acs-agent-id': 'worker-1' },
      { jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: 're.list_machines', arguments: {} } },
    );
    assert.equal(denied.body.error?.code, -32008);
    assert.equal(denied.body.error?.data?.reason_code, 'tool_denied_by_policy');
    assert.equal(lifecycleCalls.length, 0);

    // 2. Denied resource read NEVER reaches server
    const deniedRes = await postMcp(
      pki,
      gw.port,
      { 'mcp-session-id': sid, 'x-acs-agent-id': 'worker-1' },
      { jsonrpc: '2.0', id: 3, method: 'resources/read', params: { uri: 'realityengine://instances' } },
    );
    assert.equal(deniedRes.body.error?.data?.reason_code, 'resource_denied_by_policy');
    assert.equal(lifecycleCalls.length, 0);

    // 3. Cross-frame frame-scoped call NEVER reaches lifecycle stub
    const crossFrame = await postMcp(
      pki,
      gw.port,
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
      pki,
      gw.port,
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

    const auditResp = await httpsRequest(pki, gw.port, { method: 'GET', path: '/audit' });
    assert.equal(auditResp.status, 200);
    const auditJson = JSON.parse(auditResp.text);
    assert.equal(auditJson.verified, true);
    assert.equal(auditJson.count, 5);
  } finally {
    if (gw) gw.child.kill('SIGKILL');
    guardian.server.close();
    lifecycleStub.close();
    reStub.close();
    pki.cleanup();
  }
});

test('regression-mcp-smoke verifies fail-closed and admitted frame-scoped lifecycle tools over mTLS (#1011)', async () => {
  const pki = makePki();
  const stubTls = {
    cert: readFileSync(pki.file('stub.chain')),
    key: readFileSync(pki.file('stub.key')),
    ca: readFileSync(pki.file('ca.crt')),
    requestCert: true,
    rejectUnauthorized: true,
    minVersion: 'TLSv1.3',
  };

  const workDir = mkdtempSync(join(tmpdir(), 'mcp-smoke-frame-'));
  const lifecycleCalls = [];
  const lifecycleStub = createServer(stubTls, (req, res) => {
    const u = new URL(req.url, 'https://lifecycle.invalid');
    req.resume();
    lifecycleCalls.push({
      method: req.method,
      path: u.pathname,
    });
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify({ ok: true, path: u.pathname, documents: ['notes.md'], content: 'ok' }));
  });

  let registryPayload = { instances: [] };
  const reStub = createServer(stubTls, (req, res) => {
    const u = new URL(req.url, 'https://engine.invalid');
    req.resume();
    res.writeHead(200, { 'content-type': 'application/json' });
    if (u.pathname === '/instances') {
      res.end(JSON.stringify(registryPayload));
      return;
    }
    res.end(JSON.stringify({ ok: true, machines: [], records: [], dispatches: [], sources: [], events: [] }));
  });

  const runSmoke = (args, envOverrides = {}) =>
    new Promise((resolvePromise, reject) => {
      execFile(
        process.execPath,
        [smokeScript, ...args],
        {
          cwd: repoRoot,
          env: {
            ...process.env,
            RE_TLS_CERT: pki.file('client.chain'),
            RE_TLS_KEY: pki.file('client.key'),
            RE_TLS_CA: pki.file('ca.crt'),
            ...envOverrides,
          },
        },
        (error, stdout, stderr) => {
          if (error) {
            reject(new Error(`regression-mcp-smoke failed (${error.code}): ${stderr || stdout || error.message}`));
            return;
          }
          resolvePromise({ stdout, stderr });
        },
      );
    });

  const guardian = createSignedGuardianStub(stubTls);

  let gw;
  try {
    const lifecyclePort = await listen(lifecycleStub);
    const rePort = await listen(reStub);
    const guardianPort = await listen(guardian.server);
    const reBaseUrl = `https://127.0.0.1:${rePort}`;
    registryPayload = {
      instances: [
        { id: 'cpp-1', runtime: 'cpp', re_url: reBaseUrl, pe_url: reBaseUrl },
        { id: 'lsp-1', runtime: 'lsp', re_url: reBaseUrl, pe_url: reBaseUrl },
      ],
    };
    const registryPath = join(workDir, 're-registry.json');
    writeFileSync(registryPath, JSON.stringify(registryPayload));

    gw = await startHttpsGateway(pki, {
      RE_REGISTRY_URL: `${reBaseUrl}/instances`,
      LIFECYCLE_URL: `https://127.0.0.1:${lifecyclePort}`,
      RE_MCP_ACS_URL: `https://127.0.0.1:${guardianPort}/api/acs`,
      RE_ACS_MASTER_KEY: TEST_ACS_MASTER_KEY_HEX,
    });

    const mcpUrl = `https://127.0.0.1:${gw.port}`;
    const noFrameOut = join(workDir, 'mcp-smoke-no-frame.json');
    await runSmoke([
      '--mcp-url', mcpUrl,
      '--registry', registryPath,
      '--skip-completion-ingest',
      '--out', noFrameOut,
    ]);

    const noFrameReport = JSON.parse(readFileSync(noFrameOut, 'utf8'));
    assert.deepEqual(noFrameReport.failures, []);
    assert.equal(lifecycleCalls.length, 0);
    for (const toolName of ['re.frame_list_documents', 're.frame_read_document']) {
      const entries = noFrameReport.smokeTools.filter((entry) => entry.tool === toolName);
      assert.equal(entries.length, 1, `${toolName} must run once across lifecycle, not per engine instance`);
      assert.equal(entries[0].instance, 'lifecycle');
      assert.equal(entries[0].status, 'passed');
      assert.equal(entries[0].mode, 'admission-refused-without-frame');
      assert.equal(entries[0].reasonCode, 'frame_scope_mismatch');
    }

    const withFrameOut = join(workDir, 'mcp-smoke-with-frame.json');
    await runSmoke([
      '--mcp-url', mcpUrl,
      '--registry', registryPath,
      '--frame-id', 'frame-A',
      '--frame-doc-path', 'notes.md',
      '--skip-completion-ingest',
      '--out', withFrameOut,
    ]);

    const withFrameReport = JSON.parse(readFileSync(withFrameOut, 'utf8'));
    assert.deepEqual(withFrameReport.failures, []);
    assert.deepEqual(
      lifecycleCalls.map((call) => `${call.method} ${call.path}`),
      [
        'GET /frames/frame-A/documents',
        'GET /frames/frame-A/documents/notes.md',
      ],
    );
    for (const toolName of ['re.frame_list_documents', 're.frame_read_document']) {
      const entries = withFrameReport.smokeTools.filter((entry) => entry.tool === toolName);
      assert.equal(entries.length, 1);
      assert.equal(entries[0].instance, 'lifecycle');
      assert.equal(entries[0].status, 'passed');
      assert.equal(entries[0].mode, 'frame-scoped-admitted');
    }
  } finally {
    if (gw) gw.child.kill('SIGKILL');
    guardian.server.close();
    lifecycleStub.close();
    reStub.close();
    rmSync(workDir, { recursive: true, force: true });
    pki.cleanup();
  }
});
