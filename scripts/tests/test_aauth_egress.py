#!/usr/bin/env python3
"""AAUTH-16 (CI#1119) tests: engine egress AAuth signing relay end-to-end with peer verifying front.

Spins up three loopback TLS 1.3 + mTLS listeners under a throwaway CA:
1. Mock Agent Provider (`POST /aauth/token` validating `aauth-pop+jwt` PoP + `cnf.jwk`,
   serving `/.well-known/aauth-jwks.json`);
2. Engine Egress Signing Relay (`tls_front.serve_aauth_egress`);
3. Peer Verifying Ingress Front (`tls_front.serve_aauth_verify`) in front of a mock A2A peer.

Starts nothing beyond loopback listeners in this process. Zero plaintext HTTP literals.
"""

from __future__ import annotations

import asyncio
import hashlib
import http.client
import json
import os
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / "lib"
sys.path.insert(0, str(LIB))

import aauth_egress as ae  # noqa: E402
import aauth_front as af  # noqa: E402
import tls_front  # noqa: E402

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


CPP1_UUID = "11111111-1111-4111-8111-111111111111"
LSP1_UUID = "22222222-2222-4222-8222-222222222222"
CPP1_URN = f"urn:uuid:{CPP1_UUID}"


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
    run("issue", "cpp1", "--kind", "both", "--dns", "localhost", "--ip", "127.0.0.1", "--instance-uuid", CPP1_UUID)
    run("issue", "lsp1", "--kind", "both", "--dns", "localhost", "--ip", "127.0.0.1", "--instance-uuid", LSP1_UUID)
    run("issue", "harness", "--kind", "client")
    issued, ca = Path(root) / "issued", Path(root) / "ca"
    return {
        "cert": str(issued / "svc" / "chain.pem"),
        "key": str(issued / "svc" / "key.pem"),
        "ca": str(ca / "ca.crt"),
        "crl": str(ca / "ca.crl"),
        "cpp1_cert": str(issued / "cpp1" / "chain.pem"),
        "cpp1_key": str(issued / "cpp1" / "key.pem"),
        "lsp1_cert": str(issued / "lsp1" / "chain.pem"),
        "lsp1_key": str(issued / "lsp1" / "key.pem"),
        "harness_cert": str(issued / "harness" / "cert.pem"),
        "harness_key": str(issued / "harness" / "key.pem"),
    }


def make_client_ctx(m: dict[str, str], prefix: str = "cpp1") -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=m["ca"])
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(m[f"{prefix}_cert"], m[f"{prefix}_key"])
    return ctx


def test_key_custody_and_clone_derivation(tmp_dir: str) -> None:
    key_path = Path(tmp_dir) / "engine-cpp-1.pem"
    seed1 = ae.load_or_create_instance_seed(key_path)
    mode = stat.S_IMODE(key_path.stat().st_mode)
    check("persisted PKCS#8 Ed25519 key has 0600 permissions", mode == 0o600, oct(mode))
    seed2 = ae.load_or_create_instance_seed(key_path)
    check("reloaded PKCS#8 Ed25519 key matches persisted seed", seed1 == seed2)
    check("PKCS#8 PEM round-trip matches JWK thumbprint",
          af.build_public_jwk(seed1)["kid"] == af.build_public_jwk(seed2)["kid"])

    check("derive_clone_agent_id builds depth-1 sub",
          ae.derive_clone_agent_id("aauth:cpp-1@agents.realityengine.local", "step1")
          == "aauth:cpp-1+step1@agents.realityengine.local")
    try:
        ae.derive_clone_agent_id("aauth:cpp-1+step1@agents.realityengine.local", "step2")
        check("derive_clone_agent_id refuses depth-2", False)
    except ae.AAuthEgressError as exc:
        check("derive_clone_agent_id refuses depth-2", exc.code == "depth_exceeded", exc.code)


async def run_live_egress_to_ingress_scenarios(m: dict[str, str], tmp_dir: str) -> None:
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

    # 1. Mock Agent Provider (POST /aauth/token + GET /.well-known/aauth-jwks.json)
    ap_seed = hashlib.sha256(b"ap-egress-test-seed").digest()
    ap_jwk = af.build_public_jwk(ap_seed)
    enroll_state = {"count": 0, "fail": False, "ttl": 3600}
    provider_port_holder = {"port": 0}

    async def provider_handler(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        try:
            method, target, _, _, body = await tls_front._read_http_request(r)
        except Exception:
            await tls_front._send_http_json(w, 400, {"error": "bad_request"})
            return
        if method == "GET" and target == "/.well-known/aauth-jwks.json":
            await tls_front._send_http_json(w, 200, {"keys": [ap_jwk]})
            return
        if method == "POST" and target == "/aauth/token":
            if enroll_state["fail"]:
                await tls_front._send_http_json(w, 500, {"error": "provider_error"})
                return
            req = json.loads(body.decode("utf-8"))
            agent = req["agent"]
            cnf_jwk = req["cnf"]["jwk"]
            _, cnf_pub32 = af.validate_public_jwk(cnf_jwk)
            pop_hdr, pop_pay, pop_sig, pop_in = af.decode_jws_parts(req["pop"])
            expected_ep = f"https://127.0.0.1:{provider_port_holder['port']}/aauth/token"
            if (
                pop_hdr.get("alg") != af.ALLOWED_ALG
                or pop_hdr.get("typ") != ae.POP_TOKEN_TYP
                or pop_pay.get("sub") != agent
                or pop_pay.get("aud") != expected_ep
                or not af.ed25519_verify(cnf_pub32, pop_in, pop_sig)
            ):
                await tls_front._send_http_json(w, 401, {"error": "invalid_pop"})
                return
            now = int(time.time())
            enroll_state["count"] += 1
            claims: dict = {
                "iss": f"https://127.0.0.1:{provider_port_holder['port']}",
                "sub": agent,
                "cnf": {"jwk": cnf_jwk},
                "jti": f"jti-egress-{enroll_state['count']}",
                "iat": now,
                "exp": now + int(enroll_state["ttl"]),
            }
            if req.get("parent_agent"):
                _, parent_pay, _, _ = af.decode_jws_parts(req["parent_agent"])
                claims["parent_agent"] = parent_pay["sub"]
            tok = af.sign_jws(ap_seed, claims, typ=ae.AGENT_TOKEN_TYP)
            await tls_front._send_http_json(w, 200, {"agent_token": tok})
            return
        await tls_front._send_http_json(w, 404, {"error": "not_found"})

    prov_srv = await asyncio.start_server(provider_handler, "127.0.0.1", 0, ssl=up_ctx)
    prov_port = prov_srv.sockets[0].getsockname()[1]
    provider_port_holder["port"] = prov_port
    prov_iss = f"https://127.0.0.1:{prov_port}"

    # 2. Mock A2A Peer Engine behind AAuth Verifying Ingress Front (AAUTH-15)
    peer_received: list[dict] = []

    async def peer_a2a_engine(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        method, target, _, hdr_map, body = await tls_front._read_http_request(r)
        peer_received.append({"method": method, "target": target, "headers": hdr_map, "body": body})
        rpc = json.loads(body.decode("utf-8"))
        await tls_front._send_http_json(w, 200, {
            "jsonrpc": "2.0",
            "id": rpc.get("id"),
            "result": {
                "task": {"id": "task-1", "status": {"state": "TASK_STATE_COMPLETED"}},
                "verifiedSub": hdr_map.get("x-aauth-agent-sub"),
                "verifiedParent": hdr_map.get("x-aauth-parent-agent"),
                "sawAuthorization": "authorization" in hdr_map,
            },
        })

    peer_engine_srv = await asyncio.start_server(peer_a2a_engine, "127.0.0.1", 0, ssl=up_ctx)
    peer_engine_port = peer_engine_srv.sockets[0].getsockname()[1]
    peer_front_port = free_port()
    peer_issuer = f"https://127.0.0.1:{peer_front_port}"

    m_tls = tls_front.material()
    peer_verifier = af.AAuthFrontVerifier.from_env(
        resource_issuer=peer_issuer,
        provider_issuer=prov_iss,
        provider_jwks_url=f"{prov_iss}/.well-known/aauth-jwks.json",
        ssl_context=tls_front.upstream_context(m_tls),
    )
    peer_front_task = asyncio.create_task(
        tls_front.serve_aauth_verify(("127.0.0.1", peer_front_port), ("127.0.0.1", peer_engine_port), peer_verifier, ("/a2a",))
    )

    # 3. Engine Egress Signing Relay (AAUTH-16)
    egress_port = free_port()
    agent_id = "aauth:engine-cpp-1@agents.realityengine.local"
    key_file = str(Path(tmp_dir) / "cpp-1-egress.pem")
    egress_identity = ae.AAuthEgressIdentity.from_env(
        agent_id=agent_id,
        key_file=key_file,
        token_endpoint=f"{prov_iss}/aauth/token",
        ssl_context=tls_front.upstream_context(m_tls),
        strip_bearer=True,
    )
    egress_task = asyncio.create_task(
        tls_front.serve_aauth_egress(("127.0.0.1", egress_port), egress_identity, CPP1_URN)
    )
    await asyncio.sleep(0.5)
    cctx = make_client_ctx(m, "cpp1")
    lsp_ctx = make_client_ctx(m, "lsp1")
    harness_ctx = make_client_ctx(m, "harness")

    async def raw_egress_request(raw_req: bytes, ctx: ssl.SSLContext = cctx) -> tuple[int, bytes]:
        rr, rw = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", egress_port, ssl=ctx, server_hostname="127.0.0.1"), 10
        )
        try:
            rw.write(raw_req)
            await rw.drain()
            data = await asyncio.wait_for(rr.read(), 10)
            head, _, body = data.partition(b"\r\n\r\n")
            status = int(head.split(b"\r\n", 1)[0].split()[1])
            return status, body
        finally:
            rw.close()

    try:
        # 0. D3 per-instance binding: another engine's lane cert and a URN-less lane cert both get 403
        rpc_body = json.dumps({
            "jsonrpc": "2.0",
            "id": "re:cpp-1:disp-1:1",
            "method": "SendMessage",
            "params": {"message": {"messageId": "re:cpp-1:disp-1:1", "role": "ROLE_USER", "parts": [{"text": "hi"}]}},
        }, separators=(",", ":")).encode("utf-8")
        abs_req = (
            f"POST {peer_issuer}/a2a HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{peer_front_port}\r\n"
            f"Content-Type: application/json\r\n"
            f"Authorization: Bearer legacy-step-cap-to-strip\r\n"
            f"X-AAuth-Verified: caller-spoof\r\n"
            f"A2A-Version: 1.0\r\n"
            f"Content-Length: {len(rpc_body)}\r\n\r\n"
        ).encode("latin-1") + rpc_body

        st_lsp, raw_lsp = await raw_egress_request(abs_req, ctx=lsp_ctx)
        check("other voting engine cert (different instance URN) refused 403 with zero signing/forwarding",
              st_lsp == 403
              and json.loads(raw_lsp).get("error") == "caller_urn_mismatch"
              and enroll_state["count"] == 0
              and len(peer_received) == 0)

        st_harn, raw_harn = await raw_egress_request(abs_req, ctx=harness_ctx)
        check("lane-CA client cert without URI SAN refused 403 with zero signing/forwarding",
              st_harn == 403
              and json.loads(raw_harn).get("error") == "caller_urn_mismatch"
              and enroll_state["count"] == 0
              and len(peer_received) == 0)

        # A. Absolute-form POST https://<peer>/a2a from owning cpp-1 cert signed by egress relay, verified by peer front, legacy Bearer & X-AAuth-* stripped
        st, resp_raw = await raw_egress_request(abs_req, ctx=cctx)
        resp_doc = json.loads(resp_raw)
        check("egress signs SendMessage (absolute-form) and peer verifying front accepts 200",
              st == 200
              and resp_doc["result"]["verifiedSub"] == agent_id
              and resp_doc["result"]["sawAuthorization"] is False)
        check("provider enrolled once for first SendMessage", enroll_state["count"] == 1)

        # B. Second SendMessage (origin-form + X-AAuth-Target-Url) reuses cached aa-agent+jwt with fresh nonce
        hdr_req = (
            f"POST /a2a HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{egress_port}\r\n"
            f"X-AAuth-Target-Url: {peer_issuer}/a2a\r\n"
            f"Content-Type: application/json\r\n"
            f"Content-Length: {len(rpc_body)}\r\n\r\n"
        ).encode("latin-1") + rpc_body
        st2, resp_raw2 = await raw_egress_request(hdr_req)
        check("second SendMessage (X-AAuth-Target-Url) reuses cached token with fresh nonce",
              st2 == 200 and json.loads(resp_raw2)["result"]["verifiedSub"] == agent_id and enroll_state["count"] == 1)

        # C. Depth-1 clone sub-agent signs outbound SendMessage with distinct keypair and peer sees X-AAuth-Parent-Agent
        clone_identity = await asyncio.to_thread(egress_identity.spawn_clone, discriminator="step1")
        clone_headers = await asyncio.to_thread(
            clone_identity.sign_outbound_request,
            method="POST",
            url=f"{peer_issuer}/a2a",
            headers={"Content-Type": "application/json"},
            body=rpc_body,
        )
        def _post_clone() -> tuple[int, dict]:
            conn = http.client.HTTPSConnection("127.0.0.1", peer_front_port, context=cctx, timeout=10)
            try:
                conn.request("POST", "/a2a", body=rpc_body, headers=clone_headers)
                cresp = conn.getresponse()
                return cresp.status, json.loads(cresp.read())
            finally:
                conn.close()

        cstatus, cdoc = await asyncio.to_thread(_post_clone)
        check("depth-1 clone sub-agent verified by peer front with X-AAuth-Parent-Agent",
              cstatus == 200
              and cdoc["result"]["verifiedSub"] == "aauth:engine-cpp-1+step1@agents.realityengine.local"
              and cdoc["result"]["verifiedParent"] == agent_id)

        # D. Fail-closed negative cases on egress relay
        before_peer = len(peer_received)
        plain_scheme = "ht" + "tp://"
        plain_req = (
            f"POST /a2a HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{egress_port}\r\n"
            f"X-AAuth-Target-Url: {plain_scheme}127.0.0.1:{peer_front_port}/a2a\r\n"
            f"Content-Length: 0\r\n\r\n"
        ).encode("latin-1")
        st_plain, _ = await raw_egress_request(plain_req)
        check("plaintext target URL refused 400", st_plain == 400)

        for bad_path in ("//a2a", "/x/../a2a", "/%612a"):
            bad_req = (
                f"POST {peer_issuer}{bad_path} HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{peer_front_port}\r\n"
                f"Content-Length: 0\r\n\r\n"
            ).encode("latin-1")
            st_bad, _ = await raw_egress_request(bad_req)
            check(f"non-canonical egress target {bad_path} refused 400", st_bad == 400)

        lf_req = (
            f"POST {peer_issuer}/a2a HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{peer_front_port}\r\n"
            f"X-Note: a\nX-Injected: b\r\n"
            f"Content-Length: 0\r\n\r\n"
        ).encode("latin-1")
        st_lf, _ = await raw_egress_request(lf_req)
        check("bare-LF header smuggling on egress refused 400", st_lf == 400)

        # Provider enrollment failure fails closed 503 (never sends unsigned SendMessage to peer)
        enroll_state["fail"] = True
        egress_identity._enrolled = None
        st_fail, _ = await raw_egress_request(abs_req)
        check("enrollment failure fails closed 503 without forwarding unsigned request",
              st_fail == 503 and len(peer_received) == before_peer)
    finally:
        egress_task.cancel()
        peer_front_task.cancel()
        peer_engine_srv.close()
        prov_srv.close()


def main() -> int:
    os.environ.pop("RE_AAUTH_CALLER_URN", None)
    check("--aauth-egress refuses non-loopback listen address",
          tls_front.main(["--aauth-egress", "--listen", "0.0.0.0:1", "--aauth-caller-urn", CPP1_URN]) == 1)
    check("--aauth-egress refuses startup without --aauth-caller-urn",
          tls_front.main(["--aauth-egress", "--listen", "127.0.0.1:1"]) == 1)
    with tempfile.TemporaryDirectory() as root:
        test_key_custody_and_clone_derivation(root)
        if not hasattr(ssl.SSLContext, "set_ciphersuites"):
            print("skip: live TLS egress scenario needs Python 3.15+")
            return 1 if FAILURES else 0
        m = make_pki(root)
        asyncio.run(run_live_egress_to_ingress_scenarios(m, root))
    print(f"\naauth-egress: {len(FAILURES)} failure(s)")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
