// An ACS ask through the admission proxy (RealityEngine_CI#1187): the proxy
// returns the Guardian's ask_id in the -32008 decision and passes a retry's
// x-acs-ask-id to the Guardian beside the payload, never inside it. Its own file:
// the proxy's lane-TLS client is cached per process with the first PKI it sees.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:https';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

import { createAdmissionProxy, deriveAcsSessionKey, signAcsEnvelope } from '../src/admission-proxy.js';

const TEST_ACS_MASTER_KEY_HEX = '6b'.repeat(32);
const TEST_ACS_MASTER_KEY = Buffer.from(TEST_ACS_MASTER_KEY_HEX, 'hex');

function makePki() {
  const dir = mkdtempSync(join(tmpdir(), 'mcp-ask-tls-'));
  const file = (name) => join(dir, name);
  const ossl = (...args) => execFileSync('openssl', args, { cwd: dir, stdio: 'ignore' });
  ossl('ecparam', '-name', 'secp384r1', '-genkey', '-noout', '-out', 'ca.key');
  ossl('req', '-x509', '-new', '-key', 'ca.key', '-sha384', '-days', '2', '-subj', '/CN=ask-test-ca',
    '-addext', 'basicConstraints=critical,CA:TRUE', '-addext', 'keyUsage=critical,keyCertSign,cRLSign', '-out', 'ca.crt');
  for (const name of ['gateway', 'stub']) {
    ossl('ecparam', '-name', 'secp384r1', '-genkey', '-noout', '-out', `${name}.key`);
    ossl('req', '-new', '-key', `${name}.key`, '-subj', `/CN=${name}`, '-out', `${name}.csr`);
    writeFileSync(file(`${name}.ext`), 'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n'
      + 'extendedKeyUsage=serverAuth,clientAuth\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n');
    ossl('x509', '-req', '-in', `${name}.csr`, '-CA', 'ca.crt', '-CAkey', 'ca.key', '-CAcreateserial', '-sha384', '-days', '2',
      '-extfile', `${name}.ext`, '-out', `${name}.crt`);
    writeFileSync(file(`${name}.chain`), readFileSync(file(`${name}.crt`)) + readFileSync(file('ca.crt')));
  }
  return { file, cleanup: () => rmSync(dir, { recursive: true, force: true }) };
}

// A Guardian stand-in that signs as the real one does and decides with `decide`.
function createGuardianStub(stubTls, { onHook, decide }) {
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
        reply = signAcsEnvelope(sk, { jsonrpc: '2.0', id: body.id ?? null, result: { server_hello: { acs_version: '0.1.5', session_id: sid } } });
      } else {
        onHook(params);
        reply = signAcsEnvelope(sk, { jsonrpc: '2.0', id: body.id ?? null, result: decide(body) });
      }
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify(reply));
    });
  });
  return { server };
}

function listen(server) {
  return new Promise((res) => server.listen(0, '127.0.0.1', () => res(server.address().port)));
}

test('an ACS ask: the proxy returns its ask_id and passes x-acs-ask-id to the Guardian outside the payload (#1187)', async () => {
  const pki = makePki();
  const stubTls = {
    cert: readFileSync(pki.file('stub.chain')),
    key: readFileSync(pki.file('stub.key')),
    ca: readFileSync(pki.file('ca.crt')),
    requestCert: true,
    rejectUnauthorized: true,
    minVersion: 'TLSv1.3',
  };
  const hooks = [];
  // The Guardian stand-in: `ask` for a mutating call, `allow` for its retry
  // naming the ask once, then `deny` as already used.
  let used = false;
  const guardian = createGuardianStub(stubTls, {
    onHook: (params) => hooks.push(params),
    decide: (body) => {
      const askId = body.params.ask_id;
      if (!askId) return { disposition: 'ask', reason_code: 'requires_approval', reason: 'mutating MCP tool', ask_id: 'acs-ask-7f' };
      if (askId === 'acs-ask-7f' && !used) { used = true; return { disposition: 'allow', reason_code: 'ask_approved', reason: 'approved', ask_id: askId }; }
      return { disposition: 'deny', reason_code: 'ask_already_used', reason: 'used', ask_id: askId };
    },
  });
  const savedTls = { cert: process.env.RE_TLS_CERT, key: process.env.RE_TLS_KEY, ca: process.env.RE_TLS_CA };
  process.env.RE_TLS_CERT = pki.file('gateway.chain');
  process.env.RE_TLS_KEY = pki.file('gateway.key');
  process.env.RE_TLS_CA = pki.file('ca.crt');
  try {
    const gPort = await listen(guardian.server);
    const proxy = createAdmissionProxy({ acsUrl: `https://127.0.0.1:${gPort}/api/acs`, acsMasterKey: TEST_ACS_MASTER_KEY_HEX });
    const headers = { 'x-acs-agent-id': 'agent-ask', 'mcp-session-id': 'sess-ask' };
    const body = { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name: 're.write', arguments: { v: 1 } } };

    const asked = await proxy.evaluate({ headers }, body);
    assert.equal(asked.allowed, false);
    assert.equal(asked.code, -32008);
    assert.equal(asked.reasonCode, 'requires_approval');
    assert.equal(asked.guardianDisposition, 'ask');
    assert.equal(asked.askId, 'acs-ask-7f');

    const retried = await proxy.evaluate({ headers: { ...headers, 'x-acs-ask-id': 'acs-ask-7f' } }, body);
    assert.equal(retried.allowed, true);
    assert.equal(retried.reasonCode, 'allow');
    const again = await proxy.evaluate({ headers: { ...headers, 'x-acs-ask-id': 'acs-ask-7f' } }, body);
    assert.equal(again.allowed, false);
    assert.equal(again.reasonCode, 'ask_already_used');

    // The retry's payload is the first call's; the ask id travels beside it.
    assert.equal(hooks.length, 3);
    assert.equal(hooks[0].ask_id, undefined);
    assert.equal(hooks[1].ask_id, 'acs-ask-7f');
    assert.deepEqual(hooks[1].payload, hooks[0].payload);
    assert.equal(hooks[1].metadata.session_id, hooks[0].metadata.session_id);

    const bad = await proxy.evaluate({ headers: { ...headers, 'x-acs-ask-id': '../etc' } }, body);
    assert.equal(bad.allowed, false);
    assert.equal(bad.reasonCode, 'invalid_ask_id');
    assert.equal(hooks.length, 3, 'an invalid ask id never reaches the Guardian');
  } finally {
    for (const [k, envKey] of [['cert', 'RE_TLS_CERT'], ['key', 'RE_TLS_KEY'], ['ca', 'RE_TLS_CA']]) {
      if (savedTls[k] === undefined) delete process.env[envKey];
      else process.env[envKey] = savedTls[k];
    }
    guardian.server.close();
    pki.cleanup();
  }
});
