"""HTTP/mTLS probe client for K2 PE surfaces and compatible A2A services."""

from __future__ import annotations

import json
import ssl
import sys
from pathlib import Path
from typing import Any
from urllib import error, request

RE_EXTENSION_URI = "https://github.com/jateeter/RealityEngine_CI/blob/re-a2a-v0.1/docs/A2A_FRAMEWORK_SPEC.md"


def _install_lane_tls_if_configured() -> None:
    lib_dir = Path(__file__).resolve().parents[3] / "scripts" / "lib"
    if str(lib_dir) not in sys.path:
        sys.path.insert(0, str(lib_dir))
    try:
        import re_tls  # noqa: PLC0415

        re_tls.install_lane_opener()
    except Exception:
        pass


def request_json(
    url: str,
    *,
    method: str = "GET",
    body: Any = None,
    headers: dict[str, str] | None = None,
    timeout: int = 10,
) -> tuple[int, dict[str, str], Any]:
    """Perform an HTTP/HTTPS JSON call without throwing on 4xx/5xx responses."""
    _install_lane_tls_if_configured()
    req_headers = {"Accept": "application/json", **(headers or {})}
    raw_body = None
    if body is not None:
        raw_body = json.dumps(body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = request.Request(url, data=raw_body, method=method, headers=req_headers)
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw) if raw else None
            except ValueError:
                parsed = raw
            return int(resp.status), dict(resp.headers), parsed
    except error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw else None
        except ValueError:
            parsed = raw
        return int(exc.code), dict(exc.headers), parsed
    except (error.URLError, ssl.SSLError, TimeoutError, OSError) as exc:
        return 0, {}, {"error": str(exc)}


def is_unsupported_501(status: int, payload: Any) -> bool:
    return status == 501 and isinstance(payload, dict) and payload.get("participation") == "unsupported"


def probe_pe_k2(pe_url: str) -> tuple[int, list[str]]:
    """Probe K2 routes on a live PE URL. Returns (exit_code, messages)."""
    base = pe_url.rstrip("/")
    msgs: list[str] = []

    st_status, _, status_body = request_json(f"{base}/api/integrations/a2a/status")
    if st_status == 0:
        return 3, [f"PE unreachable at {base}: {status_body}"]
    if is_unsupported_501(st_status, status_body):
        return 3, [f"PE at {base} reports participation=unsupported (501)"]
    if st_status != 200 or not isinstance(status_body, dict):
        return 1, [f"GET /api/integrations/a2a/status returned HTTP {st_status}: {status_body}"]
    for key in ("participation", "enabled", "reA2aVersion", "a2aVersion", "acsVersion"):
        if key not in status_body:
            msgs.append(f"GET /api/integrations/a2a/status missing required field {key!r}")

    card_status, _, card_body = request_json(f"{base}/.well-known/agent-card.json")
    if is_unsupported_501(card_status, card_body):
        return 3, [f"PE card route at {base} reports participation=unsupported (501)"]
    if card_status != 200 or not isinstance(card_body, dict):
        msgs.append(f"GET /.well-known/agent-card.json returned HTTP {card_status}")
    else:
        exts = ((card_body.get("capabilities") or {}).get("extensions")) or []
        has_ext = any(isinstance(e, dict) and e.get("uri") == RE_EXTENSION_URI and e.get("required") is True for e in exts)
        if not has_ext:
            msgs.append("Agent Card does not declare required re-a2a-v0.1 extension")

    asks_status, _, asks_body = request_json(f"{base}/api/integrations/a2a/asks")
    if asks_status != 200 or not isinstance(asks_body, dict) or not isinstance(asks_body.get("asks"), list):
        msgs.append(f"GET /api/integrations/a2a/asks returned HTTP {asks_status} / non-list asks")

    if msgs:
        return 1, msgs
    return 0, [f"PE at {base} satisfies K2 surface checks"]


def probe_compatible_service(service_url: str) -> tuple[int, list[str]]:
    """Verify a compatible service declares and preserves the re-a2a-v0.1 extension."""
    base = service_url.rstrip("/")
    card_status, _, card_body = request_json(f"{base}/.well-known/agent-card.json")
    if card_status == 0:
        return 3, [f"Compatible service unreachable at {base}: {card_body}"]
    if card_status != 200 or not isinstance(card_body, dict):
        return 1, [f"GET /.well-known/agent-card.json returned HTTP {card_status}"]
    exts = ((card_body.get("capabilities") or {}).get("extensions")) or []
    if not any(isinstance(e, dict) and e.get("uri") == RE_EXTENSION_URI and e.get("required") is True for e in exts):
        return 1, [f"Service card at {base} missing required extension {RE_EXTENSION_URI}"]
    return 0, [f"Compatible service at {base} declares {RE_EXTENSION_URI}"]
