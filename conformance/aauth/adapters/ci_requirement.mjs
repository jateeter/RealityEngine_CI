#!/usr/bin/env node
// AAUTH-03 / AAUTH-18 adapter: RealityEngine_CI mcp/src/aauth-deferred.js
// (`AAuth-Requirement` RFC 8941 parser & canonical formatter).
//
//   node ci_requirement.mjs <path to mcp/src/aauth-deferred.js>
//
// Reads one JSON case per stdin line ({"id","kind","input"}) and answers one
// line per case with the library's own parsed value. For canonical cases, also
// round-trips through formatAAuthRequirement so emitter drift fails closed.
import readline from 'node:readline';
import { pathToFileURL } from 'node:url';

const modPath = process.argv[2];
if (!modPath) {
  console.error('usage: ci_requirement.mjs <aauth-deferred.js>');
  process.exit(2);
}
const deferred = await import(pathToFileURL(modPath).href);

const run = {
  requirement: ({ header, canonical }) => {
    const parsed = deferred.parseAAuthRequirement(header);
    if (canonical) {
      const params = {};
      if (parsed.URL !== undefined) params.url = parsed.URL;
      if (parsed.Code !== undefined) params.code = parsed.Code;
      if (parsed.ResourceToken !== undefined) params['resource-token'] = parsed.ResourceToken;
      const formatted = deferred.formatAAuthRequirement(parsed.Requirement, params);
      if (formatted !== header) {
        return {
          result: 'reject',
          detail: `canonical re-format mismatch: got ${formatted}, expected ${header}`
        };
      }
    }
    return { value: parsed };
  }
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
