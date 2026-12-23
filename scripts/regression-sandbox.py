#!/usr/bin/env python3
"""Stage `sandbox`: a replica seeded from near-miss K-lines, N-of-N (RealityEngine_CI#605, #603).

Done when (#605): a replica booted from a bundle of the regression universe
re-establishes a sampled set of near-misses on each of the three engines, the
source stores are unchanged, and the replica's own K-lines are in its own store.

After `kline-boundaries` has left abandoned K-lines in the voters' stores:
  export     from every voter, its near-misses and the completed K-lines of the
             same focal machines as one bundle (scripts/sandbox.py export). The
             three must agree on what the sandbox replays: the same near-miss
             sample, the same affected machines (focal, scope, contributors), and
             the same scoped fingerprint from each voter's replica clones (#935).
             A store keeps its instance's whole history, so bundle sizes may
             differ and are reported, not compared;
  up         one sandbox of three new instances, from one bundle: a replica of
             each voting runtime, one at a time, each with a sandbox lane UUID,
             its own state, store, registry and port, its corpus the scoped one
             cloned from the source (refused unless its fingerprint matches),
             the bundle imported read-only;
  replay     a sample of near-misses, each restored from its activeBefore (a
             capture right after it is the restored K-line, still naming the
             source instance in its clocks, #904) and
             replayed faithfully (its OSREs must reproduce and it must be
             abandoned again), then with the failing cell flipped;
  down       and the source's store is byte-identical to before the replica ran.

Across the three replicas the replays agree: the same near-misses, reproduced
alike, and the same outcome when varied (docs/QUORUM_CONTRACT.md, no reference
member). No voter's store or the instance registry changes while they run.

TLS lane only: with RE_TLS off the stage is not evaluable, never plaintext.

Usage:
  regression-sandbox.py --registry FILE --corpus DIR --out REPORT [--repo RUNTIME=DIR ...] [--sample N]
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
import re_tls  # noqa: E402
re_tls.install_lane_opener()
import instance_uuids  # noqa: E402
from followers import voters  # noqa: E402
import numeric_agreement as NA  # noqa: E402  (#1139)

spec = importlib.util.spec_from_file_location("sandbox", HERE / "sandbox.py")
sandbox = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sandbox)

from voting_set import QUORUM_NAME, VOTING_RUNTIMES as VOTERS  # noqa: E402  (QUORUM_CONTRACT.md section 1)


def tree_digest(root: Path) -> str:
    """One sha256 over every file under ROOT: names and bytes, in path order."""
    h = hashlib.sha256()
    for f in sorted(p for p in root.rglob("*") if p.is_file()):
        h.update(str(f.relative_to(root)).encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def ns(**kw: Any) -> argparse.Namespace:
    return argparse.Namespace(**kw)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--registry", required=True)
    ap.add_argument("--corpus", required=True, help="the machines/ directory the universe booted from")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--repo", action="append", default=[], metavar="RUNTIME=DIR")
    ap.add_argument("--kline-store", type=Path, help="the voters' K-line store parent")
    ap.add_argument("--sample", type=int, default=8)
    args = ap.parse_args()
    report: dict[str, Any] = {"stage": "sandbox", "issue": "RealityEngine_CI#605", "runtimes": {}}
    args.out.parent.mkdir(parents=True, exist_ok=True)

    def finish(result: str, failures: list[str], reason: str | None = None) -> int:
        report.update(result=result, failures=failures)
        if reason:
            report["reason"] = reason
        args.out.write_text(json.dumps(report, indent=2) + "\n")
        for vid, r in report["runtimes"].items():
            print(f"  {vid}: {json.dumps({k: r[k] for k in ('klines', 'affectedMachines', 'scopedFingerprint', 'machines', 'replayed', 'recaptured', 'reproduced', 'completedWhenVaried', 'replicaKlines', 'sourceUnchanged') if k in r})}")
        for f in failures:
            print(f"  FAIL {f}")
        print(f"sandbox: {result.upper()}" + (f" ({reason})" if reason else ""))
        return 0 if result in ("pass", "not-evaluable", "not-applicable") else 1

    if os.environ.get("RE_TLS", "off") != "on":
        return finish("not-evaluable", [], "a replica runs on the TLS lane only (RE_TLS=on)")
    doc = sandbox.load_registry(args.registry)
    by_runtime = {i["runtime"]: i for i in voters(doc.get("instances", [])) if i.get("runtime") in VOTERS}
    missing = [rt for rt in VOTERS if rt not in by_runtime]
    if missing:
        return finish("not-applicable", [], f"{QUORUM_NAME} needs {', '.join(VOTERS)}; this deployment lacks {', '.join(missing)}")
    repos = dict(r.split("=", 1) for r in args.repo)
    store_parent = args.kline_store or Path(instance_uuids.clock_dir()).parent / "klines"
    failures: list[str] = []
    outcomes: dict[str, dict[str, Any]] = {}
    scratch = Path(tempfile.mkdtemp(prefix="sandbox-stage-"))
    # The replica never writes the source's instance registry (#605, isolation).
    registry_file = Path(args.registry) if Path(args.registry).is_file() else None
    registry_before = hashlib.sha256(registry_file.read_bytes()).hexdigest() if registry_file else None
    try:
        # A. Every voter exports; the three must agree on what the sandbox replays
        #    (no reference voter): the near-miss sample, the affected machines, and
        #    the scoped fingerprint from each voter's replica clones (#935).
        bundles: dict[str, Path] = {}
        agreed: dict[str, dict[str, Any]] = {}
        before: dict[str, str | None] = {}
        for rt in VOTERS:
            inst = by_runtime[rt]
            iid = inst["id"]
            r: dict[str, Any] = {}
            report["runtimes"][iid] = r
            bundle = scratch / f"{iid}.jsonl"
            try:
                sandbox.cmd_export(ns(registry=args.registry, source=iid, out=str(bundle)))
            except (SystemExit, ValueError, OSError) as exc:
                failures.append(f"{iid}: export: {exc}")
                continue
            bundles[rt] = bundle
            source_store = store_parent / str(inst.get("instance_uuid", "")).lower()
            before[rt] = tree_digest(source_store) if source_store.is_dir() else None
            _, records = sandbox.read_bundle(bundle)
            klines = [k for k in records if k.get("format") in ("re-kline/1", "re-kline/2", "re-kline/3", "re-kline/4")]
            affected = sandbox.affected_machines(records)
            try:
                scope = sandbox.clone_corpus(inst["re_url"].rstrip("/"), affected, scratch / f"corpus-{iid}" / "machines")
            except (SystemExit, ValueError, OSError) as exc:
                failures.append(f"{iid}: replica clone: {exc}")
                continue
            # What the sandbox replays must agree. The whole bundle need not: each voter's
            # store keeps its instance's history across universes (re-kline/1 records from
            # before the windows, runs cut short), so its count is reported, not compared.
            sample = [sandbox.sample_key(k) for k in sandbox.sample_near_misses(records, args.sample)]
            agreed[rt] = {"sample": sample, "affected": affected, "fingerprint": scope["fingerprint"]}
            r.update(klines=len(klines), affectedMachines=len(affected), scopedFingerprint=scope["fingerprint"],
                     assets=len(scope["assets"]))
        if len(agreed) == len(VOTERS):
            # #1139: the number of affected machines first, held to agreement;
            # then the sets themselves, which can differ at one count.
            verdict = NA.judge("affected machines", {rt: len(v["affected"]) for rt, v in agreed.items()},
                               list(agreed))
            if verdict["failure"]:
                failures.append(verdict["failure"])
            for field in ("sample", "affected", "fingerprint"):
                if field == "affected" and verdict["failure"]:
                    continue
                if len({json.dumps(v[field]) for v in agreed.values()}) != 1:
                    failures.append(f"the voters' bundles differ in {field}: "
                                    + json.dumps({rt: v[field] if field != "affected" else len(v[field])
                                                  for rt, v in agreed.items()})[:400])
        # B. One sandbox of three: a replica of each voting runtime from one bundle,
        #    one at a time (memory), each replaying the same near-misses.
        src_rt = next((rt for rt in VOTERS if rt in bundles), None)
        if src_rt is None:
            return finish("fail", failures or ["no voter exported a bundle"])
        src = by_runtime[src_rt]
        report["sandbox"] = {"source": src["id"], "replicas": {}}
        for rt in VOTERS:
            name = f"regression-{rt}"
            r = report["sandbox"]["replicas"].setdefault(rt, {})
            if (sandbox.state_of(name) / "replica.json").exists():
                sandbox.cmd_down(ns(name=name))
            shutil.rmtree(sandbox.state_of(name), ignore_errors=True)
            try:
                sandbox.cmd_up(ns(registry=args.registry, source=src["id"], bundle=str(bundles[src_rt]),
                                  corpus=args.corpus, runtime=rt, repo=repos.get(rt), name=name))
            except (SystemExit, ValueError, OSError) as exc:
                failures.append(f"replica {rt}: up: {exc}")
                continue
            state = sandbox.state_of(name)
            try:
                sandbox.cmd_replay(ns(name=name, kline=None, sample=args.sample, vary=None))
            except (SystemExit, ValueError, OSError) as exc:
                failures.append(f"replica {rt}: replay: {exc}")
            finally:
                meta = json.loads((state / "replica.json").read_text())
                sandbox.cmd_down(ns(name=name))
            ledger = [json.loads(l) for l in (state / "experiments.jsonl").read_text().splitlines() if l.strip()] \
                if (state / "experiments.jsonl").exists() else []
            if ledger:
                shutil.copyfile(state / "experiments.jsonl", args.out.parent / f"sandbox-{rt}-experiments.jsonl")
            replica_store = state / "klines" / meta["replica"]
            own = sum(1 for f in replica_store.glob("segment-*.jsonl") for line in f.read_text().splitlines() if line)
            imported = list((replica_store / "imported").rglob("*.jsonl"))
            r.update(replica=meta["replica"], machines=len((meta.get("scope") or {}).get("machines") or []),
                     fingerprint=meta.get("fingerprint"), replayed=len(ledger),
                     recaptured=sum(1 for e in ledger if e["faithful"].get("recaptured")),
                     reproduced=sum(1 for e in ledger if e["faithful"].get("reproduced")),
                     abandonedAgain=sum(1 for e in ledger if e["faithful"].get("abandoned")),
                     completedWhenVaried=sum(1 for e in ledger if (e.get("varied") or {}).get("completed")),
                     replicaKlines=own, imported=len(imported),
                     # Assets: a simulacrum of each the replica clones hold (#935, lass#41).
                     # A missing one is named, not failed: its lanes are in the K-lines.
                     assetsTaken=len((((meta.get("scope") or {}).get("simulacra")) or {}).get("taken") or []),
                     assetsMissing=(((meta.get("scope") or {}).get("simulacra")) or {}).get("missing") or [])
            report["runtimes"].setdefault(f"replica-{rt}", r)
            if not ledger:
                failures.append(f"replica {rt}: no near-miss was replayed")
            if r["reproduced"] != len(ledger):
                failures.append(f"replica {rt}: {len(ledger) - r['reproduced']} of {len(ledger)} near-misses did not reproduce")
            if r["recaptured"] != len(ledger):
                failures.append(f"replica {rt}: {len(ledger) - r['recaptured']} of {len(ledger)} restores did not capture "
                                "back as the restored K-line, the source's clocks included (#904)")
            if own == 0:
                failures.append(f"replica {rt}: the replica recorded no K-line of its own")
            if not imported or any(os.access(f, os.W_OK) for f in imported):
                failures.append(f"replica {rt}: the bundle is not imported read-only under the replica's store")
            if meta["replica"] in {str(i.get("instance_uuid", "")).lower() for i in by_runtime.values()}:
                failures.append(f"replica {rt}: the replica took a voter's UUID")
            outcomes[rt] = {f"{e['focal']['machine']}/{e['focal']['sequence']}@{e['difference'].get('cell')}":
                            [e["faithful"].get("reproduced"), e["faithful"].get("abandoned"),
                             (e.get("varied") or {}).get("completed")] for e in ledger}
            shutil.rmtree(state, ignore_errors=True)
        if len(outcomes) == len(VOTERS) and len({json.dumps(o, sort_keys=True) for o in outcomes.values()}) != 1:
            failures.append("the replicas' replays differ: " + json.dumps(
                {rt: sorted(o.items()) for rt, o in outcomes.items()})[:600])
        report["agreement"] = len(outcomes) == len(VOTERS) and \
            len({json.dumps(o, sort_keys=True) for o in outcomes.values()}) == 1
        # Isolation: no voter's store changed while the replicas ran.
        for rt, digest in before.items():
            inst = by_runtime[rt]
            source_store = store_parent / str(inst.get("instance_uuid", "")).lower()
            unchanged = digest is not None and digest == (tree_digest(source_store) if source_store.is_dir() else None)
            report["runtimes"][inst["id"]]["sourceUnchanged"] = unchanged
            if not unchanged:
                failures.append(f"{inst['id']}: the source store changed while the replicas ran ({source_store})")
        if registry_file:
            report["sourceRegistryUnchanged"] = hashlib.sha256(registry_file.read_bytes()).hexdigest() == registry_before
            if not report["sourceRegistryUnchanged"]:
                failures.append(f"the source's instance registry changed while the replicas ran ({registry_file})")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return finish("pass" if not failures else "fail", failures)


if __name__ == "__main__":
    sys.exit(main())
