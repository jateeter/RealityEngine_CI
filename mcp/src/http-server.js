// RealityEngine MCP gateway — Streamable HTTP entrypoint.
//
// Exposes the MCP server over Streamable HTTP at POST/GET/DELETE /mcp for
// ecosystem integration (remote MCP clients, gateways, other services).
// Sessions are tracked by the `mcp-session-id` response/request header.
//
//   RE_MCP_HTTP_HOST (default 127.0.0.1)
//   RE_MCP_HTTP_PORT (default 7331)
//
// Deferred ACS `ask` responses (AAUTH-18, RealityEngine_CI#1121):
//   POST /mcp -> 202 Accepted with AAuth-Requirement, Location, Retry-After
//   GET  /mcp/deferred/:askId -> 202 pending | 200 approved/consumed | 403 denied | 410 expired
//
// A plain GET /healthz is provided for liveness checks.

import { randomUUID } from 'node:crypto';
import { z } from 'zod';
import { toolByName } from './tools.js';
import { realpathSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { createServer as createMcpServer } from './server.js';
import { settings } from './config.js';
import { withManagerContext, managerCaller, managerPreflight, auditManagerAdmission, initializeManagerBinding } from './manager-binding.js';
import { createListener, insecureTlsAllowed } from './lane-tls.js';
import { createAdmissionProxy } from './admission-proxy.js';
import {
  ASK_ID_RE,
  createDeferredAskStore,
  createLifecycleAskStatusResolver,
} from './aauth-deferred.js';

async function readBody(req) {
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  if (!chunks.length) return undefined;
  const raw = Buffer.concat(chunks).toString('utf8');
  try {
    return JSON.parse(raw);
  } catch {
    return raw;
  }
}

function sendJson(res, status, obj, extraHeaders = {}) {
  const body = JSON.stringify(obj);
  res.writeHead(status, { 'content-type': 'application/json', ...extraHeaders });
  res.end(body);
}

function requestCaller(req) {
  if (process.env.RE_MCP_MANAGER_POLICY) return managerCaller(req, { allowed: false }, {}).certificateSHA256 ?? '';
  const headers = req?.headers ?? {};
  const pick = (name) => {
    const val = headers[name];
    if (Array.isArray(val)) return String(val[0] ?? '').trim();
    return typeof val === 'string' ? val.trim() : '';
  };
  const direct = pick('x-acs-agent-id') || pick('x-acs-caller');
  if (direct) return direct;
  try {
    const cert = req?.socket?.getPeerCertificate?.(false);
    const cn = cert?.subject?.CN;
    return typeof cn === 'string' ? cn.trim() : '';
  } catch {
    return '';
  }
}

function firstHeader(req, name) {
  const val = req?.headers?.[name];
  if (Array.isArray(val)) return String(val[0] ?? '').trim();
  return typeof val === 'string' ? val.trim() : '';
}

export function createMcpHttpHandler({
  admissionProxy,
  deferredStore = createDeferredAskStore(),
  askStatusResolver = createLifecycleAskStatusResolver(),
  transports = new Map(),
  onAdmittedPost = null,
} = {}) {
  if (!admissionProxy) {
    throw new Error('createMcpHttpHandler requires an admissionProxy');
  }

  const sessionOwners = new Map();
  return async function handleMcpHttpRequest(req, res) {
    const url = new URL(req.url, 'https://mcp.invalid');

    if (url.pathname === '/healthz') {
      return sendJson(res, 200, { status: 'ok', server: settings.serverName, version: settings.serverVersion });
    }

    if (url.pathname === '/audit' && process.env.RE_MCP_MANAGER_POLICY) return sendJson(res, 403, { error: 'Use instance-scoped manager.observe audit' });
    if (url.pathname === '/audit') {
      return sendJson(res, 200, admissionProxy.auditBundle());
    }

    // AAUTH-18: Deferred ACS ask polling endpoint (`GET /mcp/deferred/:askId`).
    if (url.pathname.startsWith('/mcp/deferred/')) {
      if (req.method !== 'GET') {
        res.writeHead(405, { allow: 'GET' });
        return res.end();
      }
      let askId;
      try {
        askId = decodeURIComponent(url.pathname.slice('/mcp/deferred/'.length));
      } catch {
        return sendJson(res, 400, { error: 'malformed ask id' });
      }
      if (!ASK_ID_RE.test(askId)) {
        return sendJson(res, 400, { error: 'invalid ask id' });
      }
      let entry = deferredStore.get(askId);
      if (!entry) {
        return sendJson(res, 404, { error: 'deferred ask not found', ask_id: askId });
      }
      const caller = requestCaller(req);
      if (entry.caller && caller !== entry.caller) {
        return sendJson(res, 403, { error: 'caller does not own deferred ask', ask_id: askId });
      }
      if (entry.status === 'pending' && typeof askStatusResolver === 'function') {
        try {
          const live = await askStatusResolver(askId, entry);
          if (live && live.status && live.status !== 'pending') {
            entry = deferredStore.updateStatus(askId, live) || entry;
          }
        } catch (err) {
          return sendJson(res, 503, { error: `ask status unavailable: ${err.message}`, ask_id: askId });
        }
      }
      if (entry.status === 'pending') {
        return sendJson(
          res,
          202,
          {
            ask_id: entry.askId,
            status: 'pending',
            request_hash: entry.requestHash,
            retry_after: entry.retryAfterSeconds,
          },
          deferredStore.buildDeferredHeaders(entry),
        );
      }
      if (entry.status === 'approved') {
        return sendJson(res, 200, {
          ask_id: entry.askId,
          status: 'approved',
          decision: 'approve',
          request_hash: entry.requestHash,
          ...(entry.receiptId ? { receipt_id: entry.receiptId } : {}),
          retry_header: 'x-acs-ask-id',
          retry_value: entry.askId,
        });
      }
      if (entry.status === 'consumed') {
        return sendJson(res, 200, {
          ask_id: entry.askId,
          status: 'consumed',
          request_hash: entry.requestHash,
        });
      }
      if (entry.status === 'expired') {
        return sendJson(res, 410, {
          ask_id: entry.askId,
          status: 'expired',
          request_hash: entry.requestHash,
          reason: entry.reason || 'deferred ask expired',
        });
      }
      return sendJson(res, 403, {
        ask_id: entry.askId,
        status: 'denied',
        decision: 'deny',
        request_hash: entry.requestHash,
        reason: entry.reason || 'ask denied by reviewer',
      });
    }

    if (url.pathname !== '/mcp') {
      return sendJson(res, 404, { error: 'not found', hint: 'MCP endpoint is /mcp' });
    }

    const sessionId = req.headers['mcp-session-id'];
    let transport = sessionId ? transports.get(sessionId) : undefined;

    try {
      if (req.method === 'POST') {
        const body = await readBody(req);
        const ownerMismatch = process.env.RE_MCP_MANAGER_POLICY && transport && sessionOwners.get(sessionId) !== requestCaller(req);
        let preflight = ownerMismatch ? { allowed: false, code: -32008, reasonCode: 'manager_session_owner', reason: 'MCP session belongs to another certificate' } : managerPreflight(req, body);
        if (!preflight && body?.method === 'tools/call' && String(body?.params?.name ?? '').startsWith('manager.')) {
          const tool = toolByName(body.params.name);
          if (!tool || !z.object(tool.input).strict().safeParse(body.params.arguments ?? {}).success) preflight = { allowed: false, code: -32602, reasonCode: 'manager_invalid_arguments', reason: 'Invalid Manager tool arguments' };
        }
        // In the Manager profile, ACS attribution and deferred ownership derive from TLS too.
        if (process.env.RE_MCP_MANAGER_POLICY) {
          req.headers['x-acs-agent-id'] = requestCaller(req);
          delete req.headers['x-acs-caller'];
        }
        const decision = preflight ?? await admissionProxy.evaluate(req, body);
        if (decision.allowed && process.env.RE_MCP_MANAGER_POLICY && body?.method === 'tools/call' && !String(body?.params?.name ?? '').startsWith('manager.')) {
          decision.allowed = false; decision.code = -32008; decision.reasonCode = 'manager_tools_only'; decision.reason = 'Direct native tools are disabled by the Manager capability profile';
        }
        if (decision.allowed && body?.method === 'tools/call' && String(body?.params?.name ?? '').startsWith('manager.')) {
          const tool = toolByName(body.params.name);
          if (!tool || !z.object(tool.input).strict().safeParse(body.params.arguments ?? {}).success) {
            decision.allowed = false; decision.code = -32602; decision.reasonCode = 'manager_invalid_arguments'; decision.reason = 'Invalid Manager tool arguments';
          }
        }
        const managerContext = managerCaller(req, decision, body);
        try { auditManagerAdmission(managerContext, decision, body); }
        catch { return sendJson(res, 503, { error: 'Manager audit unavailable; no operation executed' }); }
        if (!decision.allowed) {
          // AAUTH-18 (AAUTH_PROFILE §6.1): an ACS `ask` maps to HTTP 202
          // Accepted with canonical AAuth-Requirement, Location, and Retry-After.
          if (decision.guardianDisposition === 'ask' && decision.askId) {
            const entry = deferredStore.recordAsk({
              askId: decision.askId,
              requestHash: decision.requestHash,
              chainHash: decision.chainHash,
              caller: requestCaller(req),
              sessionId: firstHeader(req, 'mcp-session-id') || firstHeader(req, 'x-acs-session-id'),
              frameId: firstHeader(req, 'x-acs-frame-id'),
              method: body && typeof body === 'object' ? String(body.method || '') : '',
              target: decision.audit?.target || '',
              reasonCode: decision.reasonCode,
              reason: decision.reason,
            });
            const deferredHeaders = deferredStore.buildDeferredHeaders(entry);
            return sendJson(
              res,
              202,
              {
                jsonrpc: '2.0',
                id: body && typeof body === 'object' ? (body.id ?? null) : null,
                deferred: {
                  ask_id: entry.askId,
                  status: 'pending',
                  location: deferredHeaders.location,
                  retry_after: entry.retryAfterSeconds,
                  request_hash: entry.requestHash,
                  chain_hash: entry.chainHash,
                },
                error: {
                  code: decision.code,
                  message: decision.reason,
                  data: {
                    disposition: 'ask',
                    guardian_disposition: 'ask',
                    reason_code: decision.reasonCode,
                    ask_id: entry.askId,
                    deferred_location: deferredHeaders.location,
                    chain_hash: decision.chainHash,
                    request_hash: decision.requestHash,
                  },
                },
              },
              deferredHeaders,
            );
          }
          return sendJson(res, 200, {
            jsonrpc: '2.0',
            id: body && typeof body === 'object' ? (body.id ?? null) : null,
            error: {
              code: decision.code,
              message: decision.reason,
              data: {
                disposition: 'deny',
                reason_code: decision.reasonCode,
                chain_hash: decision.chainHash,
                request_hash: decision.requestHash,
                ...(decision.guardianDisposition ? { guardian_disposition: decision.guardianDisposition } : {}),
                ...(decision.askId ? { ask_id: decision.askId } : {}),
              },
            },
          });
        }

        const retryAskId = firstHeader(req, 'x-acs-ask-id');
        if (retryAskId) {
          deferredStore.markConsumed(retryAskId);
        }

        if (typeof onAdmittedPost === 'function') {
          return await withManagerContext(managerContext, () => onAdmittedPost(req, res, body, decision));
        }

        const isInit =
          body && typeof body === 'object' && !Array.isArray(body) && body.method === 'initialize';

        if (!transport && isInit) {
          // New session: spin up a fresh server + transport pair.
          transport = new StreamableHTTPServerTransport({
            sessionIdGenerator: () => randomUUID(),
            onsessioninitialized: (id) => { transports.set(id, transport); if (process.env.RE_MCP_MANAGER_POLICY) sessionOwners.set(id, requestCaller(req)); },
          });
          transport.onclose = () => {
            if (transport.sessionId) { transports.delete(transport.sessionId); sessionOwners.delete(transport.sessionId); }
          };
          const mcp = createMcpServer();
          await mcp.connect(transport);
        } else if (!transport) {
          return sendJson(res, 400, {
            jsonrpc: '2.0',
            error: { code: -32000, message: 'No valid session. Send an initialize request first.' },
            id: null,
          });
        }
        return withManagerContext(managerContext, () => transport.handleRequest(req, res, body));
      }

      if (req.method === 'GET' || req.method === 'DELETE') {
        if (process.env.RE_MCP_MANAGER_POLICY) {
          const allowed = !!transport && sessionOwners.get(sessionId) === requestCaller(req);
          const decision = { allowed, reasonCode: allowed ? 'manager_session_owner' : 'manager_session_denied' };
          const body = { method: `session/${req.method.toLowerCase()}` };
          try { auditManagerAdmission(managerCaller(req, decision, body), decision, body); }
          catch { return sendJson(res, 503, { error: 'Manager audit unavailable; no operation executed' }); }
          if (!allowed) return sendJson(res, 403, { error: 'MCP session certificate binding required' });
        }
        if (!transport) {
          return sendJson(res, 400, { error: 'Unknown or missing mcp-session-id' });
        }
        return transport.handleRequest(req, res);
      }

      res.writeHead(405, { allow: 'GET, POST, DELETE' });
      res.end();
    } catch (err) {
      process.stderr.write(`[realityengine-mcp:http] error: ${err.stack || err.message}\n`);
      if (!res.headersSent) sendJson(res, 500, { error: err.message });
    }
  };
}

function isMainModule() {
  if (!process.argv[1]) return false;
  try {
    return realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url));
  } catch {
    return false;
  }
}

if (isMainModule()) {
  // Off the lane only: with RE_TLS_CERT set verification is never turned off.
  if (insecureTlsAllowed()) {
    process.env.NODE_TLS_REJECT_UNAUTHORIZED = '0';
  }

  let admissionProxy;
  try {
    initializeManagerBinding();
    admissionProxy = createAdmissionProxy();
  } catch (err) {
    process.stderr.write(`[realityengine-mcp:http] startup refused (fail-closed): ${err.message}\n`);
    process.exit(1);
  }

  const handler = createMcpHttpHandler({ admissionProxy });
  const { server: httpServer, scheme, note } = createListener(handler);

  httpServer.listen(settings.httpPort, settings.httpHost, () => {
    // The port actually bound: the configured one, or the OS's pick when it is 0.
    // A caller that wants a free port passes 0 and reads it here, rather than
    // probing a port, closing it, and racing every other process for it.
    process.stderr.write(
      `[realityengine-mcp:http] listening on ${scheme}://${settings.httpHost}:${httpServer.address().port}/mcp ` +
        `(health: /healthz)${note}\n`
    );
  });
}
