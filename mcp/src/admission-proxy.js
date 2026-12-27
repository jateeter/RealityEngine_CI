// Fail-closed Inbound MCP Admission Proxy (RealityEngine_CI#850, #714, #928).
//
// Evaluates every inbound MCP JSON-RPC request before it reaches the MCP server
// or downstream RE/PE/lifecycle endpoints, consults the mandatory upstream
// OWASP ACS Guardian (refusing to start without RE_MCP_ACS_URL or an explicit
// evaluator), verifies every Guardian envelope signature (RFC 5869 HKDF-SHA256
// + RFC 8785 JCS HMAC-SHA256), mints a unique per-request UUID request_id so
// repeated identical legitimate calls never collide on replay protection, and
// records both admissions and refusals in an RFC 8785 JCS SHA-256 hash-chained
// audit ledger.

import { createHash, createHmac, hkdfSync, randomUUID, timingSafeEqual } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { laneFetch } from './lane-tls.js';
import { toolByName } from './tools.js';

export const GENESIS_PREV_HASH = '0'.repeat(64);
const HEX64_RE = /^[0-9a-f]{64}$/i;

export function jcs(value) {
  if (value === null || value === undefined) return 'null';
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) throw new Error('JCS forbids non-finite numbers');
    return Object.is(value, -0) || value === 0 ? '0' : JSON.stringify(value);
  }
  if (typeof value === 'string') return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map((v) => jcs(v)).join(',')}]`;
  if (typeof value === 'object') {
    const keys = Object.keys(value)
      .filter((k) => value[k] !== undefined)
      .sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
    return `{${keys.map((k) => `${JSON.stringify(k)}:${jcs(value[k])}`).join(',')}}`;
  }
  return JSON.stringify(String(value));
}

export function sha256Jcs(value) {
  return createHash('sha256').update(jcs(value), 'utf8').digest('hex');
}

export function deriveAcsSessionKey(masterKey, sessionId) {
  return Buffer.from(
    hkdfSync('sha256', masterKey, Buffer.alloc(32, 0), Buffer.from(sessionId, 'utf8'), 32),
  );
}

export function signAcsEnvelope(sessionKey, envelope) {
  const unsigned = {};
  for (const [k, v] of Object.entries(envelope)) {
    if (k !== 'signature' && v !== undefined) unsigned[k] = v;
  }
  const signature = createHmac('sha256', sessionKey).update(jcs(unsigned), 'utf8').digest('hex');
  return { ...unsigned, signature };
}

export function verifyAcsEnvelope(sessionKey, envelope) {
  if (!envelope || typeof envelope !== 'object' || Array.isArray(envelope)) return false;
  const sig = envelope.signature;
  if (typeof sig !== 'string' || !HEX64_RE.test(sig)) return false;
  const unsigned = {};
  for (const [k, v] of Object.entries(envelope)) {
    if (k !== 'signature' && v !== undefined) unsigned[k] = v;
  }
  const expected = createHmac('sha256', sessionKey).update(jcs(unsigned), 'utf8').digest('hex');
  const a = Buffer.from(sig.toLowerCase(), 'ascii');
  const b = Buffer.from(expected.toLowerCase(), 'ascii');
  return a.length === b.length && timingSafeEqual(a, b);
}

function parseKeyMaterial(raw) {
  if (!raw) return null;
  if (Buffer.isBuffer(raw)) return raw.length > 0 ? raw : null;
  const text = String(raw).trim();
  if (!text) return null;
  if (/^[0-9a-f]{64,}$/i.test(text) && text.length % 2 === 0) {
    return Buffer.from(text, 'hex');
  }
  return Buffer.from(text, 'utf8');
}

function resolveMasterKeyFromEnv() {
  for (const fileVar of ['RE_MCP_ACS_MASTER_KEY_FILE', 'RE_ACS_MASTER_KEY_FILE']) {
    const file = (process.env[fileVar] ?? '').trim();
    if (file && existsSync(file)) {
      return parseKeyMaterial(readFileSync(file, 'utf8'));
    }
  }
  for (const rawVar of ['RE_MCP_ACS_MASTER_KEY', 'RE_ACS_MASTER_KEY']) {
    const val = (process.env[rawVar] ?? '').trim();
    if (val) return parseKeyMaterial(val);
  }
  return null;
}

export class McpAdmissionAuditChain {
  constructor() {
    this.items = [];
  }

  headHash() {
    return this.items.length === 0 ? GENESIS_PREV_HASH : this.items[this.items.length - 1].chainHash;
  }

  entries() {
    return this.items;
  }

  append(record) {
    const seq = this.items.length;
    const prevHash = this.headHash();
    const unsigned = {
      seq,
      prevHash,
      requestHash: record.requestHash,
      caller: record.caller,
      sessionId: record.sessionId,
      frameId: record.frameId || null,
      method: record.method,
      target: record.target || null,
      disposition: record.disposition,
      reasonCode: record.reasonCode,
      reason: record.reason,
    };
    const chainHash = sha256Jcs(unsigned);
    const full = { ...unsigned, chainHash };
    this.items.push(full);
    return full;
  }

  verify() {
    const errors = [];
    for (let i = 0; i < this.items.length; i += 1) {
      const rec = this.items[i];
      const expectedPrev = i === 0 ? GENESIS_PREV_HASH : this.items[i - 1].chainHash;
      if (rec.seq !== i) errors.push(`seq mismatch at ${i}: got ${rec.seq}`);
      if (rec.prevHash !== expectedPrev) errors.push(`prevHash mismatch at ${i}`);
      const unsigned = {
        seq: rec.seq,
        prevHash: rec.prevHash,
        requestHash: rec.requestHash,
        caller: rec.caller,
        sessionId: rec.sessionId,
        frameId: rec.frameId || null,
        method: rec.method,
        target: rec.target || null,
        disposition: rec.disposition,
        reasonCode: rec.reasonCode,
        reason: rec.reason,
      };
      if (rec.chainHash !== sha256Jcs(unsigned)) {
        errors.push(`chainHash mismatch at ${i}`);
      }
    }
    return errors;
  }
}

function splitCsv(raw) {
  return (raw ?? '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);
}

function firstHeader(headers, name) {
  const val = headers?.[name];
  if (Array.isArray(val)) return String(val[0] ?? '').trim();
  return typeof val === 'string' ? val.trim() : '';
}

function peerCertCaller(req) {
  try {
    const cert = req?.socket?.getPeerCertificate?.(false);
    const cn = cert?.subject?.CN;
    return typeof cn === 'string' ? cn.trim() : '';
  } catch {
    return '';
  }
}

export function createAdmissionProxy(options = {}) {
  const auditChain = new McpAdmissionAuditChain();
  const guardianEvaluator = options.guardianEvaluator || null;
  const guardianTimeoutMs = Number(options.guardianTimeoutMs ?? process.env.RE_MCP_ACS_TIMEOUT_MS ?? 3000);
  const requireGuardian = options.requireGuardian !== false;
  const explicitMasterKey = options.acsMasterKey !== undefined ? parseKeyMaterial(options.acsMasterKey) : undefined;
  const handshakenSessions = new Set();

  function policyConfig() {
    return {
      mode: (options.mode ?? process.env.RE_MCP_ADMISSION_MODE ?? 'enforce').toLowerCase(),
      requireCaller:
        options.requireCaller ?? /^(1|true|yes)$/i.test(process.env.RE_MCP_REQUIRE_CALLER ?? ''),
      deniedTools: new Set(options.deniedTools ?? splitCsv(process.env.RE_MCP_DENIED_TOOLS)),
      allowedTools: options.allowedTools
        ? new Set(options.allowedTools)
        : splitCsv(process.env.RE_MCP_ALLOWED_TOOLS).length
          ? new Set(splitCsv(process.env.RE_MCP_ALLOWED_TOOLS))
          : null,
      allowMutation:
        options.allowMutation ?? /^(1|true|yes)$/i.test(process.env.RE_MCP_ALLOW_MUTATION ?? ''),
      deniedResources: options.deniedResources ?? splitCsv(process.env.RE_MCP_DENIED_RESOURCES),
      allowedResources: options.allowedResources ?? splitCsv(process.env.RE_MCP_ALLOWED_RESOURCES),
      acsUrl: (options.acsUrl ?? process.env.RE_MCP_ACS_URL ?? '').trim(),
      acsMasterKey: explicitMasterKey !== undefined ? explicitMasterKey : resolveMasterKeyFromEnv(),
    };
  }

  const startupCfg = policyConfig();
  if (requireGuardian && startupCfg.mode !== 'disabled' && !guardianEvaluator && !startupCfg.acsUrl) {
    throw new Error('RE_MCP_ACS_URL is required for MCP admission proxy (fail-closed startup)');
  }

  async function postGuardianJson(url, body, signal) {
    const resp = await laneFetch(url, {
      method: 'POST',
      headers: { 'content-type': 'application/json', accept: 'application/json' },
      body: JSON.stringify(body),
      signal,
    });
    if (!resp.ok) {
      return { ok: false, status: resp.status, json: null };
    }
    return { ok: true, status: resp.status, json: await resp.json() };
  }

  // An ACS ask (RealityEngine_CI#1187): the Guardian answers `ask` with an
  // ask_id, which the proxy returns in the -32008 error data. The caller retries
  // the same call with that id in the x-acs-ask-id header; the proxy passes it
  // as the hook call's ask_id, outside the payload, so the request the Guardian
  // binds the ask to (requestS256 over the payload) is the same. Only the
  // Guardian decides whether the retry is admitted.
  async function consultGuardian(cfg, method, params, caller, sessionId, frameId, askId = '') {
    const hook = method.startsWith('protocols/MCP/') ? method : `protocols/MCP/${method}`;
    const payload = { ...params, ...(frameId ? { frame_id: frameId } : {}) };
    if (guardianEvaluator) {
      const res = await Promise.race([
        Promise.resolve(guardianEvaluator({ hook, method, params: payload, caller, sessionId, frameId, askId })),
        new Promise((_, reject) =>
          setTimeout(() => reject(new Error('guardian_timeout')), guardianTimeoutMs)
        ),
      ]);
      if (!res || res.disposition !== 'allow') {
        return {
          allowed: false,
          code: -32008,
          reasonCode: res?.reason_code || 'guardian_denied',
          reason: res?.reason || 'Denied by ACS Guardian',
          guardianDisposition: res?.disposition || 'deny',
          ...(typeof res?.ask_id === 'string' ? { askId: res.ask_id } : {}),
        };
      }
      return { allowed: true, reasonCode: res.reason_code || 'allow', reason: res.reason || 'allow' };
    }

    if (!cfg.acsUrl) {
      return {
        allowed: false,
        code: -32005,
        reasonCode: 'guardian_unconfigured',
        reason: 'RE_MCP_ACS_URL is not configured (fail-closed)',
      };
    }

    if (!cfg.acsMasterKey) {
      return {
        allowed: false,
        code: -32005,
        reasonCode: 'guardian_key_missing',
        reason: 'RE_MCP_ACS_MASTER_KEY(_FILE) is required to verify ACS Guardian signatures',
      };
    }

    const effectiveSessionId = sessionId || 'mcp-http';
    const effectiveAgentId = caller || 'mcp-client';
    const sessionKey = deriveAcsSessionKey(cfg.acsMasterKey, effectiveSessionId);
    const sessionCacheKey = `${effectiveSessionId}::${effectiveAgentId}`;

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), guardianTimeoutMs);
    try {
      if (!handshakenSessions.has(sessionCacheKey)) {
        const hello = await postGuardianJson(
          cfg.acsUrl,
          {
            jsonrpc: '2.0',
            id: `mcp-hello-${randomUUID()}`,
            method: 'handshake/hello',
            params: {
              acs_version: '0.1.5',
              session_id: effectiveSessionId,
              agent_id: effectiveAgentId,
            },
          },
          controller.signal,
        );
        if (!hello.ok) {
          return {
            allowed: false,
            code: -32005,
            reasonCode: 'guardian_unavailable',
            reason: `ACS Guardian handshake returned HTTP ${hello.status}`,
          };
        }
        if (!verifyAcsEnvelope(sessionKey, hello.json)) {
          return {
            allowed: false,
            code: -32005,
            reasonCode: 'guardian_signature_invalid',
            reason: 'ACS Guardian ServerHello signature verification failed',
          };
        }
        if (!hello.json?.result) {
          return {
            allowed: false,
            code: -32005,
            reasonCode: 'guardian_handshake_failed',
            reason: hello.json?.error?.message || 'ACS Guardian handshake failed',
          };
        }
        handshakenSessions.add(sessionCacheKey);
      }

      const requestId = `mcp-${randomUUID()}`;
      const call = await postGuardianJson(
        cfg.acsUrl,
        {
          jsonrpc: '2.0',
          id: requestId,
          method: hook,
          params: {
            acs_version: '0.1.5',
            request_id: requestId,
            timestamp: Date.now(),
            metadata: { session_id: effectiveSessionId, agent_id: effectiveAgentId },
            payload,
            ...(askId ? { ask_id: askId } : {}),
          },
        },
        controller.signal,
      );
      if (!call.ok) {
        return {
          allowed: false,
          code: -32005,
          reasonCode: 'guardian_unavailable',
          reason: `ACS Guardian returned HTTP ${call.status}`,
        };
      }
      const json = call.json;
      if (!verifyAcsEnvelope(sessionKey, json)) {
        return {
          allowed: false,
          code: -32005,
          reasonCode: 'guardian_signature_invalid',
          reason: 'ACS Guardian response signature verification failed',
        };
      }
      const disp = json?.result?.disposition;
      if (disp !== 'allow') {
        const resultAskId = json?.result?.ask_id;
        return {
          allowed: false,
          code: -32008,
          reasonCode: json?.result?.reason_code || 'guardian_denied',
          reason: json?.result?.reason || json?.error?.message || 'Denied by ACS Guardian',
          guardianDisposition: typeof disp === 'string' ? disp : 'deny',
          ...(typeof resultAskId === 'string' ? { askId: resultAskId } : {}),
        };
      }
      return {
        allowed: true,
        reasonCode: json?.result?.reason_code || 'allow',
        reason: json?.result?.reason || 'admitted',
      };
    } catch (err) {
      return {
        allowed: false,
        code: -32005,
        reasonCode: 'guardian_unavailable',
        reason: `ACS Guardian unavailable (fail-closed): ${err.message}`,
      };
    } finally {
      clearTimeout(timer);
    }
  }

  async function evaluate(req, body) {
    const cfg = policyConfig();
    const headers = req?.headers ?? {};
    const caller =
      firstHeader(headers, 'x-acs-agent-id') ||
      firstHeader(headers, 'x-acs-caller') ||
      peerCertCaller(req) ||
      '';
    const sessionId =
      firstHeader(headers, 'mcp-session-id') || firstHeader(headers, 'x-acs-session-id') || '';
    const frameId = firstHeader(headers, 'x-acs-frame-id') || '';
    const askId = firstHeader(headers, 'x-acs-ask-id') || '';

    const rpcMethod = body && typeof body === 'object' && !Array.isArray(body) ? String(body.method || '') : '';
    const params =
      body && typeof body === 'object' && !Array.isArray(body) && body.params && typeof body.params === 'object'
        ? body.params
        : {};
    const requestHash = sha256Jcs(body ?? {});

    let allowed = true;
    let code = 0;
    let reasonCode = 'allow';
    let reason = 'admitted by inbound MCP proxy';
    let target = rpcMethod;
    // The Guardian's own disposition and ask id when it answered `ask`, for the
    // -32008 error data; the proxy's disposition stays allow or deny.
    let guardianDisposition = '';
    let resultAskId = '';

    const recordAndReturn = () => {
      const entry = auditChain.append({
        requestHash,
        caller: caller || 'anonymous',
        sessionId: sessionId || '__initialize__',
        frameId,
        method: rpcMethod || '__invalid__',
        target,
        disposition: allowed ? 'allow' : 'deny',
        reasonCode,
        reason,
      });
      return {
        allowed,
        code,
        reasonCode,
        reason,
        ...(guardianDisposition ? { guardianDisposition } : {}),
        ...(resultAskId ? { askId: resultAskId } : {}),
        chainHash: entry.chainHash,
        requestHash,
        audit: entry,
      };
    };

    if (cfg.mode === 'disabled') {
      reasonCode = 'proxy_disabled';
      reason = 'admission proxy bypassed by configuration';
      return recordAndReturn();
    }

    if (!rpcMethod) {
      allowed = false;
      code = -32600;
      reasonCode = 'invalid_request';
      reason = 'JSON-RPC method is required';
      return recordAndReturn();
    }

    if (askId && !/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(askId)) {
      allowed = false;
      code = -32602;
      reasonCode = 'invalid_ask_id';
      reason = 'x-acs-ask-id must be 1-128 letters, digits, ".", "_", ":" or "-"';
      return recordAndReturn();
    }

    if (cfg.requireCaller && !caller) {
      allowed = false;
      code = -32008;
      reasonCode = 'missing_caller_identity';
      reason = 'Authenticated caller identity (x-acs-agent-id, x-acs-caller, or client cert) is required';
      return recordAndReturn();
    }

    if (rpcMethod === 'tools/call') {
      const toolName = String(params.name ?? '').trim();
      const args = params.arguments && typeof params.arguments === 'object' ? params.arguments : {};
      target = toolName || 'unknown_tool';
      const toolDef = toolByName(toolName);

      if (!toolName) {
        allowed = false;
        code = -32602;
        reasonCode = 'missing_tool_name';
        reason = 'tools/call requires params.name';
        return recordAndReturn();
      }
      if (cfg.deniedTools.has(toolName)) {
        allowed = false;
        code = -32008;
        reasonCode = 'tool_denied_by_policy';
        reason = `Tool '${toolName}' is denied by inbound MCP admission policy`;
        return recordAndReturn();
      }
      if (toolDef?.frameScoped) {
        const assetId = String(args.assetId ?? '').trim();
        if (!frameId || !assetId || frameId !== assetId) {
          allowed = false;
          code = -32008;
          reasonCode = 'frame_scope_mismatch';
          reason = `Frame-scoped tool '${toolName}' requires x-acs-frame-id matching assetId`;
          return recordAndReturn();
        }
      }
    } else if (rpcMethod === 'resources/read') {
      const uri = String(params.uri ?? '').trim();
      target = uri || 'unknown_resource';
      if (!uri) {
        allowed = false;
        code = -32602;
        reasonCode = 'missing_resource_uri';
        reason = 'resources/read requires params.uri';
        return recordAndReturn();
      }
      if (cfg.deniedResources.some((prefix) => uri.startsWith(prefix))) {
        allowed = false;
        code = -32008;
        reasonCode = 'resource_denied_by_policy';
        reason = `Resource '${uri}' is denied by inbound MCP admission policy`;
        return recordAndReturn();
      }
      if (
        cfg.allowedResources.length > 0 &&
        !cfg.allowedResources.some((prefix) => uri.startsWith(prefix))
      ) {
        allowed = false;
        code = -32008;
        reasonCode = 'resource_not_allowlisted';
        reason = `Resource '${uri}' is outside allowed resource prefixes`;
        return recordAndReturn();
      }
    }

    try {
      const guardianDecision = await consultGuardian(
        cfg,
        rpcMethod,
        params,
        caller,
        sessionId,
        frameId,
        askId,
      );
      if (!guardianDecision.allowed) {
        allowed = false;
        code = guardianDecision.code;
        reasonCode = guardianDecision.reasonCode;
        reason = guardianDecision.reason;
        guardianDisposition = guardianDecision.guardianDisposition || '';
        resultAskId = guardianDecision.askId || '';
      }
    } catch (err) {
      allowed = false;
      code = -32005;
      reasonCode = 'guardian_unavailable';
      reason = `ACS Guardian evaluation failed closed: ${err.message}`;
    }

    return recordAndReturn();
  }

  function auditBundle() {
    const errors = auditChain.verify();
    return {
      headHash: auditChain.headHash(),
      count: auditChain.entries().length,
      verified: errors.length === 0,
      errors,
      entries: auditChain.entries(),
    };
  }

  return { evaluate, auditBundle, auditChain };
}
