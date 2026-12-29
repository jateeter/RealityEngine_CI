#!/usr/bin/env python3
"""AAUTH-15 (CI#1118) tests: engine ingress AAuth verifying front, runtime policy, and 5-of-5 metadata parity.

Starts only loopback TLS 1.3 + mTLS listeners with a throwaway CA in a temp dir.
Zero plaintext HTTP literals.
"""

from __future__ import annotations

import asyncio
import hashlib
import http.client
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / "lib"
sys.path.insert(0, str(LIB))

import aauth_front as af  # noqa: E402
import tls_front  # noqa: E402
from voting_set import VOTING_RUNTIMES  # noqa: E402

FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    suffix = f" ({detail})" if detail and not cond else ""
    print(("ok   " if cond else "FAIL ") + name + suffix)
    if not cond:
        FAILURES.append(name)


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def make_pki(root: str) -> dict[str, str]:
    env = {**os.environ, "RE_PKI_DIR": root}
    run = lambda *a: subprocess.run(  # noqa: E731
        [sys.executable, str(LIB / "re_pki.py"), *a],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    run("init")
    run("issue", "svc", "--kind", "both", "--dns", "localhost", "--ip", "127.0.0.1")
    run("issue", "client", "--kind", "client")
    issued, ca = Path(root) / "issued", Path(root) / "ca"
    return {
        "cert": str(issued / "svc" / "chain.pem"),
        "key": str(issued / "svc" / "key.pem"),
        "ca": str(ca / "ca.crt"),
        "crl": str(ca / "ca.crl"),
        "client_cert": str(issued / "client" / "cert.pem"),
        "client_key": str(issued / "client" / "key.pem"),
    }


def make_client_ctx(m: dict[str, str]) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=m["ca"])
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(m["client_cert"], m["client_key"])
    return ctx


def https_request(
    port: int,
    ctx: ssl.SSLContext,
    method: str,
    path: str,
    headers: dict[str, str] | None = None,
    body: bytes = b"",
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPSConnection("127.0.0.1", port, context=ctx, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        raw = resp.read()
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, hdrs, raw
    finally:
        conn.close()


def mint_agent_jwt(
    ap_seed: bytes,
    agent_seed: bytes,
    *,
    iss: str,
    sub: str,
    now: int,
    ttl: int = 3600,
    parent_agent: str | None = None,
    jti: str = "jti-test-1",
) -> str:
    payload: dict = {
        "iss": iss,
        "sub": sub,
        "cnf": {"jwk": af.build_public_jwk(agent_seed)},
        "jti": jti,
        "iat": now,
        "exp": now + ttl,
    }
    if parent_agent is not None:
        payload["parent_agent"] = parent_agent
    return af.sign_jws(ap_seed, payload, typ="aa-agent+jwt")


def test_rfc8032_pure_python() -> None:
    # RFC 8032 §7.1 TEST 1 (empty message)
    seed1 = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
    pub1 = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
    sig1 = bytes.fromhex(
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
        "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
    )
    check("rfc8032 pure-python public key matches vector 1", af._ed25519_public_from_seed_pure(seed1) == pub1)
    check("rfc8032 pure-python sign matches vector 1", af._ed25519_sign_pure(seed1, b"") == sig1)
    check("rfc8032 pure-python verify accepts vector 1", af._ed25519_verify_pure(pub1, b"", sig1))
    bad_sig = bytearray(sig1)
    bad_sig[0] ^= 0x01
    check("rfc8032 pure-python verify rejects 1-bit flip", not af._ed25519_verify_pure(pub1, b"", bytes(bad_sig)))
    # Non-canonical s >= L rejected
    non_canon = sig1[:32] + (af._L + 1).to_bytes(32, "little")
    check("rfc8032 pure-python verify rejects s >= L", not af._ed25519_verify_pure(pub1, b"", non_canon))


def test_jose_and_token_fail_closed() -> None:
    ap_seed = hashlib.sha256(b"ap-seed-1").digest()
    agent_seed = hashlib.sha256(b"agent-seed-1").digest()
    iss = "https://agents.realityengine.local"
    now = int(time.time())
    verifier = af.AAuthFrontVerifier(
        resource_issuer="https://127.0.0.1:9999",
        trusted_issuers={iss: [af.build_public_jwk(ap_seed)]},
        now_fn=lambda: now,
    )

    # alg=EdDSA rejected
    bad_hdr = af.b64u_encode(json.dumps({"alg": "EdDSA", "typ": "aa-agent+jwt", "kid": "k"}).encode())
    bad_pay = af.b64u_encode(json.dumps({"iss": iss, "sub": "aauth:a@example.org", "iat": now, "exp": now + 60}).encode())
    bad_tok = f"{bad_hdr}.{bad_pay}.{af.b64u_encode(b'0' * 64)}"
    try:
        verifier.verify_agent_token(bad_tok, now=now)
        check("EdDSA agent JWT refused", False)
    except af.AAuthFrontError as exc:
        check("EdDSA agent JWT refused as unsupported_algorithm", exc.code == "unsupported_algorithm", exc.code)

    # TTL > 24h refused
    long_tok = mint_agent_jwt(ap_seed, agent_seed, iss=iss, sub="aauth:a@agents.realityengine.local", now=now, ttl=86401)
    try:
        verifier.verify_agent_token(long_tok, now=now)
        check("TTL > 24h agent JWT refused", False)
    except af.AAuthFrontError as exc:
        check("TTL > 24h agent JWT refused", exc.code == "invalid_signature", exc.code)

    # Depth-2 sub-agent refused
    d2_tok = mint_agent_jwt(
        ap_seed,
        agent_seed,
        iss=iss,
        sub="aauth:parent+c1+c2@agents.realityengine.local",
        parent_agent="aauth:parent+c1@agents.realityengine.local",
        now=now,
    )
    try:
        verifier.verify_agent_token(d2_tok, now=now)
        check("depth-2 sub-agent refused", False)
    except af.AAuthFrontError as exc:
        check("depth-2 sub-agent refused", exc.code == "invalid_signature", exc.code)

    # Valid depth-1 clone sub-agent accepted
    d1_tok = mint_agent_jwt(
        ap_seed,
        agent_seed,
        iss=iss,
        sub="aauth:parent+clone1@agents.realityengine.local",
        parent_agent="aauth:parent@agents.realityengine.local",
        now=now,
    )
    claims, _, _ = verifier.verify_agent_token(d1_tok, now=now)
    check("valid depth-1 sub-agent accepted", claims["parent_agent"] == "aauth:parent@agents.realityengine.local")


async def run_live_front_scenarios(m: dict[str, str]) -> None:
    os.environ.update({
        "RE_TLS_CERT": m["cert"],
        "RE_TLS_KEY": m["key"],
        "RE_TLS_CA": m["ca"],
        "RE_TLS_CRL": m["crl"],
    })
    up_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    up_ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    up_ctx.load_cert_chain(m["cert"], m["key"])
    up_ctx.load_verify_locations(cafile=m["ca"])
    up_ctx.verify_mode = ssl.CERT_REQUIRED

    received_upstream: list[dict] = []

    async def upstream_echo_engine(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        try:
            method, target, raw_hdrs, hdr_map, body = await tls_front._read_http_request(r)
            received_upstream.append({
                "method": method,
                "target": target,
                "headers": hdr_map,
                "body": body.decode("utf-8", errors="replace"),
            })
            resp_payload = {
                "ok": True,
                "path": target,
                "aauthHeaders": {k: v for k, v in hdr_map.items() if k.startswith("x-aauth-")},
            }
            await tls_front._send_http_json(w, 200, resp_payload)
        except Exception:
            await tls_front._send_http_json(w, 400, {"error": "upstream_bad_request"})

    upstream_srv = await asyncio.start_server(upstream_echo_engine, "127.0.0.1", 0, ssl=up_ctx)
    up_port = upstream_srv.sockets[0].getsockname()[1]

    # Live JWKS provider endpoint to test unknown_key rotation refresh.
    ap_seed_v1 = hashlib.sha256(b"ap-live-v1").digest()
    ap_seed_v2 = hashlib.sha256(b"ap-live-v2").digest()
    active_jwks = [af.build_public_jwk(ap_seed_v1)]

    async def jwks_server(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        try:
            await tls_front._read_http_request(r)
            await tls_front._send_http_json(w, 200, {"keys": active_jwks})
        except Exception:
            await tls_front._send_http_json(w, 400, {"error": "bad"})

    jwks_srv = await asyncio.start_server(jwks_server, "127.0.0.1", 0, ssl=up_ctx)
    jwks_port = jwks_srv.sockets[0].getsockname()[1]
    prov_iss = f"https://127.0.0.1:{jwks_port}"

    front_port = free_port()
    resource_issuer = f"https://127.0.0.1:{front_port}"
    policy_secret = "operator-policy-secret-test"

    front_material = tls_front.material()
    verifier = af.AAuthFrontVerifier.from_env(
        resource_issuer=resource_issuer,
        provider_issuer=prov_iss,
        provider_jwks_url=f"{prov_iss}/.well-known/aauth-jwks.json",
        ssl_context=tls_front.upstream_context(front_material),
    )
    verifier._policy_token = policy_secret

    front_task = asyncio.create_task(
        tls_front.serve_aauth_verify(("127.0.0.1", front_port), ("127.0.0.1", up_port), verifier, ("/a2a",))
    )
    await asyncio.sleep(0.4)
    cctx = make_client_ctx(m)

    try:
        # 1. Discovery metadata
        st, _, raw = await asyncio.to_thread(https_request, front_port, cctx, "GET", "/.well-known/aauth-resource.json")
        meta = json.loads(raw)
        check("front serves /.well-known/aauth-resource.json 200", st == 200 and meta["issuer"] == resource_issuer)
        check("metadata has draft-00 + suite extras", set(meta.keys()) >= af.REQUIRED_RESOURCE_METADATA_KEYS)
        check("metadata signature_window defaults to 60", meta["signature_window"] == 60)

        # 2. Runtime policy auth + bounds + immediate reflection
        st, _, _ = await asyncio.to_thread(https_request, front_port, cctx, "GET", "/aauth/verification-policy")
        check("GET /aauth/verification-policy without token refused 401", st == 401)
        st, _, _ = await asyncio.to_thread(
            https_request, front_port, cctx, "PUT", "/aauth/verification-policy",
            {"Authorization": "Bearer wrong-token", "Content-Type": "application/json"},
            b'{"signatureWindowSeconds":120}',
        )
        check("PUT /aauth/verification-policy with wrong token refused 403", st == 403)
        st, _, _ = await asyncio.to_thread(
            https_request, front_port, cctx, "PUT", "/aauth/verification-policy",
            {"Authorization": f"Bearer {policy_secret}", "Content-Type": "application/json"},
            b'{"signatureWindowSeconds":3601}',
        )
        check("PUT /aauth/verification-policy out-of-range refused 400", st == 400)
        st, _, raw = await asyncio.to_thread(
            https_request, front_port, cctx, "PUT", "/aauth/verification-policy",
            {"Authorization": f"Bearer {policy_secret}", "Content-Type": "application/json"},
            b'{"signatureWindowSeconds":120,"requireNonce":true,"requireAlg":true}',
        )
        pol = json.loads(raw)
        check("PUT /aauth/verification-policy updates policy 200",
              st == 200 and pol == {"signatureWindowSeconds": 120, "requireNonce": True, "requireAlg": True})
        st, _, raw = await asyncio.to_thread(https_request, front_port, cctx, "GET", "/.well-known/aauth-resource.json")
        check("metadata reflects updated signature_window=120 without restart", json.loads(raw)["signature_window"] == 120)

        # 3. Unsigned POST /a2a refused 401 with canonical challenge headers, never forwarded
        before_count = len(received_upstream)
        st, hdrs, _ = await asyncio.to_thread(
            https_request, front_port, cctx, "POST", "/a2a",
            {"Content-Type": "application/json"},
            b'{"jsonrpc":"2.0","id":"1","method":"SendMessage"}',
        )
        check("unsigned POST /a2a refused 401 with canonical headers",
              st == 401
              and hdrs.get("signature-error") == "error=invalid_signature"
              and hdrs.get("aauth-requirement") == "requirement=agent-token"
              and hdrs.get("accept-signature-scheme") == "jwt"
              and hdrs.get("accept-signature-alg") == "Ed25519")
        check("unsigned POST /a2a never reaches upstream engine", len(received_upstream) == before_count)

        # 4. Signed POST /a2a verified, spoofed X-AAuth-* stripped, verified headers injected
        agent_seed = hashlib.sha256(b"agent-live-1").digest()
        now = int(time.time())
        agent_sub = "aauth:engine-cpp-1@agents.realityengine.local"
        agent_jwt = mint_agent_jwt(ap_seed_v1, agent_seed, iss=prov_iss, sub=agent_sub, now=now, jti="jti-live-1")
        body = b'{"jsonrpc":"2.0","id":"1","method":"SendMessage","params":{}}'
        signed_hdrs = af.sign_http_request(
            method="POST",
            url=f"{resource_issuer}/a2a",
            headers={
                "Content-Type": "application/json",
                "X-AAuth-Agent-Sub": "aauth:spoofed@evil.example",
                "X-AAuth-Verified": "spoofed",
            },
            body=body,
            seed32=agent_seed,
            agent_jwt=agent_jwt,
            created=now,
            nonce="nonce-live-1",
            include_alg=True,
        )
        st, _, raw = await asyncio.to_thread(https_request, front_port, cctx, "POST", "/a2a", signed_hdrs, body)
        resp_json = json.loads(raw)
        check("signed POST /a2a forwarded 200 with verified identity headers (spoofed stripped)",
              st == 200
              and resp_json["aauthHeaders"].get("x-aauth-verified") == "true"
              and resp_json["aauthHeaders"].get("x-aauth-agent-sub") == agent_sub
              and resp_json["aauthHeaders"].get("x-aauth-agent-issuer") == prov_iss
              and resp_json["aauthHeaders"].get("x-aauth-agent-jti") == "jti-live-1")

        # 5. Replay of same (sub, nonce) refused 401
        st, hdrs, _ = await asyncio.to_thread(https_request, front_port, cctx, "POST", "/a2a", signed_hdrs, body)
        check("replayed (sub, nonce) on POST /a2a refused 401", st == 401 and hdrs.get("signature-error") == "error=invalid_signature")

        # 6. Wrong @authority (Host mismatch) refused 401
        wrong_auth_hdrs = af.sign_http_request(
            method="POST",
            url="https://other-engine.example:9999/a2a",
            headers={"Content-Type": "application/json"},
            body=body,
            seed32=agent_seed,
            agent_jwt=agent_jwt,
            created=now,
            nonce="nonce-live-2",
            include_alg=True,
        )
        st, hdrs, _ = await asyncio.to_thread(https_request, front_port, cctx, "POST", "/a2a", wrong_auth_hdrs, body)
        check("wrong @authority Host mismatch refused 401", st == 401 and hdrs.get("signature-error") == "error=invalid_signature")

        # 7. Tampered body fails Content-Digest 401
        tamper_hdrs = af.sign_http_request(
            method="POST",
            url=f"{resource_issuer}/a2a",
            headers={"Content-Type": "application/json"},
            body=body,
            seed32=agent_seed,
            agent_jwt=agent_jwt,
            created=now,
            nonce="nonce-live-3",
            include_alg=True,
        )
        st, hdrs, _ = await asyncio.to_thread(
            https_request, front_port, cctx, "POST", "/a2a", tamper_hdrs, b'{"tampered":true}'
        )
        check("tampered body fails Content-Digest 401", st == 401 and hdrs.get("signature-error") == "error=invalid_signature")

        # 8. Unprotected lane route (/api/health) passes through and strips spoofed X-AAuth-* headers
        st, _, raw = await asyncio.to_thread(
            https_request, front_port, cctx, "GET", "/api/health",
            {"X-AAuth-Verified": "true", "X-AAuth-Agent-Sub": "aauth:spoof@evil.example"},
        )
        check("unprotected /api/health passes through with spoofed X-AAuth-* stripped",
              st == 200 and json.loads(raw)["aauthHeaders"] == {})

        # 8b. Anti-smuggling & canonical-path hardening (CI#1249 review regressions)
        async def raw_https_status(raw_req: bytes) -> int:
            rr, rw = await asyncio.wait_for(
                asyncio.open_connection("127.0.0.1", front_port, ssl=cctx, server_hostname="127.0.0.1"), 5
            )
            try:
                rw.write(raw_req)
                await rw.drain()
                head = await asyncio.wait_for(rr.readuntil(b"\r\n\r\n"), 5)
                return int(head.split(b"\r\n", 1)[0].split()[1])
            finally:
                rw.close()

        before_smuggle = len(received_upstream)
        # Exact bare-LF header smuggling payload from review
        lf_smuggle = (
            b"POST /public HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\n"
            b"X-Note: a\nX-AAuth-Verified: true\nX-AAuth-Agent-Sub: aauth:evil\r\n"
            b"Content-Length: 0\r\n\r\n"
        )
        check("bare-LF header smuggling rejected 400", await raw_https_status(lf_smuggle) == 400)
        # Bare CR in header value
        cr_smuggle = b"GET /public HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Note: a\rb\r\n\r\n"
        check("bare-CR in header rejected 400", await raw_https_status(cr_smuggle) == 400)
        # NUL CTL in header value
        ctl_smuggle = b"GET /public HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Note: a\x00b\r\n\r\n"
        check("CTL character in header rejected 400", await raw_https_status(ctl_smuggle) == 400)
        # obs-fold line starting with SP
        obs_fold = b"GET /public HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Note: a\r\n X-AAuth-Verified: true\r\n\r\n"
        check("obs-fold header continuation rejected 400", await raw_https_status(obs_fold) == 400)
        # Whitespace before colon
        ws_colon = b"GET /public HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Note : a\r\n\r\n"
        check("whitespace before colon rejected 400", await raw_https_status(ws_colon) == 400)
        # Non-token header name
        bad_name = b"GET /public HTTP/1.1\r\nHost: 127.0.0.1\r\nX(Bad): a\r\n\r\n"
        check("non-RFC9110 header name rejected 400", await raw_https_status(bad_name) == 400)
        # Duplicate singleton Host header
        dup_host = b"GET /public HTTP/1.1\r\nHost: 127.0.0.1\r\nHost: evil.example\r\n\r\n"
        check("duplicate singleton Host rejected 400", await raw_https_status(dup_host) == 400)
        # Non-canonical targets cannot bypass /a2a protection
        for bad_target in (b"//a2a", b"/%61%32%61", b"/x/../a2a", b"/./a2a", b"/a2a;x"):
            req = b"POST " + bad_target + b" HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 0\r\n\r\n"
            check(f"non-canonical target {bad_target.decode()} rejected 400", await raw_https_status(req) == 400)
        # Uppercase /A2A is still protected (401 without signature, never forwarded)
        upper_a2a = b"POST /A2A HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 0\r\n\r\n"
        check("uppercase /A2A requires AAuth verification (401)", await raw_https_status(upper_a2a) == 401)
        # Unsupported Transfer-Encoding rejected 501; TE+CL rejected 400
        bad_te = b"POST /public HTTP/1.1\r\nHost: 127.0.0.1\r\nTransfer-Encoding: x-chunked\r\n\r\n"
        check("unsupported Transfer-Encoding rejected 501", await raw_https_status(bad_te) == 501)
        te_and_cl = b"POST /public HTTP/1.1\r\nHost: 127.0.0.1\r\nTransfer-Encoding: chunked\r\nContent-Length: 0\r\n\r\n"
        check("Transfer-Encoding + Content-Length rejected 400", await raw_https_status(te_and_cl) == 400)
        check("none of the smuggling/bypass payloads reached upstream", len(received_upstream) == before_smuggle)

        # 9. Key rotation triggers live HTTPS mTLS JWKS refresh on unknown_key
        active_jwks.append(af.build_public_jwk(ap_seed_v2))
        rotated_jwt = mint_agent_jwt(
            ap_seed_v2,
            agent_seed,
            iss=prov_iss,
            sub="aauth:engine-cpp-1+clone1@agents.realityengine.local",
            parent_agent="aauth:engine-cpp-1@agents.realityengine.local",
            now=now,
            jti="jti-live-rot",
        )
        rot_hdrs = af.sign_http_request(
            method="POST",
            url=f"{resource_issuer}/a2a",
            headers={"Content-Type": "application/json"},
            body=body,
            seed32=agent_seed,
            agent_jwt=rotated_jwt,
            created=now,
            nonce="nonce-live-4",
            include_alg=True,
        )
        st, _, raw = await asyncio.to_thread(https_request, front_port, cctx, "POST", "/a2a", rot_hdrs, body)
        rj = json.loads(raw)
        check("rotated provider key refreshes JWKS and forwards clone X-AAuth-Parent-Agent",
              st == 200
              and rj["aauthHeaders"].get("x-aauth-parent-agent") == "aauth:engine-cpp-1@agents.realityengine.local")

        # 10. Five-voter live metadata parity across all 5 VOTING_RUNTIMES fronts (AAUTH_PROFILE §5.4)
        voter_tasks: list[asyncio.Task] = []
        voter_ports: dict[str, int] = {}
        for voter in VOTING_RUNTIMES:
            vp = free_port()
            voter_ports[voter] = vp
            vv = af.AAuthFrontVerifier(
                resource_issuer=f"https://127.0.0.1:{vp}",
                policy_token=policy_secret,
            )
            voter_tasks.append(
                asyncio.create_task(tls_front.serve_aauth_verify(("127.0.0.1", vp), ("127.0.0.1", up_port), vv, ("/a2a",)))
            )
        await asyncio.sleep(0.5)
        try:
            docs: dict[str, dict | None] = {}
            for voter, vp in voter_ports.items():
                vst, _, vraw = await asyncio.to_thread(https_request, vp, cctx, "GET", "/.well-known/aauth-resource.json")
                docs[voter] = json.loads(vraw) if vst == 200 else None
            parity_ok = af.compare_aauth_resource_metadata(docs)
            check("5-of-5 voter metadata parity agrees across all VOTING_RUNTIMES fronts",
                  parity_ok["ok"] and parity_ok["signatureWindow"]["value"] == 60)

            # Mutate 1 voter's policy window and confirm 5-of-5 parity fails closed via numeric_agreement
            one_voter = VOTING_RUNTIMES[0]
            await asyncio.to_thread(
                https_request, voter_ports[one_voter], cctx, "PUT", "/aauth/verification-policy",
                {"Authorization": f"Bearer {policy_secret}", "Content-Type": "application/json"},
                b'{"signatureWindowSeconds":90}',
            )
            _, _, vraw_mod = await asyncio.to_thread(https_request, voter_ports[one_voter], cctx, "GET", "/.well-known/aauth-resource.json")
            docs_split = {**docs, one_voter: json.loads(vraw_mod)}
            parity_split = af.compare_aauth_resource_metadata(docs_split)
            check("5-of-5 metadata parity fails closed on signature_window split",
                  not parity_split["ok"] and any("signature_window" in p for p in parity_split["problems"]))

            # Missing/silent voter fails closed
            docs_silent = {**docs, VOTING_RUNTIMES[-1]: None}
            parity_silent = af.compare_aauth_resource_metadata(docs_silent)
            check("5-of-5 metadata parity fails closed on silent voter",
                  not parity_silent["ok"] and any("silent voter" in p for p in parity_silent["problems"]))

            # Member-set split fails closed without a reference voter
            extra_doc = {**docs[VOTING_RUNTIMES[1]], "extra_drift": True}  # type: ignore[misc]
            parity_keys = af.compare_aauth_resource_metadata({**docs, VOTING_RUNTIMES[1]: extra_doc})
            check("5-of-5 metadata parity fails closed on member-set drift",
                  not parity_keys["ok"] and any("member sets disagree" in p for p in parity_keys["problems"]))
        finally:
            for vt in voter_tasks:
                vt.cancel()
    finally:
        front_task.cancel()
        upstream_srv.close()
        jwks_srv.close()


def main() -> int:
    test_rfc8032_pure_python()
    test_jose_and_token_fail_closed()
    if not hasattr(ssl.SSLContext, "set_ciphersuites"):
        print("skip: live TLS front scenario needs Python 3.15+")
        return 1 if FAILURES else 0
    with tempfile.TemporaryDirectory() as root:
        m = make_pki(root)
        asyncio.run(run_live_front_scenarios(m))
    print(f"\naauth-front: {len(FAILURES)} failure(s)")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
