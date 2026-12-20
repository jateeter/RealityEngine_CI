#!/usr/bin/env python3
"""Reset-and-trace cleanliness verifier (RealityEngine_CI#1025).

Verifies the 5-voter reset clearing contract end to end on a live universe:

1. Traffic writes trace-exported records on every voter:
   - a semantic observation on RE (`GET /api/audit/semantics`), via a single
     `POST /api/push` (or `POST /api/engine/process` fallback);
   - a localAI invocation record on PE (`GET /api/integrations/localai/ledger`),
     via a refused contract-probe `POST /api/integrations/localai/invoke`
     (which always records without needing localAIStack up);
   - any dispatch records (`GET /api/dispatch/ledger`) created by the push.
2. Default reset (`POST /api/engine/reset {}`, `POST /api/reset {}`) reports
   `auditCleared: false` on both halves and preserves the audit and ledger
   records.
3. Clean-floor reset (`reset_pair(..., clear_audit=True)`, sending
   `?clearAudit=true` and `{"clearAudit": true}` to both RE and PE) reports
   `auditCleared: true` on both halves and empties on every voter:
   - `GET {re}/api/audit/semantics` (`records == []`, `count == 0`);
   - `GET {pe}/api/dispatch/ledger` (`records == []`);
   - `GET {pe}/api/integrations/localai/ledger` (`records == []`);
   - `GET {pe}/api/state` (`lastPush is None`, `globalStep == 0`).
4. When `RealityEngine_Machines/scripts/export-runtime-trace.py` is available
   (and `--check-trace-export` is enabled, default on), exports a trace without
   `--push` and asserts zero `re:SequenceObservation`, `re:DispatchRecord`,
   `re:ACPDispatch`, and `re:MCPInvocation` events remain on every voter.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import sys
import urllib.error
import urllib.request
from typing import Any

CI_DIR = pathlib.Path(__file__).resolve().parents[1]
LIB_DIR = CI_DIR / "scripts" / "lib"
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))

from reset_contract import reset_pair  # noqa: E402


def _install_tls() -> None:
    try:
        import re_tls

        re_tls.install_lane_opener()
    except Exception:
        pass


def _request_json(
    method: str,
    url: str,
    body: Any = None,
    timeout: float = 30.0,
) -> tuple[int, Any]:
    _install_tls()
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw) if raw.strip() else {}
        except ValueError:
            payload = {"raw": raw}
        return err.code, payload


def _get_json(url: str, timeout: float = 30.0) -> tuple[int, Any]:
    return _request_json("GET", url, None, timeout=timeout)


def _post_json(url: str, body: Any, timeout: float = 30.0) -> tuple[int, Any]:
    return _request_json("POST", url, body, timeout=timeout)


def _load_exporter(machines_dir: pathlib.Path | None) -> Any | None:
    candidates: list[pathlib.Path] = []
    if machines_dir is not None:
        candidates.append(machines_dir / "scripts" / "export-runtime-trace.py")
    candidates.append(CI_DIR.parent / "RealityEngine_Machines" / "scripts" / "export-runtime-trace.py")
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("export_runtime_trace", path)
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod
    return None


def _seed_voter(re_url: str, pe_url: str) -> list[str]:
    """Write a trace-exported event on RE and a ledger record on PE."""
    notes: list[str] = []
    # 1. Refused contract-probe invoke ALWAYS writes to GET /api/integrations/localai/ledger.
    st_inv, _ = _post_json(
        f"{pe_url}/api/integrations/localai/invoke",
        {"endpoint": "/v1/models", "method": "GET", "requestClass": "contract-probe"},
    )
    if st_inv not in (200, 403, 502):
        notes.append(f"localai/invoke returned unexpected status {st_inv}")
    # 2. One compact push exercises PE -> RE -> audit/dispatch.
    st_push, _ = _post_json(f"{pe_url}/api/push", {"compact": True})
    if not (200 <= st_push < 300):
        notes.append(f"POST /api/push returned {st_push}")
    return notes


def verify_voter(
    engine_id: str,
    re_url: str,
    pe_url: str,
    exporter: Any | None = None,
) -> dict[str, Any]:
    re_url = re_url.rstrip("/")
    pe_url = pe_url.rstrip("/")
    failures: list[str] = []

    seed_notes = _seed_voter(re_url, pe_url)

    _, re_audit_before = _get_json(f"{re_url}/api/audit/semantics")
    _, pe_disp_before = _get_json(f"{pe_url}/api/dispatch/ledger")
    _, pe_loc_before = _get_json(f"{pe_url}/api/integrations/localai/ledger")

    re_before_n = len(re_audit_before.get("records", [])) if isinstance(re_audit_before, dict) else 0
    disp_before_n = len(pe_disp_before.get("records", [])) if isinstance(pe_disp_before, dict) else 0
    loc_before_n = len(pe_loc_before.get("records", [])) if isinstance(pe_loc_before, dict) else 0

    if loc_before_n < 1:
        failures.append(
            f"{engine_id}: expected >=1 localAI ledger record before reset, got {loc_before_n}"
        )

    # 1. Plain reset must keep audit and ledger records and report auditCleared=false.
    st_re_plain, re_plain = _post_json(f"{re_url}/api/engine/reset", {})
    st_pe_plain, pe_plain = _post_json(f"{pe_url}/api/reset", {})
    if not (200 <= st_re_plain < 300):
        failures.append(f"{engine_id}: plain RE reset returned {st_re_plain}")
    elif isinstance(re_plain, dict) and re_plain.get("auditCleared") is not False:
        failures.append(
            f"{engine_id}: plain RE reset expected auditCleared=false, got {re_plain.get('auditCleared')!r}"
        )
    if not (200 <= st_pe_plain < 300):
        failures.append(f"{engine_id}: plain PE reset returned {st_pe_plain}")
    elif isinstance(pe_plain, dict) and pe_plain.get("auditCleared") is not False:
        failures.append(
            f"{engine_id}: plain PE reset expected auditCleared=false, got {pe_plain.get('auditCleared')!r}"
        )

    _, re_audit_plain = _get_json(f"{re_url}/api/audit/semantics")
    _, pe_disp_plain = _get_json(f"{pe_url}/api/dispatch/ledger")
    _, pe_loc_plain = _get_json(f"{pe_url}/api/integrations/localai/ledger")
    if len(re_audit_plain.get("records", [])) < re_before_n:
        failures.append(f"{engine_id}: plain RE reset dropped semantic audit records")
    if len(pe_disp_plain.get("records", [])) < disp_before_n:
        failures.append(f"{engine_id}: plain PE reset dropped dispatch ledger records")
    if len(pe_loc_plain.get("records", [])) < loc_before_n:
        failures.append(f"{engine_id}: plain PE reset dropped localAI ledger records")

    # 2. clearAudit=true reset must empty RE audit + PE dispatch & localAI ledgers + lastPush.
    failures.extend(reset_pair(_post_json, re_url, pe_url, engine_id, clear_audit=True))

    st_aud, re_audit_after = _get_json(f"{re_url}/api/audit/semantics")
    st_disp, pe_disp_after = _get_json(f"{pe_url}/api/dispatch/ledger")
    st_loc, pe_loc_after = _get_json(f"{pe_url}/api/integrations/localai/ledger")
    st_state, pe_state_after = _get_json(f"{pe_url}/api/state")

    re_after_n = len(re_audit_after.get("records", [])) if isinstance(re_audit_after, dict) else -1
    disp_after_n = len(pe_disp_after.get("records", [])) if isinstance(pe_disp_after, dict) else -1
    loc_after_n = len(pe_loc_after.get("records", [])) if isinstance(pe_loc_after, dict) else -1

    if not (200 <= st_aud < 300) or re_after_n != 0 or re_audit_after.get("count", re_after_n) != 0:
        failures.append(
            f"{engine_id}: RE /api/audit/semantics not empty after clearAudit reset "
            f"(status={st_aud}, records={re_after_n})"
        )
    if not (200 <= st_disp < 300) or disp_after_n != 0:
        failures.append(
            f"{engine_id}: PE /api/dispatch/ledger not empty after clearAudit reset "
            f"(status={st_disp}, records={disp_after_n})"
        )
    if not (200 <= st_loc < 300) or loc_after_n != 0:
        failures.append(
            f"{engine_id}: PE /api/integrations/localai/ledger not empty after clearAudit reset "
            f"(status={st_loc}, records={loc_after_n})"
        )
    if not (200 <= st_state < 300):
        failures.append(f"{engine_id}: PE /api/state returned {st_state} after clearAudit reset")
    else:
        if pe_state_after.get("lastPush") is not None:
            failures.append(f"{engine_id}: PE lastPush not null after reset")
        if pe_state_after.get("globalStep") not in (0, None):
            failures.append(
                f"{engine_id}: PE globalStep expected 0 after reset, got {pe_state_after.get('globalStep')!r}"
            )

    trace_counts: dict[str, int] | None = None
    if exporter is not None:
        tr = exporter.export(engine_id, re_url, pe_url, do_push=False)
        trace_counts = dict(tr.counts)
        for cls in (
            "re:SequenceObservation",
            "re:DispatchRecord",
            "re:ACPDispatch",
            "re:MCPInvocation",
        ):
            n = trace_counts.get(cls, 0)
            if n != 0:
                failures.append(
                    f"{engine_id}: exported trace still contains {n} {cls} record(s) after clearAudit reset"
                )

    return {
        "engine": engine_id,
        "seedNotes": seed_notes,
        "before": {
            "reAudit": re_before_n,
            "peDispatchLedger": disp_before_n,
            "peLocalAiLedger": loc_before_n,
        },
        "afterClearAudit": {
            "reAudit": re_after_n,
            "peDispatchLedger": disp_after_n,
            "peLocalAiLedger": loc_after_n,
        },
        "traceCounts": trace_counts,
        "failures": failures,
        "pass": not failures,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify clearAudit reset empties trace-exported records across voters (#1025).")
    ap.add_argument("--registry", required=True, help="Path to registry.json")
    ap.add_argument("--machines-repo", default=None, help="Optional path to RealityEngine_Machines checkout")
    ap.add_argument("--no-trace-export", action="store_true", help="Skip export-runtime-trace.py check")
    ap.add_argument("--out", default=None, help="Optional output JSON report path")
    args = ap.parse_args(argv)

    registry = json.loads(pathlib.Path(args.registry).read_text(encoding="utf-8"))
    instances = [
        inst
        for inst in registry.get("instances", [])
        if inst.get("re_url") and inst.get("pe_url")
        and inst.get("pe_participation") != "unsupported"
    ]
    if not instances:
        print("reset-trace-clean: FAIL — registry lists no RE+PE voting instances", file=sys.stderr)
        return 1

    exporter = None
    if not args.no_trace_export:
        exporter = _load_exporter(pathlib.Path(args.machines_repo) if args.machines_repo else None)

    results = [
        verify_voter(inst["id"], inst["re_url"], inst["pe_url"], exporter=exporter)
        for inst in instances
    ]
    failures = [f for r in results for f in r["failures"]]
    summary = {
        "voters": [r["engine"] for r in results],
        "traceExportChecked": exporter is not None,
        "results": results,
        "failures": failures,
        "pass": not failures,
    }

    if args.out:
        out_path = pathlib.Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    for r in results:
        status = "PASS" if r["pass"] else "FAIL"
        print(
            f"reset-trace-clean [{status}] {r['engine']}: "
            f"before={r['before']} afterClearAudit={r['afterClearAudit']}"
        )
    if failures:
        for f in failures:
            print(f"  FAIL: {f}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
