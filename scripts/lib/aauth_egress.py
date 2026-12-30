#!/usr/bin/env python3
"""AAuth draft 00 engine egress identity, enrollment & request signing (AAUTH-16, CI#1119).

Implements the outbound engine-as-agent signing layer (`docs/AAUTH_PROFILE.md` D3/D4, §4.2, §5.1, §5.4)
used by `scripts/lib/tls_front.py --aauth-egress` with zero external Python dependencies:

- Per-instance Ed25519 key custody (D3) stored as standard PKCS#8 PEM with `0600` permissions.
- Enrollment against the lifecycle Agent Provider (`POST /aauth/token`, AAUTH-07) over lane mTLS
  using an `aauth-pop+jwt` proof-of-possession JWT bound to the instance's `cnf.jwk`.
- Automatic caching and proactive refresh before token expiry; fails closed if enrollment fails
  or returned `aa-agent+jwt` does not bind to the instance's keypair.
- Depth-1 clone sub-agent enrollment helper (`spawn_clone`, D4 / AAUTH-08) with a distinct Ed25519 keypair.
- RFC 9421 + RFC 9530 (`Content-Digest`) + OpenID Signature Keys 1.0 (`Signature-Key: sig=jwt; jwt="..."`)
  signing for outbound A2A `SendMessage` requests, stripping legacy `Authorization: Bearer` headers by default.

Claims stay "conformant to AAuth draft 00 (self-tested)".
"""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

LIB_DIR = Path(__file__).resolve().parent
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

import aauth_front as af  # noqa: E402

AGENT_TOKEN_TYP = "aa-agent+jwt"
POP_TOKEN_TYP = "aauth-pop+jwt"
POP_TTL_SECONDS = 60
DEFAULT_REFRESH_MARGIN_SECONDS = 60

# Standard RFC 8410 PKCS#8 DER prefix for a 32-byte Ed25519 private seed:
# SEQUENCE { INTEGER 0, SEQUENCE { OID 1.3.101.112 }, OCTET STRING { OCTET STRING (32 bytes) } }
_ED25519_PKCS8_PREFIX = bytes.fromhex("302e020100300506032b657004220420")
_DISCRIMINATOR_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class AAuthEgressError(RuntimeError):
    """Fail-closed AAuth egress key custody, enrollment, or signing error."""

    def __init__(self, code: str, message: str | None = None) -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message or code


def encode_ed25519_pkcs8_pem(seed32: bytes) -> bytes:
    """Encode a 32-byte Ed25519 seed as a standard RFC 8410 PKCS#8 PEM private key."""
    if len(seed32) != 32:
        raise AAuthEgressError("invalid_key", f"Ed25519 seed must be 32 bytes, got {len(seed32)}")
    der = _ED25519_PKCS8_PREFIX + seed32
    b64 = base64.b64encode(der).decode("ascii")
    lines = [b64[i : i + 64] for i in range(0, len(b64), 64)]
    pem = "-----BEGIN PRIVATE KEY-----\n" + "\n".join(lines) + "\n-----END PRIVATE KEY-----\n"
    return pem.encode("ascii")


def decode_ed25519_pkcs8_pem(pem_bytes: bytes) -> bytes:
    """Decode a standard RFC 8410 PKCS#8 Ed25519 PEM private key into its 32-byte seed."""
    text = pem_bytes.decode("ascii", errors="strict")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines or lines[0] != "-----BEGIN PRIVATE KEY-----" or lines[-1] != "-----END PRIVATE KEY-----":
        raise AAuthEgressError("invalid_key", "expected PKCS#8 PRIVATE KEY PEM")
    der = base64.b64decode("".join(lines[1:-1]).encode("ascii"), validate=True)
    if len(der) != len(_ED25519_PKCS8_PREFIX) + 32 or not der.startswith(_ED25519_PKCS8_PREFIX):
        raise AAuthEgressError("invalid_key", "PEM is not a standard 32-byte Ed25519 PKCS#8 key")
    return der[len(_ED25519_PKCS8_PREFIX) :]


def load_or_create_instance_seed(key_path: str | os.PathLike[str] | None = None) -> bytes:
    """Load an existing PKCS#8 Ed25519 key or generate and persist one with `0600` permissions (D3)."""
    if key_path is None:
        return secrets.token_bytes(32)
    path = Path(key_path)
    if path.is_file():
        return decode_ed25519_pkcs8_pem(path.read_bytes())
    seed = secrets.token_bytes(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    pem = encode_ed25519_pkcs8_pem(seed)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, pem)
    finally:
        os.close(fd)
    return seed


def build_pop_jwt(
    seed32: bytes,
    *,
    agent: str,
    token_endpoint: str,
    now: int | None = None,
    jti: str | None = None,
) -> str:
    """Build an `aauth-pop+jwt` proof-of-possession JWT for `POST /aauth/token` (AAUTH-07)."""
    if not af.is_valid_agent_id(agent):
        raise AAuthEgressError("invalid_input", f"invalid AAuth agent identifier: {agent!r}")
    if not isinstance(token_endpoint, str) or not token_endpoint.startswith("https://"):
        raise AAuthEgressError("invalid_input", "token_endpoint must use https://")
    iat = int(time.time()) if now is None else int(now)
    payload = {
        "iss": agent,
        "sub": agent,
        "aud": token_endpoint.rstrip("/"),
        "iat": iat,
        "exp": iat + POP_TTL_SECONDS,
        "jti": jti or str(uuid.uuid4()),
    }
    return af.sign_jws(seed32, payload, typ=POP_TOKEN_TYP)


def validate_enrolled_agent_token(
    agent_token: str,
    expected_seed32: bytes,
    *,
    expected_sub: str | None = None,
    now: int | None = None,
) -> dict[str, Any]:
    """Validate structure, `cnf.jwk` binding, `sub`, and lifetime of an `aa-agent+jwt`."""
    cur = int(time.time()) if now is None else int(now)
    try:
        header, payload, sig, _ = af.decode_jws_parts(agent_token)
    except Exception as exc:
        raise AAuthEgressError("invalid_agent_token", f"malformed aa-agent+jwt: {exc}") from exc
    if header.get("alg") != af.ALLOWED_ALG or header.get("typ") != AGENT_TOKEN_TYP:
        raise AAuthEgressError("invalid_agent_token", "aa-agent+jwt must have alg=Ed25519 and typ=aa-agent+jwt")
    if len(sig) != 64:
        raise AAuthEgressError("invalid_agent_token", "aa-agent+jwt signature must be 64 bytes")
    cnf = payload.get("cnf")
    if not isinstance(cnf, dict) or not isinstance(cnf.get("jwk"), dict):
        raise AAuthEgressError("invalid_agent_token", "aa-agent+jwt missing cnf.jwk")
    try:
        cnf_jwk, _ = af.validate_public_jwk(cnf["jwk"])
    except ValueError as exc:
        raise AAuthEgressError("invalid_agent_token", f"invalid cnf.jwk: {exc}") from exc
    expected_jwk = af.build_public_jwk(expected_seed32)
    if af.jwk_thumbprint(cnf_jwk) != af.jwk_thumbprint(expected_jwk):
        raise AAuthEgressError("invalid_agent_token", "aa-agent+jwt cnf.jwk does not match instance signing key")
    sub = payload.get("sub")
    if not af.is_valid_agent_id(sub):
        raise AAuthEgressError("invalid_agent_token", f"invalid aa-agent+jwt sub: {sub!r}")
    if expected_sub is not None and sub != expected_sub:
        raise AAuthEgressError("invalid_agent_token", f"aa-agent+jwt sub {sub!r} != expected {expected_sub!r}")
    iat = payload.get("iat")
    exp = payload.get("exp")
    if isinstance(iat, bool) or not isinstance(iat, int) or isinstance(exp, bool) or not isinstance(exp, int):
        raise AAuthEgressError("invalid_agent_token", "aa-agent+jwt missing integer iat/exp")
    if exp <= iat or (exp - iat) > af.MAX_TOKEN_TTL_SECONDS:
        raise AAuthEgressError("invalid_agent_token", "aa-agent+jwt lifetime exceeds 24h")
    if cur >= exp:
        raise AAuthEgressError("expired_agent_token", "aa-agent+jwt is expired")
    return payload


def derive_clone_agent_id(parent_agent_id: str, discriminator: str) -> str:
    """Derive a depth-1 clone sub-agent identifier `aauth:<local>+<disc>@<domain>` (D4 / AAUTH-08)."""
    if not af.is_valid_agent_id(parent_agent_id):
        raise AAuthEgressError("invalid_input", f"invalid parent agent id: {parent_agent_id!r}")
    if not isinstance(discriminator, str) or not _DISCRIMINATOR_RE.match(discriminator):
        raise AAuthEgressError("invalid_input", f"invalid clone discriminator: {discriminator!r}")
    body = parent_agent_id[len("aauth:") :]
    local, domain = body.rsplit("@", 1)
    if "+" in local:
        raise AAuthEgressError("depth_exceeded", "cannot spawn a depth-2 clone from an existing sub-agent")
    return f"aauth:{local}+{discriminator}@{domain}"


@dataclass(frozen=True)
class EnrolledAgentToken:
    token: str
    sub: str
    iss: str
    exp: int
    parent_agent: str | None = None


class AAuthEgressIdentity:
    """Manages one engine instance's AAuth keypair, `aa-agent+jwt` enrollment, and request signing."""

    def __init__(
        self,
        *,
        agent_id: str,
        seed32: bytes,
        token_endpoint: str | None = None,
        ssl_context: ssl.SSLContext | None = None,
        static_agent_token: str | None = None,
        parent_agent_token: str | None = None,
        token_ttl: int | None = None,
        refresh_margin_seconds: int = DEFAULT_REFRESH_MARGIN_SECONDS,
        strip_bearer: bool = True,
        now_fn: Callable[[], int] | None = None,
    ) -> None:
        if not af.is_valid_agent_id(agent_id):
            raise AAuthEgressError("invalid_input", f"invalid agent_id: {agent_id!r}")
        if len(seed32) != 32:
            raise AAuthEgressError("invalid_key", "seed32 must be 32 bytes")
        if token_endpoint is not None and not token_endpoint.startswith("https://"):
            raise AAuthEgressError("invalid_input", "token_endpoint must use https://")
        if not token_endpoint and not static_agent_token:
            raise AAuthEgressError("unconfigured", "either token_endpoint or static_agent_token is required")
        self.agent_id = agent_id
        self._seed32 = seed32
        self.public_jwk = af.build_public_jwk(seed32)
        self.token_endpoint = token_endpoint.rstrip("/") if token_endpoint else None
        self._ssl_context = ssl_context
        self._parent_agent_token = parent_agent_token
        self._token_ttl = token_ttl
        self._refresh_margin = max(0, int(refresh_margin_seconds))
        self.strip_bearer = bool(strip_bearer)
        self._now = now_fn or (lambda: int(time.time()))
        self._lock = threading.Lock()
        self._enrolled: EnrolledAgentToken | None = None
        if static_agent_token:
            claims = validate_enrolled_agent_token(
                static_agent_token,
                self._seed32,
                expected_sub=self.agent_id,
                now=self._now(),
            )
            self._enrolled = EnrolledAgentToken(
                token=static_agent_token,
                sub=claims["sub"],
                iss=str(claims.get("iss", "")).rstrip("/"),
                exp=int(claims["exp"]),
                parent_agent=claims.get("parent_agent"),
            )

    @classmethod
    def from_env(
        cls,
        *,
        agent_id: str | None = None,
        key_file: str | None = None,
        token_endpoint: str | None = None,
        agent_token_file: str | None = None,
        ssl_context: ssl.SSLContext | None = None,
        strip_bearer: bool = True,
    ) -> AAuthEgressIdentity:
        aid = (agent_id or os.environ.get("RE_AAUTH_AGENT_ID", "")).strip()
        if not aid:
            inst = os.environ.get("RE_INSTANCE_ID", "").strip()
            dom = os.environ.get("RE_AAUTH_PROVIDER_DOMAIN", "agents.realityengine.local").strip()
            if inst and dom:
                aid = f"aauth:{inst}@{dom}"
        if not aid:
            raise AAuthEgressError("unconfigured", "RE_AAUTH_AGENT_ID (or --aauth-agent-id) is required")

        kf = (key_file or os.environ.get("RE_AAUTH_AGENT_KEY_FILE", "")).strip() or None
        seed32 = load_or_create_instance_seed(kf)

        ep = (token_endpoint or os.environ.get("RE_AAUTH_TOKEN_ENDPOINT", "")).strip() or None
        static_tok: str | None = None
        tf = (agent_token_file or os.environ.get("RE_AAUTH_AGENT_TOKEN_FILE", "")).strip()
        if tf:
            p = Path(tf)
            if not p.is_file():
                raise AAuthEgressError("unconfigured", f"agent token file not found: {tf}")
            static_tok = p.read_text(encoding="utf-8").strip() or None

        return cls(
            agent_id=aid,
            seed32=seed32,
            token_endpoint=ep,
            ssl_context=ssl_context,
            static_agent_token=static_tok,
            strip_bearer=strip_bearer,
        )

    def _enroll_locked(self, now: int) -> EnrolledAgentToken:
        if not self.token_endpoint:
            raise AAuthEgressError("enrollment_unavailable", "no token_endpoint configured for enrollment/refresh")
        pop = build_pop_jwt(self._seed32, agent=self.agent_id, token_endpoint=self.token_endpoint, now=now)
        payload: dict[str, Any] = {
            "agent": self.agent_id,
            "cnf": {"jwk": self.public_jwk},
            "pop": pop,
        }
        if self._token_ttl is not None:
            payload["ttl"] = int(self._token_ttl)
        if self._parent_agent_token is not None:
            payload["parent_agent"] = self._parent_agent_token

        raw_body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        req = urllib.request.Request(
            self.token_endpoint,
            data=raw_body,
            method="POST",
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, context=self._ssl_context, timeout=15) as resp:
                status = getattr(resp, "status", 200)
                resp_body = resp.read()
        except urllib.error.HTTPError as exc:
            raise AAuthEgressError("enrollment_failed", f"Agent Provider returned HTTP {exc.code}") from exc
        except (OSError, urllib.error.URLError, ssl.SSLError) as exc:
            raise AAuthEgressError("enrollment_failed", f"Agent Provider unreachable: {exc}") from exc

        if status != 200:
            raise AAuthEgressError("enrollment_failed", f"Agent Provider returned HTTP {status}")
        try:
            data = json.loads(resp_body.decode("utf-8"))
        except Exception as exc:
            raise AAuthEgressError("enrollment_failed", "Agent Provider returned invalid JSON") from exc

        raw_token = data.get("agent_token") or data.get("token") if isinstance(data, dict) else None
        if not isinstance(raw_token, str) or not raw_token:
            raise AAuthEgressError("enrollment_failed", "Agent Provider response missing agent_token")
        claims = validate_enrolled_agent_token(
            raw_token,
            self._seed32,
            expected_sub=self.agent_id,
            now=now,
        )
        enrolled = EnrolledAgentToken(
            token=raw_token,
            sub=claims["sub"],
            iss=str(claims.get("iss", "")).rstrip("/"),
            exp=int(claims["exp"]),
            parent_agent=claims.get("parent_agent"),
        )
        self._enrolled = enrolled
        return enrolled

    def ensure_agent_token(self, *, force_refresh: bool = False) -> EnrolledAgentToken:
        """Return a valid, unexpired `aa-agent+jwt`, enrolling or refreshing over lane mTLS as needed."""
        with self._lock:
            now = self._now()
            if (
                not force_refresh
                and self._enrolled is not None
                and (self._enrolled.exp - now) > self._refresh_margin
            ):
                return self._enrolled
            if not self.token_endpoint:
                if self._enrolled is not None and now < self._enrolled.exp:
                    return self._enrolled
                raise AAuthEgressError("expired_agent_token", "static aa-agent+jwt expired and no token_endpoint configured")
            return self._enroll_locked(now)

    def spawn_clone(self, *, discriminator: str, key_path: str | os.PathLike[str] | None = None) -> AAuthEgressIdentity:
        """Create a depth-1 clone sub-agent identity with a distinct Ed25519 keypair (D4 / AAUTH-08)."""
        parent_enrolled = self.ensure_agent_token()
        if parent_enrolled.parent_agent is not None:
            raise AAuthEgressError("depth_exceeded", "cannot spawn a depth-2 clone from an existing sub-agent")
        clone_sub = derive_clone_agent_id(self.agent_id, discriminator)
        clone_seed = load_or_create_instance_seed(key_path)
        if clone_seed == self._seed32:
            raise AAuthEgressError("key_reuse", "clone sub-agent must use a distinct Ed25519 keypair")
        return AAuthEgressIdentity(
            agent_id=clone_sub,
            seed32=clone_seed,
            token_endpoint=self.token_endpoint,
            ssl_context=self._ssl_context,
            parent_agent_token=parent_enrolled.token,
            token_ttl=self._token_ttl,
            refresh_margin_seconds=self._refresh_margin,
            strip_bearer=self.strip_bearer,
            now_fn=self._now,
        )

    def sign_outbound_request(
        self,
        *,
        method: str,
        url: str,
        headers: Mapping[str, str] | None = None,
        body: bytes = b"",
        nonce: str | None = None,
        origin_instance: str | None = None,
    ) -> dict[str, str]:
        """Sign an outbound HTTPS request (e.g. A2A SendMessage) under RFC 9421 + Signature-Key.

        When `origin_instance` is provided (cross-instance egress, AAUTH_PROFILE §5.4.1),
        attaches `AAuth-Origin-Instance` and covers `aauth-origin-instance` in `Signature-Input`.
        """
        if not isinstance(url, str) or not url.startswith("https://"):
            raise AAuthEgressError("insecure_target", "outbound AAuth target URL must use https://")
        if origin_instance is not None and not af.is_valid_instance_urn(origin_instance):
            raise AAuthEgressError("invalid_input", f"invalid origin_instance URN: {origin_instance!r}")
        enrolled = self.ensure_agent_token()
        clean_headers: dict[str, str] = {}
        for k, v in (headers or {}).items():
            kl = k.lower()
            if kl in (
                "signature-key",
                "signature-input",
                "signature",
                "content-digest",
                af.ORIGIN_INSTANCE_COMPONENT,
            ):
                continue
            if self.strip_bearer and kl == "authorization" and v.strip().lower().startswith("bearer "):
                continue
            clean_headers[k] = v

        if origin_instance is not None:
            clean_headers[af.ORIGIN_INSTANCE_HEADER] = origin_instance.strip()

        fresh_nonce = nonce if nonce is not None else secrets.token_urlsafe(18)
        return af.sign_http_request(
            method=method.upper(),
            url=url,
            headers=clean_headers,
            body=body,
            seed32=self._seed32,
            agent_jwt=enrolled.token,
            created=self._now(),
            nonce=fresh_nonce,
            include_alg=True,
        )
