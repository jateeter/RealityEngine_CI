// AAuth Draft 00 Deferred 202 Responses for ACS `ask` (AAUTH-18, RealityEngine_CI#1121;
// AAUTH_PROFILE.md §6.1, building on RealityEngine_CI#1187 / PR #1193).
//
// Implements:
// - Canonical RFC 8941 `AAuth-Requirement` formatter & parser matching
//   conformance/aauth/vendor/aauth-go-v0.3.0/requirement.json;
// - PHI-safe `DeferredAskStore` keyed by `askId` (never stores raw secrets or
//   request content; binds caller identity and requestHash);
// - Optional lifecycle `/asks/:id` status resolver so `GET /mcp/deferred/:askId`
//   polls the lifecycle-hosted review decision until approved, denied, or expired.

import { existsSync, readFileSync } from 'node:fs';
import { laneFetch } from './lane-tls.js';

export const ASK_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
const SF_TOKEN_RE = /^[A-Za-z*][A-Za-z0-9!#$%&'*+\-.^_`|~:/]*$/;
const DEFAULT_DEFERRED_TTL_MS = 300_000;
const DEFAULT_RETRY_AFTER_SECONDS = 2;

function quoteSfString(value) {
  const str = String(value);
  if (/[\r\n\u0000-\u001f\u007f]/.test(str)) {
    throw new Error('AAuth-Requirement parameter value contains control characters');
  }
  return `"${str.replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"`;
}

function unquoteSfString(raw) {
  if (!raw.startsWith('"') || !raw.endsWith('"') || raw.length < 2) {
    throw new Error('Expected RFC 8941 quoted string');
  }
  let out = '';
  for (let i = 1; i < raw.length - 1; i += 1) {
    const ch = raw[i];
    if (ch === '\\') {
      if (i + 1 >= raw.length - 1) throw new Error('Trailing escape in quoted string');
      i += 1;
      const next = raw[i];
      if (next !== '"' && next !== '\\') throw new Error(`Invalid escape \\${next}`);
      out += next;
    } else {
      out += ch;
    }
  }
  return out;
}

function splitOutsideQuotes(str, delimiter) {
  const parts = [];
  let current = '';
  let inQuotes = false;
  let escaped = false;
  for (let i = 0; i < str.length; i += 1) {
    const ch = str[i];
    if (inQuotes) {
      current += ch;
      if (escaped) {
        escaped = false;
      } else if (ch === '\\') {
        escaped = true;
      } else if (ch === '"') {
        inQuotes = false;
      }
      continue;
    }
    if (ch === '"') {
      inQuotes = true;
      current += ch;
    } else if (ch === delimiter) {
      parts.push(current);
      current = '';
    } else {
      current += ch;
    }
  }
  if (inQuotes) throw new Error('Unterminated quoted string in structured field');
  parts.push(current);
  return parts;
}

/**
 * Format an RFC 8941 `AAuth-Requirement` header value in canonical form
 * (draft-hardt-oauth-aauth-protocol §11.6.1 / §11.6.2).
 */
export function formatAAuthRequirement(requirement, params = {}) {
  const req = String(requirement || '').trim();
  if (!SF_TOKEN_RE.test(req)) {
    throw new Error(`Invalid AAuth-Requirement token: ${req}`);
  }
  let out = `requirement=${req}`;
  if (params && typeof params === 'object') {
    for (const [k, v] of Object.entries(params)) {
      if (v === undefined || v === null || v === '') continue;
      if (!/^[a-z*][a-z0-9_.*-]*$/.test(k)) {
        throw new Error(`Invalid AAuth-Requirement parameter key: ${k}`);
      }
      out += `; ${k}=${quoteSfString(v)}`;
    }
  }
  return out;
}

/**
 * Parse an RFC 8941 `AAuth-Requirement` header value into the draft-00
 * normalized structure `{ Requirement, URL?, Code?, ResourceToken? }`.
 * Unknown parameters and unknown dictionary members are ignored per draft 00.
 */
export function parseAAuthRequirement(headerValue) {
  if (typeof headerValue !== 'string' || !headerValue.trim()) {
    throw new Error('AAuth-Requirement header is empty');
  }
  for (const rawMember of splitOutsideQuotes(headerValue, ',')) {
    const member = rawMember.trim();
    if (!member) continue;
    const eq = member.indexOf('=');
    if (eq <= 0) throw new Error('Malformed AAuth-Requirement dictionary member');
    const key = member.slice(0, eq).trim();
    const rhs = member.slice(eq + 1).trim();
    if (key !== 'requirement') continue;

    const segments = splitOutsideQuotes(rhs, ';');
    const reqToken = segments[0].trim();
    if (!reqToken || reqToken.startsWith('"') || !SF_TOKEN_RE.test(reqToken)) {
      throw new Error('AAuth-Requirement value must be an RFC 8941 Token');
    }
    const parsed = { Requirement: reqToken };
    for (const rawSeg of segments.slice(1)) {
      const seg = rawSeg.trim();
      if (!seg) continue;
      const peq = seg.indexOf('=');
      if (peq <= 0) continue;
      const pk = seg.slice(0, peq).trim();
      const pv = seg.slice(peq + 1).trim();
      const val = pv.startsWith('"') ? unquoteSfString(pv) : pv;
      if (pk === 'url') parsed.URL = val;
      else if (pk === 'code') parsed.Code = val;
      else if (pk === 'resource-token') parsed.ResourceToken = val;
    }
    return parsed;
  }
  throw new Error('AAuth-Requirement header missing requirement member');
}

function validHttpsUrl(raw) {
  const s = String(raw || '').trim();
  if (!s) return '';
  let u;
  try {
    u = new URL(s);
  } catch {
    return '';
  }
  return u.protocol === 'https:' ? u.href.replace(/\/$/, '') : '';
}

export function createDeferredAskStore({
  ttlMs = Number(process.env.RE_MCP_DEFERRED_TTL_MS ?? DEFAULT_DEFERRED_TTL_MS),
  defaultRetryAfterSeconds = Number(process.env.RE_MCP_DEFERRED_RETRY_AFTER_S ?? DEFAULT_RETRY_AFTER_SECONDS),
  interactionUrl = process.env.RE_AAUTH_INTERACTION_URL ?? '',
  now = () => Date.now(),
} = {}) {
  const entries = new Map();
  const baseInteractionUrl = validHttpsUrl(interactionUrl);
  const effectiveTtlMs = Number.isFinite(ttlMs) && ttlMs > 0 ? ttlMs : DEFAULT_DEFERRED_TTL_MS;
  const retryAfterSeconds =
    Number.isInteger(defaultRetryAfterSeconds) && defaultRetryAfterSeconds > 0
      ? defaultRetryAfterSeconds
      : DEFAULT_RETRY_AFTER_SECONDS;

  function pruneExpired() {
    const t = now();
    for (const [id, entry] of entries.entries()) {
      if (entry.status === 'pending' && t >= entry.expiresAt) {
        entry.status = 'expired';
        entry.reason = 'deferred ask expired';
      }
      // Drop long-expired records (2x TTL) to bound memory.
      if (t >= entry.expiresAt + effectiveTtlMs) {
        entries.delete(id);
      }
    }
  }

  function recordAsk({
    askId,
    requestHash,
    chainHash = '',
    caller = '',
    sessionId = '',
    frameId = '',
    method = '',
    target = '',
    reasonCode = 'requires_approval',
    reason = 'approval required',
    interactionUrl: overrideInteractionUrl = '',
  }) {
    if (typeof askId !== 'string' || !ASK_ID_RE.test(askId)) {
      throw new Error('Invalid askId for deferred ask store');
    }
    pruneExpired();
    const t = now();
    const existing = entries.get(askId);
    const resolvedInteraction = validHttpsUrl(overrideInteractionUrl) || baseInteractionUrl;
    const entry = {
      askId,
      requestHash: String(requestHash || ''),
      chainHash: String(chainHash || ''),
      caller: String(caller || ''),
      sessionId: String(sessionId || ''),
      frameId: String(frameId || ''),
      method: String(method || ''),
      target: String(target || ''),
      reasonCode: String(reasonCode || 'requires_approval'),
      reason: String(reason || 'approval required'),
      interactionUrl: resolvedInteraction,
      retryAfterSeconds,
      status: existing?.status && existing.status !== 'pending' ? existing.status : 'pending',
      decision: existing?.decision || null,
      receiptId: existing?.receiptId || null,
      createdAt: existing?.createdAt ?? t,
      expiresAt: existing?.expiresAt ?? t + effectiveTtlMs,
    };
    entries.set(askId, entry);
    return { ...entry };
  }

  function get(askId) {
    pruneExpired();
    const entry = entries.get(askId);
    if (!entry) return null;
    if (entry.status === 'pending' && now() >= entry.expiresAt) {
      entry.status = 'expired';
      entry.reason = 'deferred ask expired';
    }
    return { ...entry };
  }

  function updateStatus(askId, { status, decision = null, receiptId = null, reason = null }) {
    const entry = entries.get(askId);
    if (!entry) return null;
    if (['pending', 'approved', 'denied', 'expired', 'consumed'].includes(status)) {
      entry.status = status;
    }
    if (decision !== null) entry.decision = decision;
    if (receiptId !== null) entry.receiptId = receiptId;
    if (reason !== null) entry.reason = reason;
    return { ...entry };
  }

  function markConsumed(askId) {
    return updateStatus(askId, { status: 'consumed' });
  }

  function buildAskRequirement(entry) {
    if (entry?.interactionUrl) {
      return formatAAuthRequirement('interaction', {
        url: entry.interactionUrl,
        code: entry.askId,
      });
    }
    return formatAAuthRequirement('approval');
  }

  function buildDeferredHeaders(entry) {
    return {
      'aauth-requirement': buildAskRequirement(entry),
      location: `/mcp/deferred/${encodeURIComponent(entry.askId)}`,
      'retry-after': String(entry.retryAfterSeconds || retryAfterSeconds),
    };
  }

  return {
    recordAsk,
    get,
    updateStatus,
    markConsumed,
    buildAskRequirement,
    buildDeferredHeaders,
  };
}

function readTokenFromEnv() {
  for (const fileVar of ['LIFECYCLE_GUARDIAN_TOKEN_FILE', 'RE_MCP_ASK_TOKEN_FILE']) {
    const f = (process.env[fileVar] || '').trim();
    if (f && existsSync(f)) {
      const val = readFileSync(f, 'utf8').trim();
      if (val) return val;
    }
  }
  for (const rawVar of ['LIFECYCLE_GUARDIAN_TOKEN', 'RE_MCP_ASK_TOKEN']) {
    const val = (process.env[rawVar] || '').trim();
    if (val) return val;
  }
  return '';
}

/**
 * Default ask status resolver against the lifecycle service (`GET /asks/:id`,
 * localAssetStorageStack#77 / RealityEngine_CI#1187).
 */
export function createLifecycleAskStatusResolver({
  lifecycleUrl = process.env.LIFECYCLE_URL || process.env.ASSETS_LIFECYCLE_URL || '',
  token = readTokenFromEnv(),
  fetchImpl = laneFetch,
} = {}) {
  const base = validHttpsUrl(lifecycleUrl);
  if (!base || !token) return null;
  return async function resolveAskStatus(askId) {
    const url = `${base}/asks/${encodeURIComponent(askId)}`;
    const resp = await fetchImpl(url, {
      method: 'GET',
      headers: {
        accept: 'application/json',
        authorization: `Bearer ${token}`,
      },
    });
    if (resp.status === 404) return null;
    if (!resp.ok) {
      throw new Error(`lifecycle ask status HTTP ${resp.status}`);
    }
    const data = await resp.json();
    const rawStatus = String(data?.status || 'pending').toLowerCase();
    const status =
      rawStatus === 'approved' || rawStatus === 'denied' || rawStatus === 'expired'
        ? rawStatus
        : 'pending';
    return {
      status,
      decision: status === 'approved' ? 'approve' : status === 'denied' ? 'deny' : null,
      receiptId: data?.receipt?.id || (typeof data?.receipt === 'string' ? data.receipt : null),
      reason: typeof data?.reason === 'string' ? data.reason : null,
    };
  };
}
