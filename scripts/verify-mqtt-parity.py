#!/usr/bin/env python3
"""Cross-engine MQTT parity verifier (RealityEngine_CI#317, #520).

Compares the live-traffic-invariant MQTT contract across all voting PEs after
the exclusive MQTT window (`run_mqtt_yuma` + `mqtt_bridges mute`):

1. Broker & mapping parity: every voting PE connected and accepted the exact
   same mapping count (`enableAcceptedCount == count > 0`).
2. On-change ingest invariants: live message delivery counts naturally vary
   under live Yuma traffic (#317, #520), so this asserts invariants rather than
   exact delivery counts: every PE mapped at least one message/source, and when
   `messagesMapped` and `pushesTriggered` are reported, `0 <= pushesTriggered <= messagesMapped`
   (and `pushesTriggered >= 1` once `messagesMapped > 0`).
2b. Silent voter (#1199 (c); owner, 2026-12-29): message arrival from a live
   third-party broker is not compared as equality, but a voter that mapped 0
   messages while another voter mapped more than 0 is a defect signal and fails
   the stage, whatever sources it declared. Scala's bridge received nothing on
   the v0.0.3 runs and passed because its declared sources were non-zero.
2c. Declared source count (#1199 (b); owner, 2026-12-29): every voter declares
   the sources its rules fix at enable, so `observedMqttSourceCount` is a
   function of the mappings, not of broker traffic, and goes through the #1139
   rule: every voter reports the same count or the stage fails, with each
   voter's count on the line.
3. Source region & value parity (--check-live): for every MQTT source observed
   on two or more voting PEs, every voter agrees on exact `(offset, length)` and
   normalized values lie in `[0.0, 1.0]`.
4. Exclusivity handback (--check-live): after `mqtt_bridges mute`, every voting
   PE reports its MQTT bridge disabled (`enabled == False`, `connected == False`).
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import sys
import urllib.request
from typing import Any

CI_DIR = pathlib.Path(__file__).resolve().parents[1]
LIB_DIR = CI_DIR / "scripts" / "lib"
if str(LIB_DIR) not in sys.path:
    sys.path.insert(0, str(LIB_DIR))
import numeric_agreement as NA  # noqa: E402  (#1139)


def _fetch_json(url: str, timeout: float = 10.0) -> dict[str, Any]:
    try:
        import re_tls

        re_tls.install_lane_opener()
    except Exception:
        pass
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _extract_counters(report: dict[str, Any]) -> tuple[int | None, int | None]:
    for key in ("finalStatus", "broker"):
        blob = report.get(key)
        if key == "broker" and isinstance(blob, dict):
            blob = blob.get("status")
        if not isinstance(blob, dict):
            continue
        # Every PE reports its counters under `bridge` (the v003 runs, all five
        # voters); `stats` and the top level are older shapes. Reading only
        # those left messagesMapped null on every run, which hid a voter that
        # mapped nothing (#1199).
        stats = next((blob[k] for k in ("bridge", "stats") if isinstance(blob.get(k), dict)), blob)
        mapped = _int_or_none(stats.get("messagesMapped"))
        pushed = _int_or_none(stats.get("pushesTriggered"))
        if mapped is not None or pushed is not None:
            return mapped, pushed
    return None, None


def _extract_mqtt_sources(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    raw = payload.get("sources") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for src in raw:
        if not isinstance(src, dict):
            continue
        sid = str(src.get("id") or "")
        origin = str(src.get("origin") or src.get("kind") or "").lower()
        if not sid:
            continue
        if "mqtt" not in origin and not sid.lower().startswith(("mqtt", "yuma")):
            continue
        region = src.get("region") if isinstance(src.get("region"), dict) else {}
        offset = _int_or_none(region.get("offset"))
        length = _int_or_none(region.get("length"))
        values = src.get("values") if isinstance(src.get("values"), list) else []
        out[sid] = {"offset": offset, "length": length, "values": values}
    return out


def numeric_comparison(values, expected, instance_ids):
    """The #1139 rule (lib/numeric_agreement.py): every instance reports the same
    accepted mapping count, or the stage fails. A disagreement is never passed on
    the declarations: each instance's declared count is added to the failure line
    as annotation, and the machine registry holds no value for MQTT mappings."""
    if len(instance_ids) < 2:
        return {"source": "instance-consensus", "passed": False,
                "failures": [f"accepted MQTT mappings: {len(instance_ids)} instance(s), nothing to agree"]}
    verdict = NA.judge("accepted MQTT mappings", values, instance_ids)
    if not verdict["failure"]:
        return {"source": "instance-consensus", "passed": True, "failures": []}
    declared = ", ".join(f"{inst}={expected.get(inst)}" for inst in sorted(instance_ids))
    return {"source": "instance-consensus", "passed": False,
            "failures": [verdict["failure"] + f"; declared mappings: {declared}"]}


def source_count_comparison(counts, instance_ids):
    """#1199 (b): the #1139 rule over `observedMqttSourceCount`. Since every
    voter declares its fixed-topic sources at enable, the count follows the
    mappings and must agree. A voter reporting no count is unreadable and
    fails, never read as zero."""
    if len(instance_ids) < 2:
        return {"source": "instance-consensus", "passed": False,
                "failures": [f"observed MQTT sources: {len(instance_ids)} instance(s), nothing to agree"]}
    verdict = NA.judge("observed MQTT sources", counts, instance_ids)
    if not verdict["failure"]:
        return {"source": "instance-consensus", "passed": True, "failures": []}
    return {"source": "instance-consensus", "passed": False, "failures": [verdict["failure"]]}


def silent_voters(mapped: dict[str, int | None]) -> dict[str, Any]:
    """#1199 (c): fail when one voter mapped 0 messages while another mapped
    more than 0. Counts are not compared for equality (arrival from a live
    broker depends on timing); only zero against non-zero is a finding. Every
    voter's count is on the failure line, none as the reference (#138). A voter
    that reports no count is named as unreadable, never read as zero."""
    readable = {inst: n for inst, n in mapped.items() if n is not None}
    unreadable = sorted(inst for inst, n in mapped.items() if n is None)
    zero = sorted(inst for inst, n in readable.items() if n <= 0)
    nonzero = sorted(inst for inst, n in readable.items() if n > 0)
    failures: list[str] = []
    if zero and nonzero:
        counts = ", ".join(f"{inst}={mapped[inst]}" for inst in sorted(mapped))
        failures.append(
            f"messagesMapped: {', '.join(zero)} mapped 0 messages while "
            f"{', '.join(nonzero)} mapped some (rule: no voter silent while another "
            f"receives, #1199); per voter: {counts}"
        )
    return {"rule": "zero-vs-nonzero messagesMapped", "zero": zero, "nonzero": nonzero,
            "unreadable": unreadable, "passed": not failures, "failures": failures}


def evaluate(
    reports: dict[str, dict[str, Any]],
    live_status: dict[str, dict[str, Any]] | None = None,
    live_sources: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    disagreements: list[str] = []
    summaries: dict[str, dict[str, Any]] = {}

    if len(reports) < 2:
        disagreements.append(
            f"mqtt-parity requires at least 2 PE reports to compare; found {len(reports)}"
        )

    accepted_counts: dict[str, int | None] = {}
    source_counts: dict[str, int | None] = {}
    for inst in sorted(reports):
        rep = reports[inst]
        mappings = rep.get("mappings") if isinstance(rep.get("mappings"), dict) else {}
        broker = rep.get("broker") if isinstance(rep.get("broker"), dict) else {}
        sources = rep.get("sources") if isinstance(rep.get("sources"), dict) else {}

        declared_count = _int_or_none(mappings.get("count"))
        accepted = _int_or_none(mappings.get("enableAcceptedCount"))
        connected = bool(broker.get("connected"))
        obs_sources = _int_or_none(sources.get("observedMqttSourceCount")) or 0
        mapped, pushed = _extract_counters(rep)

        accepted_counts[inst] = accepted
        source_counts[inst] = _int_or_none(sources.get("observedMqttSourceCount"))
        summaries[inst] = {
            "status": rep.get("status"),
            "connected": connected,
            "mappingCount": declared_count,
            "enableAcceptedCount": accepted,
            "observedMqttSourceCount": obs_sources,
            "messagesMapped": mapped,
            "pushesTriggered": pushed,
        }

        if not connected:
            disagreements.append(f"{inst}: MQTT bridge did not connect")
        if declared_count is None or declared_count <= 0:
            disagreements.append(f"{inst}: no MQTT mappings resolved (count={declared_count})")
        if mapped is not None:
            if mapped <= 0 and obs_sources <= 0:
                disagreements.append(f"{inst}: observed 0 mapped messages and 0 MQTT sources")
            if pushed is not None:
                if pushed < 0 or pushed > mapped:
                    disagreements.append(
                        f"{inst}: on-change push invariant violated "
                        f"(pushesTriggered={pushed} > messagesMapped={mapped})"
                    )
                elif mapped > 0 and pushed == 0:
                    disagreements.append(
                        f"{inst}: mapped {mapped} message(s) but triggered 0 pushes"
                    )
        elif obs_sources <= 0:
            disagreements.append(f"{inst}: observed 0 MQTT sources")

    silent = silent_voters({inst: summary["messagesMapped"] for inst, summary in summaries.items()})
    disagreements.extend(silent["failures"])

    comparison = numeric_comparison(
        accepted_counts,
        {inst: summary["mappingCount"] for inst, summary in summaries.items()},
        list(reports),
    )
    disagreements.extend(comparison["failures"])

    source_comparison = source_count_comparison(source_counts, list(reports))
    disagreements.extend(source_comparison["failures"])

    if live_status:
        for inst in sorted(live_status):
            st = live_status[inst]
            enabled = bool(st.get("enabled"))
            conn = bool(st.get("connected"))
            summaries.setdefault(inst, {})["postMuteEnabled"] = enabled
            summaries.setdefault(inst, {})["postMuteConnected"] = conn
            if enabled or conn:
                disagreements.append(
                    f"{inst}: MQTT bridge still active after mute "
                    f"(enabled={enabled}, connected={conn})"
                )

    if live_sources:
        by_source: dict[str, dict[str, tuple[int | None, int | None]]] = {}
        for inst in sorted(live_sources):
            parsed = _extract_mqtt_sources(live_sources[inst])
            for sid, info in parsed.items():
                by_source.setdefault(sid, {})[inst] = (info["offset"], info["length"])
                for idx, val in enumerate(info["values"]):
                    if not isinstance(val, (int, float)) or isinstance(val, bool) or not math.isfinite(val):
                        disagreements.append(f"{inst}: source {sid}[{idx}] non-finite value {val!r}")
                    elif val < 0.0 or val > 1.0:
                        disagreements.append(
                            f"{inst}: source {sid}[{idx}]={val} outside normalized [0, 1] range"
                        )
        for sid, placements in sorted(by_source.items()):
            if len(placements) < 2:
                continue
            unique = set(placements.values())
            if len(unique) > 1:
                detail = ", ".join(f"{k}={v}" for k, v in sorted(placements.items()))
                disagreements.append(f"source {sid}: region placement disagreement ({detail})")

    return {
        "status": "passed" if not disagreements else "failed",
        "instances": summaries,
        "numericComparisons": {"acceptedMappings": comparison,
                               "observedMqttSources": source_comparison},
        "silentVoters": silent,
        "disagreements": disagreements,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify cross-engine MQTT parity (#317).")
    parser.add_argument("--reports-dir", required=True, help="Directory holding mqtt-yuma-<id>.json reports")
    parser.add_argument("--registry", help="Instance registry JSON path (for live post-mute checks)")
    parser.add_argument("--check-live", action="store_true", help="Verify live muted status and source regions")
    parser.add_argument("--out", help="Optional path to write JSON summary report")
    args = parser.parse_args(argv)

    rdir = pathlib.Path(args.reports_dir)
    reports: dict[str, dict[str, Any]] = {}
    for path in sorted(rdir.glob("mqtt-yuma-*.json")):
        inst = path.stem.removeprefix("mqtt-yuma-")
        if inst == "skipped":
            continue
        reports[inst] = json.loads(path.read_text(encoding="utf-8"))

    if args.registry:
        registry = json.loads(pathlib.Path(args.registry).read_text(encoding="utf-8"))
        for entry in registry.get("instances", []):
            if entry.get("id") and entry.get("pe_url"):
                reports.setdefault(entry["id"], {})

    live_status: dict[str, dict[str, Any]] | None = None
    live_sources: dict[str, dict[str, Any]] | None = None
    if args.check_live and args.registry:
        reg = json.loads(pathlib.Path(args.registry).read_text(encoding="utf-8"))
        live_status = {}
        live_sources = {}
        for entry in reg.get("instances", []):
            inst = entry.get("id")
            pe_url = entry.get("pe_url")
            if not inst or not pe_url or inst not in reports:
                continue
            live_status[inst] = _fetch_json(f"{pe_url}/api/mqtt/status")
            live_sources[inst] = _fetch_json(f"{pe_url}/api/sources")

    result = evaluate(reports, live_status=live_status, live_sources=live_sources)
    if args.out:
        out_path = pathlib.Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    for name, comparison in result["numericComparisons"].items():
        print(f"mqtt-parity: {name} source={comparison['source']} "
              f"{'PASS' if comparison['passed'] else 'FAIL'}")

    if result["status"] == "passed":
        print(f"mqtt-parity: PASS ({len(result['instances'])} instance(s) verified)")
        return 0
    print(f"mqtt-parity: FAIL ({len(result['disagreements'])} disagreement(s)):", file=sys.stderr)
    for item in result["disagreements"]:
        print(f"  - {item}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
