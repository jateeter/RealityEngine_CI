#!/usr/bin/env python3
"""An OpenSSL front for a Go listener: the profile on the public port (RealityEngine_GO#6).

Go's crypto/tls has no TLS 1.3 suite setting, so a Go listener also accepts
TLS_AES_128_GCM_SHA256, which config/transport-profile.json does not. The
suite's pattern for Go services (docs/TRANSPORT_SECURITY.md, 2026-11-12) keeps
the Go listener on loopback and puts an OpenSSL front on the public port. This
is that front for a native process, as lib/obs_front_conf.py's nginx is for
the observability containers:

- the public side is TLS 1.3 only, the profile's AEAD suites and groups
  (X25519MLKEM768 where OpenSSL 3.5+ offers it), a client certificate from
  the lane CA required, and the CRL checked;
- the upstream side is a TLS 1.3 client with the same certificate, verifying
  the Go listener against the lane CA, its address and the CRL. The upstream
  must be a loopback address. Nothing is plaintext on either hop.

The public side may listen on any address: loopback, a host address, or every
interface (0.0.0.0), because it is the profile-compliant listener a peer reaches,
on the lane where the peer is, such as localAI's containers at the host's LAN
address (#892). Only the upstream, the Go listener whose TLS 1.3 suites cannot be
restricted, has to stay on loopback.

It relays bytes, not HTTP, so streams pass through as they are produced.

--egress is the same front facing the other way (RealityEngine_GO#76; owner,
2026-12-14). Go's crypto/tls cannot set the signature schemes its ClientHello
offers either, so on the lane a Go process does not open TLS to a peer itself:
it sends `CONNECT host:port` to this relay over a loopback mTLS hop
(RE_TLS_EGRESS, RealityEngine_GO internal/lanetls), and the relay opens the
TLS to the peer at the profile, presenting the instance certificate and
verifying the peer against the lane CA, its name and the CRL. It listens on
loopback only, since it holds the instance's key, and answers anything but a
CONNECT with 405.

    tls_front.py --listen HOST:PORT --upstream 127.0.0.1:PORT [--pid-file PATH]

Material comes from the runtime contract, all of RE_TLS_CERT, RE_TLS_KEY and
RE_TLS_CA required and RE_TLS_CRL checked when set: the front has no
plaintext mode and no unverified mode.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import ipaddress
import json
import os
import re
import signal
import ssl
import sys
import urllib.parse
from pathlib import Path

LIB_DIR = Path(__file__).resolve().parent
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

import aauth_egress  # noqa: E402
import aauth_front  # noqa: E402

PROFILE = Path(__file__).resolve().parents[2] / "config" / "transport-profile.json"
# The profile's TLS 1.3 signature schemes, in OpenSSL's names: the lifecycle
# library's transport-profile/signature-algorithms entry (owner, 2026-12-14),
# which scripts/check-transport-signatures.py holds this constant to. Set as
# both lists, as C++ does: what this end signs with and offers in its
# ClientHello, and what it asks for in its CertificateRequest. Without it the
# front offered OpenSSL's default list, ML-DSA, SLH-DSA and brainpool among
# them, on go-1's lane ports (RealityEngine_Scala#272, RealityEngine_GO#76).
PROFILE_SIGALGS = "ECDSA+SHA256:ECDSA+SHA384:ECDSA+SHA512:ed25519:rsa_pss_rsae_sha256:rsa_pss_rsae_sha384:rsa_pss_rsae_sha512:RSA+SHA256:RSA+SHA384:RSA+SHA512"
_CHUNK = 64 * 1024
_MAX_HTTP_HEADER_BYTES = 64 * 1024
_MAX_HTTP_BODY_BYTES = 16 * 1024 * 1024
_HTTP_REASON = {
    200: "OK",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    405: "Method Not Allowed",
    413: "Payload Too Large",
    501: "Not Implemented",
    502: "Bad Gateway",
    503: "Service Unavailable",
}
_RFC9110_TOKEN_RE = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
_SINGLETON_HEADERS = frozenset({
    "host",
    "content-length",
    "content-type",
    "content-digest",
    "signature-key",
    "signature-input",
    "signature",
    "authorization",
})


class _HttpParseError(ValueError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


def _has_ctl(text: str, *, allow_htab: bool = False) -> bool:
    for ch in text:
        o = ord(ch)
        if o == 0x7F or (o < 0x20 and not (allow_htab and o == 0x09)):
            return True
    return False


def _validate_canonical_origin_target(target: str) -> str:
    """Validate that an HTTP request-target is a canonical origin-form path[?query].

    Rejects anything that could cause front/engine routing disagreement:
    non-origin form, `//`, `.`/`..` dot segments, `%`-encoding in path, `;`
    path parameters, `\\`, `#`, whitespace, or control characters.
    Returns the validated path component.
    """
    if not target or not target.startswith("/") or target.startswith("//"):
        raise _HttpParseError(400, "request target must be canonical origin-form")
    if "#" in target or "\\" in target or _has_ctl(target) or any(c in (" ", "\t") for c in target):
        raise _HttpParseError(400, "illegal characters in request target")
    path_part = target.split("?", 1)[0]
    if "//" in path_part or "%" in path_part or ";" in path_part:
        raise _HttpParseError(400, "non-canonical path in request target")
    segments = path_part.split("/")
    for seg in segments[1:]:
        if seg in (".", ".."):
            raise _HttpParseError(400, "dot segment forbidden in request target")
    return path_part


class FrontError(RuntimeError):
    """The front cannot hold the profile with what it was given."""


def material() -> dict[str, str | None]:
    names = ("RE_TLS_CERT", "RE_TLS_KEY", "RE_TLS_CA")
    found = {n: os.environ.get(n, "") for n in names}
    missing = [n for n, v in found.items() if not v or not os.path.isfile(v)]
    if missing:
        raise FrontError(", ".join(missing) + " unset or not a file; the front has no plaintext mode")
    crl = os.environ.get("RE_TLS_CRL") or None
    if crl and not os.path.isfile(crl):
        raise FrontError(f"RE_TLS_CRL names {crl}, which is not a file")
    return {"cert": found["RE_TLS_CERT"], "key": found["RE_TLS_KEY"], "ca": found["RE_TLS_CA"], "crl": crl}


def profile_tls() -> tuple[list[str], list[str]]:
    """The profile's suites, and its groups in preference order."""
    tls = json.loads(PROFILE.read_text())["tls"]
    groups = tls["keyExchangeGroups"]
    return list(tls["cipherSuites"]), list(groups["preferred"]) + list(groups["fallback"])


def groups_for(groups: list[str], openssl: tuple[int, ...]) -> list[str]:
    """The PQ hybrid needs OpenSSL 3.5+; the fallbacks are always offered."""
    return [g for g in groups if "MLKEM" not in g or openssl >= (3, 5)]


def _harden(ctx: ssl.SSLContext, m: dict[str, str | None]) -> ssl.SSLContext:
    if not all(hasattr(ctx, a) for a in ("set_ciphersuites", "set_groups", "set_server_sigalgs", "set_client_sigalgs")):
        raise FrontError("this Python cannot set TLS 1.3 suites, groups and signature schemes (needs Python 3.15+)")
    suites, groups = profile_tls()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    ctx.set_ciphersuites(":".join(suites))  # pyright: ignore[reportAttributeAccessIssue]
    ctx.set_groups(":".join(groups_for(groups, ssl.OPENSSL_VERSION_INFO)))  # pyright: ignore[reportAttributeAccessIssue]
    ctx.set_server_sigalgs(PROFILE_SIGALGS)  # pyright: ignore[reportAttributeAccessIssue]
    ctx.set_client_sigalgs(PROFILE_SIGALGS)  # pyright: ignore[reportAttributeAccessIssue]
    ctx.load_cert_chain(m["cert"], m["key"])  # type: ignore[arg-type]
    ctx.load_verify_locations(cafile=m["ca"])
    ctx.verify_mode = ssl.CERT_REQUIRED
    if m["crl"]:
        ctx.load_verify_locations(cafile=m["crl"])
        ctx.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
    return ctx


def server_context(m: dict[str, str | None]) -> ssl.SSLContext:
    return _harden(ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER), m)


def upstream_context(m: dict[str, str | None]) -> ssl.SSLContext:
    ctx = _harden(ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT), m)
    ctx.check_hostname = True
    return ctx


def address(spec: str) -> tuple[str, int]:
    """host:port for the public side: any IP address, or localhost."""
    host, sep, port = spec.rpartition(":")
    if not sep or not port.isdigit():
        raise FrontError(f"{spec!r} is not host:port")
    host = host.strip("[]")
    if host == "localhost":
        host = "127.0.0.1"
    try:
        ipaddress.ip_address(host)
    except ValueError:
        raise FrontError(f"{host!r} is not an IP address") from None
    return host, int(port)


def target(spec: str) -> tuple[str, int]:
    """host:port a CONNECT names: a DNS name or an IP address, and a port."""
    host, sep, port = spec.rpartition(":")
    host = host.strip("[]")
    if not sep or not host or not port.isdigit() or not 0 < int(port) < 65536:
        raise FrontError(f"{spec!r} is not host:port")
    if any(c.isspace() or c in "/@" for c in host):
        raise FrontError(f"{host!r} is not a host")
    return host, int(port)


def loopback(spec: str) -> tuple[str, int]:
    """host:port for the upstream Go listener, which must stay on loopback."""
    host, port = address(spec)
    if not ipaddress.ip_address(host).is_loopback:
        raise FrontError(f"{host} is not a loopback address; the Go listener stays on loopback")
    return host, port


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(_CHUNK):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.IncompleteReadError, OSError, ssl.SSLError):
        pass
    finally:
        with contextlib.suppress(OSError, RuntimeError, ssl.SSLError):
            writer.close()


async def _relay(client_r, client_w, upstream: tuple[str, int], up_ctx: ssl.SSLContext) -> None:
    try:
        up_r, up_w = await asyncio.open_connection(*upstream, ssl=up_ctx, server_hostname=upstream[0])
    except (OSError, ssl.SSLError) as exc:
        print(f"tls_front: upstream {upstream[0]}:{upstream[1]} refused: {exc}", file=sys.stderr)
        client_w.close()
        return
    await asyncio.gather(_pipe(client_r, up_w), _pipe(up_r, client_w))


async def _answer(w: asyncio.StreamWriter, status: str) -> None:
    with contextlib.suppress(OSError, RuntimeError, ssl.SSLError, ConnectionError):
        w.write(f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
        await w.drain()
        w.close()


async def _egress(client_r, client_w, up_ctx: ssl.SSLContext) -> None:
    """One CONNECT: the peer at the profile, then bytes both ways."""
    try:
        head = await asyncio.wait_for(client_r.readuntil(b"\r\n\r\n"), 10)
    except (asyncio.LimitOverrunError, asyncio.IncompleteReadError, asyncio.TimeoutError,
            ConnectionError, OSError, ssl.SSLError):
        await _answer(client_w, "400 Bad Request")
        return
    parts = head.split(b"\r\n", 1)[0].decode("latin-1").split()
    if len(parts) != 3 or parts[0] != "CONNECT" or not parts[2].startswith("HTTP/1."):
        await _answer(client_w, "405 Method Not Allowed")
        return
    try:
        host, port = target(parts[1])
    except FrontError:
        await _answer(client_w, "400 Bad Request")
        return
    try:
        up_r, up_w = await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=up_ctx, server_hostname=host), 15)
    except (OSError, ssl.SSLError, asyncio.TimeoutError) as exc:
        print(f"tls_front: egress to {host}:{port} refused: {exc}", file=sys.stderr)
        await _answer(client_w, "502 Bad Gateway")
        return
    client_w.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
    await client_w.drain()
    await asyncio.gather(_pipe(client_r, up_w), _pipe(up_r, client_w))


async def serve_egress(listen: tuple[str, int], pid_file: str | None) -> None:
    m = material()
    srv_ctx, up_ctx = server_context(m), upstream_context(m)
    server = await asyncio.start_server(lambda r, w: _egress(r, w, up_ctx), *listen, ssl=srv_ctx)
    if pid_file:
        Path(pid_file).write_text(f"{os.getpid()}\n")
    print(f"tls_front: egress relay on https://{listen[0]}:{listen[1]} (CONNECT host:port)", flush=True)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    async with server:
        await stop.wait()


async def serve(listen: tuple[str, int], upstream: tuple[str, int], pid_file: str | None) -> None:
    m = material()
    srv_ctx, up_ctx = server_context(m), upstream_context(m)
    server = await asyncio.start_server(lambda r, w: _relay(r, w, upstream, up_ctx), *listen, ssl=srv_ctx)
    if pid_file:
        Path(pid_file).write_text(f"{os.getpid()}\n")
    print(f"tls_front: https://{listen[0]}:{listen[1]} -> https://{upstream[0]}:{upstream[1]}", flush=True)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    async with server:
        await stop.wait()


async def _send_http_json(
    w: asyncio.StreamWriter,
    status_code: int,
    payload: dict,
    extra_headers: dict[str, str] | None = None,
) -> None:
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    reason = _HTTP_REASON.get(status_code, "Error")
    lines = [
        f"HTTP/1.1 {status_code} {reason}",
        "Content-Type: application/json",
        f"Content-Length: {len(body)}",
        "Connection: close",
    ]
    for k, v in (extra_headers or {}).items():
        lines.append(f"{k}: {v}")
    raw = ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + body
    with contextlib.suppress(OSError, RuntimeError, ssl.SSLError, ConnectionError):
        w.write(raw)
        await w.drain()
        w.close()


async def _read_chunked_body(r: asyncio.StreamReader) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        size_line = await asyncio.wait_for(r.readuntil(b"\r\n"), 15)
        size_str = size_line[:-2].split(b";", 1)[0].strip()
        size = int(size_str, 16)
        if size < 0 or total + size > _MAX_HTTP_BODY_BYTES:
            raise ValueError("chunked body exceeds limit")
        if size == 0:
            # Consume trailing headers ending with CRLF.
            while True:
                trailer = await asyncio.wait_for(r.readuntil(b"\r\n"), 15)
                if trailer == b"\r\n":
                    break
            break
        data = await asyncio.wait_for(r.readexactly(size), 15)
        crlf = await asyncio.wait_for(r.readexactly(2), 15)
        if crlf != b"\r\n":
            raise ValueError("malformed chunk terminator")
        chunks.append(data)
        total += size
    return b"".join(chunks)


async def _read_http_request(
    r: asyncio.StreamReader,
    *,
    allow_absolute_https: bool = False,
) -> tuple[str, str, list[tuple[str, str]], dict[str, str], bytes]:
    head = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 15)
    if len(head) > _MAX_HTTP_HEADER_BYTES:
        raise _HttpParseError(400, "HTTP header block too large")
    lines = head[:-4].decode("latin-1").split("\r\n")
    req_line = lines[0]
    if _has_ctl(req_line):
        raise _HttpParseError(400, "control character in HTTP request line")
    req_parts = req_line.split(" ")
    if len(req_parts) != 3 or not _RFC9110_TOKEN_RE.match(req_parts[0]) or not req_parts[2].startswith("HTTP/1."):
        raise _HttpParseError(400, "malformed HTTP request line")
    method, target = req_parts[0].upper(), req_parts[1]
    if allow_absolute_https and target.startswith("https://"):
        if "#" in target or "\\" in target or _has_ctl(target) or any(c in (" ", "\t") for c in target):
            raise _HttpParseError(400, "illegal characters in absolute target URL")
        parsed_abs = urllib.parse.urlsplit(target)
        if not parsed_abs.hostname:
            raise _HttpParseError(400, "missing host in absolute target URL")
        abs_origin = (parsed_abs.path or "/") + (f"?{parsed_abs.query}" if parsed_abs.query else "")
        _validate_canonical_origin_target(abs_origin)
    else:
        _validate_canonical_origin_target(target)

    raw_headers: list[tuple[str, str]] = []
    hdr_map: dict[str, str] = {}
    for line in lines[1:]:
        if not line:
            raise _HttpParseError(400, "empty header line")
        if line[0] in (" ", "\t"):
            raise _HttpParseError(400, "obs-fold header continuation forbidden")
        if _has_ctl(line, allow_htab=True):
            raise _HttpParseError(400, "control character (including bare LF/CR) in header line")
        if ":" not in line:
            raise _HttpParseError(400, "malformed HTTP header line")
        k, v = line.split(":", 1)
        # RFC 9110 §5.1 / RFC 9112 §5.1: no whitespace between field-name and colon.
        if not k or not _RFC9110_TOKEN_RE.match(k):
            raise _HttpParseError(400, "invalid HTTP header name")
        v_clean = v.strip(" \t")
        if _has_ctl(v_clean, allow_htab=True):
            raise _HttpParseError(400, "control character in header value")
        kl = k.lower()
        if kl in _SINGLETON_HEADERS and kl in hdr_map:
            raise _HttpParseError(400, f"duplicate singleton header {kl}")
        raw_headers.append((k, v_clean))
        hdr_map[kl] = f"{hdr_map[kl]}, {v_clean}" if kl in hdr_map else v_clean

    body = b""
    has_te = "transfer-encoding" in hdr_map
    has_cl = "content-length" in hdr_map
    if has_te and has_cl:
        raise _HttpParseError(400, "Transfer-Encoding and Content-Length cannot both be present")
    if has_te:
        codings = [c.strip().lower() for c in hdr_map["transfer-encoding"].split(",") if c.strip()]
        if codings != ["chunked"]:
            raise _HttpParseError(501, f"unsupported Transfer-Encoding: {hdr_map['transfer-encoding']}")
        body = await _read_chunked_body(r)
    elif has_cl:
        cl_raw = hdr_map["content-length"]
        if not cl_raw.isdigit():
            raise _HttpParseError(400, "invalid Content-Length")
        cl = int(cl_raw)
        if cl < 0 or cl > _MAX_HTTP_BODY_BYTES:
            raise _HttpParseError(400, "Content-Length out of bounds")
        if cl > 0:
            body = await asyncio.wait_for(r.readexactly(cl), 15)
    return method, target, raw_headers, hdr_map, body


def _parse_protected_paths(cli_paths: list[str] | None) -> tuple[str, ...]:
    raw: list[str] = []
    if cli_paths:
        raw.extend(cli_paths)
    else:
        env_val = os.environ.get("RE_AAUTH_PROTECTED_PATHS", "").strip()
        if env_val:
            raw.extend(p.strip() for p in env_val.split(",") if p.strip())
    if not raw:
        return ("/a2a",)
    out: list[str] = []
    for p in raw:
        norm = p if p.startswith("/") else f"/{p}"
        norm = norm.rstrip("/") or "/"
        if norm not in out:
            out.append(norm)
    return tuple(out)


async def _handle_aauth_http(
    client_r: asyncio.StreamReader,
    client_w: asyncio.StreamWriter,
    upstream: tuple[str, int],
    up_ctx: ssl.SSLContext,
    verifier: aauth_front.AAuthFrontVerifier,
    protected_paths: tuple[str, ...],
) -> None:
    """AAuth verifying HTTP/1.1 front handler (AAUTH-15, CI#1118)."""
    try:
        method, target, raw_headers, hdr_map, body = await _read_http_request(client_r)
    except _HttpParseError as exc:
        err_code = "not_implemented" if exc.status_code == 501 else "bad_request"
        await _send_http_json(client_w, exc.status_code, {"error": err_code, "message": str(exc)})
        return
    except (ValueError, asyncio.LimitOverrunError, asyncio.IncompleteReadError,
            asyncio.TimeoutError, ConnectionError, OSError, ssl.SSLError):
        await _send_http_json(client_w, 400, {"error": "bad_request"})
        return

    path = target.split("?", 1)[0]
    norm_path = path.rstrip("/") or "/"
    norm_path_ci = norm_path.lower()

    # 1. Local AAuth resource metadata discovery (AAUTH_PROFILE §5.2/§5.4).
    if norm_path_ci == "/.well-known/aauth-resource.json":
        if method != "GET":
            await _send_http_json(client_w, 405, {"error": "method_not_allowed"})
            return
        try:
            await _send_http_json(client_w, 200, verifier.resource_metadata())
        except aauth_front.AAuthFrontError as exc:
            await _send_http_json(client_w, exc.status_code, {"error": exc.code, "message": exc.message})
        return

    # 2. Local runtime verification policy (AAUTH_PROFILE §5.5).
    if norm_path_ci == "/aauth/verification-policy":
        if method not in ("GET", "PUT"):
            await _send_http_json(client_w, 405, {"error": "method_not_allowed"})
            return
        try:
            verifier.authorize_policy_request(hdr_map)
        except aauth_front.AAuthFrontError as exc:
            await _send_http_json(client_w, exc.status_code, {"error": exc.code, "message": exc.message})
            return
        if method == "GET":
            await _send_http_json(client_w, 200, verifier.get_policy())
            return
        try:
            patch = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            await _send_http_json(client_w, 400, {"error": "invalid_input", "message": "invalid JSON body"})
            return
        try:
            updated = verifier.set_policy(patch)
        except aauth_front.AAuthFrontError as exc:
            await _send_http_json(client_w, exc.status_code, {"error": exc.code, "message": exc.message})
            return
        await _send_http_json(client_w, 200, updated)
        return

    # 3. Protected routes (matched case-insensitively on canonical path) or any AAuth headers.
    has_aauth_headers = any(k in hdr_map for k in ("signature-key", "signature-input", "signature"))
    is_protected = any(
        norm_path_ci == p.lower() or (p != "/" and norm_path_ci.startswith(f"{p.lower()}/"))
        for p in protected_paths
    )

    injected_headers: dict[str, str] = {}
    if is_protected or has_aauth_headers:
        try:
            identity = await asyncio.to_thread(
                verifier.verify_request,
                method=method,
                target=target,
                headers=hdr_map,
                body=body,
            )
        except aauth_front.AAuthFrontError as exc:
            await _send_http_json(
                client_w,
                exc.status_code,
                {"error": exc.code, "message": exc.message},
                extra_headers=exc.challenge_headers() if exc.status_code == 401 else None,
            )
            return
        injected_headers = identity.forwarded_headers()

    # Always strip client-supplied X-AAuth-* headers before forwarding upstream.
    fwd_headers: list[tuple[str, str]] = [
        (k, v)
        for k, v in raw_headers
        if not k.lower().startswith("x-aauth-")
        and k.lower() not in ("connection", "transfer-encoding", "content-length")
    ]
    for k, v in injected_headers.items():
        fwd_headers.append((k, v))
    fwd_headers.append(("Content-Length", str(len(body))))
    fwd_headers.append(("Connection", "close"))

    try:
        up_r, up_w = await asyncio.wait_for(
            asyncio.open_connection(*upstream, ssl=up_ctx, server_hostname=upstream[0]),
            15,
        )
    except (OSError, ssl.SSLError, asyncio.TimeoutError) as exc:
        print(f"tls_front: upstream {upstream[0]}:{upstream[1]} refused: {exc}", file=sys.stderr)
        await _send_http_json(client_w, 502, {"error": "bad_gateway"})
        return

    req_head = (
        f"{method} {target} HTTP/1.1\r\n"
        + "\r\n".join(f"{k}: {v}" for k, v in fwd_headers)
        + "\r\n\r\n"
    ).encode("latin-1")
    try:
        up_w.write(req_head + body)
        await up_w.drain()
    except (ConnectionError, OSError, ssl.SSLError):
        with contextlib.suppress(OSError, RuntimeError, ssl.SSLError):
            up_w.close()
        await _send_http_json(client_w, 502, {"error": "bad_gateway"})
        return

    await _pipe(up_r, client_w)
    with contextlib.suppress(OSError, RuntimeError, ssl.SSLError):
        up_w.close()


def _peer_uri_sans(w: asyncio.StreamWriter) -> list[str]:
    """Return all URI Subject Alternative Names from the peer's verified TLS certificate."""
    ssl_obj = w.get_extra_info("ssl_object")
    if ssl_obj is None:
        return []
    cert = ssl_obj.getpeercert()
    if not isinstance(cert, dict):
        return []
    return [val for kind, val in cert.get("subjectAltName", ()) if kind == "URI" and isinstance(val, str)]


async def _handle_aauth_egress(
    client_r: asyncio.StreamReader,
    client_w: asyncio.StreamWriter,
    up_ctx: ssl.SSLContext,
    identity: aauth_egress.AAuthEgressIdentity,
    caller_urn: str,
) -> None:
    """AAuth signing egress HTTP/1.1 forward relay (AAUTH-16, CI#1119).

    Requires the loopback mTLS caller's verified client certificate to carry the
    exact configured instance URI SAN (`caller_urn`, e.g. `urn:uuid:<uuid>`, D3)
    before reading/signing any request; any other lane-CA certificate is refused
    with `403 Forbidden`. Accepts absolute `https://` request-targets or
    origin-form paired with `X-AAuth-Target-Url: https://...`, signs with the
    engine instance's `aa-agent+jwt` + Ed25519 keypair under RFC 9421 + RFC 9530
    + Signature-Key, and forwards over TLS 1.3 + mTLS at the transport profile.
    Fails closed (`503`) if enrollment or signing fails — never forwards unsigned.
    """
    try:
        method, target, raw_headers, hdr_map, body = await _read_http_request(
            client_r, allow_absolute_https=True
        )
    except _HttpParseError as exc:
        err_code = "not_implemented" if exc.status_code == 501 else "bad_request"
        await _send_http_json(client_w, exc.status_code, {"error": err_code, "message": str(exc)})
        return
    except (ValueError, asyncio.LimitOverrunError, asyncio.IncompleteReadError,
            asyncio.TimeoutError, ConnectionError, OSError, ssl.SSLError):
        await _send_http_json(client_w, 400, {"error": "bad_request"})
        return

    # D3 per-instance binding: only the owning engine instance certificate may use this relay.
    peer_uris = _peer_uri_sans(client_w)
    if caller_urn not in peer_uris:
        await _send_http_json(
            client_w,
            403,
            {
                "error": "caller_urn_mismatch",
                "message": "client certificate URI SAN does not match configured engine instance URN",
            },
        )
        return

    if method == "CONNECT":
        await _send_http_json(client_w, 405, {"error": "method_not_allowed", "message": "use HTTP request form with --aauth-egress"})
        return

    if target.startswith("https://"):
        full_url = target
    else:
        hdr_target = hdr_map.get("x-aauth-target-url", "").strip()
        if not hdr_target or not hdr_target.startswith("https://"):
            await _send_http_json(
                client_w,
                400,
                {"error": "bad_request", "message": "aauth-egress requires https:// target URL"},
            )
            return
        if "#" in hdr_target or "\\" in hdr_target or _has_ctl(hdr_target) or any(c in (" ", "\t") for c in hdr_target):
            await _send_http_json(client_w, 400, {"error": "bad_request", "message": "illegal target URL"})
            return
        parsed_hdr = urllib.parse.urlsplit(hdr_target)
        hdr_origin = (parsed_hdr.path or "/") + (f"?{parsed_hdr.query}" if parsed_hdr.query else "")
        try:
            _validate_canonical_origin_target(hdr_origin)
        except _HttpParseError as exc:
            await _send_http_json(client_w, 400, {"error": "bad_request", "message": str(exc)})
            return
        full_url = hdr_target

    parsed = urllib.parse.urlsplit(full_url)
    peer_host = parsed.hostname
    peer_port = parsed.port or 443
    if not peer_host or not 0 < peer_port < 65536:
        await _send_http_json(client_w, 400, {"error": "bad_request", "message": "invalid target host/port"})
        return
    origin_target = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
    peer_authority = aauth_front.derive_authority(full_url)

    # Filter hop-by-hop, internal routing, and spoofable X-AAuth-* headers before signing.
    base_headers: dict[str, str] = {}
    for k, v in raw_headers:
        kl = k.lower()
        if kl.startswith("x-aauth-") or kl in (
            "connection",
            "proxy-connection",
            "transfer-encoding",
            "content-length",
            "host",
        ):
            continue
        base_headers[k] = v
    base_headers["Host"] = peer_authority

    try:
        signed_headers = await asyncio.to_thread(
            identity.sign_outbound_request,
            method=method,
            url=full_url,
            headers=base_headers,
            body=body,
        )
    except aauth_egress.AAuthEgressError as exc:
        await _send_http_json(client_w, 503, {"error": exc.code, "message": exc.message})
        return

    fwd_headers: list[tuple[str, str]] = [
        (k, v)
        for k, v in signed_headers.items()
        if k.lower() not in ("connection", "transfer-encoding", "content-length")
    ]
    fwd_headers.append(("Content-Length", str(len(body))))
    fwd_headers.append(("Connection", "close"))

    try:
        up_r, up_w = await asyncio.wait_for(
            asyncio.open_connection(peer_host, peer_port, ssl=up_ctx, server_hostname=peer_host),
            15,
        )
    except (OSError, ssl.SSLError, asyncio.TimeoutError) as exc:
        print(f"tls_front: aauth-egress to {peer_host}:{peer_port} refused: {exc}", file=sys.stderr)
        await _send_http_json(client_w, 502, {"error": "bad_gateway"})
        return

    req_head = (
        f"{method} {origin_target} HTTP/1.1\r\n"
        + "\r\n".join(f"{k}: {v}" for k, v in fwd_headers)
        + "\r\n\r\n"
    ).encode("latin-1")
    try:
        up_w.write(req_head + body)
        await up_w.drain()
    except (ConnectionError, OSError, ssl.SSLError):
        with contextlib.suppress(OSError, RuntimeError, ssl.SSLError):
            up_w.close()
        await _send_http_json(client_w, 502, {"error": "bad_gateway"})
        return

    await _pipe(up_r, client_w)
    with contextlib.suppress(OSError, RuntimeError, ssl.SSLError):
        up_w.close()


def _validate_caller_urn(raw: str | None) -> str:
    urn = (raw or os.environ.get("RE_AAUTH_CALLER_URN", "")).strip()
    if not urn or not urn.startswith("urn:") or len(urn) < 8 or any(c.isspace() for c in urn):
        raise FrontError(
            "--aauth-egress requires --aauth-caller-urn (or RE_AAUTH_CALLER_URN) set to the instance URI SAN (e.g. urn:uuid:<uuid>)"
        )
    return urn


async def serve_aauth_egress(
    listen: tuple[str, int],
    identity: aauth_egress.AAuthEgressIdentity,
    caller_urn: str,
    pid_file: str | None = None,
) -> None:
    urn = _validate_caller_urn(caller_urn)
    m = material()
    srv_ctx, up_ctx = server_context(m), upstream_context(m)
    server = await asyncio.start_server(
        lambda r, w: _handle_aauth_egress(r, w, up_ctx, identity, urn),
        *listen,
        ssl=srv_ctx,
    )
    if pid_file:
        Path(pid_file).write_text(f"{os.getpid()}\n")
    print(
        f"tls_front: aauth-egress on https://{listen[0]}:{listen[1]} as {identity.agent_id} (caller {urn})",
        flush=True,
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    async with server:
        await stop.wait()


async def serve_aauth_verify(
    listen: tuple[str, int],
    upstream: tuple[str, int],
    verifier: aauth_front.AAuthFrontVerifier,
    protected_paths: tuple[str, ...] = ("/a2a",),
    pid_file: str | None = None,
) -> None:
    m = material()
    srv_ctx, up_ctx = server_context(m), upstream_context(m)
    server = await asyncio.start_server(
        lambda r, w: _handle_aauth_http(r, w, upstream, up_ctx, verifier, protected_paths),
        *listen,
        ssl=srv_ctx,
    )
    if pid_file:
        Path(pid_file).write_text(f"{os.getpid()}\n")
    print(
        f"tls_front: aauth-verify https://{listen[0]}:{listen[1]} -> https://{upstream[0]}:{upstream[1]}",
        flush=True,
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    async with server:
        await stop.wait()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "tls_front").splitlines()[0])
    ap.add_argument("--listen", required=True, help="host:port to serve the profile on (any address; 0.0.0.0 for every interface)")
    ap.add_argument("--upstream", help="the Go listener's host:port (loopback); not with --egress")
    ap.add_argument("--egress", action="store_true",
                    help="relay a Go process's outbound CONNECTs at the profile; --listen must be loopback")
    ap.add_argument("--aauth-egress", action="store_true",
                    help="AAUTH-16: sign outbound engine A2A requests with aa-agent+jwt; --listen must be loopback")
    ap.add_argument("--aauth-caller-urn",
                    help="required URI SAN (e.g. urn:uuid:<instance_uuid>) the loopback caller cert must carry (D3)")
    ap.add_argument("--aauth-agent-id", help="engine instance AAuth identifier (aauth:<local>@<domain>)")
    ap.add_argument("--aauth-agent-key-file", help="path to engine instance PKCS#8 Ed25519 private key (0600)")
    ap.add_argument("--aauth-token-endpoint", help="Agent Provider https://.../aauth/token enrollment endpoint")
    ap.add_argument("--aauth-agent-token-file", help="optional pre-enrolled aa-agent+jwt file")
    ap.add_argument("--aauth-keep-bearer", action="store_true",
                    help="keep legacy Authorization: Bearer header when signing outbound requests (default strips it)")
    ap.add_argument("--aauth-verify", action="store_true",
                    help="AAUTH-15: verify inbound AAuth HTTP signatures and serve AAuth metadata/policy at the front")
    ap.add_argument("--aauth-resource-issuer", help="https:// issuer URL published at /.well-known/aauth-resource.json")
    ap.add_argument("--aauth-authority", action="append", default=[],
                    help="additional accepted @authority host[:port] (repeatable)")
    ap.add_argument("--aauth-provider-issuer", help="trusted Agent Provider https:// issuer URL")
    ap.add_argument("--aauth-provider-jwks-url", help="override Agent Provider https:// JWKS URL")
    ap.add_argument("--aauth-policy-token-file", help="operator token file authorizing /aauth/verification-policy")
    ap.add_argument("--aauth-protect-path", action="append", default=[],
                    help="path prefix requiring AAuth verification (repeatable; default /a2a)")
    ap.add_argument("--pid-file")
    args = ap.parse_args(argv)
    egress_mode = bool(args.egress or args.aauth_egress)
    if args.egress and args.aauth_egress:
        ap.error("choose either --egress or --aauth-egress, not both")
    if egress_mode == bool(args.upstream):
        ap.error("give --upstream for a front, or --egress/--aauth-egress for a relay, not both")
    if args.aauth_verify and egress_mode:
        ap.error("--aauth-verify cannot be combined with --egress/--aauth-egress")
    try:
        if args.egress:
            asyncio.run(serve_egress(loopback(args.listen), args.pid_file))
        elif args.aauth_egress:
            listen_addr = loopback(args.listen)
            caller_urn = _validate_caller_urn(args.aauth_caller_urn)
            m = material()
            identity = aauth_egress.AAuthEgressIdentity.from_env(
                agent_id=args.aauth_agent_id,
                key_file=args.aauth_agent_key_file,
                token_endpoint=args.aauth_token_endpoint,
                agent_token_file=args.aauth_agent_token_file,
                ssl_context=upstream_context(m),
                strip_bearer=not args.aauth_keep_bearer,
            )
            asyncio.run(serve_aauth_egress(listen_addr, identity, caller_urn, args.pid_file))
        elif args.aauth_verify:
            m = material()
            verifier = aauth_front.AAuthFrontVerifier.from_env(
                resource_issuer=args.aauth_resource_issuer,
                accepted_authorities=args.aauth_authority,
                provider_issuer=args.aauth_provider_issuer,
                provider_jwks_url=args.aauth_provider_jwks_url,
                ssl_context=upstream_context(m),
                policy_token_file=args.aauth_policy_token_file,
            )
            protected = _parse_protected_paths(args.aauth_protect_path)
            asyncio.run(serve_aauth_verify(address(args.listen), loopback(args.upstream), verifier, protected, args.pid_file))
        else:
            asyncio.run(serve(address(args.listen), loopback(args.upstream), args.pid_file))
    except (FrontError, ValueError, aauth_egress.AAuthEgressError) as exc:
        print(f"tls_front: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
