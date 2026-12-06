"""Deterministic scripted A2A v1.0.1 mock agent server (task K12 harness)."""

from __future__ import annotations

import contextlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

RE_EXTENSION_URI = "https://github.com/jateeter/RealityEngine_CI/blob/re-a2a-v0.1/docs/A2A_FRAMEWORK_SPEC.md"


class _MockAgentState:
    def __init__(self, script: dict[str, Any] | None = None) -> None:
        self.script = script or {"mode": "return", "values": {"score": 1.0}}
        self.requests: list[dict[str, Any]] = []
        self.port: int = 0


def _build_handler(state: _MockAgentState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _write_json(self, code: int, payload: Any, extra_headers: dict[str, str] | None = None) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/.well-known/agent-card.json":
                card = {
                    "name": "re-conformance-mock-agent",
                    "version": "1.0.1",
                    "url": f"https://127.0.0.1:{state.port}/a2a",
                    "defaultInputModes": ["text/plain", "application/json"],
                    "defaultOutputModes": ["application/json"],
                    "capabilities": {
                        "streaming": False,
                        "extensions": [{"uri": RE_EXTENSION_URI, "required": True}],
                    },
                    "skills": [{"id": "re.test", "name": "Conformance Test Skill"}],
                    "metadata": {
                        "reA2aVersion": "re-a2a-v0.1",
                        "a2aVersion": "1.0.1",
                        "acsVersion": "0.1.5",
                    },
                }
                self._write_json(200, card)
                return
            self._write_json(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/a2a":
                self._write_json(404, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                rpc = json.loads(raw.decode("utf-8"))
            except ValueError:
                self._write_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
                return

            ext_hdr = self.headers.get("A2A-Extensions", "")
            msg = (rpc.get("params") or {}).get("message") or {}
            metadata = msg.get("metadata") or {}
            ext = metadata.get(RE_EXTENSION_URI) if isinstance(metadata, dict) else None
            state.requests.append({"headers": dict(self.headers), "rpc": rpc})

            if RE_EXTENSION_URI not in ext_hdr or not isinstance(ext, dict):
                self._write_json(
                    400,
                    {
                        "jsonrpc": "2.0",
                        "id": rpc.get("id"),
                        "error": {"code": -32602, "message": "Missing or invalid RealityEngine extension"},
                    },
                )
                return

            frame = ext.get("frame") or {}
            cont = frame.get("continuation") or {}
            echo = {
                "assetId": frame.get("assetId", "asset-0"),
                "continuationId": cont.get("continuationId", "k1"),
                "generation": cont.get("generation", 1),
                "documents": [
                    {k: d[k] for k in ("uri", "revision", "sha256") if k in d}
                    for d in (frame.get("documents") or [])
                ],
            }
            mode = state.script.get("mode", "return")
            if mode == "echo-tamper":
                echo["generation"] = int(echo.get("generation", 0)) + 99

            task_state = {"return": "completed", "park": "input-required", "fail": "failed"}.get(mode, "completed")
            return_part = {
                "outcome": "return" if mode in ("return", "echo-tamper") else mode,
                "return": state.script.get("return", {"ok": True}),
                "values": state.script.get("values", {}),
                "echo": echo,
            }
            if mode == "fail":
                return_part["reason"] = state.script.get("reason", "scripted_failure")

            task_obj = {
                "id": "task-conformance-1",
                "contextId": (ext.get("context") or {}).get("contextId", "re:ctx:test"),
                "status": {"state": task_state},
                "artifacts": [
                    {
                        "artifactId": "art-1",
                        "metadata": {RE_EXTENSION_URI: ext},
                        "parts": [{"data": return_part}],
                    }
                ],
            }
            self._write_json(
                200,
                {"jsonrpc": "2.0", "id": rpc.get("id"), "result": {"task": task_obj}},
                extra_headers={"A2A-Extensions": RE_EXTENSION_URI, "A2A-Version": "1.0"},
            )

    return Handler


@contextlib.contextmanager
def run_mock_agent(script: dict[str, Any] | None = None):
    """Run a scripted loopback mock A2A agent for local harness self-tests."""
    state = _MockAgentState(script)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _build_handler(state))
    state.port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, state
    finally:
        server.shutdown()
        server.server_close()
