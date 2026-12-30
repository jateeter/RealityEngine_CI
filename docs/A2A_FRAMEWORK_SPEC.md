# RealityEngine A2A Framework Specification

**Version:** `re-a2a-v0.1`. Last reviewed: 2026-12-06.
**Status: frozen for Phase 3 PE implementations.** Owner rulings of 2026-11-23
(§ 13) and 2026-12-02 (A15 ACS Guardian folded into K7/K8) are applied.

This document is task **K1** in `docs/OWASP_ACS_ROADMAP.md` § A2A, and its
§ 6 is task **K3**. It is the master that every engine's implementation of the
RealityEngine A2A framework follows (decisions A9–A12, owner, 2026-11-23).

"Must", "must not" and "may" are normative. Every "must" is tested by a
conformance vector (§ 11), named beside the rule as `[V-…]`. A rule without a
vector is not yet enforceable, and the kit lists it as pending.

## 1. What the framework is

The framework is how RealityEngine meets agents. It has two patterns, and every
A2A exchange is one of them:

- **Dispatch (egress).** A PE's trigger envelope, recorded in its dispatch
  ledger, becomes an A2A message to a remote agent. The engine instance is the
  A2A **client**.
- **Ingress.** What an agent returns (the reply to a dispatch), or an agent
  calling RealityEngine on its own initiative, becomes a Reality Event write
  through the PE's ingress. The engine instance is an A2A **server**.

**Where it lives (A10, A11).**
- This specification and its conformance kit live in RealityEngine_CI.
- **Each engine implements the framework itself,** in its own repository and
  language, inside its PE. The implementations are C++, Common Lisp, Scala, and,
  as followers, Rust, Go and the TypeScript PE.
- The parts talk to each other and to the PE through in-process calls. **No
  HTTP or HTTPS is used inside an engine instance.** HTTP exists only at the A2A
  boundary, where A2A requires it.

**What is contained (A9).** Every mapping to the underlying standards is
inside the framework module of each engine, and nothing else in the engine
reaches past it:
- A2A's bindings and versions;
- OWASP ACS and the Guardian;
- MCP wrapping;
- OpenTelemetry and OCSF;
- the AgBOM.

**Invariants it keeps** (`docs/EXTERNAL_INTEGRATION_CONTRACT.md` §2):
- **2.1** Projection is registry-owned. Nothing in the framework chooses a
  region or a mapping.
- **2.2** Ingress alone activates a source.
- **2.3** Governance (severity, paging, runbook, SLA) is CES-owned. Policy
  here is safety only.
- **2.4** Dispatch is fire-and-record. The framework works off the PE cycle,
  on the PE's own worker, and never blocks a step.
- **2.5** The RE stays deterministic. The framework is in the PE, and nothing in
  it reaches the RE.

## 2. Versions this release pins

| Standard | Pinned version / binding | Wire / header constants |
|---|---|---|
| A2A | `v1.0.1` (A2A v1.0 JSON-RPC 2.0 binding) | `A2A-Version: 1.0`, `A2A-Extensions`, Agent Card at `GET /.well-known/agent-card.json` |
| AAuth | `1.0 draft 00` + OpenID Signature Keys `1.0 draft 00` + RFC 9421 / RFC 9530 (`docs/AAUTH_PROFILE.md`, self-tested) | `Signature-Key` (`jwt`), `Signature-Input`, `Signature`, `Content-Digest`, `AAuth-Access`, `AAuth-Requirement`, `Signature-Error` |
| OWASP ACS | `v0.1.5` (ACS-Core + ACS-Audit profiles) | Fail-closed Guardian port; ContextEntry § 8.2 chain |
| JSON canonical form | RFC 8785, JSON Canonicalization Scheme (JCS) | — |

Each implementation declares `re-a2a: "re-a2a-v0.1"` together with the A2A and
ACS versions it speaks (`"1.0.1"` and `"0.1.5"`), in its Agent Card (§ 5.1) and
in its K2 status route (§ 9).

## 3. The parts and their in-process interfaces

These interfaces are language-neutral. Each engine realises them in its own
idiom, and its resolution document (§ 12) records how. They are internal:
none is an HTTP route.

| Part | Operations (inputs → outputs) | Roadmap |
|---|---|---|
| **Dispatch ledger** (exists today) | `claim(instance) → record?`; `update(record.id, status, receipt?, error?)` | SURFACE_SPEC "Dispatch surface shapes" |
| **Agent directory** | `resolve(binding) → AgentCard` | K6 |
| **Dispatch runner** | `dispatch(record) → outcome` (§ 4) | K4, C1 |
| **Ingress handler** | `accept(a2aRequest, caller) → a2aResponse` (§ 5) | K5, C7 |
| **Governance port** | `decide(hook, payload, metadata) → decision` (§ 7) | K7 |
| **Audit** | `open(session)`, `append(session, entry) → headHash`, `seal(session) → headHash` (§ 8) | K8 |
| **Telemetry** | `span(name, attrs)`, `event(ocsf)`, `metric(name, labels, value)` | K9 |
| **PE ingress** (exists today) | `write(sourceMappingId, values, provenance)`: the in-process form of today's completion ingest | SURFACE_SPEC |

The dispatch ledger and PE ingress already exist in every PE. The framework
calls them in-process and changes neither one's observable shape, except as § 9
states.

## 4. Dispatch (egress)

### 4.1 The flow

**The step's engine PE dispatches** (owner, 2026-11-23, Q5). Every dispatch,
including a workflow step's clone agent, is sent by the framework in the PE of
the engine instance that runs the step. Manager's TypeScript framework
dispatches only for Manager's own workflows, never in the basic PE → RE → PE
cycle. Manager's instantiation component asks the step's engine to clone and
observes; it does not send the A2A message.

1. A CES match records a dispatch envelope in the PE's ledger, as today. The PE
   cycle is done with it at that point (2.4).
2. The runner claims the record, idempotently by `dispatchId` `[V-D1]`.
3. Governance: `sessionStart`, `agentTrigger`, `userMessage`, `turnStart` and
   `toolCallRequest` are decided in that order, before anything is sent
   (§ 7.3). A `deny` ends the dispatch (§ 4.3); an `ask` or `defer` parks it.
4. The runner resolves the bound agent (§ 4.2) and builds the A2A message:
   - the envelope's prompt as a text part;
   - the RealityEngine extension (§ 6), and the frame profile when the
     dispatch carries an assetID;
   - request authentication via AAuth draft 00 HTTP Message Signatures
     (RFC 9421 `Signature-Input` / `Signature`, RFC 9530 `Content-Digest`,
     OpenID Signature Keys 1.0 `Signature-Key` carrying the instance's
     `aa-agent+jwt`, and key-bound `AAuth-Access` when acting on a
     resource-managed frame per `docs/AAUTH_PROFILE.md` § 5.1–§ 5.4), carried
     only in HTTP headers and never in the message or extension. (The legacy
     `Authorization: Bearer` step capability is retired behind an off-by-default
     Phase C compatibility flag and removed before `release-v0.0.4` per
     `RealityEngine_CI#1212`.)
5. The runner sends `SendMessage` (or the streaming form, when the card offers
   it) and follows the task until it reaches a terminal or interrupted state,
   within the record's TTL.
6. Ingress of the reply: the task's artifacts go through § 5.3, the commit gate,
   in-process, without any HTTP hop back to the PE.
7. `turnEnd` and `sessionEnd` are recorded, and the audit chain is sealed
   (§ 8).

### 4.2 Agent binding

A machine's `agentBinding` names an agent by its **directory entry** and a
**skill id**. The directory resolves the entry to an Agent Card URL from the
generated `config/integrations.json` and the instance registry, never from a
literal. The binding schema belongs to RealityEngine_Machines (K3). Fields
that today name an OpenClaw session key or target agent are mapped during the
deprecation window (§ 9).

### 4.3 Task state → ledger status

| A2A task state | Ledger `status` | Continuation outcome (frame profile) |
|---|---|---|
| (not yet sent) | `recorded`, today's value | — |
| `submitted`, `working` | `delivering` | — |
| `completed` | `delivered` | **return** (§ 6.4) |
| `input-required` | **`parked`** (new) | **park** (§ 6.4) |
| (the lifecycle resumes the parked continuation) | **`unparked`** (new), then `delivering` while the resumed step runs | resume |
| `failed` | `failed`, `error: "a2a:failed:<reason>"` | **fail** (§ 6.4) |
| `canceled` | `failed`, `error: "a2a:canceled"` | **fail** |
| `rejected` | `failed`, `error: "a2a:rejected:<reason>"` | **fail** |
| governance `deny` | `failed`, `error: "acs:deny:<hook>:<reason>"` | **fail** |
| TTL lapses | `failed`, `error: "a2a:timeout"` | **fail** |

Notes on the table:
- **Status names.** `recorded`, `delivering` and `delivered` are the statuses
  the voters already write: C++ (`perception_engine_server.cpp`) and LSP
  (`perception-service.lisp`) in their provider adapters, Scala through
  `PATCH /api/dispatch/records/:id`. **`parked` and `unparked` are new ledger
  statuses** (owner, 2026-11-23, Q3). They are a SURFACE_SPEC change on every
  PE, compared 3-of-3: `PATCH /api/dispatch/records/:id` accepts them, and
  `dispatch.record.updated` broadcasts them.
- **Receipt fields.** The A2A `taskId` and `contextId` are recorded in
  `providerReceipt` (`externalRunId: taskId`), and so is the agent's card URL.

### 4.4 Message identity and the context

A dispatch's A2A identities are deterministic, so that a retry is recognisable
and parity can be compared:

- `messageId` = `"re:" + instance_uuid + ":" + dispatchId + ":" + attempt`
  `[V-D2]`.
- `contextId` is set by the dispatch's **context scope** (§ 4.5) `[V-D3]`.
- `taskId` is minted by the agent (A2A does not let the client choose it), and
  is recorded in the receipt.

### 4.5 Context scope: the context's lifecycle is configuration

Owner, 2026-11-23 (Q2): a workflow chooses how long an agent's context lives.
A context may be unique to one frame, span any number of frames, or travel
with the continuation. Every frame has a continuation. **The context's
lifecycle is a primary configuration knob, and it also gives the work a
temporal information contour:** the context's opening and closing, measured on
the instance clock, bound what the agent may carry from one step to the next.

| Scope | `contextId` | Opens | Closes |
|---|---|---|---|
| `frame` | `"re:ctx:frame:" + assetId + ":" + continuationId` | the step's dispatch | the step's terminal outcome (return, fail, escape) |
| `continuation` | `"re:ctx:cont:" + assetId + ":" + delimiter` | the first step of the continuation chain | the frame's close or abandon; it **travels** with the continuation through park, resume and rework |
| `span` | `"re:ctx:span:" + spanId` | the first step that names `spanId` | an explicit close by the workflow, or the close of the last frame that names it; it spans an indeterminate number of frames |
| `dispatch` (no frame) | `"re:" + instance_uuid + ":" + dispatchId` | the dispatch | its terminal state |

Rules:
- **Where the scope is declared:** the scope comes from the template's agent
  binding (`agentBinding.context`: `{scope, spanId?}`), schema-checked in
  RealityEngine_Machines (K3). A frame step with no declaration takes
  `frame`. An ordinary dispatch with no frame takes `dispatch`.
- **No reuse:** a context id is never reused after it closes. A closed
  context's agent state is not readable by a later context `[V-D4]`.
- **The contour:** the extension's `context` member (§ 6.3) carries the scope,
  the id, and the instance-clock value at which the context opened. A closing
  is recorded in the audit chain. Together these give each step its temporal
  contour: what the agent knew, from when.
- **The lifecycle stays the authority** for the frame and its continuation. A
  context never outlives the frame chain it serves, except a `span`, which
  closes only explicitly or with its last frame.

## 5. Ingress

### 5.1 The Agent Card

Each engine instance's PE serves its own Agent Card at
`/.well-known/agent-card.json` on the PE's listener, under the lane's TLS. The
card declares:
- one interface per binding the implementation offers;
- the RealityEngine extension (§ 6) with `required: true`;
- the authentication schemes (§ 10);
- `re-a2a` and the A2A version;
- the **skills** the instance accepts: today, only `re.reply`, the return of a
  dispatch.

Unsolicited skills are added by policy (§ 5.4). A card is per instance, never
shared, and names the instance's `instance_uuid` `[V-I1]`.

### 5.2 Accepting a request

The ingress handler, in this order:
1. **Transport and caller:** mTLS for RealityEngine entities, TLS plus the
   declared scheme for external parties. An unauthenticated caller is refused
   before any parsing `[V-I2]`.
2. **Version:** `A2A-Version`. An unsupported version answers
   `VersionNotSupportedError`.
3. **Extension:** the RealityEngine extension must be activated and valid
   (§ 6.5). Otherwise the request is refused with an A2A error naming the
   failed check `[V-I3]`.
4. **Governance:** `userMessage` for a reply, `agentTrigger` for an unsolicited
   task, then the commit hook (§ 5.3).
5. **The commit gate,** then PE ingress, in-process.

### 5.3 The commit gate

Before anything is written into the PE:
- **Extract:** take the returned values from the task artifact's RealityEngine
  data part (§ 6.4).
- **Govern:** the governance port decides the commit hook (`memoryStore`, as B2
  confirms), with values, `sourceMappingId` and the resolved sensor and region.
  It may allow or deny, never modify values (A3) `[V-I4]`.
- **On allow:** `write` to PE ingress with provenance (§ 6.3).
- **On deny:** the source stays inactive (2.2), and the ledger and audit record
  why.

The PE remains the authority for `sourceMappingId`, sensor and region. The
framework reads them; it never supplies them (2.1).

### 5.4 Unsolicited ingress

An agent's own initiative, which is not a reply to one of this instance's
dispatches, is **refused** unless policy names both the caller and the skill.
An accepted unsolicited task opens its own audit session. Its `session_id` is
the A2A `taskId`, scoped by `instance_uuid`.

## 6. The RealityEngine A2A extension (K3)

### 6.1 Identity and activation

- **URI: a URL to the published specification** (owner, 2026-11-23, Q1):
  `https://github.com/jateeter/RealityEngine_CI/blob/re-a2a-v0.1/docs/A2A_FRAMEWORK_SPEC.md`
  - **It resolves.** An outside agent's developer who follows it reads exactly
    what the extension requires.
  - **It is pinned to a version.** The path names the git tag `re-a2a-vX.Y`,
    created in this repository when that version of the specification is
    published (K12), never a branch. The page behind an identifier never
    changes, and a new version of the extension is a new URI.
  - **It is compared as a string, byte for byte.** Implementations hold it as a
    constant and never fetch it at run time. A receiver that sees a URI it
    doesn't know refuses the request (§ 6.5, check 1).
  - **Until the `re-a2a-v0.1` tag is pushed on `main` merge**, implementations
    still match this exact URI string byte for byte.
- **Declared** in every RealityEngine Agent Card, and in every compatible
  service's card, under `capabilities.extensions`, with `required: true`.
- **Activated** per request with A2A's extension header (`A2A-Extensions`). The
  response echoes `A2A-Extensions` with the activated URI.
- **Carried** in `message.metadata` under the extension URI, and in each
  returned artifact's `metadata` under the same URI. The A2A convention for
  extension data is the metadata keyed by the URI.

### 6.2 Two profiles

| Profile | Present when | Carries |
|---|---|---|
| `dispatch` | always | where the request came from (§ 6.3) |
| `frame` | the dispatch acts on an assetID frame (a clone step, a document workflow) | the frame's asset references and its continuation (§ 6.3) |

A dispatch without an assetID (an ordinary CES trigger) carries `dispatch`
only.

### 6.3 The object

```json
{
  "profile": ["dispatch", "frame"],
  "dispatch": {
    "instanceUuid": "<instance_uuid>",
    "dispatchId": "<ledger id>",
    "envelopeId": "<envelope id>",
    "correlationId": "<correlation id>",
    "machineId": "<machine id>",
    "sequenceIds": ["<sequence id>"],
    "skill": "<skill id>",
    "clock": { "instance": "<instance_uuid>", "lamport": 1234, "step": 56 }
  },
  "context": {
    "scope": "continuation",
    "contextId": "re:ctx:cont:<assetID>:<delimiter>",
    "opened": { "instance": "<instance_uuid>", "lamport": 1200, "step": 50 }
  },
  "frame": {
    "assetId": "<assetID>",
    "delimiter": "<case delimiter>",
    "caseKeys": { "entity": "<entity>", "period": "<period>", "assetType": "<type>" },
    "documents": [
      { "uri": "<pod URI>", "revision": "<revision>", "sha256": "<hex>", "etag": "<etag>",
        "permissions": ["pod:read"] }
    ],
    "upstreamRefs": [ { "uri": "<URI>", "revision": "<revision>", "sha256": "<hex>" } ],
    "action": "<action>",
    "arguments": { },
    "continuation": {
      "continuationId": "k2",
      "generation": 3,
      "next": { "engineId": "<engine instance>", "templateId": "<template>" },
      "onStale": "k0"
    },
    "capabilityScope": {
      "frameId": "<assetID>", "continuationId": "k2",
      "scopes": ["pod:read"], "notAfter": "<lamport or lifecycle time>"
    }
  }
}
```

The field meanings and sources:
- **`frame`:** these are the members of the assetID frame and of the
  continuation record, as `docs/CONTINUATIONS_APPROVAL_CHAIN.md` and the
  lifecycle API define them. The framework **copies them from the lifecycle's
  frame; it never derives, mints or reorders them** `[V-X1]`.
- **`capabilityScope`:** describes the frame/continuation scope; it is never
  a credential itself. AAuth tokens, HTTP signature headers, and keys
  (`aa-agent+jwt`, `aa-access+jwt`, `Signature-Key`, `Signature-Input`,
  `AAuth-Access`, private JWK `d` members, compact JWT strings, and any legacy
  `token` / `bearerToken` / `accessToken` / `Authorization: Bearer` material,
  including literal `"Bearer "` or `"sig=jwt;"` header snippets in string
  values) travel only in HTTP headers (or stay inside key custody) and must
  never appear in the extension, a log, a trace or the audit chain `[V-X2]`.
  *Implementation status:* all five voters enforce `token`, `bearerToken`,
  `accessToken`, and `authorization` today; per-engine receiver enforcement
  for the additional AAuth leak classes (`aauthToken`, `aauthAccess`,
  `signature-key`, `signature-input`, `privateKey`, JWK `kty`+`d`, and compact
  JWT / header-snippet substrings) is **pending** (`RealityEngine_CPP#286`,
  `RealityEngine_LSP#284`, `RealityEngine_Scala#299`,
  `RealityEngine_Rust#151`, `RealityEngine_GO#100`).
- **`dispatch`:** copied from the ledger record and the instance clock. It
  never uses a wall-clock time `[V-X3]`.
- **`context`:** the scope and id of § 4.5, and the instance-clock value at
  which the context opened. It is present on every message `[V-X7]`.

### 6.4 The return

The agent returns its result in a task artifact with one **data part**. The
part's data is:

```json
{
  "outcome": "return",
  "return": { },
  "values": { },
  "echo": { "assetId": "<assetID>", "continuationId": "k2", "generation": 3,
            "documents": [ { "uri": "<pod URI>", "revision": "<revision>", "sha256": "<hex>" } ] }
}
```

- **`outcome`** is one of:
  - `return`: the step completed. `return` is written to the frame, and
    `values` go through the commit gate.
  - `park`: the step waits for a person. The A2A task goes to
    `input-required`.
  - `fail`: with `reason`. The engine side then reports the step failed to the
    lifecycle (`POST /frames/:id/continuations/:k/fail`).
- **`echo`** repeats the frame identity the agent acted on. It must equal what
  was sent, byte for byte under § 6.6, or the receiver takes the escape path
  `[V-X4]`.
- **Who records the outcome.** The agent never captures, resumes or advances a
  continuation. The engine side does that with the lifecycle, as today. A
  graph or agent never chooses the next step: only the PE's ISRE folding does.

### 6.5 What a receiver checks

Before acting, a receiver checks these in order. The first failure decides:
1. The extension is present and activated, and its version is supported.
2. The `profile` matches the request (a reply to a frame dispatch carries
   `frame`).
3. **Generation:** the continuation's `generation` equals the current one. A
   stale one takes the escape path `[V-X5]`.
4. **Pins:** every `documents[]` and `upstreamRefs[]` revision and SHA-256 is
   still current. A changed pin takes the escape path, never the approve path
   `[V-X6]`.
5. **Principal:** the caller's identity is allowed by `resumableBy`, and agents
   never resume approve, record or publish.
6. **Echo:** the `echo` equals the dispatched frame identity `[V-X4]`.

A failed check is recorded in the ledger, in the audit chain and, on the frame
profile, as the lifecycle's escape. It is never silently dropped.

### 6.6 Canonical serialisation

Every implementation must produce **the same bytes** for the same inputs:

- **JSON:** RFC 8785 (JCS), which sorts keys by UTF-16 code unit, writes
  numbers in ECMAScript form, and writes strings with minimal escaping `[V-C1]`.
  JCS uses the same number form the engines already write on the wire.
- **Strings** pass as received. No Unicode normalisation is applied, so a
  string's bytes never change in transit `[V-C2]`.
- **Times:** only the instance clock `{instance, lamport, step}` and lifecycle
  values. No wall-clock timestamp is in the extension.
- **Empty and absent:** an absent member is omitted, never written as `null`
  or `""`, except where § 6.3 shows the member always present.
- **Byte-exact parts.** The extension object and the return's `echo` are
  compared byte for byte. The rest of an A2A request is compared after the
  K12 kit's masking, which covers fields minted per instance: `instanceUuid`,
  `dispatchId`, the derived ids of § 4.4, and per-request AAuth signature or
  token fields (`signatureKey`, `signatureInput`, `signature`, `aauthAccess`,
  `aauthToken`, `token`, `capability`). Under that masking, the request must
  be identical across engines `[V-C3]`.

## 7. Governance (the port, ACS Guardian folded into K7)

Per owner ruling **A15** (2026-12-02), the ACS Guardian (`#928`, `#931`,
`Manager#385–#388`) is folded directly into K7 inside each PE rather than
hosted as a separate orchestrator or Manager endpoint:

- **Every hook goes through one in-process port.** The framework invokes hooks
  in exact normative order without HTTP hops inside the instance:
  - **Egress sequence:** `steps/sessionStart` → `steps/agentTrigger` →
    `steps/userMessage` → `steps/turnStart` → `steps/toolCallRequest` →
    `steps/toolCallResult` → `steps/agentResponse` → `steps/memoryStore` →
    `steps/turnEnd` → `steps/sessionEnd`.
  - **Ingress sequence:** `steps/userMessage` (reply) or `steps/agentTrigger`
    (unsolicited `a2a_inbound`) → `steps/memoryStore` (commit gate) →
    `steps/turnEnd` → `steps/sessionEnd`.
  - **Liveness:** `system/ping` (unaudited).
- **Hook → allowed dispositions matrix:**

| Hook | Allowed dispositions | Notes |
|---|---|---|
| `steps/sessionStart` | `allow`, `deny` | Opens audit chain; missing policy refuses startup |
| `steps/agentTrigger` | `allow`, `deny`, `ask`, `defer` | `ask` holds in `/api/integrations/a2a/asks`; `defer` capped by `RE_A2A_DEFER_MAX_MS` |
| `steps/userMessage` | `allow`, `deny`, `modify`, `ask` | `modify` redacts `prompt` / `metadata` only |
| `steps/turnStart` | `allow`, `deny`, `ask`, `defer` | Precedes outbound send |
| `steps/toolCallRequest` | `allow`, `deny`, `modify`, `ask`, `defer` | `modify` redacts tool request args/metadata only |
| `steps/toolCallResult` | `allow`, `deny` | Validates inbound tool/agent response |
| `steps/agentResponse` | `allow`, `deny` | Validates response before commit gate |
| `steps/memoryStore` | `allow`, `deny` | Commit gate: `modify` is unsupported and resolves to `deny` (`reason: "modify_unsupported"`) |
| `steps/turnEnd`, `steps/sessionEnd` | `allow` (audit only) | Seals audit chain on `sessionEnd` |
| `protocols/MCP/initialize`, `protocols/MCP/notifications/initialized`, `protocols/MCP/ping` | `allow`, `deny`, `ask` | MCP session and liveness (the last two from 1.7.0, RealityEngine_CI#1175) |
| `protocols/MCP/tools/list`, `protocols/MCP/resources/list`, `protocols/MCP/prompts/list` | `allow`, `deny`, `ask` | MCP discovery (`tools/list` from 1.7.0, #1175) |
| `protocols/MCP/tools/call`, `protocols/MCP/resources/read`, `protocols/MCP/prompts/get` | `allow`, `deny`, `ask` | MCP use; the per-call policy (`config/acs-mcp-policy.json`) decides by `request.name` / `request.uri` (`tools/call` from 1.7.0, #1175) |
| `protocols/MCP/notifications/resources/updated`, `protocols/MCP/notifications/progress` | `allow`, `deny`, `ask` | MCP notifications |

- **Fail closed (`on_decision_failure: deny`, startup refuse):** no answer, a
  timeout (`RE_A2A_DEFAULT_TIMEOUT_MS`), an invalid `requestId`, or an internal
  evaluator error resolves to `deny` `[V-G1]`. An engine instance with A2A
  active refuses to start if `RE_A2A_POLICY_PATH` is unreadable, invalid, or
  omits `default`.
- **Replay protection (`[V-G5]`):** every governance request carries
  `requestId`, `nonce`, and `timestampMs`. A duplicate `(sessionId, requestId)`
  or `(sessionId, nonce)`, or a timestamp outside `±RE_A2A_REPLAY_SKEW_MS`,
  is rejected with `deny` (`reason: "replay_detected"` or `"clock_skew"`).
- **Dispositions (`Manager#388`):** `ask` requires an authenticated distinct
  approver (`approver != preparer`); `defer` TTL is capped by
  `RE_A2A_DEFER_MAX_MS` and supersedes to `deny` on expiry; `modify` redacts
  `prompt` and `metadata` only and never touches `values`, `sourceMappingId`,
  region, TTL, target, or any member of the extension `[V-G3]`. A `modify` rule
  evaluated on a hook that forbids `modify` (such as `steps/memoryStore`)
  resolves to `deny` with `reason: "modify_unsupported"`.
- **The decision record** is `{hook, disposition, reason, policyDigest,
  requestId, sessionId, clock}`, appended to the audit chain.
- **Policy is data with exact semantics** (§ 7.1, `[V-G2]`): each engine
  evaluates the table natively with identical decisions across all six PEs.
  An optional external OPA Guardian is an interop check only, never the release
  Guardian.

### 7.1 The policy decision table

A policy is one JSON document per engine instance. In regression and the
release default, every instance has the same document.

```json
{
  "policyVersion": "re-a2a-policy-v0.1",
  "default": { "disposition": "deny", "reason": "no-rule" },
  "rules": [
    { "id": "allow-reply-from-langstack",
      "hook": "steps/userMessage",
      "when": { "all": [
        { "field": "caller.service", "op": "eq", "value": "localLangChainStack" },
        { "field": "extension.dispatch.skill", "op": "in", "value": ["re.reply"] }
      ] },
      "then": { "disposition": "allow" } }
  ]
}
```

**Evaluation** is exact and the same everywhere:
1. The rules are tried in document order. **The first rule** whose `hook`
   equals the hook being decided and whose `when` holds **decides**.
2. If none holds, `default` decides. A document without `default` or without
   `policyVersion: "re-a2a-policy-v0.1"` is refused at load, so the table is
   always total.
3. `when` is a tree of `all` (every child holds), `any` (some child holds),
   `not` (its child doesn't hold) and leaf tests.
4. **Leaf tests:**
   - `field` is a dotted path into the hook's payload: `caller.*`,
     `extension.*`, `target.*`, `prompt.*`, `metadata.*`, `values.*`,
     `request.*`, as § 3's interfaces supply them.
   - `op` is one of `eq`, `ne`, `in`, `notIn`, `prefix`, `exists` or
     `absent`.
   - There are no regular expressions, arithmetic or functions, so the
     semantics stay identical across six languages.
   - Comparison is on JCS-canonical values (§ 6.6). A number equals a number
     with the same canonical form, and a string never equals a number.
   - A path that doesn't exist makes every op false except `absent`.
5. `then` names a disposition (`allow`, `deny`, `ask`, `defer`, or `modify`
   with a `redact` list of payload paths) and an optional `reason`. A rule whose
   disposition is outside the hook's allowed set (or whose `hook` is unknown)
   triggers load refusal or runtime `modify_unsupported` denial as specified
   above.
6. **`policyDigest`** is SHA-256 over the document's JCS bytes. It is part of
   every decision record.

**What policy may not read** (invariant 2.3): `triggerConfig`, `severity`,
`paging`, `runbook`, `sla`, and `slaSeconds` (including any nested subfield
under them) are never exposed to `field`. A rule naming any forbidden path is
refused at load `[V-G4]`.

### 7.2 The built-in default policy (`[V-G6]`)

A PE with A2A enabled and **no policy document loaded** (`RE_A2A_POLICY_PATH`
unset or absent) runs this document, the same on every voter (owner ruling on
RealityEngine_CI#1226, 2026-12-29). Its rules are in hook order, and its
`policyDigest` is
`f01637e5cc69704e65bab224499794708f55abb727ef1cdb955190055963d348`:

```json
{
  "policyVersion": "re-a2a-policy-v0.1",
  "default": { "disposition": "allow", "reason": "default-allow" },
  "rules": [
    { "id": "ask-trigger-approval", "hook": "steps/agentTrigger",
      "when": { "field": "extension.dispatch.requiresApproval", "op": "eq", "value": true },
      "then": { "disposition": "ask", "reason": "requires-distinct-approver" } },
    { "id": "ask-explicit-approval", "hook": "steps/userMessage",
      "when": { "field": "extension.dispatch.requiresApproval", "op": "eq", "value": true },
      "then": { "disposition": "ask", "reason": "requires-distinct-approver" } },
    { "id": "ask-explicit-tool-approval", "hook": "steps/toolCallRequest",
      "when": { "field": "extension.dispatch.requiresApproval", "op": "eq", "value": true },
      "then": { "disposition": "ask", "reason": "requires-distinct-approver" } }
  ]
}
```

- **Why it is specified:** before the ruling each engine carried its own
  default, and they disagreed. cpp and lsp asked at `steps/toolCallRequest`;
  scala, rust and go asked at `steps/agentTrigger`. So the same
  `requiresApproval` dispatch was held on one group and allowed on the other,
  and the decision records split 2–3 on `policyDigest`.
- **A deployment** loads its own document, and this default never applies to it.
  The acs-a2a certification receipt requires a deployment policy.
- **Removed in `release-v0.0.5`** (RealityEngine_CI#1227): there will be no built-in
  default, and an unconfigured PE refuses the A2A hooks (fail closed).

### 7.3 The egress pre-send sequence (`[V-G7]`)

Every voter decides a dispatch's five pre-send hooks the same way
(RealityEngine_CI#1229). Before this section, C++ and LSP decided only
`steps/toolCallRequest`, and Scala, Rust and Go only `steps/agentTrigger`. So a
deployment rule on a hook one group never decides changed the outcome on the
other.

1. **Order.** `steps/sessionStart`, `steps/agentTrigger`,
   `steps/userMessage`, `steps/turnStart`, `steps/toolCallRequest`, each
   decided by § 7.1 against the dispatch's payload.
   - **The payload** has five members:
     - `request` (`requestId`, `sessionId`: the `dispatchId`, `nonce`: `""`,
       `timestampMs`);
     - `caller`: the dispatch request's `caller` when it names one, else
       `{"service": "perception-engine"}`;
     - `target` (`agentId`, `url`);
     - `prompt` (`text`: the envelope's prompt, `"Execute RealityEngine step"`
       when it has none);
     - `extension` (§ 6, as it will be sent).
   - **`request.requestId`** is `<messageId>:<hook>` for each hook, for
     example `re:<uuid>:<dispatchId>:1:steps/turnStart`, so replay protection
     (`[V-G5]`) sees five distinct requests.
2. **Each decision is recorded.** It's appended to the dispatch's audit chain
   (§ 8) and counted in `a2a/status` `decisions*`, whatever it says. A hook
   that isn't reached isn't recorded.
3. **What each disposition does:**
   - `allow`: the next hook is decided.
   - `modify` (`userMessage`, `toolCallRequest`): the redaction applies (§ 7)
     and the next hook is decided against the redacted payload. What is sent
     is the redacted payload.
   - `deny`: the dispatch stops. The ledger status is `failed`, with
     `error: "acs:deny:<hook>:<reason>"` (§ 4.3).
   - `ask`: the dispatch stops, `parked`, with an ask naming the hook
     (`/api/integrations/a2a/asks`).
   - `defer`: the dispatch stops, `parked`, with the record's `deferMs`. On
     expiry it supersedes to `deny` (§ 7).

   After a stop, no later hook is decided. The stop's result is
   `{dispatchId, status, chainHash, decision}`: the last pre-send entry's
   `chainHash` and the stopping decision. A `deny` adds `error`, and an `ask`
   adds `askId`.
   - **Each hook takes one tick** of the instance's sequence counter for its
     clock. An `ask` is `ask-<counter at the asking hook>`, naming the hook,
     with `sessionId` the `dispatchId`. The audit session is the `dispatchId`.
4. **After the send:** `steps/toolCallResult` on the reply (§ 7.4), then
   `agentResponse`, `memoryStore` (the commit gate, § 5.3), `turnEnd` and
   `sessionEnd`, as § 7 lists them.

`V-G7` pins the sequence. A policy that denies at each pre-send hook in turn
must stop the dispatch at that hook with exactly the earlier hooks recorded.
It also covers an `ask`, a `defer` and a `modify` whose redaction a later hook
reads. It's compared 5-of-5.

### 7.4 The dispatch and its result (`[V-G7]`)

Every voter builds, sends and reports a dispatch the same way, on the model C++
and LSP already followed (owner ruling 2026-12-29, RealityEngine_CI#1229).
Before this section, Scala, Rust and Go did differently in six places:

- they minted a missing `dispatchId`;
- they decided the policy before resolving the target;
- they sent `message/send` with the request's `parts`;
- they didn't decide `steps/toolCallResult`;
- they recorded a synthetic `steps/dispatchDelivery`;
- they returned the raw reply.

So `a2a/status` and the audit chain split 2-to-3 after every delivered dispatch.

1. **Preconditions**, each refused before any hook is decided, with
   `status: "failed"`:
   - a request that isn't an object: `dispatch request must be an object`;
   - an empty `dispatchId`: `dispatchId is required`. A voter never mints
     one;
   - no `targetUrl` and no directory entry for `agentId`:
     `agent_directory_unresolved`;
   - a token key in the extension: `token_in_extension_forbidden` (§ 6).
2. **Defaults.**

   | Field | Default |
   |---|---|
   | `attempt` | 1 |
   | `skill` | `"respond"` |
   | `preparer` | the instance UUID |
   | `prompt` | `"Execute RealityEngine step"` |
   | `contextId` | `re:<uuid>:<dispatchId>` |

   `messageId` is `re:<uuid>:<dispatchId>:<attempt>`.
3. **The extension** starts as a copy of the request's `extension` (or `{}`)
   and is filled in four steps:
   1. `profile` is set to `["dispatch"]` when absent.
   2. `dispatch` gets `instanceUuid`, `dispatchId`, `skill` and `preparer`
      over whatever it held. `requiresApproval` is added only when the
      request carries it.
   3. `context` is set to `{"scope": "dispatch", "contextId"}` when absent.
   4. That extension is what § 7.3 decides on, and what's sent.
4. **The message** is a JSON-RPC request `SendMessage` with `id` equal to
   `messageId`.
   - **Params:** `{message: {messageId, role: "ROLE_USER", contextId, parts:
     [{text: <prompt after § 7.3's modifies>}], metadata: {<extension URI>:
     extension}}, configuration: {}}`.
   - **Headers:** `A2A-Version: 1.0` and `A2A-Extensions: <extension URI>`.
   - **Endpoint:** the message is POSTed to `<targetUrl>/a2a`, with one
     slash between the two parts.
   - **TLS:** under `RE_TLS=on`, a plaintext target fails as
     `tls_profile_violation: RE_TLS=on refuses plaintext target URL`. A lane
     without its material fails as `tls_profile_violation: RE_TLS=on requires
     RE_TLS_CA, RE_TLS_CERT, and RE_TLS_KEY`. Both failures are checked before
     sending and carry the last pre-send `chainHash`.
5. **A transport failure** returns `failed` with
   `error: "a2a:transport:<message>"` and the last pre-send entry's
   `chainHash`. No result hook is decided.
6. **The reply maps to a ledger status.** It's read from `result.task`:

   | `status.state` | Ledger status | `error` |
   |---|---|---|
   | `TASK_STATE_COMPLETED` / `completed` | `delivered` | — |
   | `TASK_STATE_INPUT_REQUIRED` / `input-required` | `parked` | — |
   | `TASK_STATE_CANCELED` / `canceled` | `failed` | `a2a:canceled` |
   | `TASK_STATE_REJECTED` / `rejected` | `failed` | `a2a:rejected` |
   | any other state | `failed` | `a2a:failed:<state>` |

   A reply without a task is `failed`, with `a2a:rpc:<error.message>` when it
   carries a JSON-RPC error and `a2a:http:<status>` otherwise.
7. **`steps/toolCallResult` is decided once on every reply**, before the status
   is reported.
   - **Payload:** `{request: {requestId: <messageId>:result, sessionId:
     <dispatchId>, nonce: "", timestampMs}, ledgerStatus}`.
   - **Clock and record:** it takes one tick, and it's recorded and counted
     like the pre-send hooks.
   - **Anything other than `allow`** makes the dispatch `failed`, with
     `error: "acs:deny:steps/toolCallResult"`.
8. **The result object:**
   - `dispatchId`, `status`, `messageId`, `contextId` (the task's when it names
     one), `taskId`;
   - `chainHash` of the `toolCallResult` entry;
   - `providerReceipt` `{externalRunId: taskId, contextId, agentUrl:
     targetUrl, chainHash}`;
   - `error` when there is one, and `task` when the reply carried one.
9. **Telemetry.** Every call counts once in `dispatchesTotal` and once in
   exactly one of `dispatchesDelivered`, `dispatchesParked` or
   `dispatchesFailed`, by the status it returns. Early refusals count too.

`V-G7`'s all-allow case therefore records six decisions: five pre-send and one
`toolCallResult`.

## 8. Audit, ContextEntry chain and signing (K8)

- **One ContextEntry chain per session** (a dispatch, or an accepted
  unsolicited task; ACS § 8.2 / § 8.6, `CI#930`):
  - The root entry (`seq: 0`) is `steps/sessionStart` with `prevHash` equal to
    64 hex zeros (`"0" * 64`).
  - Each `ContextEntry` record is:
    `{ "seq", "prevHash", "requestHash", "hook", "disposition", "reason", "policyDigest", "klineRef", "clock", "entry" }`.
  - `requestHash` is the lowercase hex SHA-256 of the JCS-canonical hook request
    payload; `chainHash` is the lowercase hex SHA-256 of the JCS-canonical
    `ContextEntry` object, and becomes the next entry's `prevHash`.
  - Signed content-bearing responses publish `chain_hash` (current head
    `chainHash`) and `request_hash` (`requestHash`).
  - The seal is `steps/sessionEnd`; the head `chainHash` is written into the
    ledger `providerReceipt` `[V-A1]`.
- **Per-session key derivation and HMAC-SHA256 signing (`Manager#387`):**
  - Each instance loads its signing master secret from `RE_A2A_SIGNING_KEY_FILE`
    (from the suite secrets home, never `ACP_SESSION_KEY`) `[V-A2]`.
  - Per session, the session HMAC key is derived using **HKDF-SHA256** (RFC 5869,
    no salt / zero salt, `info = "re-a2a-v0.1:session:" + sessionId`, `L = 32`).
  - Each envelope / entry signature is `hmac_sha256(sessionKey, JCS(envelope))`
    formatted as lowercase hex.
- **Instance verdict signing (`CI#929`, `[V-A4]`):**
  - When voting or returning a governed verdict, each engine instance signs
    `JCS({ "voteId", "instanceUuid", "corpusDigest", "contextDigest", "verdict", "chainHash" })`
    with its instance signing key via HMAC-SHA256.
  - The signature is carried in `policy_data.signature` and the K-line header.
  - An unverifiable signature or split verdict resolves to `DENY` plus a
    parity incident (`[V-A4]`).
- **Provenance** is the `dispatch` profile, linking back to the CES match and
  K-line reference (`klineRef`), plus, for a commit, the response's `echo`.
- **Comparable chains:** chains from different engines for identical masked
  inputs must be byte-identical after § 6.6 masking `[V-A3]`.

## 9. Engine-facing surface (K2, a SURFACE_SPEC revision)

These are proposals for the SURFACE_SPEC "Integrations" revision. Every
route is served by every PE, and compared 3-of-3.

| Method | Path | Purpose |
|---|---|---|
| GET | `/.well-known/agent-card.json` | the instance's Agent Card (§ 5.1) |
| POST | `/a2a` | the A2A JSON-RPC endpoint (ingress, § 5) |
| GET | `/api/integrations/a2a/status` | `re-a2a`, A2A and ACS versions, participation state, the directory's agents, open sessions |
| GET | `/api/integrations/a2a/asks` | dispatches held by `ask` (C6), for Manager |
| POST | `/api/integrations/a2a/asks/:id` | an operator's `approve` or `deny` |
| GET, PATCH | `/api/dispatch/ledger`, `/api/dispatch/records/:id` | unchanged |

**Frozen `RE_A2A_*` environment configuration** (replacing `ACP_*` and `OPENCLAW_GATEWAY_URL` at milestone completion):

| Variable | Default / format | Purpose |
|---|---|---|
| `RE_A2A_ENABLED` | `false` | Enables the in-process K4–K9 A2A framework on the PE |
| `RE_A2A_POLICY_PATH` | `config/a2a-policy.json` | K7 decision table JSON document |
| `RE_A2A_SIGNING_KEY_FILE` | `${RE_SECRETS_DIR}/<repo>/a2a-signing.key` | Per-instance HMAC/HKDF root key (never `ACP_SESSION_KEY`) |
| `RE_A2A_DIRECTORY_PATH` | `config/integrations.json` | Agent Directory binding source |
| `RE_A2A_DEFAULT_TIMEOUT_MS` | `10000` | Fail-closed decision / A2A request timeout (ms) |
| `RE_A2A_DEFER_MAX_MS` | `86400000` | Upper bound for `defer` continuation TTL (ms) |
| `RE_A2A_REPLAY_SKEW_MS` | `30000` | Allowed clock skew window for `timestampMs` replay gate |

**Deprecated incrementally over `release-v0.0.3`** (owner, 2026-11-23, Q4): each
deprecation proceeds step by step while PEs migrate, and completes at release:
- `/api/integrations/acp/status` and `/api/integrations/acp/dispatch`;
- `/api/integrations/completions` as an external route (replaced by in-process ingress);
- `ACP_*` and `OPENCLAW_GATEWAY_URL` variables, replaced by the `RE_A2A_*` table above.

**Participation states** apply unchanged: `not-configured`, `not-active`,
`unsupported`, `unavailable`. A PE whose framework isn't built answers the
routes above with `unsupported`, never a success-shaped stub.

## 10. Identity and transport

- **The boundary is TLS 1.3** under `config/transport-profile.json`:
  - mTLS between RealityEngine entities (an engine's runner to an engine's
    ingress, or to a compatible service like localLangChainStack);
  - TLS-only toward external parties (the transport audience rule), with the
    card's declared scheme.
- **Certificates** are per instance, from the suite PKI.
- **AAuth request signing (`docs/AAUTH_PROFILE.md` § 5.1–§ 5.4):** outbound A2A
  `SendMessage` requests are signed with RFC 9421 + RFC 9530 `Content-Digest` +
  `Signature-Key` (`jwt`, carrying each engine instance's `aa-agent+jwt`) via
  the egress relay (`AAUTH-16`), and inbound A2A requests are verified fail
  closed at the OpenSSL ingress front (`AAUTH-15`) across all five voting
  engines. Claims stay "conformant to AAuth draft 00 (self-tested)".
- **Cross-instance connections (`docs/AAUTH_PROFILE.md` § 5.4.1, owner, 2026-12-29):**
  the egress relay separates own-instance egress (caller cert matches the
  relay's `urn:uuid:<instance_uuid>`, signed as self with no origin header)
  from cross-instance egress (caller cert matches a different registered
  engine instance's `urn:uuid:<origin_uuid>`). For cross-instance egress, the
  relay attaches `AAuth-Origin-Instance: urn:uuid:<origin_uuid>` covered by
  RFC 9421 `Signature-Input`, passes the `re-a2a-v0.1` frame body
  byte-identical under `Content-Digest`, refuses unregistered/non-instance
  callers (`403`), and never re-signs a request that already carries a signed
  `AAuth-Origin-Instance` header. At ingress, any unsigned or uncovered
  `AAuth-Origin-Instance` claim is refused (`401`, never downgraded to
  own-instance); verified origin claims are injected as
  `X-AAuth-Origin-Instance` (after stripping any client-supplied `X-AAuth-*`),
  and the receiving PE attributes the work, frame, and Source to that foreign
  instance ID without overwriting locally owned Sources or frames (per-engine
  PE attribution pending: `RealityEngine_CPP#287`, `RealityEngine_LSP#285`,
  `RealityEngine_Scala#300`, `RealityEngine_Rust#152`, `RealityEngine_GO#101`).
- **A language whose TLS can't meet the profile** uses the suite's recorded
  pattern (Go's OpenSSL front, 2026-11-12). That front terminates TLS at the
  boundary. It is not an internal HTTP hop, and the parts behind it are still
  in-process.
- **Inventory:** every boundary link goes in `config/transport-inventory.json`.

## 11. Conformance and publication (K12)

The kit lives in `conformance/a2a/` in this repository, published with each
`re-a2a` version:

- **`schemas/`:** JSON Schemas for the extension object, the return data part,
  the decision record, the audit entry and the K2 routes.
- **`vectors/`:** each vector is an input (a ledger record, a lifecycle frame, a
  policy table, an agent's reply) with the exact expected outputs:
  - the A2A request in JCS form, after masking;
  - the extension and `echo` bytes;
  - the ledger transitions;
  - the audit chain;
  - the decisions.

  The negative vectors are a stale generation, a changed pin, a wrong
  principal, a replayed request, a bad signature, a token found in the
  extension, a `modify` that touches values, an unauthenticated caller, and an
  unsupported version.
- **`harness/`:**
  - a deterministic test agent (an A2A server that answers by script);
  - a test caller (for ingress);
  - a driver that runs every vector against one PE.

  Any engine, new or existing, runs it against itself.
- **The `acs-a2a` regression stage** drives every PE through the harness. It
  compares 3-of-3 among C++, LSP and Scala, and Rust, Go and the TypeScript PE
  must agree (#842).

### 11.1 Normative vector matrix

Every rule in this specification maps to an executable fixture under
`conformance/a2a/vectors/` and is validated by `conformance/a2a/harness/driver.py`:

| Vector IDs | File (`conformance/a2a/vectors/...`) | Scope |
|---|---|---|
| `V-D1`, `V-D2`, `V-D3` | `golden/V-D1-D2-D3-dispatch-basic.json` | Idempotent `dispatchId` claim, deterministic `messageId`, context scoping (`frame`, `continuation`, `span`, `dispatch`) |
| `V-D4`, `V-X1`, `V-X3`, `V-X7` | `golden/V-X1-X7-frame-continuation.json` | Frame extension copying, Lamport clock only, `context` member & closed-context non-reuse |
| `V-C1`, `V-C2`, `V-C3` | `golden/V-C1-C3-jcs-canonical.json` | RFC 8785 JCS sorting & numbers, pass-through UTF-8 strings, masked cross-engine equality |
| `V-G2`, `V-I4` | `golden/V-G2-policy-evaluation.json` | Deterministic K7 rule table evaluation, `allow`/`deny`/`ask`/`defer`, commit-gate allow |
| `V-G7` | `golden/V-G7-egress-sequence.json` | The § 7.3 pre-send sequence: hooks decided in order, each stop (`deny`/`ask`/`defer`) ends it at that hook, `modify` carries forward, `requestId` per hook. § 7.4: the reply-state mapping and the single `steps/toolCallResult` decision (`<messageId>:result`) |
| `V-G6` | `golden/V-G6-default-policy.json` | The § 7.2 built-in default: its digest, `ask` at the three approval hooks, `default-allow` elsewhere |
| `V-A1`, `V-A3`, `V-A4` | `golden/V-A1-A4-audit-chain-and-verdict-sign.json` | ContextEntry hash chain (`prevHash`/`requestHash`/`chainHash`), masked parity, instance verdict HMAC signature |
| `V-X5` | `negative/V-X5-stale-generation.json` | Stale continuation generation triggers escape path |
| `V-X6` | `negative/V-X6-changed-pin.json` | Document / upstream sha256 or revision mismatch triggers escape path |
| `V-X4` | `negative/V-X4-echo-mismatch.json` | Tampered return `echo` triggers escape path |
| `V-X2` | `negative/V-X2-token-in-extension.json` | Credential leaked in extension/log/audit refused (5 voters enforce `token`/`bearerToken`/`accessToken`/`authorization`; AAuth classes `aauthToken`/`aauthAccess`/`signature-key`/`signature-input`/JWK `d`/JWT receiver enforcement pending: `CPP#286`, `LSP#284`, `Scala#299`, `Rust#151`, `GO#100`) |
| `V-I1`, `V-I2` | `negative/V-I2-unauthenticated-caller.json` | Unauthenticated ingress caller refused before parsing; shared/missing `instanceUuid` on card refused |
| `V-I3` | `negative/V-I3-bad-extension-version.json` | Missing/unknown extension URI or unsupported `A2A-Version` refused |
| `V-G1` | `negative/V-G1-fail-closed.json` | Timeout, error, missing policy, or missing `default` resolves to `deny` / startup refuse |
| `V-G3` | `negative/V-G3-modify-touches-values.json` | `modify` attempting to alter `values`/`sourceMappingId`/extension or run on `steps/memoryStore` denied (`modify_unsupported`) |
| `V-G4` | `negative/V-G4-forbidden-policy-field.json` | Rule reading `triggerConfig`/`severity`/`paging`/`runbook`/`sla`/`slaSeconds` refused at load |
| `V-G5` | `negative/V-G5-replay-and-wrong-principal.json` | Replayed `requestId`/`nonce`, skewed `timestampMs`, or unauthorized `resumableBy` principal refused |
| `V-A2` | `negative/V-A2-bad-signature.json` | Invalid HMAC signature or reuse of `ACP_SESSION_KEY` refused |

**An engine is aligned** when it passes every vector of `re-a2a-v0.1` (`V-D*`,
`V-I*`, `V-X*`, `V-C*`, `V-G*`, `V-A*`). A compatible service (such as
`localLangChainStack`) is aligned when it passes the service subset: declaring
the extension, echoing it byte-exact, and never minting or rewriting its members.

**Versioning:**
- A change to a `must`, the extension's shape, or a vector bumps `re-a2a`'s
  minor version.
- An engine names the version it implements, and the kit refuses a mismatch.
- A new A2A or ACS version changes this document first, then the
  implementations, under the same gate.

## 12. Per-engine resolution documents (A10)

Each engine repository holds `docs/A2A_FRAMEWORK.md`, beginning:

> Authority: RealityEngine_CI `docs/A2A_FRAMEWORK_SPEC.md`, version
> `re-a2a-vX.Y`. Where this document and the specification differ, the
> specification wins, and the difference is a defect here.

It records, rule by rule (§ and vector id):
- how the engine realises each in-process interface of § 3 in its language;
- the A2A SDK it uses, if any, and how the SDK is kept inside the framework
  module;
- any deviation, with its reason and the owner's ruling.

A resolution may decide how a rule is realised. It may never change what is
observable at the boundary. The repository's `CLAUDE.md` and `AGENTS.md`
point to both documents.

## 13. Owner rulings and open questions

Rulings of 2026-11-23 (PR #848):

- **Q2, context:** all three lifetimes are needed, plus the context-free
  dispatch. The lifecycle of the context is a primary configuration knob and a
  temporal information contour (§ 4.5).
- **Q3, park:** `parked` is a new ledger status, as is `unparked` (§ 4.3;
  "unpark" confirmed by the owner).
- **Q4, deprecation:** each deprecation proceeds incrementally over the
  milestone, and completes when the milestone is achieved (§ 9).
- **Q5, who dispatches:** the step's engine PE. Manager's TypeScript framework
  is involved only in Manager workflows (§ 4.1).
- **Q6, policy:** a chapter here (§ 7.1).

- **Q1, the extension's identifier:** a URL to the published specification,
  pinned to its version tag (§ 6.1):
  `https://github.com/jateeter/RealityEngine_CI/blob/re-a2a-v0.1/docs/A2A_FRAMEWORK_SPEC.md`.

No questions are open.
