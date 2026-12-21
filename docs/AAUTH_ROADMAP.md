# AAuth Gap-Closure Roadmap (v0.0.4 and v0.0.5)

Status: plan of record, 2026-12-21. Tracking epic: [RealityEngine_CI#1115](https://github.com/jateeter/RealityEngine_CI/issues/1115). Every issue carries the `aauth` label and its AAUTH number.

Scope: close the gaps between the Reality Engine suite and AAuth Protocol 1.0, draft 00 (OpenID AAuth working group). Until OpenID Certification for AAuth exists, the claim for v0.0.4 is "conformant to AAuth draft 00 (self-tested)", never "AAuth certified".

**38 issues, filed 2026-12-21: 22 in release-v0.0.4 (due 2027-02-01) and 16 in release-v0.0.5.** v0.0.4 holds everything AAuth draft 00 already settles. v0.0.5 holds what waits on the working group: the Implementer's Draft (Q2 2027), Supervision, federation, the extensions and the certification suites. The v0.0.5 date stays provisional until the 2027-01-11 review.

*Correction to the earlier roadmap:* OpenClaw sunsets in v0.0.3, so agent-side signing goes in **localLangChainStack**, which already shares the Ed25519 capability code with the lifecycle service.

## How each gap closes

| Gap | v0.0.4 issues | v0.0.5 issues | Closed by |
|---|---|---|---|
| Agent identifier and agent provider | [06](https://github.com/jateeter/localAssetStorageStack/issues/65), [07](https://github.com/jateeter/localAssetStorageStack/issues/66), [09](https://github.com/jateeter/RealityEngine_Machines/issues/597), [16](https://github.com/jateeter/RealityEngine_CI/issues/1119) | — | v0.0.4 |
| Agent token bound to the key (`cnf`) | [07](https://github.com/jateeter/localAssetStorageStack/issues/66) | — | v0.0.4 |
| RFC 9421 signing on every request | [10](https://github.com/jateeter/localLangChainStack/issues/26), [11](https://github.com/jateeter/localAssetStorageStack/issues/68), [15](https://github.com/jateeter/RealityEngine_CI/issues/1118), [16](https://github.com/jateeter/RealityEngine_CI/issues/1119) | [33](https://github.com/jateeter/RealityEngine_GO/issues/89), [34](https://github.com/jateeter/RealityEngine_Rust/issues/138), [35](https://github.com/jateeter/RealityEngine_Scala/issues/289), [36](https://github.com/jateeter/RealityEngine_CPP/issues/275), [37](https://github.com/jateeter/RealityEngine_LSP/issues/272) (native in each engine) | v0.0.4 at the front; v0.0.5 native |
| No bearer credentials | [12](https://github.com/jateeter/localAssetStorageStack/issues/69), [13](https://github.com/jateeter/localAIStack/issues/233), [14](https://github.com/jateeter/localLangChainStack/issues/27), [17](https://github.com/jateeter/RealityEngine_CI/issues/1120), [20](https://github.com/jateeter/RealityEngine_CI/issues/1123) | — | v0.0.4 (bearer fallback only if D5 keeps it) |
| Algorithms (`Ed25519`, `alg` required) | [04](https://github.com/jateeter/localAssetStorageStack/issues/64), [05](https://github.com/jateeter/localLangChainStack/issues/25) | — | v0.0.4 |
| Discovery metadata | [06](https://github.com/jateeter/localAssetStorageStack/issues/65), [11](https://github.com/jateeter/localAssetStorageStack/issues/68) | [24](https://github.com/jateeter/localAssetStorageStack/issues/70) (person server metadata) | Partly v0.0.4; finished v0.0.5 |
| Person server, consent, three-party mode | — | [24](https://github.com/jateeter/localAssetStorageStack/issues/70), [25](https://github.com/jateeter/RealityEngine_Manager/issues/466), [26](https://github.com/jateeter/localAssetStorageStack/issues/71) | v0.0.5 (waits on the Implementer's Draft) |
| Missions and audit | [19](https://github.com/jateeter/RealityEngine_CI/issues/1122) (preview, local) | [27](https://github.com/jateeter/RealityEngine_CI/issues/1127), [28](https://github.com/jateeter/RealityEngine_CI/issues/1128) | v0.0.5 (waits on Supervision) |
| Sub-agents | [08](https://github.com/jateeter/localAssetStorageStack/issues/67) (tokens) | [30](https://github.com/jateeter/RealityEngine_CI/issues/1130) (parent-mediated authorization) | v0.0.5 |
| Deferred responses | [18](https://github.com/jateeter/RealityEngine_CI/issues/1121) | — | v0.0.4 |
| Revocation | — | [31](https://github.com/jateeter/localAssetStorageStack/issues/72) | v0.0.5 |
| Four-party federation | — | [29](https://github.com/jateeter/RealityEngine_CI/issues/1129) | v0.0.5 |
| Budgets, R3, Events | — | [32](https://github.com/jateeter/RealityEngine_CI/issues/1131) | v0.0.5, per working-group status |
| Conformance and certification | [03](https://github.com/jateeter/RealityEngine_CI/issues/1117), [21](https://github.com/jateeter/RealityEngine_CI/issues/1124), [22](https://github.com/jateeter/RealityEngine_CI/issues/1125) | [23](https://github.com/jateeter/RealityEngine_CI/issues/1126), [38](https://github.com/jateeter/RealityEngine_CI/issues/1132) | Self-tested in v0.0.4; OpenID Certification once suites exist (may be v0.0.6) |

## v0.0.4 phases (on the existing gates)

| Phase | Window | Issues | Exit |
|---|---|---|---|
| **A: Profile and hygiene** | 2026-12-21 to 2027-01-08 | [01](https://github.com/jateeter/RealityEngine_CI/issues/1115), [02](https://github.com/jateeter/RealityEngine_CI/issues/1116), [03](https://github.com/jateeter/RealityEngine_CI/issues/1117), [04](https://github.com/jateeter/localAssetStorageStack/issues/64), [05](https://github.com/jateeter/localLangChainStack/issues/25) | Design freeze 2027-01-08: D1–D5 decided, profile merged, CI gate live |
| **B: Identity** | 2027-01-08 to 2027-01-15 | [06](https://github.com/jateeter/localAssetStorageStack/issues/65), [07](https://github.com/jateeter/localAssetStorageStack/issues/66), [08](https://github.com/jateeter/localAssetStorageStack/issues/67), [09](https://github.com/jateeter/RealityEngine_Machines/issues/597) | Agent tokens verify at whoami.aauth.dev |
| **Midpoint review** | 2027-01-11 | — | Go or no-go on 15–19; move any to v0.0.5 |
| **C: Wire** | 2027-01-11 to 2027-01-25 | [10](https://github.com/jateeter/localLangChainStack/issues/26), [11](https://github.com/jateeter/localAssetStorageStack/issues/68), [12](https://github.com/jateeter/localAssetStorageStack/issues/69), [13](https://github.com/jateeter/localAIStack/issues/233), [14](https://github.com/jateeter/localLangChainStack/issues/27), [15](https://github.com/jateeter/RealityEngine_CI/issues/1118), [16](https://github.com/jateeter/RealityEngine_CI/issues/1119), [17](https://github.com/jateeter/RealityEngine_CI/issues/1120), [18](https://github.com/jateeter/RealityEngine_CI/issues/1121), [19](https://github.com/jateeter/RealityEngine_CI/issues/1122), [20](https://github.com/jateeter/RealityEngine_CI/issues/1123) | Feature freeze 2027-01-25: no bearer agent path (per D5) |
| **D: Prove** | 2027-01-25 to 2027-02-01 | [21](https://github.com/jateeter/RealityEngine_CI/issues/1124), [22](https://github.com/jateeter/RealityEngine_CI/issues/1125) | Conformance report ships with v0.0.4 |

## v0.0.5 phase E (triggered by the working group)

| Trigger | Starts |
|---|---|
| Implementer's Draft published (Q2 2027) | [23](https://github.com/jateeter/RealityEngine_CI/issues/1126), then [24](https://github.com/jateeter/localAssetStorageStack/issues/70), [25](https://github.com/jateeter/RealityEngine_Manager/issues/466), [26](https://github.com/jateeter/localAssetStorageStack/issues/71), [30](https://github.com/jateeter/RealityEngine_CI/issues/1130), [31](https://github.com/jateeter/localAssetStorageStack/issues/72) |
| Supervision 1.0 submitted | [27](https://github.com/jateeter/RealityEngine_CI/issues/1127), [28](https://github.com/jateeter/RealityEngine_CI/issues/1128) |
| Federation text stable | [29](https://github.com/jateeter/RealityEngine_CI/issues/1129) |
| Each extension matures | [32](https://github.com/jateeter/RealityEngine_CI/issues/1131) |
| Role conformance suites published | [38](https://github.com/jateeter/RealityEngine_CI/issues/1132) |
| Capacity only (no working-group dependency) | [33](https://github.com/jateeter/RealityEngine_GO/issues/89), [34](https://github.com/jateeter/RealityEngine_Rust/issues/138), [35](https://github.com/jateeter/RealityEngine_Scala/issues/289), [36](https://github.com/jateeter/RealityEngine_CPP/issues/275), [37](https://github.com/jateeter/RealityEngine_LSP/issues/272) |

## Decisions due 2027-01-08 (AAUTH-02)
- **D1:** Agent Provider in the lifecycle service, or a new repo
- **D2:** The provider domain for `aauth:local@domain`, and whether it's public for interop
- **D3:** Agent key custody in localLangChainStack: one key per agent instance, or per dispatch
- **D4:** One identity per agent instance, with dispatchId as the mission and clones as sub-agents
- **D5:** Whether the bearer fallback survives feature freeze

## Issues for release-v0.0.4 (due 2027-02-01)

| # | Issue | Repo | Title | Closes gap | Depends on | Done when |
|---|---|---|---|---|---|---|
| 01 | [RealityEngine_CI#1115](https://github.com/jateeter/RealityEngine_CI/issues/1115) | CI | Epic: close the AAuth gaps (v0.0.4 / v0.0.5) | All | — | Every child issue linked; status table kept current |
| 02 | [RealityEngine_CI#1116](https://github.com/jateeter/RealityEngine_CI/issues/1116) | CI | Profile: pin draft 00 + Signature Keys 1.0; decide D1–D5; docs/AAUTH_PROFILE.md | All | [01](https://github.com/jateeter/RealityEngine_CI/issues/1115) | Merged by 2027-01-08 (design freeze) |
| 03 | [RealityEngine_CI#1117](https://github.com/jateeter/RealityEngine_CI/issues/1117) | CI | Conformance vectors and CI gate; vendor the community aauth-conformance suite | Certification | [02](https://github.com/jateeter/RealityEngine_CI/issues/1116) | Negative set runs in CI and fails closed |
| 04 | [localAssetStorageStack#64](https://github.com/jateeter/localAssetStorageStack/issues/64) | localAssetStorageStack | JOSE hygiene in capabilityIssuer: Ed25519 alg (not EdDSA), alg on every JWK, reject none/HS*/kty–crv mismatch | Algorithms | [02](https://github.com/jateeter/RealityEngine_CI/issues/1116) | AAUTH-03 alg vectors pass |
| 05 | [localLangChainStack#25](https://github.com/jateeter/localLangChainStack/issues/25) | localLangChainStack | JOSE hygiene in capability.py to match AAUTH-04 | Algorithms | [04](https://github.com/jateeter/localAssetStorageStack/issues/64) | Cross-verification tests pass both ways |
| 06 | [localAssetStorageStack#65](https://github.com/jateeter/localAssetStorageStack/issues/65) | localAssetStorageStack | Agent Provider: /.well-known/aauth-agent.json, JWKS, key rotation (or new repo per D1) | Identity, Discovery | [02](https://github.com/jateeter/RealityEngine_CI/issues/1116) | Metadata and JWKS fetchable over the lane |
| 07 | [localAssetStorageStack#66](https://github.com/jateeter/localAssetStorageStack/issues/66) | localAssetStorageStack | Agent token issuance: aa-agent+jwt (sub aauth:local@domain, cnf.jwk, jti, 24 h max); enrollment via lane mTLS cert | Identity, Agent token | [06](https://github.com/jateeter/localAssetStorageStack/issues/65) | Tokens verify at whoami.aauth.dev |
| 08 | [localAssetStorageStack#67](https://github.com/jateeter/localAssetStorageStack/issues/67) | localAssetStorageStack | Sub-agent tokens for clones: parent_agent, one level, distinct key | Sub-agents | [07](https://github.com/jateeter/localAssetStorageStack/issues/66) | Depth-2 and same-key requests refused |
| 09 | [RealityEngine_Machines#597](https://github.com/jateeter/RealityEngine_Machines/issues/597) | Machines | agentBinding carries the AAuth agent identifier; directory resolves the agent provider | Identity | [07](https://github.com/jateeter/localAssetStorageStack/issues/66) | Schema updated; corpus validates |
| 10 | [localLangChainStack#26](https://github.com/jateeter/localLangChainStack/issues/26) | localLangChainStack | Agent request signing: RFC 9421 + Signature-Key (jwt), covered components, content-digest, created/nonce | Signing | [07](https://github.com/jateeter/localAssetStorageStack/issues/66) | Every outbound tool call signed |
| 11 | [localAssetStorageStack#68](https://github.com/jateeter/localAssetStorageStack/issues/68) | localAssetStorageStack | Resource role on the lifecycle API: verify, 401 Signature-Error, AAuth-Requirement, resource metadata | Signing, Discovery | [07](https://github.com/jateeter/localAssetStorageStack/issues/66), [03](https://github.com/jateeter/RealityEngine_CI/issues/1117) | Unsigned agent calls refused |
| 12 | [localAssetStorageStack#69](https://github.com/jateeter/localAssetStorageStack/issues/69) | localAssetStorageStack | Resource-managed mode: session token via AAuth-Access; retire Bearer step capability (flagged per D5) | Bearer | [10](https://github.com/jateeter/localLangChainStack/issues/26), [11](https://github.com/jateeter/localAssetStorageStack/issues/68) | No bearer path at feature freeze unless D5 keeps the flag |
| 13 | [localAIStack#233](https://github.com/jateeter/localAIStack/issues/233) | localAIStack | Resource role on RAG and evidence endpoints | Bearer | [11](https://github.com/jateeter/localAssetStorageStack/issues/68) | Service Bearer replaced for agent callers |
| 14 | [localLangChainStack#27](https://github.com/jateeter/localLangChainStack/issues/27) | localLangChainStack | Resource role on the IFRS document-workflow tools | Bearer | [11](https://github.com/jateeter/localAssetStorageStack/issues/68) | /tools/execute accepts only signed agents |
| 15 | [RealityEngine_CI#1118](https://github.com/jateeter/RealityEngine_CI/issues/1118) | CI | Engine ingress verification at the OpenSSL front (all five engines) | Signing, Parity | [11](https://github.com/jateeter/localAssetStorageStack/issues/68) | 5/5 engines behind a verifying front |
| 16 | [RealityEngine_CI#1119](https://github.com/jateeter/RealityEngine_CI/issues/1119) | CI | Engines as agents: egress relay signs A2A SendMessage with each instance's agent token | Signing, Identity | [07](https://github.com/jateeter/localAssetStorageStack/issues/66) | A2A peer verifies the engine |
| 17 | [RealityEngine_CI#1120](https://github.com/jateeter/RealityEngine_CI/issues/1120) | CI | A2A_FRAMEWORK_SPEC: replace Bearer capability (§4.1, V-X2) with AAuth signatures; update vectors | Bearer | [16](https://github.com/jateeter/RealityEngine_CI/issues/1119) | Spec and vectors merged; 5 engines pass |
| 18 | [RealityEngine_CI#1121](https://github.com/jateeter/RealityEngine_CI/issues/1121) | CI | Deferred responses: ACS ask maps to 202 + AAuth-Requirement (approval pending, interaction); polling | Deferred | [11](https://github.com/jateeter/localAssetStorageStack/issues/68) | ask path returns 202 and resolves |
| 19 | [RealityEngine_CI#1122](https://github.com/jateeter/RealityEngine_CI/issues/1122) | CI | Mission preview: dispatch/frame to mission JSON and mission_s256; audit chain exports AAuth audit records | Missions | [02](https://github.com/jateeter/RealityEngine_CI/issues/1116) | Deterministic export across engines |
| 20 | [RealityEngine_CI#1123](https://github.com/jateeter/RealityEngine_CI/issues/1123) | CI | Transport docs and BOM: bearer rows retired, AAuth compensations recorded | Bearer | [12](https://github.com/jateeter/localAssetStorageStack/issues/69), [13](https://github.com/jateeter/localAIStack/issues/233), [14](https://github.com/jateeter/localLangChainStack/issues/27), [15](https://github.com/jateeter/RealityEngine_CI/issues/1118), [16](https://github.com/jateeter/RealityEngine_CI/issues/1119) | TRANSPORT_SECURITY and BOM regenerated |
| 21 | [RealityEngine_CI#1124](https://github.com/jateeter/RealityEngine_CI/issues/1124) | CI | Interop run (whoami.aauth.dev + an independent library) and conformance report shipped with v0.0.4 | Certification | [03](https://github.com/jateeter/RealityEngine_CI/issues/1117), [10](https://github.com/jateeter/localLangChainStack/issues/26), [11](https://github.com/jateeter/localAssetStorageStack/issues/68), [12](https://github.com/jateeter/localAssetStorageStack/issues/69), [13](https://github.com/jateeter/localAIStack/issues/233), [14](https://github.com/jateeter/localLangChainStack/issues/27), [15](https://github.com/jateeter/RealityEngine_CI/issues/1118), [16](https://github.com/jateeter/RealityEngine_CI/issues/1119), [17](https://github.com/jateeter/RealityEngine_CI/issues/1120) | Report published at release |
| 22 | [RealityEngine_CI#1125](https://github.com/jateeter/RealityEngine_CI/issues/1125) | CI | Upstream feedback on draft 00 to openid/aauth-protocol (John approves each post) | Certification | [21](https://github.com/jateeter/RealityEngine_CI/issues/1124) | Findings filed or recorded |

## Issues for release-v0.0.5 (date set at the 2027-01-11 review)

| # | Issue | Repo | Title | Closes gap | Depends on | Done when |
|---|---|---|---|---|---|---|
| 23 | [RealityEngine_CI#1126](https://github.com/jateeter/RealityEngine_CI/issues/1126) | CI | Re-pin to the Implementer's Draft; migration diff | All | Working group: Implementer's Draft (Q2 2027) | Profile and vectors updated |
| 24 | [localAssetStorageStack#70](https://github.com/jateeter/localAssetStorageStack/issues/70) | localAssetStorageStack | Person server: WebID-backed person identity, metadata, person token endpoint, pairwise sub | Person server | [23](https://github.com/jateeter/RealityEngine_CI/issues/1126) | Person tokens verify at a resource |
| 25 | [RealityEngine_Manager#466](https://github.com/jateeter/RealityEngine_Manager/issues/466) | Manager | Consent, interaction, clarification and permission UX in Manager | Person server | [24](https://github.com/jateeter/localAssetStorageStack/issues/70) | Consent loop works end to end |
| 26 | [localAssetStorageStack#71](https://github.com/jateeter/localAssetStorageStack/issues/71) | localAssetStorageStack | Person identity and PS authorization (three-party) on RE resources; auth token verification | Person server | [24](https://github.com/jateeter/localAssetStorageStack/issues/70) | Three-party flow passes the suite |
| 27 | [RealityEngine_CI#1127](https://github.com/jateeter/RealityEngine_CI/issues/1127) | CI | Missions at the PS: approval, mission log, audit endpoint fed by the RE audit chain | Missions | [19](https://github.com/jateeter/RealityEngine_CI/issues/1122), [24](https://github.com/jateeter/localAssetStorageStack/issues/70); Working group: Supervision | Mission log matches the audit chain |
| 28 | [RealityEngine_CI#1128](https://github.com/jateeter/RealityEngine_CI/issues/1128) | CI | Supervision mapped to the ACS Guardian | Governance | [27](https://github.com/jateeter/RealityEngine_CI/issues/1127); Working group: Supervision 1.0 submitted | Guardian decisions recorded as supervision |
| 29 | [RealityEngine_CI#1129](https://github.com/jateeter/RealityEngine_CI/issues/1129) | CI | Access server and PS–AS federation (four-party) | Federation | [26](https://github.com/jateeter/localAssetStorageStack/issues/71); Working group: federation text stable | Four-party flow passes the suite |
| 30 | [RealityEngine_CI#1130](https://github.com/jateeter/RealityEngine_CI/issues/1130) | CI | Parent-mediated sub-agent authorization and call chaining | Sub-agents | [08](https://github.com/jateeter/localAssetStorageStack/issues/67), [26](https://github.com/jateeter/localAssetStorageStack/issues/71) | Clone authorized through its parent |
| 31 | [localAssetStorageStack#72](https://github.com/jateeter/localAssetStorageStack/issues/72) | localAssetStorageStack | Revocation (§11.12): AP revokes at the PS; resources honor it | Revocation | [24](https://github.com/jateeter/localAssetStorageStack/issues/70) | Revoked agent refused on next call |
| 32 | [RealityEngine_CI#1131](https://github.com/jateeter/RealityEngine_CI/issues/1131) | CI | Extensions: Events, Budgets, R3, each adopted per WG status | Extensions | [23](https://github.com/jateeter/RealityEngine_CI/issues/1126); Working group: each extension's maturity | Decision recorded per extension |
| 33 | [RealityEngine_GO#89](https://github.com/jateeter/RealityEngine_GO/issues/89) | GO | Native request signing and verification | Parity | [15](https://github.com/jateeter/RealityEngine_CI/issues/1118), [16](https://github.com/jateeter/RealityEngine_CI/issues/1119) | Front-only path retired for GO |
| 34 | [RealityEngine_Rust#138](https://github.com/jateeter/RealityEngine_Rust/issues/138) | Rust | Native request signing and verification | Parity | [15](https://github.com/jateeter/RealityEngine_CI/issues/1118), [16](https://github.com/jateeter/RealityEngine_CI/issues/1119) | Front-only path retired for Rust |
| 35 | [RealityEngine_Scala#289](https://github.com/jateeter/RealityEngine_Scala/issues/289) | Scala | Native request signing and verification | Parity | [15](https://github.com/jateeter/RealityEngine_CI/issues/1118), [16](https://github.com/jateeter/RealityEngine_CI/issues/1119) | Front-only path retired for Scala |
| 36 | [RealityEngine_CPP#275](https://github.com/jateeter/RealityEngine_CPP/issues/275) | CPP | Native request signing and verification | Parity | [15](https://github.com/jateeter/RealityEngine_CI/issues/1118), [16](https://github.com/jateeter/RealityEngine_CI/issues/1119) | Front-only path retired for C++ |
| 37 | [RealityEngine_LSP#272](https://github.com/jateeter/RealityEngine_LSP/issues/272) | LSP | Native request signing and verification | Parity | [15](https://github.com/jateeter/RealityEngine_CI/issues/1118), [16](https://github.com/jateeter/RealityEngine_CI/issues/1119) | Front-only path retired for Lisp |
| 38 | [RealityEngine_CI#1132](https://github.com/jateeter/RealityEngine_CI/issues/1132) | CI | OpenID Certification submission once role suites exist (may slip to v0.0.6) | Certification | [23](https://github.com/jateeter/RealityEngine_CI/issues/1126), [21](https://github.com/jateeter/RealityEngine_CI/issues/1124); Working group: suites published | Certification filed |

## Milestones and labels created for this plan (2026-12-21)
- release-v0.0.4: localAssetStorageStack, localLangChainStack, localAIStack (due 2027-02-01).
- release-v0.0.5: localAssetStorageStack, Manager, GO, Rust, Scala, CPP, LSP (no date yet).
- Label `aauth` in all eleven repos.

## References
- AAuth Protocol 1.0 (draft 00): https://openid.net/specs/aauth-protocol-1_0.html
- OpenID AAuth working group: https://openid.net/wg/aauth
- Working group charter: https://openid.net/wg/aauth/charter
- Announcement: https://openid.net/announcing-the-agent-auth-aauth-working-group/
