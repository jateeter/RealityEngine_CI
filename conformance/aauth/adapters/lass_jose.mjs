#!/usr/bin/env node
// AAUTH-03 adapter: localAssetStorageStack lifecycle/src/jose.js (AAUTH-04).
//
//   node lass_jose.mjs <path to lifecycle/src/jose.js>
//
// Reads one JSON case per stdin line ({"id","kind","input"}) and answers one
// line per case with the library's own result. It never sees the expected
// result and decides nothing itself: accept means the library returned, reject
// means it threw (the message is passed back as detail).
import readline from 'node:readline';
import { pathToFileURL } from 'node:url';

const josePath = process.argv[2];
if (!josePath) {
  console.error('usage: lass_jose.mjs <jose.js>');
  process.exit(2);
}
const jose = await import(pathToFileURL(josePath).href);

const run = {
  'jws-verify': ({ token, key, allowedAlgs }) => {
    jose.verify(token, key, { allowedAlgs, requireJwkAlg: true });
    return { result: 'accept' };
  },
  'public-jwk': ({ jwk, expectedAlg }) => {
    jose.validatePublicJwk(jwk, { expectedAlg, requireAlg: true });
    return { result: 'accept' };
  },
  'jwk-thumbprint': ({ jwk }) => ({ value: jose.thumbprint(jwk) })
};

const rl = readline.createInterface({ input: process.stdin });
for await (const line of rl) {
  if (!line.trim()) continue;
  const { id, kind, input } = JSON.parse(line);
  let answer;
  if (!Object.hasOwn(run, kind)) {
    answer = { not_offered: kind };
  } else {
    try {
      answer = run[kind](input);
    } catch (e) {
      answer = { result: 'reject', detail: String(e?.message || e) };
    }
  }
  process.stdout.write(`${JSON.stringify({ id, ...answer })}\n`);
}
