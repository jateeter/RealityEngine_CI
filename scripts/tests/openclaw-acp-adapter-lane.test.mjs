// The OpenClaw ACP adapter on the lane's TLS (RealityEngine_CI#668).
//
// The adapter used to default NODE_TLS_REJECT_UNAUTHORIZED to 0 and present no
// client certificate. Its calls now go through mcp/src/lane-tls.js laneFetch:
// with RE_TLS_* set they trust the lane CA alone, present the lane certificate
// to internal peers, and refuse plaintext to an internal host.
//
// A throwaway CA from the openssl CLI; a stub PE that serves TLS 1.3 and
// requires a lane client certificate, as the engines' PEs do on the lane; and a
// stranger signed by another CA. Loopback, ephemeral ports, stopped at the end.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import https from 'node:https';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { dispatchContext, patchDispatchRecord, postJson } from '../lib/openclaw-adapter.mjs';

const dir = mkdtempSync(join(tmpdir(), 'acp-adapter-lane-'));
const file = (n) => join(dir, n);
const ossl = (...a) => execFileSync('openssl', a, { cwd: dir, stdio: 'ignore' });

function ca(name) {
  ossl('ecparam', '-name', 'secp384r1', '-genkey', '-noout', '-out', `${name}.key`);
  ossl('req', '-x509', '-new', '-key', `${name}.key`, '-sha384', '-days', '2', '-subj', `/CN=${name}`,
    '-addext', 'basicConstraints=critical,CA:TRUE', '-addext', 'keyUsage=critical,keyCertSign,cRLSign', '-out', `${name}.crt`);
}

function issue(name, by = 'ca') {
  ossl('ecparam', '-name', 'secp384r1', '-genkey', '-noout', '-out', `${name}.key`);
  ossl('req', '-new', '-key', `${name}.key`, '-subj', `/CN=${name}`, '-out', `${name}.csr`);
  writeFileSync(file(`${name}.ext`), 'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n' +
    'extendedKeyUsage=serverAuth,clientAuth\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n');
  ossl('x509', '-req', '-in', `${name}.csr`, '-CA', `${by}.crt`, '-CAkey', `${by}.key`, '-CAcreateserial', '-sha384',
    '-days', '2', '-extfile', `${name}.ext`, '-out', `${name}.crt`);
  writeFileSync(file(`${name}.chain`), readFileSync(file(`${name}.crt`)) + readFileSync(file(`${by}.crt`)));
}

const listenOn = (s) => new Promise((r) => s.listen(0, '127.0.0.1', () => r(s.address().port)));

function server(name, by, seen) {
  return https.createServer({
    cert: readFileSync(file(`${name}.chain`)), key: readFileSync(file(`${name}.key`)), ca: readFileSync(file(`${by}.crt`)),
    requestCert: true, rejectUnauthorized: true, minVersion: 'TLSv1.3'
  }, (req, res) => {
    let body = '';
    req.on('data', (c) => (body += c));
    req.on('end', () => {
      seen.push({ method: req.method, url: req.url, cn: req.socket.getPeerCertificate()?.subject?.CN, protocol: req.socket.getProtocol() });
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(req.method === 'GET'
        ? JSON.stringify({ record: { envelope: { dispatch: { autonomyMode: 'observe' }, ces: { domain: 'energy' } } } })
        : JSON.stringify({ ok: true, echo: body ? JSON.parse(body) : null }));
    });
  });
}

test('the ACP adapter on the lane: lane CA, client certificate, no plaintext', async (t) => {
  ca('ca'); ca('other-ca');
  issue('adapter'); issue('pe'); issue('stranger', 'other-ca');
  const saved = { ...process.env };
  Object.assign(process.env, { RE_TLS_CERT: file('adapter.chain'), RE_TLS_KEY: file('adapter.key'), RE_TLS_CA: file('ca.crt') });
  delete process.env.NODE_TLS_REJECT_UNAUTHORIZED;

  const seen = [];
  const pe = server('pe', 'ca', seen);
  const stranger = server('stranger', 'other-ca', []);
  const pePort = await listenOn(pe);
  const strangerPort = await listenOn(stranger);
  t.after(() => {
    pe.close(); stranger.close();
    for (const k of Object.keys(process.env)) if (!(k in saved)) delete process.env[k];
    Object.assign(process.env, saved);
    rmSync(dir, { recursive: true, force: true });
  });
  const peUrl = `https://127.0.0.1:${pePort}`;

  // Each of the adapter's calls reaches an mTLS-only PE with the lane certificate, over TLS 1.3.
  const posted = await postJson(`${peUrl}/api/integrations/acp/completion`, { values: [1, 0, 0.9, 0] });
  assert.equal(posted.status, 200);
  assert.deepEqual(posted.body.echo, { values: [1, 0, 0.9, 0] });
  const patched = await patchDispatchRecord(peUrl, 'd-1', { status: 'completed' });
  assert.equal(patched.status, 200);
  const context = await dispatchContext({ dispatchId: 'd-1' }, peUrl);
  assert.equal(context.mode, 'observe');
  assert.deepEqual(seen.map((s) => [s.method, s.cn, s.protocol]), [
    ['POST', 'adapter', 'TLSv1.3'], ['PATCH', 'adapter', 'TLSv1.3'], ['GET', 'adapter', 'TLSv1.3']
  ]);

  // A server the lane CA did not sign is refused: verification is never off.
  await assert.rejects(postJson(`https://127.0.0.1:${strangerPort}/x`, {}), (e) => /certificate|self.signed|verify/i.test(String(e.code || e.message)));

  // Plaintext to an internal host (here the single-label RFC 2606 name invalid) is refused on the lane, before any connection.
  await assert.rejects(postJson('http://invalid:18789/v1/chat/completions', {}), /refusing plaintext/); // insecure-transport: negative-test
});
