#!/usr/bin/env node
// Generates conformance/aauth/vectors/profile-negative.json (AAUTH-03, CI#1117):
// the fail-closed set that docs/AAUTH_PROFILE.md §3.3 and §7 require, beyond the
// community vectors. Deterministic: Ed25519 signatures are, and the key is the
// published RFC 8037 Appendix A.1 test key, so a rerun reproduces the file byte
// for byte (scripts/tests/test-aauth-conformance.sh checks that).
//
//   node conformance/aauth/harness/gen_profile_vectors.mjs [--check]
//
// Vectors whose verifier does not exist yet (HTTP message signatures, sub-agent
// tokens) are listed under "pending" with the AAuth item that brings the
// verifier; the gate reports them by name and never counts them as passed.
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.resolve(here, '..', 'vectors', 'profile-negative.json');

// RFC 8037 Appendix A.1 (a published test key, never a deployment key).
const D = 'nWGxne_9WmC6hEr0kuwsxERJxWl7MmkZcDusAxyuf2A';
const X = '11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo';
const KID = 'kPrK_qmxVWaYVA9wwBF6Iuo3vVzz7TxHCTwXBygrS4k';
const PUB = { kty: 'OKP', crv: 'Ed25519', x: X, kid: KID, alg: 'Ed25519', use: 'sig' };
const priv = crypto.createPrivateKey({ key: { kty: 'OKP', crv: 'Ed25519', x: X, d: D }, format: 'jwk' });

const b64u = (b) => Buffer.from(b).toString('base64url');
const seg = (o) => b64u(JSON.stringify(o));
const PAYLOAD = { iss: 'https://agent.example', sub: 'aauth:assistant@agent.example', iat: 1767225600, exp: 1767227400 };

const signEd = (header, payload = PAYLOAD) => {
  const input = `${seg(header)}.${seg(payload)}`;
  return `${input}.${b64u(crypto.sign(null, Buffer.from(input), priv))}`;
};
const good = signEd({ alg: 'Ed25519', typ: 'aa-agent+jwt', kid: KID });
const [gh, gp, gs] = good.split('.');
const hs256 = (() => {
  const input = `${seg({ alg: 'HS256', typ: 'aa-agent+jwt', kid: KID })}.${gp}`;
  // The classic confusion: the public key bytes used as an HMAC secret.
  return `${input}.${b64u(crypto.createHmac('sha256', Buffer.from(X, 'base64url')).update(input).digest())}`;
})();
const sigBytes = Buffer.from(gs, 'base64url');
const otherPayload = seg({ ...PAYLOAD, sub: 'aauth:intruder@agent.example' });

const jws = [
  { name: 'Ed25519 token verifies', token: good, expect: 'accept', clause: '§3.1' },
  { name: 'alg none is refused', token: `${seg({ alg: 'none', typ: 'aa-agent+jwt' })}.${gp}.`, expect: 'reject', clause: '§3.3 rule 1' },
  { name: 'missing alg is refused', token: signEd({ typ: 'aa-agent+jwt', kid: KID }), expect: 'reject', clause: '§3.3 rule 1' },
  { name: 'HS256 keyed with the public key is refused', token: hs256, expect: 'reject', clause: '§3.3 rule 1' },
  { name: 'polymorphic EdDSA header is refused', token: signEd({ alg: 'EdDSA', typ: 'aa-agent+jwt', kid: KID }), expect: 'reject', clause: '§3.1, §3.3 rule 1' },
  { name: 'tampered payload is refused', token: `${gh}.${otherPayload}.${gs}`, expect: 'reject', clause: '§3.3' },
  { name: '63-byte signature is refused', token: `${gh}.${gp}.${b64u(sigBytes.subarray(0, 63))}`, expect: 'reject', clause: '§3.3 rule 4' },
  { name: '65-byte signature is refused', token: `${gh}.${gp}.${b64u(Buffer.concat([sigBytes, Buffer.from([0])]))}`, expect: 'reject', clause: '§3.3 rule 4' },
  { name: 'padded (non-canonical) signature is refused', token: `${gh}.${gp}.${gs}==`, expect: 'reject', clause: '§3.3 rule 4' },
  { name: 'header alg differing from the JWK alg is refused', token: good, key: { ...PUB, alg: 'ES256' }, expect: 'reject', clause: '§3.3 rule 3' },
  { name: 'two-segment token is refused', token: `${gh}.${gp}`, expect: 'reject', clause: '§3.3' }
].map((c) => ({ key: PUB, allowedAlgs: ['Ed25519'], ...c }));

const { kid: _kid, use: _use, ...bare } = PUB;
const publicJwk = [
  { name: 'suite public JWK is accepted', jwk: PUB, expect: 'accept', clause: '§3.2' },
  { name: 'private member d is refused', jwk: { ...PUB, d: D }, expect: 'reject', clause: '§3.3 rule 2' },
  { name: 'missing alg is refused', jwk: (({ alg, ...r }) => r)(PUB), expect: 'reject', clause: '§3.2, §3.3 rule 2' },
  { name: 'alg EdDSA is refused', jwk: { ...PUB, alg: 'EdDSA' }, expect: 'reject', clause: '§3.1' },
  { name: 'alg none is refused', jwk: { ...PUB, alg: 'none' }, expect: 'reject', clause: '§3.3 rule 1' },
  { name: 'kty EC with crv Ed25519 is refused', jwk: { ...PUB, kty: 'EC' }, expect: 'reject', clause: '§3.3 rule 2' },
  { name: 'crv Ed448 with alg Ed25519 is refused', jwk: { ...PUB, crv: 'Ed448' }, expect: 'reject', clause: '§3.3 rule 2' },
  { name: 'crv X25519 with alg Ed25519 is refused', jwk: { ...PUB, crv: 'X25519' }, expect: 'reject', clause: '§3.3 rule 2' },
  { name: 'x of 31 bytes is refused', jwk: { ...PUB, x: b64u(Buffer.from(X, 'base64url').subarray(0, 31)) }, expect: 'reject', clause: '§3.3 rule 2' },
  { name: 'padded (non-canonical) x is refused', jwk: { ...PUB, x: `${X}=` }, expect: 'reject', clause: '§3.3 rule 4' },
  { name: 'bare OKP key without kid or use is accepted', jwk: bare, expect: 'accept', clause: '§3.3 interop scope' }
].map((c) => ({ expectedAlg: 'Ed25519', ...c }));

const pending = [
  { name: 'signature-key not among the covered components', kind: 'http-signature', owner: 'AAUTH-11', issue: 'localAssetStorageStack#68', clause: '§5.2 step 3' },
  { name: 'tampered Content-Digest', kind: 'http-signature', owner: 'AAUTH-11', issue: 'localAssetStorageStack#68', clause: '§5.2 step 4' },
  { name: 'created outside the replay window', kind: 'http-signature', owner: 'AAUTH-11', issue: 'localAssetStorageStack#68', clause: '§2.1, §5.2 step 3' },
  { name: 'replayed nonce', kind: 'http-signature', owner: 'AAUTH-11', issue: 'localAssetStorageStack#68', clause: '§2.1, §5.2 step 3' },
  { name: 'replayed jti', kind: 'agent-token', owner: 'AAUTH-07', issue: 'localAssetStorageStack#66', clause: '§7' },
  { name: 'depth-2 sub-agent token', kind: 'agent-token', owner: 'AAUTH-08', issue: 'localAssetStorageStack#67', clause: '§2 D4, §4.3' },
  { name: 'sub-agent reusing its parent key', kind: 'agent-token', owner: 'AAUTH-08', issue: 'localAssetStorageStack#67', clause: '§2 D4, §4.3' }
];

const doc = {
  schemaVersion: 1,
  description: 'Fail-closed negative set required by docs/AAUTH_PROFILE.md §3 and §7 (AAUTH-03). Generated by conformance/aauth/harness/gen_profile_vectors.mjs; do not edit by hand.',
  key: { note: 'RFC 8037 Appendix A.1 published test key', public: PUB },
  kinds: { 'jws-verify': jws, 'public-jwk': publicJwk },
  pending
};
const text = `${JSON.stringify(doc, null, 2)}\n`;

if (process.argv.includes('--check')) {
  const current = fs.existsSync(out) ? fs.readFileSync(out, 'utf8') : '';
  if (current !== text) {
    console.error(`profile vectors are stale: rerun node ${path.relative(process.cwd(), fileURLToPath(import.meta.url))}`);
    process.exit(1);
  }
  console.log('profile vectors: up to date');
} else {
  fs.mkdirSync(path.dirname(out), { recursive: true });
  fs.writeFileSync(out, text);
  console.log(`wrote ${out}: ${jws.length} jws-verify, ${publicJwk.length} public-jwk, ${pending.length} pending`);
}
