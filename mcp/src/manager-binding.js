// Explicit instance-scoped Manager tools. Caller headers never grant capability.
import { AsyncLocalStorage } from 'node:async_hooks';
import { createHash, randomUUID } from 'node:crypto';
import { constants, existsSync, lstatSync, openSync, closeSync, readFileSync } from 'node:fs';
import { dirname, isAbsolute, parse, resolve } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { laneFetch, laneSettings } from './lane-tls.js';
import { mutationPolicy } from './config.js';

const context = new AsyncLocalStorage();
const ID = /^[A-Za-z0-9_-]{1,128}$/;
const PIN = /^[0-9a-f]{64}$/;
export const MANAGER_OBSERVATIONS = {
  re_state: '/api/perceptual-simulation/state', pe_state: '/api/pe/state',
  machines: '/api/machines', machine_graph: '/api/machine-graph',
  re_health: '/api/health', pe_health: '/api/pe/health', streams: '/api/engine-streams', audit: null,
};
export const MANAGER_CONTROLS = { step: '/api/perceptual-simulation/step', push: '/api/pe/push', stop_auto: '/api/pe/auto/stop' };
export const withManagerContext = (value, fn) => context.run(value, fn);
// Sort recursively: an array replacer would silently omit nested keys.
const canonical = value => JSON.stringify(value, (_key, item) => item && typeof item === 'object' && !Array.isArray(item)
  ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item);
const hash = value => createHash('sha256').update(typeof value === 'string' || Buffer.isBuffer(value) ? value : JSON.stringify(value)).digest('hex');

function privateFile(file) {
  if (!isAbsolute(file)) throw new Error('Absolute owner-private file required');
  const info = lstatSync(file);
  if (!info.isFile() || info.isSymbolicLink() || info.nlink !== 1 || info.uid !== process.getuid() || (info.mode & 0o077)) throw new Error('Owner-private regular file required');
  return file;
}
export function loadManagerPolicy(file = process.env.RE_MCP_MANAGER_POLICY) {
  privateFile(file || '');
  const raw = readFileSync(file, 'utf8'); if (raw.length > 65536) throw new Error('Bounded Manager policy required');
  const policy = JSON.parse(raw);
  if (![JSON.stringify(policy), JSON.stringify(policy, null, 2)].some(s => raw.trim() === s)) throw new Error('Canonical JSON policy required (no duplicate keys)');
  if (policy.kind !== 'MANAGER_MCP_POLICY_V1' || policy.enabled !== true || !Array.isArray(policy.principals)) throw new Error('Enabled Manager policy required');
  if (typeof policy.managerUrl !== 'string') throw new Error('Manager origin required');
  const url = new URL(policy.managerUrl);
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash || !['', '/'].includes(url.pathname)) throw new Error('Fixed HTTPS Manager origin required');
  const ids = new Set(), pins = new Set();
  for (const principal of policy.principals) {
    if (typeof principal.id !== 'string' || typeof principal.certificateSHA256 !== 'string' || !ID.test(principal.id) || !PIN.test(principal.certificateSHA256) || ids.has(principal.id) || pins.has(principal.certificateSHA256)) throw new Error('Unique principal id and certificate pin required');
    ids.add(principal.id); pins.add(principal.certificateSHA256);
    if (!Array.isArray(principal.instances) || !principal.instances.length || principal.instances.some(id => !ID.test(id))) throw new Error('Exact instance capabilities required');
    if (!Array.isArray(principal.observations) || principal.observations.some(op => !Object.hasOwn(MANAGER_OBSERVATIONS, op))) throw new Error('Exact observation capabilities required');
    if (!Array.isArray(principal.controls) || principal.controls.some(op => !Object.hasOwn(MANAGER_CONTROLS, op))) throw new Error('Exact control capabilities required');
  }
  return { policy, sha256: hash(raw), file };
}

/** Append-only, FULL-synchronous audit + command reservation in one SQLite transaction. */
export class ManagerAudit {
  constructor(directory) {
    if (!directory || !isAbsolute(directory)) throw new Error('Private Manager audit directory required');
    const root = resolve(directory), info = lstatSync(root);
    if (!info.isDirectory() || info.isSymbolicLink() || info.uid !== process.getuid() || (info.mode & 0o077)) throw new Error('Private audit directory required');
    for (let p = root; p !== parse(p).root; p = dirname(p)) if (existsSync(`${p}/.git`)) throw new Error('Audit state must remain outside source repositories');
    const file = `${root}/manager-audit.sqlite`;
    if (!existsSync(file)) { const fd = openSync(file, constants.O_CREAT | constants.O_EXCL | constants.O_WRONLY | constants.O_NOFOLLOW, 0o600); closeSync(fd); }
    privateFile(file); this.file = file; this.directory = root; this.fileIdentity = lstatSync(file); this.directoryIdentity = info; this.db = new DatabaseSync(file);
    this.db.exec('PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL; PRAGMA busy_timeout=5000; CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, previous TEXT NOT NULL, body TEXT NOT NULL, hash TEXT NOT NULL); CREATE TABLE IF NOT EXISTS commands(principal TEXT, operation_id TEXT, call_id TEXT, PRIMARY KEY(principal,operation_id));');
    this.verify();
  }
  assertCurrent() {
    const file = lstatSync(privateFile(this.file)), directory = lstatSync(this.directory);
    if (file.ino !== this.fileIdentity.ino || file.dev !== this.fileIdentity.dev || directory.ino !== this.directoryIdentity.ino || directory.dev !== this.directoryIdentity.dev || (directory.mode & 0o077)) throw new Error('Manager audit store identity changed');
  }
  verify() {
    this.assertCurrent();
    let previous = ''; let sequence = 0;
    for (const row of this.db.prepare('SELECT * FROM events ORDER BY seq').all()) {
      if (row.seq !== ++sequence || row.previous !== previous || hash(row.previous + '\n' + row.body) !== row.hash) throw new Error('Manager audit chain invalid');
      previous = row.hash;
    }
    return { entries: sequence, checkpoint: previous };
  }
  append(body, reserve = null) {
    this.assertCurrent();
    this.db.exec('BEGIN IMMEDIATE');
    try {
      if (reserve) this.db.prepare('INSERT INTO commands VALUES(?,?,?)').run(reserve.principal, reserve.operationId, body.callId);
      const last = this.db.prepare('SELECT seq,hash FROM events ORDER BY seq DESC LIMIT 1').get();
      const previous = last?.hash ?? '', sequence = (last?.seq ?? 0) + 1, text = canonical(body), digest = hash(previous + '\n' + text);
      this.db.prepare('INSERT INTO events VALUES(?,?,?,?)').run(sequence, previous, text, digest);
      this.db.exec('COMMIT'); return { sequence, hash: digest };
    } catch (error) { this.db.exec('ROLLBACK'); throw error; }
  }
  read(principal, instance) {
    this.assertCurrent();
    return this.db.prepare("SELECT seq,hash,body FROM events WHERE json_extract(body,'$.principal')=? AND json_extract(body,'$.instance')=? ORDER BY seq DESC LIMIT 50").all(principal, instance).map(r => ({ sequence: r.seq, hash: r.hash, event: JSON.parse(r.body) }));
  }
  close() { this.db.close(); }
}
const stores = new Map();
function auditStore() {
  const path = process.env.RE_MCP_MANAGER_AUDIT_DIR;
  if (!stores.has(path)) stores.set(path, new ManagerAudit(path));
  return stores.get(path);
}

export function initializeManagerBinding() {
  if (!process.env.RE_MCP_MANAGER_POLICY) return;
  if (!laneSettings()?.crl || (process.env.RE_MCP_ADMISSION_MODE ?? 'enforce').toLowerCase() !== 'enforce') throw new Error('Manager profile requires mTLS/CRL and enforced ACS');
  const guardian = new URL(process.env.RE_MCP_ACS_URL || '');
  if (guardian.protocol !== 'https:' || guardian.username || guardian.password) throw new Error('Manager profile requires trusted HTTPS ACS');
  loadManagerPolicy(); auditStore().verify();
}

export function managerCaller(req, decision, body) {
  const peer = req.socket?.getPeerCertificate?.();
  return { callId: randomUUID(), certificateSHA256: req.socket?.authorized === true && peer?.raw ? hash(peer.raw) : null,
    admissionAllowed: decision.allowed === true && decision.reasonCode !== 'proxy_disabled',
    admissionHash: decision.chainHash ?? null, requestHash: decision.requestHash ?? null,
    tool: body?.params?.name, instance: body?.params?.arguments?.instance ?? null,
    operation: body?.params?.arguments?.operation ?? null, operationId: body?.params?.arguments?.operationId ?? null,
    session: String(req.headers?.['mcp-session-id'] ?? '') };
}

function authorizeManager(name, args, caller, grant, mutationAllowed, admitted = true) {
  if ((admitted && !caller?.admissionAllowed) || !caller?.certificateSHA256 || caller.tool !== name
      || caller.instance !== (args.instance ?? null) || caller.operation !== (args.operation ?? null)
      || caller.operationId !== (args.operationId ?? null)) throw new Error('Verified mTLS caller and exact admitted request required');
  const cap = grant.policy.principals.find(p => p.certificateSHA256 === caller.certificateSHA256);
  if (!cap) throw new Error('Caller certificate has no Manager capability');
  if (!mutationAllowed) throw new Error('MCP mutation/allowlist policy denied');
  if (name !== 'manager.instances' && (!ID.test(args.instance ?? '') || !cap.instances.includes(args.instance))) throw new Error('Explicit permitted instance required');
  if (name === 'manager.control' && (!cap.controls.includes(args.operation) || !/^[A-Za-z0-9_-]{16,128}$/.test(args.operationId ?? ''))) throw new Error('Control capability and unique operation id required');
  if (name === 'manager.observe' && !cap.observations.includes(args.operation)) throw new Error('Observation capability denied');
  return cap;
}

/** Capabilities are checked before ACS so an unauthorized caller cannot create asks. */
export function managerPreflight(req, body) {
  const name = body?.params?.name;
  const managerMode = !!process.env.RE_MCP_MANAGER_POLICY;
  if (managerMode && body?.method === 'resources/read') return { allowed: false, code: -32008, reasonCode: 'manager_tools_only', reason: 'Use scoped Manager tools, not native resources' };
  if (body?.method !== 'tools/call') return null;
  if (!String(name ?? '').startsWith('manager.')) return managerMode ? { allowed: false, code: -32008, reasonCode: 'manager_tools_only', reason: 'Direct native tools are disabled by the Manager profile' } : null;
  try {
    if (!['manager.instances','manager.observe','manager.control'].includes(name)) throw new Error('Unknown Manager tool');
    const grant = loadManagerPolicy(); const caller = managerCaller(req, { allowed: false }, body);
    authorizeManager(name, body.params.arguments ?? {}, caller, grant, mutationPolicy().isAllowed(name, name === 'manager.control'), false);
    return null;
  } catch { return { allowed: false, code: -32008, reasonCode: 'manager_capability_denied', reason: 'Verified Manager capability or configuration unavailable' }; }
}

/** Injection seam is for offline tests; production always uses TLS transport context. */
export async function executeManagerTool(tool, args, mutationAllowed, deps = {}) {
  let audit;
  try { audit = deps.audit ?? auditStore(); } catch { throw new Error('Manager audit unavailable; no operation executed'); }
  const caller = deps.caller ?? context.getStore();
  const callId = caller?.callId ?? randomUUID(); let principal = 'unidentified', prepared = false;
  const event = { callId, tool: tool.name, instance: args.instance ?? null, operation: args.operation ?? null,
    operationId: args.operationId ?? null, argumentsSHA256: hash(args), principal, certificateSHA256: caller?.certificateSHA256 ?? null,
    admissionHash: caller?.admissionHash ?? null, requestHash: caller?.requestHash ?? null, sessionSHA256: caller?.session ? hash(caller.session) : null, time: Date.now() };
  try {
    const grant = (deps.loadPolicy ?? loadManagerPolicy)();
    event.policySHA256 = grant.sha256;
    const cap = authorizeManager(tool.name, args, caller, grant, mutationAllowed);
    principal = cap.id; event.principal = principal;
    const control = tool.name === 'manager.control';
    audit.append({ ...event, phase: 'PREPARED' }, control ? { principal, operationId: args.operationId } : null); prepared = true;
    const request = deps.request ?? (async (method, path) => {
      if (!laneSettings()?.crl) throw new Error('Manager bindings require the profile mTLS lane and CRL');
      const response = await laneFetch(`${grant.policy.managerUrl.replace(/\/$/, '')}${path}`, { method, redirect: 'error',
        headers: { accept: 'application/json', ...instanceHeader(args.instance), 'X-MCP-Call-ID': callId,
          'X-MCP-Principal-ID': principal, ...(method === 'POST' ? { 'content-type': 'application/json' } : {}) },
        ...(method === 'POST' ? { body: '{}' } : {}), signal: AbortSignal.timeout(15000) });
      if (!response.ok) throw new Error(`Manager HTTP ${response.status}`);
      return response.json();
    });
    // Resolve no caller-supplied origins/paths; refuse an older global-only Manager.
    const localAudit = args.operation === 'audit' && !control;
    if (!localAudit) {
      const capabilities = await request('GET', '/api/manager/capabilities');
      if (capabilities.instanceBinding !== 'window-v1') throw new Error('Manager scoped-routing capability unavailable');
    }
    if (!deps.loadPolicy && loadManagerPolicy().sha256 !== grant.sha256) throw new Error('Manager policy changed before dispatch');
    let result;
    if (tool.name === 'manager.instances') {
      const inventory = await request('GET', '/api/engines');
      result = { instances: inventory.instances.filter(i => cap.instances.includes(i.id)) };
    } else if (localAudit) result = { events: audit.read(principal, args.instance) };
    else {
      const path = (control ? MANAGER_CONTROLS : MANAGER_OBSERVATIONS)[args.operation];
      if (!path) throw new Error('Unsupported scoped Manager operation');
      result = await request(control ? 'POST' : 'GET', path);
      if (args.operation === 'streams') result = { streams: result.streams.filter(s => s.id === args.instance) };
    }
    const receipt = audit.append({ ...event, phase: 'COMPLETED', responseSHA256: hash(result), time: Date.now() });
    return { instance: args.instance ?? null, principal, callId, audit: receipt, result };
  } catch (error) {
    try { audit.append({ ...event, phase: prepared ? 'FAILED_OR_UNCERTAIN' : 'DENIED', reason: String(error.code ?? error.message).slice(0,200), time: Date.now() }); }
    catch { throw new Error(`Audit completion unavailable; outcome uncertain; reconcile call ${callId}`); }
    const reason = ['ENOENT','EACCES','EPERM'].includes(error.code) ? 'Manager policy unavailable' : error.message;
    throw new Error(`${reason}; audited call ${callId}${prepared ? '; do not replay automatically' : ''}`);
  }
}
function instanceHeader(instance) { return instance ? { 'X-RE-Instance': instance } : {}; }

/** Persist ingress allow/deny before the SDK sees any Manager call. */
export function auditManagerAdmission(caller, decision, body) {
  if (!process.env.RE_MCP_MANAGER_POLICY && (body?.method !== 'tools/call' || !String(body?.params?.name ?? '').startsWith('manager.'))) return;
  auditStore().append({ callId: caller.callId, phase: decision.allowed ? 'ADMISSION_ALLOWED' : 'ADMISSION_DENIED',
    method: String(body?.method ?? '__invalid__'), tool: String(body?.params?.name ?? body?.method ?? '__invalid__'), instance: String(body?.params?.arguments?.instance ?? ''),
    certificateSHA256: caller.certificateSHA256, requestHash: decision.requestHash ?? hash(body),
    admissionHash: decision.chainHash ?? null, reason: decision.reasonCode ?? '', time: Date.now() });
}
