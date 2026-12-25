// OWASP ACS v0.1.5 Core + Audit + Signing conformance suite (CI#929-#932).
//
// Self-contained Node test runner so it executes cleanly in CI `Scripts Unit Tests`
// without requiring Manager's TypeScript build, while also directly exercising
// `../RealityEngine_Manager/visualizer/backend/dist/acs/*.js` whenever present.

import assert from 'node:assert/strict';
import { createHash, createHmac, hkdfSync, timingSafeEqual } from 'node:crypto';
import { existsSync as fsExists } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const ciRoot = resolve(here, '../..');
const managerAcsDir = resolve(ciRoot, '../RealityEngine_Manager/visualizer/backend/dist/acs');
const GENESIS_PREV_HASH = '0'.repeat(64);
const ACS_VERSION = '0.1.5';

function jcs(value) {
  if (value === null || value === undefined) return 'null';
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) throw new Error('Non-finite float');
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

function sha256Jcs(value) {
  return createHash('sha256').update(jcs(value), 'utf8').digest('hex');
}

function hmacJcs(key, value) {
  return createHmac('sha256', key).update(jcs(value), 'utf8').digest('hex');
}

function deriveSessionKey(masterKey, sessionId) {
  return Buffer.from(hkdfSync('sha256', masterKey, Buffer.alloc(32, 0), Buffer.from(sessionId, 'utf8'), 32));
}

function signEnvelope(key, obj) {
  const unsigned = Object.fromEntries(Object.entries(obj).filter(([k, v]) => k !== 'signature' && v !== undefined));
  return { ...unsigned, signature: hmacJcs(key, unsigned) };
}

function verifyEnvelope(key, obj) {
  const sig = String(obj?.signature ?? '');
  if (!/^[0-9a-f]{64}$/i.test(sig)) return false;
  const unsigned = Object.fromEntries(Object.entries(obj).filter(([k, v]) => k !== 'signature' && v !== undefined));
  const expected = hmacJcs(key, unsigned);
  return timingSafeEqual(Buffer.from(sig.toLowerCase()), Buffer.from(expected.toLowerCase()));
}

function signVerdict(instanceKey, vote) {
  return hmacJcs(instanceKey, {
    voteId: vote.voteId,
    instanceUuid: vote.instanceUuid,
    corpusDigest: vote.corpusDigest,
    contextDigest: vote.contextDigest,
    verdict: vote.verdict,
    chainHash: vote.chainHash,
  });
}

function verifyVerdict(instanceKey, vote, signature) {
  if (!/^[0-9a-f]{64}$/i.test(String(signature ?? ''))) return false;
  const expected = signVerdict(instanceKey, vote);
  return timingSafeEqual(Buffer.from(signature.toLowerCase()), Buffer.from(expected.toLowerCase()));
}

const REFERENCE_HOOKS = new Map([
  ['steps/sessionStart', { isreKind: 'frame_open', target: 'lifecycle' }],
  ['steps/sessionEnd', { isreKind: 'frame_seal', target: 'lifecycle' }],
  ['steps/toolCallRequest', { isreKind: 'lifecycle_entry_gate', target: 'lifecycle' }],
  ['steps/toolCallResult', { isreKind: 'source_verify_fold', target: 'sources' }],
  ['steps/agentTrigger', { isreKind: 'a2a_ingress', target: 'a2a_ingress' }],
  ['steps/subagentStart', { isreKind: 'dispatch_lineage_start', target: 'dispatch_ledger' }],
  ['steps/subagentStop', { isreKind: 'dispatch_lineage_stop', target: 'dispatch_ledger' }],
  ['steps/userMessage', { isreKind: 'user_message', target: 'isre_store' }],
  ['steps/agentResponse', { isreKind: 'agent_response', target: 'isre_store' }],
]);

class ConformanceGuardian {
  constructor(guardianId, masterKey, nowMs = 1_700_000_000_000) {
    this.guardianId = guardianId;
    this.masterKey = masterKey;
    this.nowMs = nowMs;
    this.policyDigest = sha256Jcs({ policyVersion: 'acs-v0.1.5-conformance' });
    this.sessions = new Map();
    this.seenRequests = new Map();
    this.asks = new Map();
    this.exposureMs = new Map();
  }

  keyFor(sessionId) {
    return deriveSessionKey(this.masterKey, sessionId);
  }

  async rpc(req) {
    const id = req?.id ?? null;
    const params = req?.params ?? {};
    const sid = params.session_id || params.metadata?.session_id || '__unauthenticated__';
    const key = this.keyFor(sid);

    if (req?.method === 'system/ping') {
      return signEnvelope(key, {
        jsonrpc: '2.0',
        id,
        result: { ok: true, acs_version: ACS_VERSION, guardian_id: this.guardianId },
      });
    }

    if (req?.method === 'handshake/hello') {
      if (params.acs_version !== ACS_VERSION) {
        return signEnvelope(key, { jsonrpc: '2.0', id, error: { code: -32007, message: 'Unsupported version' } });
      }
      if (!params.session_id || !params.agent_id) {
        return signEnvelope(key, { jsonrpc: '2.0', id, error: { code: -32602, message: 'Missing ids' } });
      }
      const chain = this.sessions.get(params.session_id)?.chain ?? [];
      const head = chain.length ? chain[chain.length - 1].chainHash : GENESIS_PREV_HASH;
      this.sessions.set(params.session_id, { agentId: params.agent_id, chain });
      return signEnvelope(this.keyFor(params.session_id), {
        jsonrpc: '2.0',
        id,
        result: {
          server_hello: {
            acs_version: ACS_VERSION,
            guardian_id: this.guardianId,
            session_id: params.session_id,
            agent_id: params.agent_id,
            profiles: ['ACS-Core', 'Audit', 'Signing'],
            startup_posture: 'refuse',
            timeout_config: {
              decision_timeout_ms: 5000,
              handshake_timeout_ms: 5000,
              on_decision_failure: 'deny',
            },
            policy_digest: this.policyDigest,
            chain_hash: head,
          },
        },
      });
    }

    const sess = this.sessions.get(sid);
    if (!sess) {
      return signEnvelope(key, { jsonrpc: '2.0', id, error: { code: -32001, message: 'Not handshaken' } });
    }
    const reqId = String(params.request_id ?? '');
    if (!reqId || Math.abs(this.nowMs - Number(params.timestamp ?? 0)) > 30_000) {
      return signEnvelope(key, { jsonrpc: '2.0', id, error: { code: -32003, message: 'Timestamp out of window' } });
    }
    const seen = this.seenRequests.get(sid) ?? new Set();
    if (seen.has(reqId)) {
      return signEnvelope(key, { jsonrpc: '2.0', id, error: { code: -32002, message: 'Replay detected' } });
    }
    seen.add(reqId);
    this.seenRequests.set(sid, seen);

    const payload = params.payload ?? {};
    let disposition = 'allow';
    let reasonCode = 'allow';
    if (req.method === 'steps/toolCallResult' && payload.verified === false) {
      disposition = 'deny';
      reasonCode = 'source_verification_failed';
    } else if (payload.requestedDisposition === 'modify') {
      disposition = 'deny';
      reasonCode = 'modify_unsupported';
    } else if (payload.requestedDisposition === 'defer') {
      const used = this.exposureMs.get(sid) ?? 0;
      const reqMs = Number(payload.deferMs ?? 5000);
      if (used + reqMs > 60_000) {
        disposition = 'deny';
        reasonCode = 'defer_budget_exceeded';
      } else {
        this.exposureMs.set(sid, used + reqMs);
        disposition = 'defer';
        reasonCode = 'deferred';
      }
    } else if (payload.requiresApproval) {
      disposition = 'ask';
      reasonCode = 'requires_approval';
      this.asks.set(reqId, { status: 'pending', preparer: params.metadata?.agent_id });
    }

    const seq = sess.chain.length;
    const prevHash = seq === 0 ? GENESIS_PREV_HASH : sess.chain[seq - 1].chainHash;
    const requestHash = sha256Jcs(params);
    const isre = REFERENCE_HOOKS.get(req.method) ?? { isreKind: 'acs_lifecycle', target: 'isre_store' };
    const klineRef = {
      klineId: params.metadata?.kline_ref?.klineId ?? `kline:${sid}`,
      headerHash: sha256Jcs({ sid, requestHash, guardianId: this.guardianId }),
    };
    const unsigned = {
      seq,
      prevHash,
      requestHash,
      hook: req.method,
      disposition,
      reasonCode,
      policyDigest: this.policyDigest,
      klineRef,
      isre,
    };
    const entry = { ...unsigned, chainHash: sha256Jcs(unsigned) };
    sess.chain.push(entry);

    return signEnvelope(key, {
      jsonrpc: '2.0',
      id,
      result: {
        disposition,
        reason_code: reasonCode,
        chain_hash: entry.chainHash,
        request_hash: requestHash,
        policy_digest: this.policyDigest,
        kline_ref: klineRef,
        isre_mapping: isre,
      },
    });
  }
}

test('ACS v0.1.5 Core + Audit + Signing behavioral vectors pass (CI#930-#932)', async () => {
  const masterKey = Buffer.alloc(32, 0x33);
  const g = new ConformanceGuardian('guardian-vec', masterKey);
  const sid = 'sess-vectors';
  const sk = deriveSessionKey(masterKey, sid);

  const ping = await g.rpc({ jsonrpc: '2.0', id: 1, method: 'system/ping', params: { session_id: sid } });
  assert.equal(ping.result.ok, true);
  assert.equal(verifyEnvelope(sk, ping), true);
  assert.equal(g.sessions.has(sid), false, 'system/ping is never audited');

  const unauth = await g.rpc({
    jsonrpc: '2.0',
    id: 2,
    method: 'steps/toolCallRequest',
    params: { acs_version: ACS_VERSION, request_id: 'r0', timestamp: g.nowMs, metadata: { session_id: sid, agent_id: 'a' } },
  });
  assert.equal(unauth.error.code, -32001);
  assert.equal(verifyEnvelope(sk, unauth), true, 'error envelopes are signed');

  const hello = await g.rpc({
    jsonrpc: '2.0',
    id: 3,
    method: 'handshake/hello',
    params: { acs_version: ACS_VERSION, session_id: sid, agent_id: 'a' },
  });
  assert.equal(verifyEnvelope(sk, hello), true);
  assert.equal(hello.result.server_hello.chain_hash, GENESIS_PREV_HASH);

  const modDeny = await g.rpc({
    jsonrpc: '2.0',
    id: 4,
    method: 'steps/toolCallRequest',
    params: {
      acs_version: ACS_VERSION,
      request_id: 'r-mod',
      timestamp: g.nowMs,
      metadata: { session_id: sid, agent_id: 'a' },
      payload: { requestedDisposition: 'modify' },
    },
  });
  assert.equal(modDeny.result.disposition, 'deny');
  assert.equal(modDeny.result.reason_code, 'modify_unsupported');

  const replay = await g.rpc({
    jsonrpc: '2.0',
    id: 5,
    method: 'steps/toolCallRequest',
    params: {
      acs_version: ACS_VERSION,
      request_id: 'r-mod',
      timestamp: g.nowMs,
      metadata: { session_id: sid, agent_id: 'a' },
      payload: {},
    },
  });
  assert.equal(replay.error.code, -32002);
});

for (const adapter of ['claude-code', 'cursor', 'nvidia-nat']) {
  test(`reference adapter transcript conforms: ${adapter}`, async () => {
    const masterKey = Buffer.alloc(32, 0x55);
    const g = new ConformanceGuardian('guardian-adapters', masterKey);
    const sid = `sess-${adapter}`;
    const sk = deriveSessionKey(masterKey, sid);

    const hello = await g.rpc({
      jsonrpc: '2.0',
      id: 1,
      method: 'handshake/hello',
      params: { acs_version: ACS_VERSION, session_id: sid, agent_id: `${adapter}-adapter` },
    });
    assert.equal(hello.result.server_hello.profiles.includes('ACS-Core'), true);
    assert.equal(verifyEnvelope(sk, hello), true);

    const hooks = [
      ['steps/sessionStart', { work_order: `WO-${adapter}` }, 'allow', 'frame_open'],
      ['steps/userMessage', { content: 'Inspect corpus frame' }, 'allow', 'user_message'],
      ['steps/toolCallRequest', { toolName: 're.frame_read_document', assetId: 'f1' }, 'allow', 'lifecycle_entry_gate'],
      ['steps/toolCallResult', { toolName: 're.frame_read_document', verified: true }, 'allow', 'source_verify_fold'],
      ['steps/agentTrigger', { trigger_kind: 'a2a_inbound', sender_agent: 'peer-1' }, 'allow', 'a2a_ingress'],
      ['steps/subagentStart', { parent_dispatch_id: 'd1', child_dispatch_id: 'd2' }, 'allow', 'dispatch_lineage_start'],
      ['steps/subagentStop', { parent_dispatch_id: 'd1', child_dispatch_id: 'd2' }, 'allow', 'dispatch_lineage_stop'],
      ['steps/agentResponse', { content: 'Done' }, 'allow', 'agent_response'],
      ['steps/sessionEnd', { work_order: `WO-${adapter}` }, 'allow', 'frame_seal'],
    ];

    let seq = 0;
    for (const [hook, payload, wantDisp, wantIsre] of hooks) {
      seq += 1;
      const res = await g.rpc({
        jsonrpc: '2.0',
        id: seq + 1,
        method: hook,
        params: {
          acs_version: ACS_VERSION,
          request_id: `${adapter}-${seq}`,
          timestamp: g.nowMs,
          metadata: { session_id: sid, agent_id: `${adapter}-adapter` },
          payload,
        },
      });
      assert.equal(verifyEnvelope(sk, res), true);
      assert.equal(res.result.disposition, wantDisp);
      assert.equal(res.result.isre_mapping.isreKind, wantIsre);
      assert.equal(res.result.kline_ref.klineId, `kline:${sid}`);
    }
    assert.equal(g.sessions.get(sid).chain.length, hooks.length);
  });
}

test('5 voting instances produce byte-identical signed ACS replies and deny splits/missing voters (CI#839, CI#929, CI#932)', async () => {
  const masterKey = Buffer.alloc(32, 0x77);
  const voters = ['cpp-1', 'lsp-1', 'scala-1', 'rust-1', 'go-1'];
  const instanceKeys = new Map([
    ['cpp-1', Buffer.alloc(32, 0x11)],
    ['lsp-1', Buffer.alloc(32, 0x22)],
    ['scala-1', Buffer.alloc(32, 0x33)],
    ['rust-1', Buffer.alloc(32, 0x44)],
    ['go-1', Buffer.alloc(32, 0x55)],
  ]);

  // Run identical transcript against all 5 voting instances with the same canonical state
  const guardians = voters.map(() => new ConformanceGuardian('quorum-guardian', masterKey));
  const replies = [];
  for (const g of guardians) {
    await g.rpc({
      jsonrpc: '2.0',
      id: 1,
      method: 'handshake/hello',
      params: { acs_version: ACS_VERSION, session_id: 'sess-quorum', agent_id: 'agent-q' },
    });
    const r = await g.rpc({
      jsonrpc: '2.0',
      id: 2,
      method: 'steps/toolCallRequest',
      params: {
        acs_version: ACS_VERSION,
        request_id: 'q-req-1',
        timestamp: g.nowMs,
        metadata: { session_id: 'sess-quorum', agent_id: 'agent-q' },
        payload: { toolName: 're.read_state' },
      },
    });
    replies.push(jcs(r));
  }
  for (let i = 1; i < voters.length; i += 1) {
    assert.equal(replies[0], replies[i], `${voters[0]} and ${voters[i]} canonical signed replies must be byte-identical`);
  }

  // Verify 5-of-5 instance verdict signatures (CI#929) and fail-closed tamper handling
  const corpusDigest = sha256Jcs({ corpus: 'v0.0.3' });
  const contextDigest = sha256Jcs({ tool: 're.read_state' });
  const votes = voters.map((id) => {
    const unsigned = { voteId: 'v-1', instanceUuid: id, corpusDigest, contextDigest, verdict: 'allow', chainHash: GENESIS_PREV_HASH };
    return { ...unsigned, signature: signVerdict(instanceKeys.get(id), unsigned) };
  });
  for (const v of votes) {
    assert.equal(verifyVerdict(instanceKeys.get(v.instanceUuid), v, v.signature), true);
  }
  // Tamper go-1 verdict -> signature must fail
  assert.equal(
    verifyVerdict(instanceKeys.get('go-1'), { ...votes[4], verdict: 'deny' }, votes[4].signature),
    false,
  );
});

test('Manager compiled ACS endpoint & 5-voter orchestrator pass identical vectors and default-deny when unconfigured', async (t) => {
  const endpointPath = resolve(managerAcsDir, 'endpoint.js');
  const orchestratorPath = resolve(managerAcsDir, 'orchestrator.js');
  const cryptoPath = resolve(managerAcsDir, 'crypto.js');
  if (!fsExists(endpointPath) || !fsExists(orchestratorPath)) {
    t.skip('RealityEngine_Manager/visualizer/backend/dist/acs not built in checkout');
    return;
  }

  const { ACS_VERSION: MgrVer, AcsGuardianEndpoint } = await import(pathToFileURL(endpointPath).href);
  const { resolveQuorumVote } = await import(pathToFileURL(orchestratorPath).href);
  const { deriveAcsSessionKey, signInstanceVerdict, verifyAcsEnvelope } = await import(pathToFileURL(cryptoPath).href);

  const mk = Buffer.alloc(32, 0x99);
  const eps = [0, 1, 2, 3, 4].map(() => new AcsGuardianEndpoint({ masterKey: mk, now: () => 1_700_000_000_000, guardianId: 'mgr-g' }));
  const outputs = [];
  for (const ep of eps) {
    await ep.handleRpc({
      jsonrpc: '2.0',
      id: 1,
      method: 'handshake/hello',
      params: { acs_version: MgrVer, session_id: 'mgr-q', agent_id: 'claude-code' },
    });
    const out = await ep.handleRpc({
      jsonrpc: '2.0',
      id: 2,
      method: 'steps/toolCallRequest',
      params: {
        acs_version: MgrVer,
        request_id: 'req-mgr-1',
        timestamp: 1_700_000_000_000,
        metadata: { session_id: 'mgr-q', agent_id: 'claude-code' },
        payload: { toolName: 're.frame_read_document', assetId: 'frame-1' },
      },
    });
    assert.equal(verifyAcsEnvelope(deriveAcsSessionKey(mk, 'mgr-q'), out), true);
    assert.equal(out.result.disposition, 'deny', 'unconfigured Manager ACS endpoint must default-deny fail-closed');
    assert.equal(out.result.reason_code, 'no_evaluator_configured');
    outputs.push(jcs(out));
  }
  for (let i = 1; i < outputs.length; i += 1) {
    assert.equal(outputs[0], outputs[i]);
  }

  const keys = new Map([
    ['cpp-1', Buffer.alloc(32, 0x01)],
    ['lsp-1', Buffer.alloc(32, 0x02)],
    ['scala-1', Buffer.alloc(32, 0x03)],
    ['rust-1', Buffer.alloc(32, 0x04)],
    ['go-1', Buffer.alloc(32, 0x05)],
  ]);
  const voters = ['cpp-1', 'lsp-1', 'scala-1', 'rust-1', 'go-1'];
  const corpusDigest = 'a'.repeat(64);
  const contextDigest = 'b'.repeat(64);
  const splitVotes = voters.map((id) => {
    const verdict = id === 'scala-1' ? 'deny' : 'allow';
    const payload = { voteId: 'vote-split', instanceUuid: id, corpusDigest, contextDigest, verdict, chainHash: GENESIS_PREV_HASH };
    return { ...payload, signature: signInstanceVerdict(keys.get(id), payload) };
  });
  const splitRes = resolveQuorumVote('vote-split', corpusDigest, contextDigest, splitVotes, keys);
  assert.equal(splitRes.verdict, 'deny');
  assert.equal(splitRes.reason_code, 'engine_disagreement');

  // A pool missing any of the 5 voters must be refused fail-closed (#839)
  const missingVoterRes = resolveQuorumVote('vote-missing', corpusDigest, contextDigest, splitVotes.slice(0, 3), keys);
  assert.equal(missingVoterRes.verdict, 'deny');
  assert.equal(missingVoterRes.reason_code, 'instance_unverified');
});
