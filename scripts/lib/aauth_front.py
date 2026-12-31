#!/usr/bin/env python3
"""AAuth draft 00 engine ingress verifier, discovery, policy & 5-of-5 parity (AAUTH-15, CI#1118).

Implements the shared verifying front module used by `scripts/lib/tls_front.py --aauth-verify`
in front of all five voting engines (`cpp`, `lsp`, `scala`, `rust`, `go`) per
`docs/AAUTH_PROFILE.md` §3, §5.2, §5.4 and §5.5:

- Zero third-party Python dependencies: stdlib RFC 8032 Ed25519 (with optional
  `cryptography` acceleration when present), RFC 7638 JWK thumbprints, RFC 9530
  `Content-Digest` (`sha-256`), RFC 9421 HTTP Message Signatures, and OpenID
  Signature Keys 1.0 (`Signature-Key: sig=jwt; jwt="<aa-agent+jwt>"`).
- Strict JOSE / JWK hygiene: `Ed25519` only (rejects `none`, `HS*`, `EdDSA`,
  `ES256`, missing `alg`, private `d` in public JWKs, `kty`/`crv` mismatch).
- `@authority` binding to configured `resource_issuer` + `RE_AAUTH_RESOURCE_AUTHORITIES`
  (fail closed on mismatch or unconfigured authorities).
- Runtime verification policy (`GET`/`PUT /aauth/verification-policy`):
  `{signatureWindowSeconds, requireNonce, requireAlg}` with `[1, 3600]` bounds
  and operator token authentication (`RE_AAUTH_POLICY_TOKEN_FILE` / `RE_AAUTH_POLICY_TOKEN`).
- Discovery metadata (`GET /.well-known/aauth-resource.json`) using AAuth draft 00
  member names (`issuer`, `signature_window`, `additional_signature_components`)
  plus Reality Engine extras (`resource`, `signing_algorithms_supported`,
  `signature_schemes_supported`).
- Five-voter metadata parity comparison (`compare_aauth_resource_metadata`) using
  `scripts/lib/voting_set.py` (`VOTING_RUNTIMES`) and `scripts/lib/numeric_agreement.py`
  with no reference voter (`CI#138`) and fail-closed silence handling.

Claims stay "conformant to AAuth draft 00 (self-tested)".
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

LIB_DIR = Path(__file__).resolve().parent
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

import numeric_agreement  # noqa: E402
from voting_set import VOTING_RUNTIMES  # noqa: E402

ALLOWED_ALG = "Ed25519"
ALLOWED_SIG_ALG = "ed25519"
MAX_TOKEN_TTL_SECONDS = 86400
DEFAULT_SIGNATURE_WINDOW_SECONDS = 60
MIN_SIGNATURE_WINDOW_SECONDS = 1
MAX_SIGNATURE_WINDOW_SECONDS = 3600

# Draft 00 §5.2 / §11.1.1 agent identifier grammar (same as mission_export.py).
_AGENT_ID_RE = re.compile(
    r"^aauth:[A-Za-z0-9._~+-]+@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}(?::[0-9]{1,5})?$"
)
_INSTANCE_URN_RE = re.compile(r"^urn:uuid:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
ORIGIN_INSTANCE_HEADER = "AAuth-Origin-Instance"
ORIGIN_INSTANCE_COMPONENT = "aauth-origin-instance"
_B64U_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_SF_KEY_RE = re.compile(r"^[a-z*][a-z0-9_.*-]*$")
_SF_TOKEN_RE = re.compile(r"^[A-Za-z*][A-Za-z0-9:!#$%&'*+\-.^_`|~/]*$")
_FORBIDDEN_JWS_ALGS = frozenset({"none", "HS256", "HS384", "HS512", "EdDSA"})

# ── Pure-Python RFC 8032 Ed25519 (zero external dependencies) ─────────────────

_P = (1 << 255) - 19
_L = (1 << 252) + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _recover_x(y: int, sign: int) -> int | None:
    if y >= _P:
        return None
    y2 = (y * y) % _P
    num = (y2 - 1) % _P
    den = (_D * y2 + 1) % _P
    x2 = (num * pow(den, _P - 2, _P)) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = (x * _I) % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


_BY = (4 * pow(5, _P - 2, _P)) % _P
_BX = _recover_x(_BY, 0)
assert _BX is not None
_B = (_BX, _BY, 1, (_BX * _BY) % _P)
_ID = (0, 1, 1, 0)


def _point_add(
    p1: tuple[int, int, int, int],
    p2: tuple[int, int, int, int],
) -> tuple[int, int, int, int]:
    x1, y1, z1, t1 = p1
    x2, y2, z2, t2 = p2
    a = ((y1 - x1) * (y2 - x2)) % _P
    b = ((y1 + x1) * (y2 + x2)) % _P
    c = (2 * t1 * t2 * _D) % _P
    d = (2 * z1 * z2) % _P
    e = (b - a) % _P
    f = (d - c) % _P
    g = (d + c) % _P
    h = (b + a) % _P
    return ((e * f) % _P, (g * h) % _P, (f * g) % _P, (e * h) % _P)


def _scalar_mult(s: int, pt: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    res = _ID
    addend = pt
    while s > 0:
        if s & 1:
            res = _point_add(res, addend)
        addend = _point_add(addend, addend)
        s >>= 1
    return res


def _point_eq(p1: tuple[int, int, int, int], p2: tuple[int, int, int, int]) -> bool:
    x1, y1, z1, _ = p1
    x2, y2, z2, _ = p2
    return (x1 * z2 - x2 * z1) % _P == 0 and (y1 * z2 - y2 * z1) % _P == 0


def _encode_point(pt: tuple[int, int, int, int]) -> bytes:
    x, y, z, _ = pt
    zi = pow(z, _P - 2, _P)
    x = (x * zi) % _P
    y = (y * zi) % _P
    b = bytearray(y.to_bytes(32, "little"))
    b[31] |= (x & 1) << 7
    return bytes(b)


def _decode_point(raw: bytes) -> tuple[int, int, int, int] | None:
    if len(raw) != 32:
        return None
    sign = (raw[31] >> 7) & 1
    y = int.from_bytes(raw, "little") & ((1 << 255) - 1)
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, (x * y) % _P)


def _ed25519_public_from_seed_pure(seed32: bytes) -> bytes:
    if len(seed32) != 32:
        raise ValueError("Ed25519 seed must be 32 bytes")
    h = hashlib.sha512(seed32).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return _encode_point(_scalar_mult(a, _B))


def _ed25519_sign_pure(seed32: bytes, message: bytes) -> bytes:
    if len(seed32) != 32:
        raise ValueError("Ed25519 seed must be 32 bytes")
    h = hashlib.sha512(seed32).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    prefix = h[32:]
    pub = _encode_point(_scalar_mult(a, _B))
    r = int.from_bytes(hashlib.sha512(prefix + message).digest(), "little") % _L
    r_enc = _encode_point(_scalar_mult(r, _B))
    k = int.from_bytes(hashlib.sha512(r_enc + pub + message).digest(), "little") % _L
    s = (r + k * a) % _L
    return r_enc + s.to_bytes(32, "little")


def _ed25519_verify_pure(pub32: bytes, message: bytes, sig64: bytes) -> bool:
    if len(pub32) != 32 or len(sig64) != 64:
        return False
    a_pt = _decode_point(pub32)
    r_pt = _decode_point(sig64[:32])
    if a_pt is None or r_pt is None:
        return False
    s = int.from_bytes(sig64[32:], "little")
    if s >= _L:
        return False
    k = int.from_bytes(hashlib.sha512(sig64[:32] + pub32 + message).digest(), "little") % _L
    lhs = _scalar_mult((8 * s) % _L, _B)
    rhs = _point_add(_scalar_mult(8, r_pt), _scalar_mult((8 * k) % _L, a_pt))
    return _point_eq(lhs, rhs)


try:
    from cryptography.exceptions import InvalidSignature as _CryptoInvalidSig  # type: ignore[import-not-found]
    from cryptography.hazmat.primitives.asymmetric.ed25519 import (  # type: ignore[import-not-found]
        Ed25519PrivateKey as _CryptoEd25519PrivateKey,
        Ed25519PublicKey as _CryptoEd25519PublicKey,
    )
    from cryptography.hazmat.primitives import serialization as _crypto_ser  # type: ignore[import-not-found]

    _HAS_CRYPTOGRAPHY = True
except Exception:
    _HAS_CRYPTOGRAPHY = False


def ed25519_public_from_seed(seed32: bytes) -> bytes:
    if _HAS_CRYPTOGRAPHY:
        priv = _CryptoEd25519PrivateKey.from_private_bytes(seed32)
        return priv.public_key().public_bytes(_crypto_ser.Encoding.Raw, _crypto_ser.PublicFormat.Raw)
    return _ed25519_public_from_seed_pure(seed32)


def ed25519_sign(seed32: bytes, message: bytes) -> bytes:
    if _HAS_CRYPTOGRAPHY:
        return _CryptoEd25519PrivateKey.from_private_bytes(seed32).sign(message)
    return _ed25519_sign_pure(seed32, message)


def ed25519_verify(pub32: bytes, message: bytes, sig64: bytes) -> bool:
    if len(pub32) != 32 or len(sig64) != 64:
        return False
    if _HAS_CRYPTOGRAPHY:
        try:
            _CryptoEd25519PublicKey.from_public_bytes(pub32).verify(sig64, message)
            return True
        except (_CryptoInvalidSig, ValueError):
            return False
    return _ed25519_verify_pure(pub32, message, sig64)


# ── Base64url, JWK & JWS helpers ──────────────────────────────────────────────


def b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64u_decode_strict(text: str) -> bytes:
    if not isinstance(text, str) or not text or "=" in text or not _B64U_RE.match(text):
        raise ValueError("malformed base64url")
    if len(text) % 4 == 1:
        raise ValueError("invalid base64url length")
    padded = text + "=" * ((4 - len(text) % 4) % 4)
    raw = base64.urlsafe_b64decode(padded.encode("ascii"))
    if b64u_encode(raw) != text:
        raise ValueError("non-canonical base64url")
    return raw


def jwk_thumbprint(jwk: Mapping[str, Any]) -> str:
    kty = jwk.get("kty")
    if kty == "OKP":
        canon = json.dumps({"crv": jwk["crv"], "kty": "OKP", "x": jwk["x"]}, separators=(",", ":"), sort_keys=True)
    elif kty == "EC":
        canon = json.dumps(
            {"crv": jwk["crv"], "kty": "EC", "x": jwk["x"], "y": jwk["y"]},
            separators=(",", ":"),
            sort_keys=True,
        )
    elif kty == "RSA":
        canon = json.dumps({"e": jwk["e"], "kty": "RSA", "n": jwk["n"]}, separators=(",", ":"), sort_keys=True)
    else:
        raise ValueError(f"unsupported JWK kty: {kty!r}")
    return b64u_encode(hashlib.sha256(canon.encode("utf-8")).digest())


def validate_public_jwk(jwk: Any, *, require_alg: bool = False) -> tuple[dict[str, Any], bytes]:
    """Validate an Ed25519 public JWK per AAUTH_PROFILE §3.2/§3.3."""
    if not isinstance(jwk, dict):
        raise ValueError("JWK must be an object")
    if "d" in jwk:
        raise ValueError("public JWK must not contain private member d")
    kty = jwk.get("kty")
    crv = jwk.get("crv")
    if kty != "OKP" or crv != "Ed25519":
        raise ValueError(f"unsupported JWK kty/crv: {kty!r}/{crv!r}")
    alg = jwk.get("alg")
    if alg is not None:
        if alg != ALLOWED_ALG:
            raise ValueError(f"unsupported JWK alg: {alg!r}")
    elif require_alg:
        raise ValueError("JWK missing required alg")
    use = jwk.get("use")
    if use is not None and use != "sig":
        raise ValueError(f"invalid JWK use: {use!r}")
    x_val = jwk.get("x")
    if not isinstance(x_val, str):
        raise ValueError("JWK missing x")
    pub32 = b64u_decode_strict(x_val)
    if len(pub32) != 32:
        raise ValueError(f"Ed25519 JWK x must decode to 32 bytes, got {len(pub32)}")
    if _decode_point(pub32) is None:
        raise ValueError("invalid Ed25519 public key encoding")
    return dict(jwk), pub32


def build_public_jwk(seed32: bytes, *, kid: str | None = None) -> dict[str, Any]:
    pub32 = ed25519_public_from_seed(seed32)
    jwk: dict[str, Any] = {
        "kty": "OKP",
        "crv": "Ed25519",
        "alg": ALLOWED_ALG,
        "use": "sig",
        "x": b64u_encode(pub32),
    }
    jwk["kid"] = kid or jwk_thumbprint(jwk)
    return jwk


def sign_jws(
    seed32: bytes,
    payload: Mapping[str, Any],
    *,
    typ: str,
    kid: str | None = None,
) -> str:
    pub_jwk = build_public_jwk(seed32, kid=kid)
    header = {"alg": ALLOWED_ALG, "typ": typ, "kid": pub_jwk["kid"]}
    h_b64 = b64u_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = b64u_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = ed25519_sign(seed32, signing_input)
    return f"{h_b64}.{p_b64}.{b64u_encode(sig)}"


def decode_jws_parts(token: str) -> tuple[dict[str, Any], dict[str, Any], bytes, bytes]:
    if not isinstance(token, str):
        raise ValueError("token must be a string")
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("compact JWS must have 3 segments")
    h_raw = b64u_decode_strict(parts[0])
    p_raw = b64u_decode_strict(parts[1])
    sig = b64u_decode_strict(parts[2])
    header = json.loads(h_raw.decode("utf-8"))
    payload = json.loads(p_raw.decode("utf-8"))
    if not isinstance(header, dict) or not isinstance(payload, dict):
        raise ValueError("JWS header and payload must be JSON objects")
    return header, payload, sig, f"{parts[0]}.{parts[1]}".encode("ascii")


# ── RFC 8941 / 9651 Structured Field parsers & formatters ─────────────────────


def format_signature_error(code: str, required_input: list[str] | tuple[str, ...] | None = None) -> str:
    out = f"error={code}"
    if required_input:
        comps = " ".join(f'"{c}"' for c in required_input)
        out += f", required_input=({comps})"
    return out


def parse_signature_error(header_value: str) -> dict[str, Any]:
    """Parse an RFC 9651 Signature-Error dictionary header."""
    if not isinstance(header_value, str) or not header_value.strip():
        raise ValueError("empty Signature-Error")
    s = header_value.strip()
    i = 0
    n = len(s)
    result: dict[str, Any] = {}
    params: dict[str, str] = {}

    def skip_ws() -> None:
        nonlocal i
        while i < n and s[i] in (" ", "\t"):
            i += 1

    while i < n:
        skip_ws()
        k_start = i
        while i < n and s[i] not in ("=", ",", " ", "\t"):
            i += 1
        key = s[k_start:i]
        if not _SF_KEY_RE.match(key):
            raise ValueError(f"invalid SF dictionary key: {key!r}")
        if i >= n or s[i] != "=":
            raise ValueError(f"missing '=' for key {key!r}")
        i += 1
        if i >= n:
            raise ValueError(f"missing value for key {key!r}")
        if key == "error":
            v_start = i
            while i < n and s[i] not in (",", ";", " ", "\t"):
                i += 1
            val = s[v_start:i]
            if not _SF_TOKEN_RE.match(val):
                raise ValueError(f"invalid error token: {val!r}")
            result["code"] = val
        elif key == "required_input":
            if s[i] != "(":
                raise ValueError("required_input must be an inner list")
            i += 1
            items: list[str] = []
            while i < n:
                skip_ws()
                if i < n and s[i] == ")":
                    i += 1
                    break
                if i >= n or s[i] != '"':
                    raise ValueError("required_input item must be a quoted string")
                i += 1
                buf: list[str] = []
                while i < n and s[i] != '"':
                    if s[i] == "\\" and i + 1 < n:
                        i += 1
                    buf.append(s[i])
                    i += 1
                if i >= n or s[i] != '"':
                    raise ValueError("unterminated string in required_input")
                i += 1
                items.append("".join(buf))
                skip_ws()
                if i < n and s[i] == ")":
                    i += 1
                    break
            result["required_input"] = items
        else:
            v_start = i
            in_quotes = False
            while i < n:
                ch = s[i]
                if ch == '"' and (i == v_start or s[i - 1] != "\\"):
                    in_quotes = not in_quotes
                elif not in_quotes and ch == ",":
                    break
                i += 1
            params[key] = s[v_start:i].strip()
        skip_ws()
        if i < n:
            if s[i] != ",":
                raise ValueError(f"expected ',' at pos {i}")
            i += 1
    if "code" not in result:
        raise ValueError("Signature-Error missing error member")
    if params:
        result["params"] = params
    return result


def format_aauth_requirement(
    requirement: str = "agent-token",
    params: Mapping[str, str] | None = None,
) -> str:
    out = f"requirement={requirement}"
    if params:
        for k, v in params.items():
            escaped = str(v).replace("\\", "\\\\").replace('"', '\\"')
            out += f'; {k}="{escaped}"'
    return out


def compute_content_digest(body: bytes) -> str:
    digest = hashlib.sha256(body).digest()
    return f"sha-256=:{base64.b64encode(digest).decode('ascii')}:"


def verify_content_digest(header_value: str, body: bytes) -> bool:
    if not isinstance(header_value, str) or not header_value.strip():
        return False
    expected = hashlib.sha256(body).digest()
    for part in header_value.split(","):
        p = part.strip()
        if p.startswith("sha-256=:") and p.endswith(":"):
            b64 = p[len("sha-256=:") : -1]
            try:
                got = base64.b64decode(b64.encode("ascii"), validate=True)
            except Exception:
                return False
            if hmac.compare_digest(got, expected):
                return True
    return False


def _split_top_level_commas(text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    in_quotes = False
    in_bytes = False
    paren_depth = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_quotes:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                i += 1
                buf.append(text[i])
            elif ch == '"':
                in_quotes = False
        elif in_bytes:
            buf.append(ch)
            if ch == ":":
                in_bytes = False
        else:
            if ch == '"':
                in_quotes = True
                buf.append(ch)
            elif ch == ":":
                in_bytes = True
                buf.append(ch)
            elif ch == "(":
                paren_depth += 1
                buf.append(ch)
            elif ch == ")":
                paren_depth = max(0, paren_depth - 1)
                buf.append(ch)
            elif ch == "," and paren_depth == 0:
                parts.append("".join(buf).strip())
                buf = []
            else:
                buf.append(ch)
        i += 1
    if buf:
        parts.append("".join(buf).strip())
    return [p for p in parts if p]


def _parse_sf_params(param_str: str) -> dict[str, Any]:
    """Parse semicolon-delimited RFC 8941 parameters."""
    params: dict[str, Any] = {}
    i = 0
    n = len(param_str)

    def skip_ws() -> None:
        nonlocal i
        while i < n and param_str[i] in (" ", "\t"):
            i += 1

    while i < n:
        skip_ws()
        if i >= n:
            break
        if param_str[i] != ";":
            raise ValueError(f"expected ';' in parameters at pos {i}")
        i += 1
        skip_ws()
        k_start = i
        while i < n and param_str[i] not in ("=", ";", " ", "\t"):
            i += 1
        key = param_str[k_start:i]
        if not _SF_KEY_RE.match(key):
            raise ValueError(f"invalid parameter key: {key!r}")
        if i >= n or param_str[i] != "=":
            params[key] = True
            continue
        i += 1
        if i >= n:
            raise ValueError(f"missing value for parameter {key!r}")
        ch = param_str[i]
        if ch == '"':
            i += 1
            buf: list[str] = []
            while i < n and param_str[i] != '"':
                if param_str[i] == "\\":
                    i += 1
                    if i >= n:
                        raise ValueError("dangling escape in parameter string")
                buf.append(param_str[i])
                i += 1
            if i >= n or param_str[i] != '"':
                raise ValueError("unterminated string parameter")
            i += 1
            params[key] = "".join(buf)
        elif ch == "?":
            if i + 1 >= n or param_str[i + 1] not in ("0", "1"):
                raise ValueError("invalid boolean parameter")
            params[key] = param_str[i + 1] == "1"
            i += 2
        elif ch == "-" or ch.isdigit():
            v_start = i
            if ch == "-":
                i += 1
            while i < n and param_str[i].isdigit():
                i += 1
            if i < n and param_str[i] == ".":
                raise ValueError("decimal parameters not supported")
            params[key] = int(param_str[v_start:i])
        else:
            v_start = i
            while i < n and param_str[i] not in (";", " ", "\t"):
                i += 1
            tok = param_str[v_start:i]
            if not _SF_TOKEN_RE.match(tok):
                raise ValueError(f"invalid token parameter value: {tok!r}")
            params[key] = tok
    return params


def parse_signature_key_header(header_value: str, *, label: str = "sig") -> tuple[str, dict[str, Any]]:
    """Parse OpenID Signature Keys 1.0 `Signature-Key` dictionary for `label`.

    Returns `(scheme, params)` or raises `AAuthFrontError` with `invalid_signature`
    or `unsupported_scheme` (matching `aauth-go-v0.3.0/signature-key.json`).
    """
    if not isinstance(header_value, str) or not header_value.strip():
        raise AAuthFrontError("invalid_signature", "missing Signature-Key header")
    entries = _split_top_level_commas(header_value)
    found: dict[str, tuple[str, dict[str, Any]]] = {}
    for entry in entries:
        eq = entry.find("=")
        if eq <= 0:
            raise AAuthFrontError("invalid_signature", "malformed Signature-Key entry")
        k = entry[:eq].strip()
        rest = entry[eq + 1 :].strip()
        if not _SF_KEY_RE.match(k):
            raise AAuthFrontError("invalid_signature", f"invalid Signature-Key label {k!r}")
        if not rest or rest[0] == '"':
            # Scheme MUST be a Token, never a quoted String.
            raise AAuthFrontError("invalid_signature", "Signature-Key scheme must be an SF Token")
        semi = rest.find(";")
        if semi == -1:
            scheme_tok = rest.strip()
            param_part = ""
        else:
            scheme_tok = rest[:semi].strip()
            param_part = rest[semi:]
        if not _SF_TOKEN_RE.match(scheme_tok):
            raise AAuthFrontError("invalid_signature", f"invalid Signature-Key scheme token {scheme_tok!r}")
        try:
            params = _parse_sf_params(param_part) if param_part else {}
        except ValueError as exc:
            raise AAuthFrontError("invalid_signature", f"malformed Signature-Key params: {exc}") from exc
        found[k] = (scheme_tok, params)
    if label not in found:
        raise AAuthFrontError("invalid_signature", f"Signature-Key missing label {label!r}")
    scheme, params = found[label]
    if scheme != "jwt":
        raise AAuthFrontError("unsupported_scheme", f"unsupported Signature-Key scheme {scheme!r}")
    jwt_val = params.get("jwt")
    if not isinstance(jwt_val, str) or not jwt_val:
        raise AAuthFrontError("invalid_signature", "Signature-Key jwt scheme requires jwt string parameter")
    return scheme, params


def parse_signature_input(header_value: str, *, label: str = "sig") -> tuple[list[str], dict[str, Any], str]:
    """Parse RFC 9421 `Signature-Input` dictionary for `label`.

    Returns `(components, params, raw_sig_params_member)` where `raw_sig_params_member`
    is the exact inner-list + parameters string used in `@signature-params`.
    """
    if not isinstance(header_value, str) or not header_value.strip():
        raise AAuthFrontError("invalid_signature", "missing Signature-Input header")
    for entry in _split_top_level_commas(header_value):
        eq = entry.find("=")
        if eq <= 0:
            raise AAuthFrontError("invalid_signature", "malformed Signature-Input entry")
        k = entry[:eq].strip()
        rest = entry[eq + 1 :].strip()
        if k != label:
            continue
        if not rest.startswith("("):
            raise AAuthFrontError("invalid_signature", "Signature-Input value must be an inner list")
        close = rest.find(")")
        if close < 0:
            raise AAuthFrontError("invalid_signature", "unterminated Signature-Input component list")
        inner = rest[1:close]
        param_part = rest[close + 1 :]
        components: list[str] = []
        i = 0
        n = len(inner)
        while i < n:
            while i < n and inner[i] in (" ", "\t"):
                i += 1
            if i >= n:
                break
            if inner[i] != '"':
                raise AAuthFrontError("invalid_signature", "Signature-Input component must be quoted")
            i += 1
            buf: list[str] = []
            while i < n and inner[i] != '"':
                if inner[i] == "\\" and i + 1 < n:
                    i += 1
                buf.append(inner[i])
                i += 1
            if i >= n or inner[i] != '"':
                raise AAuthFrontError("invalid_signature", "unterminated Signature-Input component")
            i += 1
            comp = "".join(buf)
            # Optional component parameters (not used in AAuth draft 00 profile)
            if i < n and inner[i] == ";":
                raise AAuthFrontError("invalid_input", f"unsupported component parameters on {comp!r}")
            components.append(comp)
        try:
            params = _parse_sf_params(param_part) if param_part.strip() else {}
        except ValueError as exc:
            raise AAuthFrontError("invalid_signature", f"malformed Signature-Input params: {exc}") from exc
        return components, params, rest
    raise AAuthFrontError("invalid_signature", f"Signature-Input missing label {label!r}")


def parse_signature_header(header_value: str, *, label: str = "sig") -> bytes:
    """Parse RFC 9421 `Signature` dictionary for `label` and return raw signature bytes."""
    if not isinstance(header_value, str) or not header_value.strip():
        raise AAuthFrontError("invalid_signature", "missing Signature header")
    for entry in _split_top_level_commas(header_value):
        eq = entry.find("=")
        if eq <= 0:
            continue
        k = entry[:eq].strip()
        rest = entry[eq + 1 :].strip()
        if k != label:
            continue
        if not (rest.startswith(":") and rest.endswith(":") and len(rest) >= 2):
            raise AAuthFrontError("invalid_signature", "Signature value must be an SF Byte Sequence")
        try:
            return base64.b64decode(rest[1:-1].encode("ascii"), validate=True)
        except Exception as exc:
            raise AAuthFrontError("invalid_signature", f"invalid Signature base64: {exc}") from exc
    raise AAuthFrontError("invalid_signature", f"Signature missing label {label!r}")


def derive_authority(url_or_host: str) -> str:
    """Normalize `@authority` per RFC 9421 §2.2.3 (lowercase host, omit default :443)."""
    s = str(url_or_host or "").strip()
    if not s:
        return ""
    parsed = urllib.parse.urlsplit(s if "://" in s else f"https://{s}")
    host = (parsed.hostname or "").lower()
    if not host:
        return ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = parsed.port
    scheme = (parsed.scheme or "https").lower()
    if port is None or (scheme == "https" and port == 443):
        return host
    return f"{host}:{port}"


def build_signature_base(
    *,
    method: str,
    authority: str,
    path: str,
    query: str,
    headers: Mapping[str, str],
    components: list[str],
    sig_params_raw: str,
) -> bytes:
    """Reconstruct RFC 9421 §2.5 signature base bytes."""
    lower_headers = {k.lower(): v for k, v in headers.items()}
    lines: list[str] = []
    seen: set[str] = set()
    for comp in components:
        if comp in seen:
            raise AAuthFrontError("invalid_input", f"duplicate covered component {comp!r}")
        seen.add(comp)
        if comp == "@method":
            val = method.upper()
        elif comp == "@authority":
            val = authority
        elif comp == "@path":
            val = path or "/"
        elif comp == "@query":
            val = f"?{query}" if query else "?"
        elif comp == "@target-uri":
            q = f"?{query}" if query else ""
            val = f"https://{authority}{path or '/'}{q}"
        elif comp.startswith("@"):
            raise AAuthFrontError("invalid_input", f"unsupported derived component {comp!r}")
        else:
            if comp != comp.lower():
                raise AAuthFrontError("invalid_input", f"header component must be lowercase: {comp!r}")
            if comp not in lower_headers:
                raise AAuthFrontError("invalid_input", f"covered header {comp!r} not present in request")
            val = lower_headers[comp].strip()
        lines.append(f'"{comp}": {val}')
    lines.append(f'"@signature-params": {sig_params_raw}')
    return "\n".join(lines).encode("utf-8")


# ── Errors & Verified Identity ────────────────────────────────────────────────


class AAuthFrontError(ValueError):
    """Fail-closed AAuth front verification or policy error."""

    def __init__(
        self,
        code: str,
        message: str | None = None,
        *,
        status_code: int = 401,
        required_input: list[str] | tuple[str, ...] | None = None,
        requirement: str = "agent-token",
    ) -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message or code
        self.status_code = int(status_code)
        self.required_input = list(required_input) if required_input else None
        self.requirement = requirement

    def challenge_headers(self) -> dict[str, str]:
        return {
            "Signature-Error": format_signature_error(self.code, self.required_input),
            "AAuth-Requirement": format_aauth_requirement(self.requirement),
            "Accept-Signature-Scheme": "jwt",
            "Accept-Signature-Alg": ALLOWED_ALG,
        }


@dataclass(frozen=True)
class VerifiedAgentIdentity:
    sub: str
    iss: str
    parent_agent: str | None
    jti: str
    cnf_kid: str
    exp: int
    nonce: str | None
    origin_instance: str | None = None

    def forwarded_headers(self) -> dict[str, str]:
        hdrs = {
            "X-AAuth-Verified": "true",
            "X-AAuth-Agent-Sub": self.sub,
            "X-AAuth-Agent-Issuer": self.iss,
            "X-AAuth-Agent-Kid": self.cnf_kid,
            "X-AAuth-Agent-Jti": self.jti,
        }
        if self.parent_agent:
            hdrs["X-AAuth-Parent-Agent"] = self.parent_agent
        if self.origin_instance:
            hdrs["X-AAuth-Origin-Instance"] = self.origin_instance
        return hdrs


def is_valid_instance_urn(value: Any) -> bool:
    return isinstance(value, str) and bool(_INSTANCE_URN_RE.match(value.strip()))


# ── Core Verifier & Policy State ──────────────────────────────────────────────


def _parse_window_env(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    val = int(raw)
    if val < MIN_SIGNATURE_WINDOW_SECONDS or val > MAX_SIGNATURE_WINDOW_SECONDS:
        raise ValueError(f"{name} out of range [{MIN_SIGNATURE_WINDOW_SECONDS}, {MAX_SIGNATURE_WINDOW_SECONDS}]: {val}")
    return val


def _parse_bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"invalid boolean {name}: {raw!r}")


def _resolve_https_url(url: str | None, label: str) -> str | None:
    raw = (url or "").strip().rstrip("/")
    if not raw:
        return None
    if not raw.startswith("https://"):
        raise ValueError(f"{label} must use https://: {raw!r}")
    return raw


def _load_secret_env(file_env: str, direct_env: str) -> str | None:
    fpath = os.environ.get(file_env, "").strip()
    if fpath:
        p = Path(fpath)
        if not p.is_file():
            raise ValueError(f"{file_env} points to missing file: {fpath}")
        val = p.read_text(encoding="utf-8").strip()
        if val:
            return val
    direct = os.environ.get(direct_env, "").strip()
    return direct or None


def is_valid_agent_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_AGENT_ID_RE.match(value))


def _check_sub_agent_derivation(sub: str, parent_agent: str) -> bool:
    if not is_valid_agent_id(sub) or not is_valid_agent_id(parent_agent):
        return False
    sub_body = sub[len("aauth:") :]
    parent_body = parent_agent[len("aauth:") :]
    sub_local, sub_domain = sub_body.rsplit("@", 1)
    parent_local, parent_domain = parent_body.rsplit("@", 1)
    if sub_domain.lower() != parent_domain.lower():
        return False
    if "+" in parent_local:
        return False
    prefix = f"{parent_local}+"
    if not sub_local.startswith(prefix):
        return False
    disc = sub_local[len(prefix) :]
    return bool(disc) and "+" not in disc


class AAuthFrontVerifier:
    """AAuth draft 00 verifier & runtime policy holder for engine ingress fronts."""

    def __init__(
        self,
        *,
        resource_issuer: str | None = None,
        accepted_authorities: list[str] | tuple[str, ...] | set[str] | None = None,
        trusted_issuers: Mapping[str, list[dict[str, Any]]] | None = None,
        jwks_resolver: Callable[[str, str], list[dict[str, Any]] | None] | None = None,
        policy_token: str | None = None,
        signature_window_seconds: int | None = None,
        require_nonce: bool | None = None,
        require_alg: bool | None = None,
        now_fn: Callable[[], int] | None = None,
    ) -> None:
        self.resource_issuer = _resolve_https_url(resource_issuer, "resource_issuer")
        self._allowed_authorities: set[str] = set()
        if self.resource_issuer:
            auth = derive_authority(self.resource_issuer)
            if auth:
                self._allowed_authorities.add(auth)
        for part in os.environ.get("RE_AAUTH_RESOURCE_AUTHORITIES", "").split(","):
            auth = derive_authority(part)
            if auth:
                self._allowed_authorities.add(auth)
        for part in accepted_authorities or ():
            auth = derive_authority(part)
            if auth:
                self._allowed_authorities.add(auth)
        self._trusted: dict[str, list[dict[str, Any]]] = {
            k.rstrip("/"): list(v) for k, v in (trusted_issuers or {}).items()
        }
        self._jwks_resolver = jwks_resolver
        self._policy_token = (policy_token or "").strip() or None
        self._now = now_fn or (lambda: int(time.time()))
        win = (
            _parse_window_env("RE_AAUTH_SIGNATURE_WINDOW_SECONDS", DEFAULT_SIGNATURE_WINDOW_SECONDS)
            if signature_window_seconds is None
            else int(signature_window_seconds)
        )
        if win < MIN_SIGNATURE_WINDOW_SECONDS or win > MAX_SIGNATURE_WINDOW_SECONDS:
            raise ValueError(
                f"signatureWindowSeconds must be in [{MIN_SIGNATURE_WINDOW_SECONDS}, {MAX_SIGNATURE_WINDOW_SECONDS}]"
            )
        self._window = win
        self._require_nonce = (
            _parse_bool_env("RE_AAUTH_REQUIRE_NONCE", False)
            if require_nonce is None
            else bool(require_nonce)
        )
        self._require_alg = (
            _parse_bool_env("RE_AAUTH_REQUIRE_ALG", False)
            if require_alg is None
            else bool(require_alg)
        )
        self._seen_nonces: dict[str, int] = {}

    @classmethod
    def from_env(
        cls,
        *,
        resource_issuer: str | None = None,
        accepted_authorities: list[str] | tuple[str, ...] | None = None,
        provider_issuer: str | None = None,
        provider_jwks_url: str | None = None,
        ssl_context: ssl.SSLContext | None = None,
        policy_token_file: str | None = None,
    ) -> "AAuthFrontVerifier":
        issuer = resource_issuer or os.environ.get("RE_AAUTH_RESOURCE_ISSUER", "").strip() or None
        trusted: dict[str, list[dict[str, Any]]] = {}
        raw_file = os.environ.get("RE_AAUTH_TRUSTED_JWKS_FILE", "").strip()
        if raw_file and Path(raw_file).is_file():
            doc = json.loads(Path(raw_file).read_text(encoding="utf-8"))
            if isinstance(doc, dict):
                for iss, entry in doc.items():
                    keys = entry.get("keys") if isinstance(entry, dict) else entry
                    if isinstance(keys, list):
                        trusted[iss.rstrip("/")] = keys
        prov_iss = _resolve_https_url(
            provider_issuer or os.environ.get("RE_AAUTH_PROVIDER_ISSUER"), "provider_issuer"
        )
        prov_jwks = _resolve_https_url(
            provider_jwks_url or os.environ.get("RE_AAUTH_PROVIDER_JWKS_URL"), "provider_jwks_url"
        )
        if prov_iss and prov_iss not in trusted:
            trusted[prov_iss] = []

        resolver: Callable[[str, str], list[dict[str, Any]] | None] | None = None
        if prov_iss and ssl_context is not None:
            jwks_target = prov_jwks or f"{prov_iss}/.well-known/aauth-jwks.json"

            def _fetch_jwks(iss: str, _kid: str) -> list[dict[str, Any]] | None:
                if iss.rstrip("/") != prov_iss:
                    return None
                req = urllib.request.Request(jwks_target, method="GET")
                try:
                    with urllib.request.urlopen(req, context=ssl_context, timeout=5) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                except (OSError, urllib.error.URLError, ValueError):
                    return None
                keys = data.get("keys") if isinstance(data, dict) else None
                return keys if isinstance(keys, list) else None

            resolver = _fetch_jwks

        pol_token: str | None = None
        if policy_token_file:
            p = Path(policy_token_file)
            if not p.is_file():
                raise ValueError(f"policy token file not found: {policy_token_file}")
            pol_token = p.read_text(encoding="utf-8").strip() or None
        else:
            pol_token = _load_secret_env("RE_AAUTH_POLICY_TOKEN_FILE", "RE_AAUTH_POLICY_TOKEN")

        return cls(
            resource_issuer=issuer,
            accepted_authorities=accepted_authorities,
            trusted_issuers=trusted,
            jwks_resolver=resolver,
            policy_token=pol_token,
        )

    def get_policy(self) -> dict[str, Any]:
        return {
            "signatureWindowSeconds": self._window,
            "requireNonce": self._require_nonce,
            "requireAlg": self._require_alg,
        }

    def set_policy(self, patch: Any) -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise AAuthFrontError("invalid_input", "verification policy must be a JSON object", status_code=400)
        next_window = self._window
        next_nonce = self._require_nonce
        next_alg = self._require_alg
        if "signatureWindowSeconds" in patch:
            raw_w = patch["signatureWindowSeconds"]
            if isinstance(raw_w, bool) or not isinstance(raw_w, int):
                raise AAuthFrontError("invalid_input", "signatureWindowSeconds must be an integer", status_code=400)
            if raw_w < MIN_SIGNATURE_WINDOW_SECONDS or raw_w > MAX_SIGNATURE_WINDOW_SECONDS:
                raise AAuthFrontError(
                    "invalid_input",
                    f"signatureWindowSeconds must be in [{MIN_SIGNATURE_WINDOW_SECONDS}, {MAX_SIGNATURE_WINDOW_SECONDS}]",
                    status_code=400,
                )
            next_window = raw_w
        if "requireNonce" in patch:
            if not isinstance(patch["requireNonce"], bool):
                raise AAuthFrontError("invalid_input", "requireNonce must be a boolean", status_code=400)
            next_nonce = patch["requireNonce"]
        if "requireAlg" in patch:
            if not isinstance(patch["requireAlg"], bool):
                raise AAuthFrontError("invalid_input", "requireAlg must be a boolean", status_code=400)
            next_alg = patch["requireAlg"]
        self._window = next_window
        self._require_nonce = next_nonce
        self._require_alg = next_alg
        return self.get_policy()

    def authorize_policy_request(self, headers: Mapping[str, str]) -> None:
        """Authorize GET/PUT /aauth/verification-policy using operator token."""
        if not self._policy_token:
            raise AAuthFrontError(
                "policy_unconfigured",
                "RE_AAUTH_POLICY_TOKEN is not configured on this front",
                status_code=503,
            )
        lower = {k.lower(): v for k, v in headers.items()}
        auth = lower.get("authorization", "").strip()
        if not auth:
            raise AAuthFrontError("unauthorized", "missing Authorization header", status_code=401)
        prefix = "Bearer "
        if not auth.startswith(prefix):
            raise AAuthFrontError("unauthorized", "Authorization must use Bearer scheme", status_code=401)
        token = auth[len(prefix) :].strip()
        if not hmac.compare_digest(token, self._policy_token):
            raise AAuthFrontError("forbidden", "invalid operator policy token", status_code=403)

    def resource_metadata(self) -> dict[str, Any]:
        """Draft 00 `/.well-known/aauth-resource.json` + suite extras (AAUTH_PROFILE §5.2/§5.4)."""
        if not self.resource_issuer:
            raise AAuthFrontError(
                "metadata_unconfigured",
                "RE_AAUTH_RESOURCE_ISSUER is not configured",
                status_code=503,
            )
        return {
            "issuer": self.resource_issuer,
            "signature_window": self._window,
            "additional_signature_components": ["content-type", "content-digest"],
            "resource": self.resource_issuer,
            "signing_algorithms_supported": [ALLOWED_ALG],
            "signature_schemes_supported": ["jwt"],
        }

    def _prune_and_record_nonce(self, scope: str, nonce: str, now: int) -> None:
        ttl = 2 * self._window
        expired = [k for k, exp_ts in self._seen_nonces.items() if exp_ts <= now]
        for k in expired:
            del self._seen_nonces[k]
        key = f"{scope}\x00{nonce}"
        if key in self._seen_nonces:
            raise AAuthFrontError("invalid_signature", "replayed signature nonce")
        self._seen_nonces[key] = now + ttl

    def _resolve_issuer_jwk(self, iss: str, kid: str) -> bytes:
        norm = iss.rstrip("/")
        if norm not in self._trusted:
            raise AAuthFrontError("issuer_mismatch", f"untrusted agent token issuer {norm!r}")
        for candidate in self._trusted[norm]:
            if candidate.get("kid") == kid:
                try:
                    _, pub32 = validate_public_jwk(candidate)
                except ValueError as exc:
                    raise AAuthFrontError("invalid_signature", f"invalid issuer JWK: {exc}") from exc
                return pub32
        if self._jwks_resolver is not None:
            refreshed = self._jwks_resolver(norm, kid)
            if refreshed is not None:
                self._trusted[norm] = list(refreshed)
                for candidate in self._trusted[norm]:
                    if candidate.get("kid") == kid:
                        try:
                            _, pub32 = validate_public_jwk(candidate)
                        except ValueError as exc:
                            raise AAuthFrontError("invalid_signature", f"invalid refreshed JWK: {exc}") from exc
                        return pub32
        raise AAuthFrontError("unknown_key", f"unknown issuer signing key {kid!r}")

    def verify_agent_token(self, token: str, *, now: int | None = None) -> tuple[dict[str, Any], bytes, str]:
        """Verify an `aa-agent+jwt` compact JWS and return `(claims, cnf_pub32, cnf_kid)`."""
        cur = self._now() if now is None else now
        try:
            header, payload, sig, signing_input = decode_jws_parts(token)
        except Exception as exc:
            raise AAuthFrontError("invalid_signature", f"malformed agent JWT: {exc}") from exc
        alg = header.get("alg")
        if not isinstance(alg, str) or alg in _FORBIDDEN_JWS_ALGS or alg != ALLOWED_ALG:
            raise AAuthFrontError("unsupported_algorithm", f"unsupported agent JWT alg {alg!r}")
        if header.get("typ") != "aa-agent+jwt":
            raise AAuthFrontError("invalid_signature", f"unexpected agent JWT typ {header.get('typ')!r}")
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise AAuthFrontError("unknown_key", "agent JWT missing kid")
        iss = payload.get("iss")
        if not isinstance(iss, str) or not iss.startswith("https://"):
            raise AAuthFrontError("issuer_mismatch", "agent JWT iss must be https://")
        ap_pub32 = self._resolve_issuer_jwk(iss, kid)
        if not ed25519_verify(ap_pub32, signing_input, sig):
            raise AAuthFrontError("invalid_signature", "agent JWT signature verification failed")

        iat = payload.get("iat")
        exp = payload.get("exp")
        if isinstance(iat, bool) or not isinstance(iat, int) or isinstance(exp, bool) or not isinstance(exp, int):
            raise AAuthFrontError("invalid_signature", "agent JWT missing integer iat/exp")
        if exp <= iat or (exp - iat) > MAX_TOKEN_TTL_SECONDS:
            raise AAuthFrontError("invalid_signature", "agent JWT lifetime exceeds 24h maximum")
        if cur >= exp:
            raise AAuthFrontError("expired_jwt", "agent JWT expired")
        if iat > cur + self._window:
            raise AAuthFrontError("clock_skew", "agent JWT iat is in the future")

        sub = payload.get("sub")
        if not is_valid_agent_id(sub):
            raise AAuthFrontError("invalid_signature", f"invalid agent sub {sub!r}")
        jti = payload.get("jti")
        if not isinstance(jti, str) or not jti:
            raise AAuthFrontError("invalid_signature", "agent JWT missing jti")
        parent_agent = payload.get("parent_agent")
        if parent_agent is not None:
            if not isinstance(parent_agent, str) or not _check_sub_agent_derivation(sub, parent_agent):
                raise AAuthFrontError("invalid_signature", "invalid sub-agent parent_agent derivation")

        cnf = payload.get("cnf")
        if not isinstance(cnf, dict) or not isinstance(cnf.get("jwk"), dict):
            raise AAuthFrontError("invalid_signature", "agent JWT missing cnf.jwk")
        try:
            cnf_jwk, cnf_pub32 = validate_public_jwk(cnf["jwk"])
        except ValueError as exc:
            raise AAuthFrontError("invalid_signature", f"invalid cnf.jwk: {exc}") from exc
        cnf_kid = cnf_jwk.get("kid") or jwk_thumbprint(cnf_jwk)
        return payload, cnf_pub32, str(cnf_kid)

    def verify_http_signature_with_key(
        self,
        *,
        method: str,
        authority: str,
        path: str,
        query: str,
        headers: Mapping[str, str],
        body: bytes,
        public_jwk: Mapping[str, Any],
        now: int | None = None,
        enforce_authority: bool = True,
        required_components: list[str] | tuple[str, ...] | None = None,
        require_body_coverage: bool = True,
        replay_scope: str | None = None,
    ) -> dict[str, Any]:
        """Verify an RFC 9421 request signature directly against `public_jwk`."""
        cur = self._now() if now is None else now
        lower = {k.lower(): v for k, v in headers.items()}
        sig_input_hdr = lower.get("signature-input", "")
        sig_hdr = lower.get("signature", "")
        if not sig_input_hdr or not sig_hdr:
            raise AAuthFrontError("invalid_signature", "missing Signature-Input or Signature header")

        try:
            _, pub32 = validate_public_jwk(dict(public_jwk))
        except ValueError as exc:
            if "unsupported JWK" in str(exc) or "alg" in str(exc):
                raise AAuthFrontError("unsupported_algorithm", str(exc)) from exc
            raise AAuthFrontError("invalid_signature", str(exc)) from exc

        components, params, sig_params_raw = parse_signature_input(sig_input_hdr, label="sig")
        sig_bytes = parse_signature_header(sig_hdr, label="sig")
        if len(sig_bytes) != 64:
            raise AAuthFrontError("invalid_signature", "Ed25519 signature must be 64 bytes")

        # Validate alg / created / nonce parameters per §5.2 & §5.5.
        alg_param = params.get("alg")
        if alg_param is not None:
            if not isinstance(alg_param, str) or alg_param != ALLOWED_SIG_ALG:
                raise AAuthFrontError("unsupported_algorithm", f"unsupported Signature-Input alg {alg_param!r}")
        elif self._require_alg:
            raise AAuthFrontError("invalid_input", "Signature-Input missing required alg parameter")

        created = params.get("created")
        if isinstance(created, bool) or not isinstance(created, int):
            raise AAuthFrontError("invalid_input", "Signature-Input missing integer created parameter")
        if created - cur > self._window:
            raise AAuthFrontError("clock_skew", "Signature-Input created is ahead of verifier clock")
        if cur - created > self._window:
            raise AAuthFrontError("invalid_signature", "Signature-Input created is older than signature window")

        nonce = params.get("nonce")
        if nonce is not None and (not isinstance(nonce, str) or not nonce):
            raise AAuthFrontError("invalid_input", "Signature-Input nonce must be a non-empty string")
        if nonce is None and self._require_nonce:
            raise AAuthFrontError("invalid_input", "Signature-Input missing required nonce parameter")

        # Required covered components (base set + optional additional components).
        req_comps: list[str] = ["@method", "@authority", "@path", "signature-key"]
        if query and "@query" not in req_comps:
            req_comps.append("@query")
        if body and require_body_coverage:
            if "content-digest" not in req_comps:
                req_comps.append("content-digest")
            if "content-type" in lower and "content-type" not in req_comps:
                req_comps.append("content-type")
        # Cross-instance origin claim MUST be covered by the signature and well-formed;
        # an unsigned or uncovered origin header is refused 401 and never downgraded.
        origin_hdr = lower.get(ORIGIN_INSTANCE_COMPONENT)
        if origin_hdr is not None:
            if not is_valid_instance_urn(origin_hdr):
                raise AAuthFrontError(
                    "invalid_signature",
                    f"malformed {ORIGIN_INSTANCE_HEADER} value",
                )
            if ORIGIN_INSTANCE_COMPONENT not in req_comps:
                req_comps.append(ORIGIN_INSTANCE_COMPONENT)
        for extra in required_components or ():
            c = str(extra).lower()
            if c not in req_comps:
                req_comps.append(c)
        missing = [c for c in req_comps if c not in components]
        if missing:
            raise AAuthFrontError(
                "invalid_input",
                f"missing required covered components: {', '.join(missing)}",
                required_input=req_comps,
            )

        norm_auth = derive_authority(authority)
        if enforce_authority:
            if not self._allowed_authorities:
                raise AAuthFrontError(
                    "invalid_signature",
                    "no resource authority configured on AAuth front",
                )
            if not norm_auth or norm_auth not in self._allowed_authorities:
                raise AAuthFrontError(
                    "invalid_signature",
                    f"authority {norm_auth!r} does not match configured resource authorities",
                )

        if body and (require_body_coverage or "content-digest" in components):
            cd_hdr = lower.get("content-digest", "")
            if not verify_content_digest(cd_hdr, body):
                raise AAuthFrontError("invalid_signature", "Content-Digest mismatch")

        sig_base = build_signature_base(
            method=method,
            authority=norm_auth,
            path=path,
            query=query,
            headers=headers,
            components=components,
            sig_params_raw=sig_params_raw,
        )
        if not ed25519_verify(pub32, sig_base, sig_bytes):
            raise AAuthFrontError("invalid_signature", "HTTP signature verification failed")

        if nonce is not None and replay_scope is not None:
            self._prune_and_record_nonce(replay_scope, nonce, cur)

        return {
            "created": created,
            "nonce": nonce,
            "components": components,
            "origin_instance": origin_hdr.strip() if origin_hdr is not None else None,
        }

    def verify_request(
        self,
        *,
        method: str,
        target: str,
        headers: Mapping[str, str],
        body: bytes = b"",
        now: int | None = None,
    ) -> VerifiedAgentIdentity:
        """Full AAuth draft 00 resource verification on an inbound HTTP request."""
        cur = self._now() if now is None else now
        lower = {k.lower(): v for k, v in headers.items()}
        sig_key_hdr = lower.get("signature-key", "")
        if not sig_key_hdr:
            raise AAuthFrontError("invalid_signature", "missing Signature-Key header")

        _, sk_params = parse_signature_key_header(sig_key_hdr, label="sig")
        agent_jwt = sk_params["jwt"]
        claims, cnf_pub32, cnf_kid = self.verify_agent_token(agent_jwt, now=cur)

        parsed = urllib.parse.urlsplit(target)
        path = parsed.path or "/"
        query = parsed.query
        authority = derive_authority(lower.get("host", "") or parsed.netloc)

        cnf_jwk = claims["cnf"]["jwk"]
        res = self.verify_http_signature_with_key(
            method=method,
            authority=authority,
            path=path,
            query=query,
            headers=headers,
            body=body,
            public_jwk=cnf_jwk,
            now=cur,
            enforce_authority=True,
            replay_scope=claims["sub"],
        )
        return VerifiedAgentIdentity(
            sub=claims["sub"],
            iss=claims["iss"].rstrip("/"),
            parent_agent=claims.get("parent_agent"),
            jti=claims["jti"],
            cnf_kid=cnf_kid,
            exp=int(claims["exp"]),
            nonce=res["nonce"],
            origin_instance=res.get("origin_instance"),
        )


# ── Outbound Request Signer Helper (used in tests & AAUTH-16) ─────────────────


def sign_http_request(
    *,
    method: str,
    url: str,
    headers: Mapping[str, str] | None = None,
    body: bytes = b"",
    seed32: bytes,
    agent_jwt: str,
    created: int | None = None,
    nonce: str | None = None,
    include_alg: bool = True,
) -> dict[str, str]:
    """Produce RFC 9421 + RFC 9530 + Signature-Key headers for an outbound agent request."""
    parsed = urllib.parse.urlsplit(url)
    authority = derive_authority(url)
    path = parsed.path or "/"
    query = parsed.query
    out: dict[str, str] = dict(headers or {})
    lower_keys = {k.lower() for k in out}
    if "host" not in lower_keys:
        out["Host"] = authority

    sig_key = f'sig=jwt; jwt="{agent_jwt}"'
    out["Signature-Key"] = sig_key

    components = ["@method", "@authority", "@path", "signature-key"]
    if query:
        components.append("@query")
    if body:
        out["Content-Digest"] = compute_content_digest(body)
        components.append("content-digest")
        if "content-type" in {k.lower() for k in out}:
            components.append("content-type")
    if ORIGIN_INSTANCE_COMPONENT in {k.lower() for k in out}:
        components.append(ORIGIN_INSTANCE_COMPONENT)

    ts = int(time.time()) if created is None else int(created)
    comp_list = " ".join(f'"{c}"' for c in components)
    param_parts = [f"created={ts}"]
    if nonce is not None:
        escaped_nonce = nonce.replace("\\", "\\\\").replace('"', '\\"')
        param_parts.append(f'nonce="{escaped_nonce}"')
    if include_alg:
        param_parts.append(f'alg="{ALLOWED_SIG_ALG}"')
    sig_params_raw = f"({comp_list});" + ";".join(param_parts)
    sig_base = build_signature_base(
        method=method,
        authority=authority,
        path=path,
        query=query,
        headers=out,
        components=components,
        sig_params_raw=sig_params_raw,
    )
    sig = ed25519_sign(seed32, sig_base)
    out["Signature-Input"] = f"sig={sig_params_raw}"
    out["Signature"] = f"sig=:{base64.b64encode(sig).decode('ascii')}:"
    return out


# ── Five-Voter Metadata Parity Checker (AAUTH_PROFILE §5.4) ───────────────────

REQUIRED_RESOURCE_METADATA_KEYS = frozenset({
    "issuer",
    "signature_window",
    "additional_signature_components",
    "resource",
    "signing_algorithms_supported",
    "signature_schemes_supported",
})


def compare_aauth_resource_metadata(
    docs_by_voter: Mapping[str, Mapping[str, Any] | None],
    *,
    expected_voters: tuple[str, ...] = VOTING_RUNTIMES,
) -> dict[str, Any]:
    """Compare `/.well-known/aauth-resource.json` across all 5 voters (AAUTH_PROFILE §5.4).

    - Uses `VOTING_RUNTIMES` from `scripts/lib/voting_set.py` (never hardcodes).
    - No reference voter (CI#138): groups voters by canonical member-key set and
      shared contract values, reporting every equivalence group on split.
    - Routes `signature_window` through `scripts/lib/numeric_agreement.py`.
    - Any missing/silent voter fails closed.
    """
    voters = tuple(expected_voters)
    problems: list[str] = []
    missing = [v for v in voters if v not in docs_by_voter or not isinstance(docs_by_voter[v], Mapping)]
    if missing:
        problems.append(f"silent voter(s): {', '.join(missing)}")

    # 1. signature_window numeric agreement across all expected voters.
    window_values = {
        v: (docs_by_voter[v].get("signature_window") if isinstance(docs_by_voter.get(v), Mapping) else None)
        for v in voters
    }
    window_judgment = numeric_agreement.judge("signature_window", window_values, instances=voters)
    if not window_judgment["ok"]:
        problems.append(str(window_judgment["failure"]))

    # 2. Required member keys & equivalence groups (no reference voter).
    key_groups: dict[str, list[str]] = {}
    contract_groups: dict[str, list[str]] = {}
    for v in voters:
        doc = docs_by_voter.get(v)
        if not isinstance(doc, Mapping):
            continue
        keys = sorted(doc.keys())
        missing_keys = sorted(REQUIRED_RESOURCE_METADATA_KEYS - set(keys))
        if missing_keys:
            problems.append(f"{v}: missing required metadata member(s): {', '.join(missing_keys)}")
        for url_field in ("issuer", "resource"):
            val = doc.get(url_field)
            if not isinstance(val, str) or not val.startswith("https://"):
                problems.append(f"{v}: {url_field} must be an https:// URL (got {val!r})")
        key_sig = json.dumps(keys, separators=(",", ":"))
        key_groups.setdefault(key_sig, []).append(v)

        shared_contract = {
            "keys": keys,
            "signature_window": doc.get("signature_window"),
            "additional_signature_components": doc.get("additional_signature_components"),
            "signing_algorithms_supported": doc.get("signing_algorithms_supported"),
            "signature_schemes_supported": doc.get("signature_schemes_supported"),
        }
        contract_sig = json.dumps(shared_contract, sort_keys=True, separators=(",", ":"))
        contract_groups.setdefault(contract_sig, []).append(v)

    if len(key_groups) > 1:
        desc = "; ".join(f"{members} -> {sig}" for sig, members in sorted(key_groups.items()))
        problems.append(f"metadata member sets disagree across voters: {desc}")
    if len(contract_groups) > 1:
        desc = "; ".join(f"{members} -> {sig}" for sig, members in sorted(contract_groups.items()))
        problems.append(f"metadata contract fields disagree across voters: {desc}")

    return {
        "ok": not problems,
        "claim": "conformant to AAuth draft 00 (self-tested)",
        "voters": list(voters),
        "signatureWindow": window_judgment,
        "memberKeyGroups": [
            {"voters": members, "keys": json.loads(sig)}
            for sig, members in sorted(key_groups.items())
        ],
        "problems": problems,
    }


def _cli_check_parity(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="aauth_front.py check-parity")
    ap.add_argument("--voter", action="append", required=True, help="VOTER=PATH_TO_METADATA_JSON (repeatable)")
    args = ap.parse_args(argv)
    docs: dict[str, Mapping[str, Any] | None] = {}
    for entry in args.voter:
        voter, sep, path_str = entry.partition("=")
        if not sep:
            print(f"invalid --voter argument {entry!r}; expected VOTER=PATH", file=sys.stderr)
            return 2
        p = Path(path_str)
        docs[voter] = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    res = compare_aauth_resource_metadata(docs)
    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "check-parity":
        sys.exit(_cli_check_parity(sys.argv[2:]))
    print("usage: aauth_front.py check-parity --voter cpp=path ...", file=sys.stderr)
    sys.exit(2)
