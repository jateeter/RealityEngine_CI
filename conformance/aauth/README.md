# AAuth Conformance & Mission Preview (`conformance/aauth/`)

Local AAuth draft 00 preview artifacts for `release-v0.0.4` (claim boundary: **"conformant to AAuth draft 00 (self-tested)"**, never "AAuth certified").

## Mission Preview & Audit Export (`AAUTH-19`, [RealityEngine_CI#1122](https://github.com/jateeter/RealityEngine_CI/issues/1122))

- [`schemas/mission-preview.schema.json`](schemas/mission-preview.schema.json) (`re-aauth-mission-v0.1`) — deterministic projection of a `re-a2a-v0.1` `extension` (`dispatch` + `context` + optional `frame`) into a canonical mission JSON object. `missionId` maps to `dispatch.dispatchId` (owner decision D4); document and upstream references are sorted deterministically by `(uri, revision, sha256)`; `mission_s256` is the unpadded base64url SHA-256 digest of `RFC 8785 JCS(mission)`.
- [`schemas/aauth-audit-record.schema.json`](schemas/aauth-audit-record.schema.json) (`re-aauth-audit-v0.1`) — deterministic AAuth audit export derived from a verified K8 `ContextEntry` audit chain (`conformance/a2a/harness/jcs.py`) bound to `mission_s256`, `policyDigest`, and `headChainHash`.
- [`mission_export.py`](mission_export.py) — canonical library and CLI (`mission`, `audit`, `compare`) with fail-closed chain verification, secret-leak refusal, and 5-voter masked parity comparison (`mask_export_for_parity` / `compare_exports_parity`).

Person-Server mission approval and Supervision binding are deferred to `release-v0.0.5` (`AAUTH-27`, `AAUTH-28`).

## Conformance vectors and gate (`AAUTH-03`, [RealityEngine_CI#1117](https://github.com/jateeter/RealityEngine_CI/issues/1117))

```bash
python3 conformance/aauth/harness/run_vectors.py [--report FILE]   # the gate
bash scripts/tests/test-aauth-conformance.sh                        # gate + fail-closed self-tests
node conformance/aauth/harness/gen_profile_vectors.mjs              # regenerate the profile vectors
```

- **Community vectors:** [`vendor/aauth-go-v0.3.0/`](vendor/aauth-go-v0.3.0/), copied unchanged from
  `aauth-dev/aauth-go` v0.3.0 (`testdata/vectors/`, MIT). It's the same set that `sidecat-dev/aauth-conformance`
  grades in its `vectors.library` role. Each file is pinned by sha256 in `PROVENANCE.json`, and a changed
  byte fails the gate. Update them only by copying a new tag and re-pinning.
- **Profile vectors:** [`vectors/profile-negative.json`](vectors/profile-negative.json) is the fail-closed
  set that [AAUTH_PROFILE.md](../../docs/AAUTH_PROFILE.md) §3 and §7 require:
  - JWS: `none`, missing `alg`, `HS256`, `EdDSA`, a tampered payload, bad signature lengths and padding,
    and header/JWK `alg` mismatch.
  - Public JWKs: private `d`, missing or wrong `alg`, `kty`/`crv` mismatch, and a short or padded `x`.

  The generator produces them deterministically from the RFC 8037 A.1 test key. Vectors whose verifier
  doesn't exist yet are listed under `pending`, each with the AAuth item that brings it:
  - **HTTP message signatures:** AAUTH-11.
  - **`jti` replay:** AAUTH-07.
  - **Sub-agent depth and key reuse:** AAUTH-08.
- **Adapters** ([`adapters/`](adapters/)) read one JSON case per stdin line and answer with their
  library's own result. They never see the expected result:

  | Adapter | Implementation | Kinds |
  |---|---|---|
  | `lass-jose` | localAssetStorageStack `lifecycle/src/jose.js` (AAUTH-04) | jws-verify, public-jwk, jwk-thumbprint |
  | `llcs-capability` | localLangChainStack `capability.py` (AAUTH-05); needs `cryptography` (`AAUTH_CRYPTO_PYTHON`) | public-jwk, jwk-thumbprint (OKP only, by scope) |
  | `ci-mission-export` | `mission_export.py` identifier check (AAUTH-19) | agent-identifier |
  | `ci-mcp-requirement` | `mcp/src/aauth-deferred.js` `AAuth-Requirement` parser/formatter (AAUTH-18) | requirement |

  A new verifier joins the gate by adding an adapter, plus a registry entry in `run_vectors.py`.
  The resource and signer roles (`resource.agent-identity`, `agent.signing`, `sigkey.*` in
  `sidecat-dev/aauth-conformance`) become runnable once AAUTH-10/11 land.
- **The gate fails closed** when any of these happens:
  - a vendored file changes;
  - an implementation is missing or its adapter crashes;
  - a case goes unanswered;
  - an implementation accepts what it must refuse, or refuses what it must accept;
  - a registered kind passes no case;
  - a profile vector is graded by no implementation;
  - a pending vector names no AAuth item.

  It never skips. Kinds no implementation offers yet, out-of-scope cases and pending vectors are
  listed by name in the report. They are never counted as passed.

### Draft 00 versus the profile: findings for the 2027-01-08 design freeze

These come from the community vectors, and the gate doesn't settle them. Each was an owner decision on
`AAUTH_PROFILE.md` before AAUTH-21's interop run.

**Settled (owner, 2026-12-29):**
1. The window is ±60 s by default and set at runtime from the Manager panel (profile §2.1, §5.5).
2. Suite signers always send `nonce` and `alg`. Whether a verifier requires them of others is a
   runtime setting, off by default (§2.1, §5.5).
3. Agent tokens are Ed25519 only, and the report says so (§3.1).
4. Metadata uses the draft's names, with ours kept as extra members, and parity is checked 5-of-5
   (§4.1, §5.2, §5.4).

The findings as first recorded:

1. **Signature window.** The vectors grade `created` 59 s old as valid, 61 s as invalid, and 61 s ahead as
   `clock_skew`. A resource can widen the window with `signature_window` in its metadata. Profile §2.1
   proposes ±30 s, so a suite verifier would refuse a request draft 00 accepts.
2. **`nonce` and `alg` in `Signature-Input`.** The draft's valid requests carry only `created`. Profile §5.1
   requires `nonce` and `alg="ed25519"`. A verifier that requires them refuses conforming peers. One
   resolution is to require them of the suite's own signers only.
3. **`ES256` agent tokens.** These are valid in draft 00. Profile §3.1 narrows tokens to Ed25519. That's a
   deliberate narrowing, but an external peer signing with `ES256` will be refused, and the report must
   say so.
4. **Metadata members.**
   - The draft's `aauth-agent.json` has `issuer` and `jwks_uri` (plus optional display and callback
     members). It has no `signing_algorithms_supported` or `token_endpoint`.
   - The draft's `aauth-resource.json` has `issuer`, `jwks_uri`, `access_mode`, `signature_window`,
     `additional_signature_components` and `authorization_endpoint`.
   - Profile §4.1 and §5.2 (and lass#80) use `signing_algorithms_supported`, `token_endpoint`, `resource`
     and `signature_schemes_supported`. Align these before the interop run.
