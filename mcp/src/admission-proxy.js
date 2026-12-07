// Fail-closed Inbound MCP Admission Proxy (RealityEngine_CI#850, #714).
//
// Evaluates every inbound MCP JSON-RPC request before it reaches the MCP server
// or downstream RE/PE/lifecycle endpoints, and records both admissions and refusals
// in an RFC 8785 JCS SHA-256 hash-chained audit ledger.

import { createHash } from 'node:crypto';
import { laneFetch } from './lane-tls.js';
import { toolByName } from './tools.js';

export const GENESIS_PREV_HASH = '0'.repeat(64);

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
    };
  }

  async function consultGuardian(cfg, method, params, caller, sessionId, frameId) {
    const hook = method.startsWith('protocols/MCP/') ? method : `protocols/MCP/${method}`;
    const payload = { ...params, ...(frameId ? { frame_id: frameId } : {}) };
    if (guardianEvaluator) {
      const res = await Promise.race([
        Promise.resolve(guardianEvaluator({ hook, method, params: payload, caller, sessionId, frameId })),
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
        };
      }
      return { allowed: true, reasonCode: res.reason_code || 'allow', reason: res.reason || 'allow' };
    }

    if (cfg.acsUrl) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), guardianTimeoutMs);
      try {
        const resp = await laneFetch(cfg.acsUrl, {
          method: 'POST',
          headers: { 'content-type': 'application/json', accept: 'application/json' },
          body: JSON.stringify({
            jsonrpc: '2.0',
            id: `mcp-${Date.now()}`,
            method: hook,
            params: {
              acs_version: '0.1.5',
              request_id: `mcp-${sha256Jcs({ hook, params, caller, sessionId }).slice(0, 16)}`,
              timestamp: Date.now(),
              metadata: { session_id: sessionId || 'mcp-http', agent_id: caller || 'mcp-client' },
              payload,
            },
          }),
          signal: controller.signal,
        });
        if (!resp.ok) {
          return {
            allowed: false,
            code: -32005,
            reasonCode: 'guardian_unavailable',
            reason: `ACS Guardian returned HTTP ${resp.status}`,
          };
        }
        const json = await resp.json();
        const disp = json?.result?.disposition;
        if (disp !== 'allow') {
          return {
            allowed: false,
            code: -32008,
            reasonCode: json?.result?.reason_code || 'guardian_denied',
            reason: json?.result?.reason || json?.error?.message || 'Denied by ACS Guardian',
          };
        }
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

    return { allowed: true, reasonCode: 'allow', reason: 'admitted' };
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
      );
      if (!guardianDecision.allowed) {
        allowed = false;
        code = guardianDecision.code;
        reasonCode = guardianDecision.reasonCode;
        reason = guardianDecision.reason;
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
