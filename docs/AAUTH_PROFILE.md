# Reality Engine AAuth Profile (v0.0.4)

Status: draft for owner approval; authoritative once approved at the design freeze (`2027-01-08`).
Tracking issue: [RealityEngine_CI#1116](https://github.com/jateeter/RealityEngine_CI/issues/1116) (`AAUTH-02`).
Epic: [RealityEngine_CI#1115](https://github.com/jateeter/RealityEngine_CI/issues/1115) (`AAUTH-01`).
Gap-closure roadmap: [AAUTH_ROADMAP.md](AAUTH_ROADMAP.md).

> **Conformance claim boundary:** Until OpenID Certification role suites for AAuth exist
> (`AAUTH-38` / [RealityEngine_CI#1132](https://github.com/jateeter/RealityEngine_CI/issues/1132)),
> the only permitted conformance claim for `release-v0.0.4` is **"conformant to AAuth draft 00 (self-tested)"**,
> never "AAuth certified".

---

## 1. Normative Specification Pins

All `release-v0.0.4` AAuth implementations across the suite MUST target the pinned drafts and RFCs below.
Re-pinning to the OpenID AAuth Implementer's Draft (Q2 2027) is tracked separately in `AAUTH-23`
([RealityEngine_CI#1126](https://github.com/jateeter/RealityEngine_CI/issues/1126)) for `release-v0.0.5`.

| Specification | Pinned Version | Authority / URL | Role in Reality Engine v0.0.4 |
|---|---|---|---|
| **AAuth Protocol 1.0** | **draft 00** | https://openid.net/specs/aauth-protocol-1_0.html | Agent Provider discovery, `aa-agent+jwt`, sub-agents, resource-managed access, deferred `202` responses, mission digest preview |
| **OpenID Signature Keys 1.0** | **draft 00** | https://openid.net/specs/openid-signature-keys-1_0.html | `Signature-Key` (`scheme=jwt`), `Signature-Error`, `Accept-Signature-Scheme`, `Accept-Signature-Alg` |
| **RFC 9421** | Published RFC | https://www.rfc-editor.org/rfc/rfc9421 | HTTP Message Signatures (`Signature-Input`, `Signature`, covered components, `created`, `nonce`, `alg`) |
| **RFC 9530** | Published RFC | https://www.rfc-editor.org/rfc/rfc9530 | `Content-Digest` (`sha-256`) for body integrity on signed requests |
| **RFC 8941** | Published RFC | https://www.rfc-editor.org/rfc/rfc8941 | Structured Field Values parsing/serialization for HTTP signature and AAuth headers |
| **RFC 7638** | Published RFC | https://www.rfc-editor.org/rfc/rfc7638 | SHA-256 JWK Thumbprint (`kid` derivation over `{"crv","kty","x"}`) |
| **RFC 7800** | Published RFC | https://www.rfc-editor.org/rfc/rfc7800 | Proof-of-possession confirmation claim (`cnf.jwk`) inside `aa-agent+jwt` |
| **RFC 9864** | Published RFC | https://www.rfc-editor.org/rfc/rfc9864 | Fully-specified JOSE algorithm identifier `Ed25519` (forbidding polymorphic `EdDSA`) |

---

## 2. Locked Owner Decisions (D1–D5, 2026-12-28)

Recorded on [RealityEngine_CI#1116](https://github.com/jateeter/RealityEngine_CI/issues/1116) and
[RealityEngine_CI#1212](https://github.com/jateeter/RealityEngine_CI/issues/1212). Every downstream PR in
Phases A–D MUST conform to these five rulings:

1. **D1 — Agent Provider hosting:** The Agent Provider lives inside `localAssetStorageStack`'s lifecycle
   service (`localAssetStorageStack/lifecycle/src/`), which already holds Ed25519 signing custody and
   enrolls peers over lane mTLS. No new repository is created. (`AAUTH-06` / `localAssetStorageStack#65`)
2. **D2 — Provider domain and public interop isolation:**
   - Local and release installs use a local, non-public provider domain (`RE_AAUTH_PROVIDER_DOMAIN`,
     default `agents.realityengine.local`) for agent identifiers `aauth:<local>@<domain>`.
   - A separate **public interop domain** serves **only** static provider metadata
     (`/.well-known/aauth-agent.json`) and a static test JWKS containing test agent keys for
     `whoami.aauth.dev` (`AAUTH-07`, `AAUTH-21`) and the independent-library verification run.
   - **Hard security invariant:** No install private key or install JWKS is ever exposed on the public
     interop domain.
3. **D3 — Agent key custody:** One Ed25519 keypair per agent instance (not per dispatch). Key rotation
   handling is specified in §4.1. At an engine's egress relay, callers are separated into own-instance
   egress (signed as self) and cross-instance egress from a registered foreign engine instance (signed
   with a signature-covered `AAuth-Origin-Instance` header; §5.4.1). Unregistered or non-instance callers
   are refused (`403`).
4. **D4 — Identity, mission, and sub-agent model:**
   - One AAuth identity (`sub: aauth:<local>@<domain>`) per agent instance.
   - `dispatchId` is the local mission identifier (`AAUTH-19`).
   - Each clone is a **one-level sub-agent** (`parent_agent` set to the parent's `sub`) with its own
     **distinct** Ed25519 keypair (`AAUTH-08` / `localAssetStorageStack#67`).
5. **D5 — Bearer capability retirement and removal:**
   - During Phase C migration, the legacy D8 Bearer step capability (`Authorization: Bearer <JWT>`) may
     remain behind an explicit opt-in compatibility flag that is **off by default** (`AAUTH-12`).
   - All certification runs execute with the flag off.
   - Before `release-v0.0.4` is cut, [RealityEngine_CI#1212](https://github.com/jateeter/RealityEngine_CI/issues/1212)
     removes the Bearer agent code path, flag, transport rows, and BOM entries completely across
     `localAssetStorageStack`, `localAIStack`, `localLangChainStack`, and `RealityEngine_CI`, enforced
     by a CI grep gate and `check-transport-inventory.py --require-compliant`.

### 2.1 Profile Choices

The owner settled the signature window and the `nonce`/`alg` requirement on 2026-12-29
(the CI#1225 draft-00 findings). Both are runtime settings (§5.5), not constants. The two
remaining parameters are still proposed defaults for confirmation before `2027-01-08`.

- **Signature window (`created`):** `±60 s` by default, the draft's value, on RFC 9421
  `Signature-Input` `created` timestamps. It is set at runtime from the Manager configuration panel
  (§5.5), and each resource publishes its current value as `signature_window` (§5.2). It is separate
  from the ACS Guardian replay window, which is unchanged.
- **Nonce deduplication window:** a seen `(agent, nonce)` entry is retained for at least
  `2 × signature window` (`120 s` by default). It moves with the window.
- **`nonce` and `alg` in `Signature-Input`:** the suite's own signers always send both (§5.1).
  Whether a verifier requires them of other signers is a runtime setting (§5.5). By default it does
  not, because draft 00's valid requests carry only `created`. A `nonce` that is present is always
  deduplicated, and an `alg` that is present must be `"ed25519"`.
- **JWKS rotation overlap:** retain a retiring AP public JWK in `/.well-known/aauth-jwks.json` for at
  least the maximum token TTL (`24 h`).
- **Suite JWK `use` member:** emit `"use": "sig"` on every public JWK published by suite services.

---

## 3. Cryptographic & JOSE Hygiene (`AAUTH-04`, `AAUTH-05`, `AAUTH-03`)

Applies identically to `localAssetStorageStack/lifecycle/src/jose.js` + `identity.js` (`AAUTH-04`) and
`localLangChainStack/capability.py` (`AAUTH-05`), and is gated fail-closed by `AAUTH-03`
([RealityEngine_CI#1117](https://github.com/jateeter/RealityEngine_CI/issues/1117)).

### 3.1 Allowed Algorithms
- **JWS / JWT `alg`:** MUST be `"Ed25519"` (fully-specified per RFC 9864). Polymorphic `"EdDSA"` MUST
  be rejected on all AAuth tokens and migrated off in `capabilityIssuer` / `capability.py`.
  - This is a deliberate narrowing of draft 00, which also allows `ES256` agent tokens (owner,
    2026-12-29). An external peer that signs with `ES256` is refused.
  - The `AAUTH-21` conformance report states that refusal as a profile limit, not a defect.
- **RFC 9421 `Signature-Input` `alg`:** MUST be `"ed25519"`.
- **Digest algorithm (`Content-Digest` and `mission_s256`):** SHA-256 (`sha-256` per RFC 9530).

### 3.2 Suite-Published JWK Representation (`AAUTH-04`, `AAUTH-05`)
Every public JWK published by Reality Engine suite components (Agent Provider JWKS, `capabilityIssuer`,
`localLangChainStack` `cnf.jwk`, and the `D2` static interop JWKS) MUST:
- be a JSON object containing **no** private key member (`d` MUST be absent);
- declare `"kty": "OKP"`, `"crv": "Ed25519"`, `"alg": "Ed25519"`, and `"use": "sig"` (proposed in §2.1);
- carry `"x"` as unpadded base64url encoding of exactly **32 raw public-key bytes**;
- carry `"kid"` equal to the RFC 7638 SHA-256 thumbprint of `{"crv":"Ed25519","kty":"OKP","x":"<x>"}`.

### 3.3 Fail-Closed Verifier Rules
Suite verifiers MUST reject (never downgrade or fall back):
1. Missing `alg`, `alg: "none"`, any symmetric `HS*` (`HS256`, `HS384`, `HS512`), or polymorphic `alg: "EdDSA"` on any JWS/JWT header.
2. Any JWK containing private member `d`, invalid `x` length (`≠ 32` bytes), or any `kty`–`crv`–`alg`
   mismatch (e.g., `kty: "EC"` with `crv: "Ed25519"`, `crv: "Ed448"` with `alg: "Ed25519"`, or JWK `alg`
   present and different from `"Ed25519"`).
3. Header `alg` differing from the resolved JWK's `alg` (when present on the JWK).
4. Malformed base64url (non-canonical padding or invalid length) or signature length `≠ 64` bytes.

*Interop scope:* Suite-issued JWKs MUST always carry `alg: "Ed25519"` (and `use: "sig"` per §2.1).
When verifying keys published by external peers (`whoami.aauth.dev` or an independent library in
`AAUTH-21`), acceptance of optional JWK metadata (`alg`, `use`) follows AAuth draft 00 and the
vendored `AAUTH-03` conformance vectors so strict suite-issuance hygiene does not create false
interop rejections.

*Solid-OIDC scope note:* `localAssetStorageStack/lifecycle/src/jose.js` also signs Solid-OIDC DPoP proofs (`ES256`,
`typ: "dpop+jwt"`) toward `assets-css`. Those Solid-OIDC DPoP functions remain scoped strictly to Solid
Pod traffic and MUST NOT be accepted by any AAuth verifier.

---

## 4. Agent Provider, Discovery & Token Issuance (`AAUTH-06`–`09`)

### 4.1 Agent Provider Discovery (`AAUTH-06`)
Hosted by the lifecycle service (`D1`) and mirrored statically (metadata + test JWKS only) on the `D2`
public interop domain:

- **`GET /.well-known/aauth-agent.json`** (JSON, `application/json`):
  ```json
  {
    "issuer": "https://<provider-host>",
    "jwks_uri": "https://<provider-host>/.well-known/aauth-jwks.json",
    "name": "Reality Engine Agent Provider",
    "token_endpoint": "https://<provider-host>/aauth/token",
    "signing_algorithms_supported": ["Ed25519"]
  }
  ```
  - **Member names** (owner, 2026-12-29): the draft's members carry the draft's names: `issuer`,
    `jwks_uri`, and the optional display members (`name`, `description`, `logo_uri`, ...). The
    vendored `aauth-go` metadata vectors (`conformance/aauth/vendor/aauth-go-v0.3.0/metadata.json`)
    are the reference for those names.
  - **Extras:** our own members, `token_endpoint` and `signing_algorithms_supported`, stay as extra
    members. A draft-00 consumer ignores them, and no suite consumer may need them in place of a
    draft member.
  - On the `D2` static public interop domain, `token_endpoint` is omitted.
- **`GET /.well-known/aauth-jwks.json`** (JSON): `{ "keys": [ <public JWKs per §3.2> ] }`.
- **Key rotation:** Rotation publishes the new public JWK alongside the retiring key for at least the
  overlap window in §2.1 (`24 h`, matching maximum token TTL) so in-flight tokens verify cleanly, while
  all newly minted tokens sign with the new `kid`.

### 4.2 Enrollment & Agent Tokens (`AAUTH-07`)
- **Enrollment authentication:** Agents enroll over the suite's mutual TLS lane (`TRANSPORT_SECURITY.md`).
  The Agent Provider verifies the peer's lane client certificate and requires proof-of-possession of the
  agent's submitted `cnf.jwk` before minting a token.
- **Token format (`aa-agent+jwt`):**
  - Protected JWS header:
    ```json
    {
      "alg": "Ed25519",
      "typ": "aa-agent+jwt",
      "kid": "<ap-signing-kid>"
    }
    ```
  - Required JWT claims:
    - `iss`: Agent Provider issuer URL matching `/.well-known/aauth-agent.json` `issuer`.
    - `sub`: Agent identifier `aauth:<local>@<domain>` (`D2`, `D3`/`D4`).
    - `cnf`: `{ "jwk": { <agent public JWK per §3.2> } }` (RFC 7800).
    - `jti`: Unique token identifier (UUIDv4 or UUIDv7).
    - `iat`: Issued-at UNIX epoch seconds (integer).
    - `exp`: Expiration UNIX epoch seconds (integer), MUST satisfy `0 < (exp - iat) <= 86400` (24 hours max).

### 4.3 Sub-Agent Tokens for Clones (`AAUTH-08`)
- When a parent agent instance spawns a clone, the Agent Provider issues a sub-agent `aa-agent+jwt` with:
  - `sub`: Distinct clone agent identifier `aauth:<clone-local>@<domain>`.
  - `parent_agent`: Parent's `sub` (`aauth:<parent-local>@<domain>`).
  - `cnf.jwk`: Clone's own Ed25519 public JWK.
- **Hard fail-closed rules:**
  - **Depth-1 maximum:** If the requesting token already carries `parent_agent`, issuance MUST fail (`403`).
  - **Distinct key required:** If the requested child `cnf.jwk` thumbprint equals the parent's `cnf.jwk`
    thumbprint, issuance MUST fail (`400`/`403`).
  - **Bounded lifetime:** Child `exp` MUST NOT exceed parent `exp` (and never exceeds `24 h`).

### 4.4 Corpus `agentBinding` (`AAUTH-09`)
`RealityEngine_Machines#597` extends `metadata.agentBinding` to carry the AAuth agent identifier
(`aauth:<local>@<domain>`) and resolves its Agent Provider through the agent directory rather than
embedding static credentials or legacy OpenClaw routing fields.

---

## 5. HTTP Request Signing & Resource Verification (`AAUTH-10`–`17`)

### 5.1 Outbound Agent Signing (`AAUTH-10`, `AAUTH-16`)
Every outbound HTTP request from an agent (`localLangChainStack` tool calls in `AAUTH-10`, and engine
egress-relay A2A `SendMessage` calls in `AAUTH-16`) MUST carry an RFC 9421 HTTP Message Signature bound
to the agent's `aa-agent+jwt` via OpenID Signature Keys 1.0 (`jwt` scheme) and RFC 9530 `Content-Digest`
when a body is present.

*Non-normative wire examples:* the header snippets in §5.1–§5.2 and §6.1 are illustrative only. Exact
RFC 8941 structured-field syntax, dictionary member keys, and parameter names are governed by AAuth
Protocol 1.0 draft 00, OpenID Signature Keys 1.0 draft 00, and the vendored `AAUTH-03` (`CI#1117`)
conformance vectors.

1. **`Signature-Key`** (OpenID Signature Keys 1.0, `jwt` scheme; non-normative illustration):
   ```http
   Signature-Key: sig=jwt; jwt="<aa-agent+jwt>"
   ```
2. **`Content-Digest`** (RFC 9530, REQUIRED whenever the request has a non-empty body; non-normative illustration):
   ```http
   Content-Digest: sha-256=:<base64-sha256-of-body>:
   ```
3. **`Signature-Input`** (RFC 9421):
   - Covered components MUST include `"@method"`, `"@authority"`, `"@path"`, `"signature-key"`, plus
     `"@query"` whenever a query string is present and `"content-digest"` whenever a body is present.
   - Parameters every suite signer sends: `created=<unix-int>`, `nonce="<fresh-unique-string>"`, `alg="ed25519"`. Whether a verifier requires `nonce` and `alg` of other signers is the runtime policy (§5.5).
   - Non-normative illustration:
     ```http
     Signature-Input: sig=("@method" "@authority" "@path" "signature-key" "content-digest");created=1798483200;nonce="9f1c...";alg="ed25519"
     ```
4. **`Signature`** (RFC 9421; non-normative illustration):
   ```http
   Signature: sig=:<base64-64-byte-ed25519-signature>:
   ```

### 5.2 Resource Verification & Discovery (`AAUTH-11`, `AAUTH-13`, `AAUTH-14`, `AAUTH-15`)
Applies to every resource surface in `v0.0.4`:
- Lifecycle API (`localAssetStorageStack#68`, `AAUTH-11`)
- RAG & evidence endpoints (`localAIStack#233`, `AAUTH-13`)
- IFRS document-workflow `/tools/execute` (`localLangChainStack#27`, `AAUTH-14`)
- Five-voter engine ingress via the OpenSSL front proxy (`RealityEngine_CI#1118`, `AAUTH-15`)

Verification algorithm (strictly fail-closed):
1. Parse `Signature-Input`, `Signature`, and `Signature-Key` using RFC 8941 Structured Fields.
2. Confirm `Signature-Key` carries `scheme=jwt` with a syntactically valid compact JWS.
3. Confirm `Signature-Input` covers `@method`, `@authority`, `@path`, `signature-key`, `@query` (if
   present), and `content-digest` (if body present). Verify `created` within the signature window
   (§2.1, default `±60 s`). Check `alg="ed25519"` and a fresh `nonce` (deduplicated for `2 × window`)
   when present, and require them only as the runtime policy says (§5.5).
4. If body is present, recompute SHA-256 and confirm exact match against `Content-Digest`.
5. Decode `aa-agent+jwt`: enforce `typ == "aa-agent+jwt"`, `alg == "Ed25519"`, trusted `iss` resolved via
   `/.well-known/aauth-agent.json` + JWKS (cached with refresh on `unknown_key`), valid signature,
   unexpired `exp`, `exp - iat <= 86400`, valid `sub`, and valid `cnf.jwk` (§3.2).
6. Verify the RFC 9421 `Signature` over the reconstructed signature base using `cnf.jwk`.

On verification failure, resources MUST refuse the request with **`401 Unauthorized`** carrying
structured `Signature-Error` and `AAuth-Requirement` headers (wire syntax per draft 00 and `AAUTH-03`
vectors; non-normative examples: `Signature-Error: error=invalid_signature` / `unknown_key` /
`expired_signature` / `missing_signature` and `AAuth-Requirement: requirement=agent-token`).

Each protected resource publishes **`GET /.well-known/aauth-resource.json`**.
- **Draft members:** `issuer` and `signature_window`, the current runtime value in seconds (§5.5),
  under the draft's names. `jwks_uri` and `additional_signature_components` are present where the
  resource has them.
- **Extras:** our `resource`, `signing_algorithms_supported: ["Ed25519"]` and
  `signature_schemes_supported: ["jwt"]` stay as extra members.

In step 3 above, the window and the `nonce`/`alg` requirement are the ones in effect when the request
is verified (§5.5).

### 5.3 Resource-Managed Mode (`AAUTH-12`)
For frame-scoped multi-step lifecycle access (`localAssetStorageStack#69`), the lifecycle resource issues
a key-bound session token via `AAuth-Access` bound to the agent's verified `cnf.jwk`. On subsequent
requests, the agent still signs every HTTP request under RFC 9421 (§5.1) — possession of the token alone
is never sufficient without the Ed25519 private key.

### 5.4 Five-Voter Engine Boundary (`AAUTH-15`, `AAUTH-16`, `AAUTH-17`)
In `v0.0.4`, all five voting engines (`cpp-1`, `lsp-1`, `scala-1`, `rust-1`, `go-1`) achieve AAuth parity
without duplicating cryptographic parsers five times before the Implementer's Draft settles:
- **Ingress (`AAUTH-15` / `CI#1118`):** The OpenSSL front verifies incoming AAuth signatures and forwards
  verified agent identity headers to the engine over the private loopback/lane link.
- **Egress (`AAUTH-16` / `CI#1119`):** The egress relay holds each engine instance's `aa-agent+jwt` and
  Ed25519 keypair and signs outbound A2A `SendMessage` calls.
- **A2A spec update (`AAUTH-17` / `CI#1120`):** [A2A_FRAMEWORK_SPEC.md](A2A_FRAMEWORK_SPEC.md) §4.1 and
  vector `V-X2` replace `Authorization: Bearer <capability>` with AAuth request signatures.
- Native per-engine signing/verification is tracked for `v0.0.5` (`AAUTH-33`–`37`).
- **Five-engine metadata parity** (owner, 2026-12-29): every voter's ingress front serves the same
  `/.well-known/aauth-resource.json` member set under the names in §5.2.
  - The front is one shared component, so the members agree by construction.
  - The `AAUTH-15` stage still reads the document from all five fronts and compares it 5-of-5.
    `signature_window` goes through `scripts/lib/numeric_agreement.py`; the member sets must be equal.
  - A voter that does not answer is a failure, never agreement.

#### 5.4.1 Cross-Instance Egress and Foreign-Instance Attribution (owner, 2026-12-29)

Engine instances dispatch agentic work to each other and pass `re-a2a-v0.1` frames along. The
egress relay (`scripts/lib/tls_front.py --aauth-egress`) and ingress verifying front
(`--aauth-verify`) distinguish **two connection classes** using the loopback mTLS client
certificate's `URI` SAN (`urn:uuid:<instance_uuid>`):

1. **Own-instance egress:** the caller certificate carries the relay's own instance URN
   (`--aauth-caller-urn` / `RE_AAUTH_CALLER_URN`). The relay signs as self and emits no
   `AAuth-Origin-Instance` header.
2. **Cross-instance egress:** the caller certificate carries a different `urn:uuid:<origin_uuid>`
   listed in the instance registry (`--aauth-instance-registry-file` / `--aauth-allowed-peer-urn` /
   `RE_AAUTH_ALLOWED_PEER_URNS`):
   - **Signed origin header:** the relay attaches `AAuth-Origin-Instance: urn:uuid:<origin_uuid>`
     (derived solely from the verified peer certificate, never from caller headers) and covers
     `"aauth-origin-instance"` in RFC 9421 `Signature-Input`.
   - **Byte-identical frame pass-through:** the `re-a2a-v0.1` frame body (frame/continuation IDs,
     generation, envelope) is forwarded byte-identical and covered by `Content-Digest` (`sha-256`).
     The relay never rewrites frame instance UUIDs or continuations.
   - **Allowed callers:** only lane-CA certificates whose `urn:uuid:<uuid>` is this instance or a
     registered foreign engine instance are accepted; unregistered instances and non-instance
     callers (such as the harness or Manager without an instance URN) are refused with `403`.
   - **Chain depth (no re-signing):** a relay never re-signs a request that already carries a signed
     `AAuth-Origin-Instance` header; the original `AAuth-Origin-Instance` and signature headers are
     preserved intact. Because the inbound RFC 9421 signature covers `@authority` and `@path`,
     untouched pass-through applies to **same-target** forwarding only; ordinary onward A→B→C
     dispatch constructs a new request signed by B's relay and attributed to B at C. An unsigned
     pre-existing `AAuth-Origin-Instance` header is refused (`403`).
3. **Ingress verification and foreign-origin attribution (`--aauth-verify`):**
   - Any inbound request carrying `AAuth-Origin-Instance` MUST have `"aauth-origin-instance"`
     covered in `Signature-Input` and carry a valid `urn:uuid:<uuid>`; an unsigned or uncovered
     origin claim is refused with `401` and never downgraded to own-instance.
   - All client-supplied `X-AAuth-*` headers (including spoofed `X-AAuth-Origin-Instance`) are
     stripped at both egress and ingress. After verification succeeds, the ingress front injects
     `X-AAuth-Origin-Instance: urn:uuid:<origin_uuid>` alongside `X-AAuth-Verified` and
     `X-AAuth-Agent-*`.
   - The receiving PE attributes the dispatched work, frame, and any resulting Source to the
     **foreign instance ID** (`X-AAuth-Origin-Instance`), registering it as foreign-origin and
     never merging it into or overwriting a locally owned Source or frame.
   - *Implementation status:* relay and ingress front enforcement land in `RealityEngine_CI#1119`;
     per-engine PE foreign-origin Source/frame attribution is **pending** (`RealityEngine_CPP#287`,
     `RealityEngine_LSP#285`, `RealityEngine_Scala#300`, `RealityEngine_Rust#152`,
     `RealityEngine_GO#101`).

### 5.5 Runtime Verification Policy (owner, 2026-12-29)
The signature window and the `nonce`/`alg` requirement are one runtime policy:

```json
{ "signatureWindowSeconds": 60, "requireNonce": false, "requireAlg": false }
```

- **Where it is set:** the Manager configuration panel (Settings → AAuth verification). The Manager
  backend serves it at `GET`/`PUT /api/aauth/verification-policy` and pushes each change to every
  suite verifier.
  - **Verifiers:** the lifecycle, localAIStack, localLangChainStack, and the five voters' ingress
    fronts. Each takes the policy at `PUT /aauth/verification-policy`, over the lane's mTLS, with its
    operator role.
  - **Status:** the panel shows each verifier's acknowledgement. A verifier that does not acknowledge
    is shown as stale, never as applied.
- **When it applies:** without a restart. Each verifier reads the policy in effect at verification
  time, and its `aauth-resource.json` reports the same `signature_window`.
- **Boot value:** `RE_AAUTH_SIGNATURE_WINDOW_SECONDS`, `RE_AAUTH_REQUIRE_NONCE` and
  `RE_AAUTH_REQUIRE_ALG` give each verifier its value before the first push. The default is the JSON
  above.
- **Bounds:**
  - `signatureWindowSeconds` is an integer in `[1, 3600]`. A value outside it is refused with 400,
    and the policy in effect stays.
  - Setting `requireNonce` or `requireAlg` to `true` refuses every peer that omits that parameter,
    draft-00 conforming peers included. Certification runs with the defaults.
- **Signers are unaffected.** The suite's own signers always send `nonce` and `alg` (§2.1).

---

## 6. Deferred Responses & Mission Preview (`AAUTH-18`, `AAUTH-19`)

### 6.1 Deferred `202` Responses for ACS `ask` (`AAUTH-18`)
Building directly on the lifecycle-hosted ACS `ask` review loop (`RealityEngine_CI#1187` / PR `#1193`,
`localAssetStorageStack#77`, `RealityEngine_Manager#473`):
- When an agent action triggers an ACS Guardian `ask` disposition, the resource responds with
  **`202 Accepted`** carrying:
  - an `AAuth-Requirement` header indicating pending approval / interaction and polling location (exact
    structured-field parameters governed by draft 00 and `AAUTH-03`; non-normative illustration:
    `AAuth-Requirement: requirement=interaction`),
  - the persisted `ask_id` reference bound to the request hash (never exposing raw secrets or PHI).
- The agent polls the deferred status endpoint (using signed AAuth requests) until a distinct Solid-OIDC
  WebID reviewer (`GOV07`) approves or denies the ask, then retries with the bound approval receipt.

### 6.2 Local Mission Preview & Audit Export (`AAUTH-19`)
- Maps each `dispatchId` + assetID frame deterministically to a canonical mission JSON document and its
  digest `mission_s256 = base64url(SHA-256(JCS(mission)))`.
- `AAUTH-19` ([RealityEngine_CI#1122](https://github.com/jateeter/RealityEngine_CI/issues/1122)) defines
  the audit-export emitter (alongside the dispatch / lifecycle audit chain) and the deterministic export
  fields compared across engine runs. Person-Server mission approval and Supervision binding wait for
  `v0.0.5` (`AAUTH-27`, `AAUTH-28`).

---

## 7. Conformance Gate, Transport Inventory & Interop (`AAUTH-03`, `AAUTH-20`–`22`)

- **CI Conformance Gate (`AAUTH-03` / `CI#1117`):** Vendors the community `aauth-conformance` vector set
  plus a fail-closed negative suite testing: `alg: "none"`, `HS256`, `EdDSA`, missing `alg`, `kty–crv`
  mismatch, private `d` in JWK, uncovered `signature-key`, tampered `Content-Digest`, expired `created`,
  replayed `nonce`/`jti`, depth-2 sub-agent, and parent/child key reuse.
- **Transport Security & BOM (`AAUTH-20` / `CI#1123` + `CI#1212`):** Updates
  [TRANSPORT_SECURITY.md](TRANSPORT_SECURITY.md), `config/transport-inventory.json`, and
  [TRANSPORT_BOM.md](TRANSPORT_BOM.md) to retire every Bearer agent row and record AAuth request-signature
  controls.
- **External Interop (`AAUTH-21` / `CI#1124`):** Verifies tokens minted against the `D2` static public
  interop domain at `whoami.aauth.dev` and runs an independent-library verification pass, publishing the
  self-tested conformance report with `release-v0.0.4`.
- **Upstream Feedback (`AAUTH-22` / `CI#1125`):** Compiles draft-00 implementation findings for
  `openid/aauth-protocol`; every upstream post requires explicit owner approval before submission.

---

## 8. Explicit `v0.0.4` vs. `v0.0.5` Boundary

| Capability | `v0.0.4` (this profile) | `v0.0.5` (WG-gated / capacity) |
|---|---|---|
| JOSE hygiene (`Ed25519`, strict JWK) | In scope (`AAUTH-04`, `05`) | — |
| Agent Provider, `aa-agent+jwt`, 1-level sub-agents | In scope (`AAUTH-06`–`09`) | Parent-mediated auth (`AAUTH-30`), revocation (`AAUTH-31`) |
| RFC 9421 + `Signature-Key` (`jwt`) signing & resource roles | In scope (`AAUTH-10`–`14`) | — |
| Five voting engines | OpenSSL front + egress relay (`AAUTH-15`–`17`) | Native per-engine crypto (`AAUTH-33`–`37`) |
| Deferred `202` for ACS `ask` | In scope (`AAUTH-18`) | — |
| Runtime verification policy (window, `nonce`/`alg`) | In scope (§5.5; Manager panel) | — |
| Missions & audit | Local preview + `mission_s256` (`AAUTH-19`) | PS missions + Supervision (`AAUTH-27`, `28`) |
| Bearer agent capability | Removed before cut (`CI#1212`) | None |
| Person Server, 3-party consent, 4-party PS–AS federation | Out of scope | `AAUTH-24`–`26`, `29` |
| Extensions (Events, Budgets, R3) | Out of scope | `AAUTH-32` |
| Conformance & Certification | Self-tested draft-00 report (`AAUTH-03`, `21`, `22`) | Implementer's Draft (`AAUTH-23`), OpenID Certification (`AAUTH-38`) |
