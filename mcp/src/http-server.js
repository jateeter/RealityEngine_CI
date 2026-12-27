// RealityEngine MCP gateway — Streamable HTTP entrypoint.
//
// Exposes the MCP server over Streamable HTTP at POST/GET/DELETE /mcp for
// ecosystem integration (remote MCP clients, gateways, other services).
// Sessions are tracked by the `mcp-session-id` response/request header.
//
//   RE_MCP_HTTP_HOST (default 127.0.0.1)
//   RE_MCP_HTTP_PORT (default 7331)
//
// A plain GET /healthz is provided for liveness checks.

import { randomUUID } from 'node:crypto';

import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { createServer as createMcpServer } from './server.js';
import { settings } from './config.js';
import { createListener, insecureTlsAllowed } from './lane-tls.js';
import { createAdmissionProxy } from './admission-proxy.js';

// Off the lane only: with RE_TLS_CERT set verification is never turned off.
if (insecureTlsAllowed()) {
  process.env.NODE_TLS_REJECT_UNAUTHORIZED = '0';
}

// Active transports keyed by session id.
const transports = new Map();
let admissionProxy;
try {
  admissionProxy = createAdmissionProxy();
} catch (err) {
  process.stderr.write(`[realityengine-mcp:http] startup refused (fail-closed): ${err.message}\n`);
  process.exit(1);
}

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

function sendJson(res, status, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(status, { 'content-type': 'application/json' });
  res.end(body);
}

const { server: httpServer, scheme, note } = createListener(async (req, res) => {
  const url = new URL(req.url, 'http://mcp.invalid');

  if (url.pathname === '/healthz') {
    return sendJson(res, 200, { status: 'ok', server: settings.serverName, version: settings.serverVersion });
  }

  if (url.pathname === '/audit') {
    return sendJson(res, 200, admissionProxy.auditBundle());
  }

  if (url.pathname !== '/mcp') {
    return sendJson(res, 404, { error: 'not found', hint: 'MCP endpoint is /mcp' });
  }

  const sessionId = req.headers['mcp-session-id'];
  let transport = sessionId ? transports.get(sessionId) : undefined;

  try {
    if (req.method === 'POST') {
      const body = await readBody(req);
      const decision = await admissionProxy.evaluate(req, body);
      if (!decision.allowed) {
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
              // An ACS ask (RealityEngine_CI#1187): retry the same call with
              // this id in x-acs-ask-id once a reviewer has approved it.
              ...(decision.guardianDisposition ? { guardian_disposition: decision.guardianDisposition } : {}),
              ...(decision.askId ? { ask_id: decision.askId } : {}),
            },
          },
        });
      }
      const isInit =
        body && typeof body === 'object' && !Array.isArray(body) && body.method === 'initialize';

      if (!transport && isInit) {
        // New session: spin up a fresh server + transport pair.
        transport = new StreamableHTTPServerTransport({
          sessionIdGenerator: () => randomUUID(),
          onsessioninitialized: (id) => transports.set(id, transport),
        });
        transport.onclose = () => {
          if (transport.sessionId) transports.delete(transport.sessionId);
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
      return transport.handleRequest(req, res, body);
    }

    if (req.method === 'GET' || req.method === 'DELETE') {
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
});

httpServer.listen(settings.httpPort, settings.httpHost, () => {
  // The port actually bound: the configured one, or the OS's pick when it is 0.
  // A caller that wants a free port passes 0 and reads it here, rather than
  // probing a port, closing it, and racing every other process for it.
  process.stderr.write(
    `[realityengine-mcp:http] listening on ${scheme}://${settings.httpHost}:${httpServer.address().port}/mcp ` +
      `(health: /healthz)${note}\n`
  );
});
