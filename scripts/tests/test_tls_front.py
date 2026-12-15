#!/usr/bin/env python3
"""tls_front.py (RealityEngine_GO#6): the profile in front, TLS behind, nothing plaintext.

A throwaway CA (re_pki.py under a temporary RE_PKI_DIR, a named test fixture)
issues a service certificate and a client certificate. An upstream TLS 1.3 +
mTLS echo server that also accepts TLS_AES_128_GCM_SHA256 stands in for a Go
listener; the front sits before it. Checks:

- material is all or nothing, and an upstream off loopback is refused;
- a lane client reaches the upstream through the front;
- the front refuses a client without a certificate, TLS 1.2, and a suite
  outside the profile, which the upstream itself would have accepted;
- the front asks for the profile's signature schemes in its CertificateRequest,
  and offers them in its ClientHello upstream (RealityEngine_Scala#272), read
  with the openssl CLI;
- --egress (RealityEngine_GO#76): a CONNECT over the loopback mTLS hop reaches a
  peer at the profile (its ClientHello offers the profile's signature list,
  read by openssl s_server -www), and the relay answers anything else 405,
  a malformed target 400, an unreachable peer 502, and listens on loopback only.
Starts nothing beyond loopback listeners in this process.
"""

from __future__ import annotations

import asyncio
import os
import socket
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / "lib"
sys.path.insert(0, str(LIB))
import tls_front  # noqa: E402  # pyright: ignore[reportMissingImports]

FAILURES: list[str] = []
OPENSSL = next((p for p in ("/opt/homebrew/opt/openssl@3/bin/openssl", "/usr/local/opt/openssl@3/bin/openssl")
                if os.access(p, os.X_OK)), "openssl")


def check(name: str, cond: bool) -> None:
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAILURES.append(name)


def pki(root: str) -> dict[str, str]:
    env = {**os.environ, "RE_PKI_DIR": root}
    run = lambda *a: subprocess.run([sys.executable, str(LIB / "re_pki.py"), *a], env=env, check=True,  # noqa: E731
                                    capture_output=True, text=True)
    run("init")
    run("issue", "svc", "--kind", "both", "--dns", "localhost", "--ip", "127.0.0.1")
    run("issue", "client", "--kind", "client")
    issued, ca = Path(root) / "issued", Path(root) / "ca"
    return {"cert": str(issued / "svc" / "chain.pem"), "key": str(issued / "svc" / "key.pem"),
            "ca": str(ca / "ca.crt"), "crl": str(ca / "ca.crl"),
            "client_cert": str(issued / "client" / "cert.pem"), "client_key": str(issued / "client" / "key.pem")}


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def client_ctx(m: dict[str, str], *, cert: bool = True, tls12: bool = False, suite: str | None = None) -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=m["ca"])
    if tls12:
        ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    else:
        ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    if suite:
        ctx.set_ciphersuites(suite)  # pyright: ignore[reportAttributeAccessIssue]
    if cert:
        ctx.load_cert_chain(m["client_cert"], m["client_key"])
    return ctx


async def attempt(port: int, ctx: ssl.SSLContext) -> bytes | None:
    try:
        r, w = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port, ssl=ctx, server_hostname="127.0.0.1"), 5)
        w.write(b"ping")
        await w.drain()
        data = await asyncio.wait_for(r.read(4), 5)
        w.close()
        return data or None
    except (OSError, ssl.SSLError, asyncio.TimeoutError, ConnectionError):
        return None


# OpenSSL prints some schemes by their legacy names; compare IANA names.
LEGACY = {"ECDSA+SHA256": "ecdsa_secp256r1_sha256", "ECDSA+SHA384": "ecdsa_secp384r1_sha384",
          "ECDSA+SHA512": "ecdsa_secp521r1_sha512", "RSA-PSS+SHA256": "rsa_pss_rsae_sha256",
          "RSA-PSS+SHA384": "rsa_pss_rsae_sha384", "RSA-PSS+SHA512": "rsa_pss_rsae_sha512",
          "RSA+SHA256": "rsa_pkcs1_sha256", "RSA+SHA384": "rsa_pkcs1_sha384", "RSA+SHA512": "rsa_pkcs1_sha512",
          "Ed25519": "ed25519"}


def _sigalgs(text: str, label: str) -> list[str] | None:
    for line in text.splitlines():
        if line.startswith(label):
            return [LEGACY.get(n, n) for n in line[len(label):].strip().split(":")]
    return None


async def requested_sigalgs(port: int, m: dict[str, str]) -> list[str] | None:
    """The CertificateRequest's list, as openssl s_client reports it."""
    proc = await asyncio.create_subprocess_exec(
        OPENSSL, "s_client", "-tls1_3", "-connect", f"127.0.0.1:{port}", "-servername", "localhost",
        "-CAfile", m["ca"], "-cert", m["client_cert"], "-key", m["client_key"],
        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    out, _ = await asyncio.wait_for(proc.communicate(), 10)
    return _sigalgs(out.decode(errors="replace"), "Requested Signature Algorithms:")


async def offered_upstream_sigalgs(material: dict[str, str | None], m: dict[str, str]) -> list[str] | None:
    """The ClientHello's list the front sends upstream, as openssl s_server -www echoes it."""
    port = free_port()
    proc = await asyncio.create_subprocess_exec(
        OPENSSL, "s_server", "-tls1_3", "-accept", f"127.0.0.1:{port}", "-cert", m["cert"], "-key", m["key"],
        "-CAfile", m["ca"], "-Verify", "1", "-www",
        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        page = b""
        for _ in range(50):
            try:
                r, w = await asyncio.open_connection("127.0.0.1", port, ssl=tls_front.upstream_context(material),
                                                     server_hostname="127.0.0.1")
            except OSError:
                await asyncio.sleep(0.1)
                continue
            w.write(b"GET / HTTP/1.0\r\n\r\n")
            await w.drain()
            page = await asyncio.wait_for(r.read(), 10)
            w.close()
            break
        return _sigalgs(page.decode(errors="replace"), "Signature Algorithms:")
    finally:
        proc.kill()
        await proc.wait()


async def connect_through(relay_port: int, m: dict[str, str], line: bytes) -> tuple[bytes, asyncio.StreamReader | None, asyncio.StreamWriter | None]:
    """Send one request line over the loopback hop; the relay's status line, and the open stream on 200."""
    r, w = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", relay_port, ssl=client_ctx(m),
                                                          server_hostname="127.0.0.1"), 5)
    w.write(line)
    await w.drain()
    head = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 10)
    status = head.split(b"\r\n", 1)[0]
    if b" 200 " in status:
        return status, r, w
    w.close()
    return status, None, None


async def egress_scenario(m: dict[str, str]) -> None:
    relay_port = free_port()
    task = asyncio.create_task(tls_front.serve_egress(("127.0.0.1", relay_port), None))
    peer_port = free_port()
    peer = await asyncio.create_subprocess_exec(
        OPENSSL, "s_server", "-tls1_3", "-accept", f"127.0.0.1:{peer_port}", "-cert", m["cert"], "-key", m["key"],
        "-CAfile", m["ca"], "-Verify", "1", "-www",
        stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    await asyncio.sleep(0.8)
    try:
        status, r, w = await connect_through(relay_port, m, f"CONNECT 127.0.0.1:{peer_port} HTTP/1.1\r\nHost: 127.0.0.1:{peer_port}\r\n\r\n".encode())
        check("egress: a CONNECT to a lane peer is established", r is not None and w is not None)
        if r is not None and w is not None:
            w.write(b"GET / HTTP/1.0\r\n\r\n")
            await w.drain()
            page = (await asyncio.wait_for(r.read(), 10)).decode(errors="replace")
            w.close()
            profile = [LEGACY.get(n, n) for n in tls_front.PROFILE_SIGALGS.split(":")]
            check("egress: the peer sees the profile's signature schemes, in order", _sigalgs(page, "Signature Algorithms:") == profile)
            check("egress: the peer sees TLS 1.3 at a profile suite",
                  "TLSv1.3" in page and any(c in page for c in tls_front.profile_tls()[0]))
        status, _, _ = await connect_through(relay_port, m, b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        check("egress: anything but CONNECT is answered 405", b" 405 " in status)
        status, _, _ = await connect_through(relay_port, m, b"CONNECT no-port HTTP/1.1\r\n\r\n")
        check("egress: a malformed target is answered 400", b" 400 " in status)
        dead = free_port()
        status, _, _ = await connect_through(relay_port, m, f"CONNECT 127.0.0.1:{dead} HTTP/1.1\r\n\r\n".encode())
        check("egress: an unreachable peer is answered 502", b" 502 " in status)
        check("egress: the hop refuses a client without a lane certificate",
              await attempt(relay_port, client_ctx(m, cert=False)) is None)
    finally:
        peer.kill()
        await peer.wait()
        task.cancel()


async def scenario(m: dict[str, str]) -> None:
    material = {"cert": m["cert"], "key": m["key"], "ca": m["ca"], "crl": m["crl"]}
    # The upstream: TLS 1.3 + mTLS, any TLS 1.3 suite, as a Go listener behaves.
    up_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    up_ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    up_ctx.load_cert_chain(m["cert"], m["key"])
    up_ctx.load_verify_locations(cafile=m["ca"])
    up_ctx.verify_mode = ssl.CERT_REQUIRED

    async def echo(r, w):
        w.write(await r.read(4))
        await w.drain()
        w.close()

    upstream = await asyncio.start_server(echo, "127.0.0.1", 0, ssl=up_ctx)
    up_port = upstream.sockets[0].getsockname()[1]
    front_port = free_port()
    os.environ.update({"RE_TLS_CERT": m["cert"], "RE_TLS_KEY": m["key"], "RE_TLS_CA": m["ca"], "RE_TLS_CRL": m["crl"]})
    task = asyncio.create_task(tls_front.serve(("127.0.0.1", front_port), ("127.0.0.1", up_port), None))
    await asyncio.sleep(0.5)
    try:
        aes128 = "TLS_AES_128_GCM_SHA256"
        check("the upstream alone accepts a suite outside the profile (the defect the front exists for)",
              await attempt(up_port, client_ctx(m, suite=aes128)) == b"ping")
        check("a lane client reaches the upstream through the front",
              await attempt(front_port, client_ctx(m)) == b"ping")
        check("the front refuses a client without a certificate", await attempt(front_port, client_ctx(m, cert=False)) is None)
        check("the front refuses TLS 1.2", await attempt(front_port, client_ctx(m, tls12=True)) is None)
        check("the front refuses a suite outside the profile", await attempt(front_port, client_ctx(m, suite=aes128)) is None)
        profile = [LEGACY.get(n, n) for n in tls_front.PROFILE_SIGALGS.split(":")]
        check("the front asks for the profile's signature schemes, in order",
              await requested_sigalgs(front_port, m) == profile)
        check("the front offers the profile's signature schemes upstream, in order",
              await offered_upstream_sigalgs(material, m) == profile)
        ctx = tls_front.server_context(material)
        check("the front offers only the profile's TLS 1.3 suites",
              {c["name"] for c in ctx.get_ciphers() if c["protocol"] == "TLSv1.3"} <= set(tls_front.profile_tls()[0]))
    finally:
        task.cancel()
        upstream.close()


def main() -> int:
    for k in ("RE_TLS_CERT", "RE_TLS_KEY", "RE_TLS_CA", "RE_TLS_CRL"):
        os.environ.pop(k, None)
    try:
        tls_front.material()
        check("missing material refuses", False)
    except tls_front.FrontError:
        check("missing material refuses", True)
    try:
        tls_front.loopback("192.0.2.1:8443")
        check("an upstream off loopback is refused", False)
    except tls_front.FrontError:
        check("an upstream off loopback is refused", True)
    check("localhost reads as 127.0.0.1", tls_front.loopback("localhost:1") == ("127.0.0.1", 1))
    # The public side is reachable where the peer is (#892): any IP address.
    check("the public side may listen on every interface", tls_front.address("0.0.0.0:8443") == ("0.0.0.0", 8443))
    check("the public side may listen on a host address", tls_front.address("192.0.2.1:8443") == ("192.0.2.1", 8443))
    try:
        tls_front.address("not-an-address:8443")
        check("a public side that is not an IP address is refused", False)
    except tls_front.FrontError:
        check("a public side that is not an IP address is refused", True)
    if not hasattr(ssl.SSLContext, "set_ciphersuites"):
        print("skip: this Python cannot set TLS 1.3 suites (needs 3.15+)")
        return 0 if not FAILURES else 1
    check("egress: --egress listens on loopback only", tls_front.main(["--egress", "--listen", "0.0.0.0:1"]) == 1)
    with tempfile.TemporaryDirectory() as root:
        m = pki(root)
        asyncio.run(scenario(m))
        os.environ.update({"RE_TLS_CERT": m["cert"], "RE_TLS_KEY": m["key"], "RE_TLS_CA": m["ca"], "RE_TLS_CRL": m["crl"]})
        asyncio.run(egress_scenario(m))
    print(f"\n{len(FAILURES)} failure(s)")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
