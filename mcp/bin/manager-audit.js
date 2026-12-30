#!/usr/bin/env node
// Local owner audit inspection. This is not an unauthenticated remote endpoint.
import { existsSync } from 'node:fs';
import { ManagerAudit } from '../src/manager-binding.js';
const args = process.argv.slice(2);
const position = args.indexOf('--dir'); const directory = position >= 0 ? args[position + 1] : null;
if (!directory || !existsSync(`${directory}/manager-audit.sqlite`)) throw new Error('Existing owner-private --dir audit store required');
const audit = new ManagerAudit(directory);
try {
  audit.db.exec('BEGIN');
  const checkpoint = audit.verify();
  const events = args.includes('--export') ? audit.db.prepare('SELECT * FROM events ORDER BY seq').all() : undefined;
  audit.db.exec('COMMIT');
  console.log(JSON.stringify({ kind: 'MANAGER_MCP_AUDIT_CHECKPOINT_V1', ...checkpoint, ...(events ? { events } : {}) }, null, 2));
} finally { audit.close(); }
