#!/usr/bin/env python3
"""Record the CES output contract for every domain, from one corpus-composed run.

A CES is a representation of a regular expression, so any difference between
runtimes is a defect rather than variance, and the quorum is N-of-N — never a
majority, and the largest cluster is not the answer (`docs/QUORUM_CONTRACT.md`
§1).

## What this replaces

The previous recorder drove one chain at a time by registering a source of its
own, `ces-contract-{run}-{runtime}`, and pushing vectors through it.
`SURFACE_SPEC.md` names that pattern and rules it out:

    A probe that registers its own source and pushes values through it is
    measuring a synthetic stimulus: it exercises whatever region it chose rather
    than the corpus, and three engines can agree on it while disagreeing on
    everything the corpus would have driven.

Every shard it produced was discarded rather than re-recorded, because a re-run
reproduces the artefact faithfully. The divergences those shards reported —
including a three-runtime split on the RS ring — do not exist: driven correctly
the three runtimes are byte-identical on both trajectory surfaces.

## The shape now

One drive, all domains. Arming the interned sources composes ISRESeed(n), and
one push advances every machine's sequence together, so the corpus drives itself
as a whole and the machines are exercised against each other in the shared
space. Each domain's shard is then a *projection* of that single run onto its
own machines. That is both more faithful than a per-domain sweep and far
cheaper: twelve shards from one drive rather than twelve boot-load-record
cycles.

A machine's contract is what it **committed**: OSRE(n) projected onto its
declared output region. OSRE is the resolved, single-valued, already-arbitrated
write set for the step, which is the one surface where the value is unambiguous.

## What a shard asserts, and what it does not

It asserts that under a stated stimulus the three runtimes committed the same
cells, each step read at its completion point: the drive waits for every step's
(ISRE, OSRE) pair on the engine's own synchronisation primitive
(`GET /api/engine/steps/:n/pair`, #375) rather than after a wall-clock settle.
The stimulus fingerprint is recorded in the shard so a later reader can tell
what conditions produced it, rather than assuming. Shards recorded before #375
carry `settleMs: 0` and `completionPoint: "none exposed"`; they stay comparable,
because comparability is resident machines, seed depth and steps.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Iterable
from urllib import error, request

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR / "lib"))
from voting_set import QUORUM_NAME, VOTING_RUNTIMES  # noqa: E402  (QUORUM_CONTRACT.md section 1)
import numeric_agreement as NA  # noqa: E402  (#1139)
import re_tls  # noqa: E402
re_tls.install_lane_opener()  # the lane CA and harness certificate when RE_TLS=on (#732)
from registry_url import registry_url  # noqa: E402

import ces_seed_drive as seed  # noqa: E402
from reset_contract import reset_instances  # noqa: E402

Json = dict[str, Any]

REPO_ROOT = SCRIPT_DIR.parent
# The corpus the universe booted on. startUniverse.sh reads the same variable,
# so a universe started on a worktree of the corpus (MACHINES_DIR=...) is
# recorded against that worktree and not against whatever branch the sibling
# checkout happens to be on: a shard's fingerprint must describe the machines
# the runtimes actually ran.
MACHINES_ROOT = Path(os.environ.get("MACHINES_DIR") or REPO_ROOT.parent / "RealityEngine_Machines")
# A corpus selection may name machines another repo owns: the regression corpus
# draws rag_corrective_cycle, session_rag_context and session_agent_context from
# localAIStack. The cesgen registry builder resolves them there, so the recorder
# must too, or the shard covers a narrower scope than the registry measures and
# reads `stale` (+3 added) the moment it is written.
LOCAL_AI_MACHINES = REPO_ROOT.parent / "localAIStack" / "data" / "machines"
SHARD_DIR = REPO_ROOT / "config" / "ces-contracts"


# ── transport ───────────────────────────────────────────────────────────────

def _req(method: str, url: str, body: Json | None = None, timeout: int = 180) -> tuple[int, Any]:
    req = request.Request(
        url,
        data=(json.dumps(body).encode() if body is not None else None),
        headers={"Content-Type": "application/json"},
        method=method,
    )
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {})
    except error.HTTPError as exc:
        return exc.code, {}
    except Exception as exc:  # noqa: BLE001
        return 0, {"error": f"{type(exc).__name__}: {exc}"}


def get_json(url: str) -> tuple[int, Any]:
    return _req("GET", url)


def post_json(url: str, body: Json) -> tuple[int, Any]:
    return _req("POST", url, body)


def patch_json(url: str, body: Json) -> tuple[int, Any]:
    return _req("PATCH", url, body)


def delete_json(url: str) -> tuple[int, Any]:
    return _req("DELETE", url)


# ── the corpus side ─────────────────────────────────────────────────────────

def load_corpus(include_localai: bool = False) -> dict[str, Json]:
    """machineName -> {domain, output region}, read from the corpus on disk.

    Keyed on name rather than id: machine ids are minted per-runtime for
    anything imported at runtime, so the same file answers a different id in
    each engine. See `ces_seed_drive.source_fingerprint`.

    `include_localai` adds localAIStack's own machines, keyed by basename as the
    cesgen registry keys them, for a --corpus scope that names them. Never for
    domain recording: they belong to no corpus domain.
    """
    root = MACHINES_ROOT / "machines"
    corpus: dict[str, Json] = {}
    if include_localai:
        # Machine-factory candidates, which a --corpus scope may name
        # (config/extension-corpus.txt). Keyed by basename, as the cesgen registry
        # keys a file outside the corpus root, and labelled with their package.
        # Read first so an admitted machine of the same name replaces one.
        for path in factory_machine_files():
            try:
                machine = json.loads(path.read_text(encoding="utf-8")).get("machine")
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(machine, dict):
                continue
            mapping = machine.get("perceptualMapping") or {}
            if isinstance(machine.get("name"), str) and isinstance(mapping.get("output"), dict):
                corpus[machine["name"]] = {"domain": path.parent.parent.name, "output": mapping["output"],
                                           "input": mapping.get("input"), "relFile": path.name,
                                           "candidate": True}
    if include_localai and LOCAL_AI_MACHINES.is_dir():
        for path in sorted(LOCAL_AI_MACHINES.glob("*.json")):
            try:
                machine = json.loads(path.read_text(encoding="utf-8")).get("machine")
            except Exception:  # noqa: BLE001
                continue
            if not isinstance(machine, dict):
                continue
            mapping = machine.get("perceptualMapping") or {}
            if isinstance(machine.get("name"), str) and isinstance(mapping.get("output"), dict):
                corpus[machine["name"]] = {"domain": "localai", "output": mapping["output"],
                                           "input": mapping.get("input"), "relFile": path.name}
    for path in sorted(root.rglob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        machine = doc.get("machine")
        if not isinstance(machine, dict):
            continue
        name = machine.get("name")
        mapping = machine.get("perceptualMapping") or {}
        output = mapping.get("output")
        if not isinstance(name, str) or not isinstance(output, dict):
            continue
        parts = path.relative_to(root).parts
        domain = parts[1] if parts[0] == "domains" and len(parts) > 2 else parts[0]
        corpus[name] = {"domain": domain, "output": output,
                        "input": mapping.get("input"), "relFile": str(path.relative_to(root))}
    return corpus


def factory_machine_files() -> list[Path]:
    """Each machine-factory package's machines/*.json (RealityEngine_Machines
    machine_factory/domains/<package>/machines/), as the cesgen registry builder
    resolves a selection's candidates."""
    factory = MACHINES_ROOT / "machine_factory" / "domains"
    if not factory.is_dir():
        return []
    return sorted(factory.glob("*/machines/*.json"))


def factory_package_files(package: str) -> list[Path]:
    """One machine-factory package's machine files: machines/ and candidate-machines/.

    The whole package, as it stands. energyInfrastructure's machines/ are its
    historical import clones and share basenames with machines/domains/energy/,
    so a factory scope is booted from its own root (the package's files only),
    never resolved through the corpus by basename.
    """
    pkg = MACHINES_ROOT / "machine_factory" / "domains" / package
    return [f for sub in ("machines", "candidate-machines") if (pkg / sub).is_dir()
            for f in sorted((pkg / sub).glob("*.json"))]


def load_factory(package: str) -> dict[str, Json]:
    """machineName -> facts for one factory package, as load_corpus describes a corpus machine."""
    out: dict[str, Json] = {}
    for path in factory_package_files(package):
        try:
            machine = json.loads(path.read_text(encoding="utf-8")).get("machine")
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(machine, dict):
            continue
        mapping = machine.get("perceptualMapping") or {}
        if isinstance(machine.get("name"), str) and isinstance(mapping.get("output"), dict):
            out[machine["name"]] = {"domain": package, "output": mapping["output"],
                                    "input": mapping.get("input"), "relFile": path.name,
                                    "path": str(path), "candidate": True}
    return out


def _outside_root(rel: str) -> Path:
    """A basename-keyed file outside the corpus root: localAIStack's, else a factory candidate's."""
    local = LOCAL_AI_MACHINES / rel
    if local.exists():
        return local
    hits = [p for p in factory_machine_files() if p.name == rel]
    return hits[0] if len(hits) == 1 else local


def corpus_fingerprint(rel_files: Iterable[str] | None = None) -> Json:
    """Fingerprint over the scope's own machines, not the whole corpus.

    A shard describes a scope, so its fingerprint must cover exactly that
    scope's machines — which is what
    `RealityEngine_Machines/scripts/build-ces-contract-registry.py` compares
    against (`fp.fingerprint_paths(paths, MACHINES)` over the scope selection).
    Writing a corpus-wide digest instead makes every shard read `stale` the
    moment any machine anywhere changes, including machines the shard says
    nothing about — all 15 reported stale with empty drift, digests matching,
    because the two sides were fingerprinting different sets.
    """
    sys.path.insert(0, str(MACHINES_ROOT / "scripts"))
    import ces_corpus_fingerprint as fp  # noqa: E402

    root = MACHINES_ROOT / "machines"
    # A localAIStack machine's relFile is its basename, and fingerprint_paths
    # keys a file outside the corpus root by basename -- as the builder does.
    paths = ([root / rel if (root / rel).exists() else _outside_root(rel)
              for rel in sorted(rel_files)] if rel_files is not None
             else sorted(root.rglob("*.json")))
    return fp.fingerprint_paths(paths, root)


def factory_fingerprint(package: str) -> Json:
    """The package's files, keyed by basename as a file outside the corpus root keys."""
    sys.path.insert(0, str(MACHINES_ROOT / "scripts"))
    import ces_corpus_fingerprint as fp  # noqa: E402
    return fp.fingerprint_paths(factory_package_files(package), MACHINES_ROOT / "machines")


# ── the run ─────────────────────────────────────────────────────────────────

def instances_from_registry(url: str) -> list[Json]:
    status, payload = get_json(url)
    if status != 200:
        raise SystemExit(f"instance registry {url} returned {status}")
    out = []
    for entry in payload.get("instances", []):
        if entry.get("status") != "running" or entry.get("role") == "follower":
            continue  # a follower is never a vote (QUORUM_CONTRACT.md §1, #963)
        out.append({"id": entry["id"], "re": entry["re_url"], "pe": entry["pe_url"]})
    return out


def drive_corpus(instances: list[Json], steps: int | None, window_ms: int) -> Json:
    """Reset, arm, verify the stimulus matches across the quorum, then drive."""
    report: Json = {"failures": [], "instances": [i["id"] for i in instances]}

    report["reset"] = reset_instances(post_json, instances) or []
    if report["reset"]:
        report["failures"].append("reset failed; a run from unequal starting state "
                                  "compares residue, not behaviour")
        return report

    # Reconcile before arming. Neither unload nor bootstrap maintains the source
    # population against the resident corpus, so inheriting whatever the PE is
    # holding means driving a corpus other than the one loaded.
    populations: dict[str, list[Json]] = {}
    for inst in instances:
        sources, rec_failures, sourceless = seed.reconcile_sources(
            get_json, post_json, delete_json, inst["re"], inst["pe"])
        if sourceless:
            # Recorded, not failed: a machine that authors no inputSequences
            # contributes nothing to the seed, which is true and harmless. Named
            # so a shard says what was resident but silent rather than implying
            # every resident machine was driven.
            report.setdefault("sourcelessMachines", {})[inst["id"]] = sourceless
        report["failures"].extend(f"{inst['id']}: {f}" for f in rec_failures)
        if rec_failures:
            return report
        arm_failures = seed.arm_all(patch_json, inst["pe"], sources)
        report["failures"].extend(f"{inst['id']}: {f}" for f in arm_failures)
        sources, _ = seed.interned_sources(get_json, inst["pe"])
        populations[inst["id"]] = sources

    report["internedSources"] = {k: len(v) for k, v in populations.items()}
    report["armed"] = {k: sum(1 for s in v if s.get("active")) for k, v in populations.items()}
    # #1139: the stimulus counts agree across every instance before the
    # populations themselves are compared. No machine registry value applies.
    ids = [inst["id"] for inst in instances]
    for measure in ("internedSources", "armed"):
        verdict = NA.judge(f"stimulus {measure}", report[measure], ids)
        if verdict["failure"]:
            report["failures"].append(verdict["failure"])
    if report["failures"]:
        return report

    parity = seed.assert_stimulus_parity(populations)
    if parity:
        report["failures"].extend(parity)
        return report
    report["stimulusFingerprint"] = seed.source_fingerprint(populations[instances[0]["id"]])

    depth = seed.seed_depth(populations[instances[0]["id"]])
    report["seedDepth"] = depth
    steps = depth if steps is None else steps
    report["steps"] = steps

    for inst in instances:
        driven, failures = seed.drive(post_json, inst["pe"], steps, get_json, inst["re"], window_ms)
        report["failures"].extend(f"{inst['id']}: {f}" for f in failures)
        if driven != steps:
            report["failures"].append(f"{inst['id']}: drove {driven} of {steps} steps")

    histories: dict[str, dict[str, list[Json]]] = {}
    for inst in instances:
        histories[inst["id"]] = {}
        for kind in ("isre", "osre"):
            entries, err = seed.history(get_json, inst["re"], kind)
            if err:
                report["failures"].append(f"{inst['id']}: {err}")
                return report
            histories[inst["id"]][kind] = entries
            # A history shorter than the drive means the 1024-entry ring buffer
            # evicted steps this run produced; longer means something else drove
            # this runtime. Both make the projection below describe a window
            # other than the one intended (#307).
            if len(entries) != steps:
                report["failures"].append(
                    f"{inst['id']}: {kind}-history holds {len(entries)} entries after "
                    f"{steps} pushes — {'truncated by the ring buffer' if len(entries) < steps else 'driven by something else'}")
    report["historyLengths"] = {rid: {k: len(v) for k, v in h.items()}
                               for rid, h in histories.items()}
    report["histories"] = histories
    return report


# ── projection and quorum ───────────────────────────────────────────────────

def machine_verdict(histories: dict[str, dict[str, list[Json]]], order: list[str],
                    region: Json) -> Json:
    """N-of-N over one machine's committed output across the run."""
    committed = {rid: seed.project(histories[rid]["osre"], region) for rid in order}

    clusters: dict[str, list[str]] = {}
    for rid in order:
        clusters.setdefault(json.dumps(committed[rid]), []).append(rid)
    grouped = sorted((sorted(m) for m in clusters.values()), key=lambda m: (-len(m), m))

    fired = any(any(cell for cell in row) for row in committed[order[0]])
    if len(grouped) == 1:
        return {"verdict": "agreed" if fired else "agreed-silent",
                "committed": committed[order[0]]}
    return {
        "verdict": "disagreement",
        "clusters": [{"instances": members,
                      "committed": committed[members[0]]} for members in grouped],
    }


def build_shards(report: Json, corpus: dict[str, Json], resident: set[str],
                 order: list[str]) -> dict[str, Json]:
    histories = report["histories"]
    shards: dict[str, Json] = {}

    for name, facts in sorted(corpus.items()):
        if name not in resident:
            continue
        domain = facts["domain"]
        shard = shards.setdefault(domain, {"machines": {}, "counts": {}})
        shard["machines"][name] = machine_verdict(histories, order, facts["output"])

    for domain, shard in shards.items():
        counts: dict[str, int] = {}
        for entry in shard["machines"].values():
            counts[entry["verdict"]] = counts.get(entry["verdict"], 0) + 1
        shard["counts"] = counts
    return shards


def split_candidates(shards: dict[str, Json], corpus: dict[str, Json]) -> tuple[Json, Json]:
    """(admitted machines, machine-factory candidates) across every projected shard."""
    admitted: Json = {}
    candidates: Json = {}
    for shard in shards.values():
        for name, entry in shard["machines"].items():
            (candidates if corpus.get(name, {}).get("candidate") else admitted)[name] = entry
    return admitted, candidates


def compare_shard(label: str, doc: Json, machines: dict[str, Json],
                  stimulus_now: dict[str, Any]) -> tuple[int, list[str], str | None]:
    """Compare one recorded shard with what this run committed.

    Returns (machines checked, drift lines, incomparable reason). A shard is
    comparable only under the stimulus it was recorded with -- the same resident
    set, seed depth and steps -- so a mismatch there is reported as
    incomparable, never as drift.
    """
    was_stim = doc.get("stimulus") or {}
    mismatch = [f"{key} {was_stim.get(key)!r} != {now!r}"
                for key, now in sorted(stimulus_now.items()) if was_stim.get(key) != now]
    if mismatch:
        return 0, [], f"{label}: recorded under a different stimulus ({'; '.join(mismatch)})"

    drift: list[str] = []
    recorded = doc.get("machines", {})
    for name, entry in sorted(machines.items()):
        was = recorded.get(name)
        if was is None:
            drift.append(f"{label}/{name}: not in the recorded shard")
        elif was.get("verdict") != entry.get("verdict"):
            drift.append(f"{label}/{name}: verdict {was.get('verdict')} -> {entry.get('verdict')}")
        elif json.dumps(was, sort_keys=True) != json.dumps(entry, sort_keys=True):
            drift.append(f"{label}/{name}: same verdict ({entry.get('verdict')}) "
                         "but the committed output changed")
    for name in sorted(set(recorded) - set(machines)):
        drift.append(f"{label}/{name}: recorded but not committed by this run")
    return len(machines), drift, None


def corpus_membership_drift(label: str, doc: Json, now: Json) -> list[str]:
    """What changed in a corpus scope's machine files since its shard was recorded.

    A corpus shard is a recording of one manifest's machines. When the manifest
    gains, loses or edits a machine, the shard describes a corpus that no longer
    exists, and the remedy is to re-record it -- which the line says.
    """
    was = (doc.get("corpusFingerprint") or {}).get("members") or {}
    cur = now.get("members") or {}
    lines = [f"{label}: +{rel} (not in the recorded corpus)" for rel in sorted(set(cur) - set(was))]
    lines += [f"{label}: -{rel} (recorded, no longer in the corpus)" for rel in sorted(set(was) - set(cur))]
    lines += [f"{label}: ~{rel} (changed since recorded)"
              for rel in sorted(set(cur) & set(was)) if cur[rel] != was[rel]]
    if lines:
        lines.append(f"{label}: re-record with --corpus {label.split(':', 1)[1]} --write")
    return lines


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--registry", default=registry_url())
    ap.add_argument("--steps", type=int, default=None,
                    help="pushes to drive; default is the full interned seed depth")
    ap.add_argument("--step-window-ms", type=int, default=seed.DEFAULT_WINDOW_MS,
                    help="how long to wait for each step's (ISRE, OSRE) pair at its "
                         "completion point (RealityEngine_CI#375)")
    ap.add_argument("--write", action="store_true", help="write shards to config/ces-contracts/")
    ap.add_argument("--check", action="store_true",
                    help="record, compare against the shards on disk, write nothing. "
                         "Non-zero on drift. This is the gate half: a recorded "
                         "contract nobody re-checks silently becomes an assertion "
                         "about the past.")
    ap.add_argument("--corpus", default=None, metavar="NAME",
                    help="record a test-environment corpus scope instead of a domain: "
                         "the machine set named by config/<NAME>-corpus.txt, written "
                         "as corpus-<NAME>.json. The scope is a manifest rather than a "
                         "directory, so it may span domains and need not be a subset of "
                         "the floor — arbiter-fixture is neither.")
    ap.add_argument("--factory", default=None, metavar="PACKAGE",
                    help="record one machine-factory package (RealityEngine_Machines "
                         "machine_factory/domains/PACKAGE: machines/ and candidate-machines/), "
                         "from a universe booted on that package alone, as "
                         "factory-PACKAGE.json. Factory work is outside the cesgen "
                         "registry until admitted, so this shard is a record, never a "
                         "gate: --check reports its drift and exits 0.")
    ap.add_argument("--only", default=None, metavar="DOMAIN",
                    help="write only this domain's shard. Required when recording "
                         "under isolation: the floor corpus the universe boots on "
                         "contains machines from several domains, so an unfiltered "
                         "--write would emit a shard for each of those covering only "
                         "the handful resident, overwriting a complete shard with a "
                         "partial one that looks just as authoritative.")
    args = ap.parse_args()
    if args.factory and (args.corpus or args.only):
        ap.error("--factory records one package's own boot; it does not combine with --corpus or --only")

    instances = instances_from_registry(args.registry)
    if len(instances) != len(VOTING_RUNTIMES):
        print(f"FAIL quorum is {QUORUM_NAME}; the instance registry lists {len(instances)} running")
        return 1
    order = sorted(i["id"] for i in instances)

    report = drive_corpus(instances, args.steps, args.step_window_ms)
    if report["failures"]:
        print("FAIL the run could not be made comparable:")
        for line in report["failures"][:12]:
            print(f"  {line}")
        return 1

    corpus = load_corpus(include_localai=bool(args.corpus))
    resident, res_err = seed.machine_registry(get_json, instances[0]["re"])
    if res_err:
        print(f"FAIL could not read the machine registry: {res_err}")
        return 1
    # #1139: every instance holds the same number of resident machines before
    # one instance's set is taken as the run's. The corpus-contract machine
    # registry is not given here: a scope boots a subset of the corpus.
    resident_counts: dict[str, Any] = {}
    for inst in instances:
        names, err = seed.machine_registry(get_json, inst["re"])
        resident_counts[inst["id"]] = None if err else len(names)
    verdict = NA.judge("resident machines", resident_counts, [inst["id"] for inst in instances])
    if verdict["failure"]:
        print(f"FAIL {verdict['failure']}")
        return 1
    if args.factory:
        corpus = load_factory(args.factory)
        if not corpus:
            print(f"FAIL --factory={args.factory}: no machine files under "
                  f"machine_factory/domains/{args.factory}/ in {MACHINES_ROOT}")
            return 1
        absent = sorted(set(corpus) - resident)
        if absent:
            print(f"FAIL --factory={args.factory}: {len(absent)} of the package's machine(s) not resident: "
                  f"{', '.join(absent[:4])}")
            return 1
        # localAIStack registers its own machines into every universe at its
        # startup (localai/...), the corpus scopes' boots included; anything
        # else resident is a different stimulus wearing this package's name.
        extra = sorted(n for n in resident - set(corpus) if not n.startswith("localai/"))
        if extra:
            print(f"FAIL --factory={args.factory}: {len(extra)} resident machine(s) outside the package "
                  f"(boot the package alone): {', '.join(extra[:4])}")
            return 1
        resident = set(corpus)
    if args.corpus:
        manifest = REPO_ROOT / "config" / f"{args.corpus}-corpus.txt"
        if not manifest.exists():
            print(f"FAIL no corpus manifest at {manifest.relative_to(REPO_ROOT)}")
            return 1
        wanted = {line.strip() for line in manifest.read_text(encoding="utf-8").splitlines()
                  if line.strip() and not line.strip().startswith("#")}
        # An entry is a corpus-relative path or a basename, as
        # materialize-machine-corpus.sh resolves it: localAIStack and factory
        # machines are keyed by basename, and the extension manifest names its
        # candidates domains/<package>/<file>. An entry that resolves to nothing
        # fails: dropping it silently recorded a scope narrower than its name.
        by_rel = {facts["relFile"]: name for name, facts in corpus.items()}
        by_base = {Path(rel).name: name for rel, name in by_rel.items()}
        scoped = {by_rel.get(rel) or by_base.get(Path(rel).name) for rel in wanted} - {None}
        unresolved = sorted(rel for rel in wanted if rel not in by_rel and Path(rel).name not in by_base)
        if unresolved:
            print(f"FAIL --corpus={args.corpus} names {len(unresolved)} entr(ies) no corpus root resolves: "
                  f"{', '.join(unresolved[:4])}")
            return 1
        absent_cand = sorted(n for n in scoped if n not in resident and corpus[n].get("candidate"))
        if absent_cand:
            # A candidate the engines did not load is reported, not gating.
            print(f"  note: {len(absent_cand)} machine-factory candidate(s) not resident, not gating: "
                  f"{', '.join(absent_cand[:4])}")
        absent = sorted(n for n in scoped if n not in resident and not corpus[n].get("candidate"))
        if absent:
            # Recording silence for a machine the engines never loaded is
            # indistinguishable from a machine that genuinely does nothing.
            print(f"FAIL --corpus={args.corpus} names {len(absent)} machine(s) not resident: "
                  f"{', '.join(absent[:4])}")
            return 1
        resident = resident & scoped

    shards = build_shards(report, corpus, resident, order)
    withheld: list[str] = []

    if args.only:
        if args.only not in shards:
            print(f"FAIL --only={args.only} but no machine of that domain is resident; "
                  f"resident domains are {', '.join(sorted(shards)) or '(none)'}")
            return 1
        # Report every domain the drive covered, write only the one asked for.
        # The others are real observations but partial, and a partial shard on
        # disk is indistinguishable from a complete one.
        withheld = sorted(set(shards) - {args.only})
        shards = {args.only: shards[args.only]}

    scope_files = {name: facts["relFile"] for name, facts in corpus.items()}
    total = {"agreed": 0, "agreed-silent": 0, "disagreement": 0}
    for domain in sorted(shards):
        counts = shards[domain]["counts"]
        for key in total:
            total[key] += counts.get(key, 0)
        print(f"  {domain:22} " + "  ".join(f"{k}={counts.get(k, 0)}" for k in
                                            ("agreed", "agreed-silent", "disagreement")))

    print(f"\n  {len(shards)} domains, {sum(total.values())} machines: "
          + ", ".join(f"{v} {k}" for k, v in total.items()))
    print(f"  stimulus: {report['armed']} armed, seed depth {report['seedDepth']}, "
          f"{report['steps']} steps driven")
    if args.only and withheld:
        print(f"  withheld (partial under isolation, not written): {', '.join(withheld)}")

    if args.check:
        # A shard is only comparable under the stimulus it was recorded with.
        # Each was recorded under isolation — its domain plus the boot floor —
        # so its seed is that machine set and its length is that set's longest
        # interned sequence. Checked against a universe holding anything else,
        # every machine's committed output legitimately differs and none of it
        # is drift in the contract.
        #
        # Found by running it: domain-health-personal records 62 machines
        # resident at seed depth 79, and a check against a 23-machine universe
        # at depth 31 reported two machines as drifted while printing
        # "agreed -> agreed" — a verdict transition to itself, which is what a
        # comparison of two different questions looks like. run-all-tests.sh
        # invokes --check, so left alone this gate would fire on almost every
        # run, and a gate that always fires is the same as no gate.
        drift: list[str] = []
        incomparable: list[str] = []
        checked = 0
        stimulus_now = {"residentMachines": len(resident), "seedDepth": report["seedDepth"],
                        "steps": report["steps"]}

        if args.factory:
            label = f"factory:{args.factory}"
            path = SHARD_DIR / f"factory-{args.factory}.json"
            if not path.exists():
                print(f"\n  {label}: no shard on disk (record with --factory {args.factory} --write); not gating")
                return 0
            doc = json.loads(path.read_text(encoding="utf-8"))
            lines = corpus_membership_drift(label, doc, factory_fingerprint(args.factory))
            n, more, why = compare_shard(label, doc, shards.get(args.factory, {}).get("machines", {}),
                                         stimulus_now)
            lines += more
            if why:
                print(f"\n  {label}: not comparable under this universe: {why}")
            print(f"\n  {label}: {len(lines)} drift line(s) across {n} machine(s), not gating"
                  + ("" if not lines else ": re-record when the package is settled"))
            for line in lines[:20]:
                print(f"    {line}")
            return 0
        if args.corpus:
            # A corpus scope is recorded as one artifact, corpus-<NAME>.json, so
            # that is what it is checked against. This used to fall through to
            # the per-domain shards below: the corpus shard --write produces was
            # never read, and the regression corpus's localAIStack machines
            # project a `localai` domain that has no domain shard and cannot
            # have one, so the check exited 1 on "no shard on disk" whatever the
            # runtimes did.
            label = f"corpus:{args.corpus}"
            path = SHARD_DIR / f"corpus-{args.corpus}.json"
            if not path.exists():
                drift.append(f"{label}: no shard on disk to check against "
                             f"(record with --corpus {args.corpus} --write)")
            else:
                doc = json.loads(path.read_text(encoding="utf-8"))
                committed, cand_now = split_candidates(shards, corpus)
                drift += corpus_membership_drift(
                    label, doc, corpus_fingerprint([scope_files[n] for n in committed
                                                    if n in scope_files]))
                if not drift:
                    n, lines, why = compare_shard(label, doc, committed, stimulus_now)
                    checked += n
                    drift += lines
                    if why:
                        incomparable.append(why)
                    else:
                        # Candidates are compared and reported, never gating: a
                        # machine-factory work in progress cannot fail this gate
                        # until it is admitted (it then moves into `machines`).
                        _, cand_lines, _ = compare_shard(f"{label} candidate", {
                            "stimulus": doc.get("stimulus"), "machines": doc.get("candidates", {})},
                            cand_now, stimulus_now)
                        if cand_lines:
                            print(f"\n  candidate drift, not gating ({len(cand_lines)}): "
                                  "re-record when the package is settled")
                            for line in cand_lines[:12]:
                                print(f"    {line}")
        else:
            for domain, shard in sorted(shards.items()):
                path = SHARD_DIR / f"domain-{domain}.json"
                if not path.exists():
                    drift.append(f"{domain}: no shard on disk to check against")
                    continue
                doc = json.loads(path.read_text(encoding="utf-8"))
                n, lines, why = compare_shard(domain, doc, shard["machines"], stimulus_now)
                checked += n
                drift += lines
                if why:
                    incomparable.append(why)

        if incomparable:
            print(f"\n  not comparable under this universe ({len(incomparable)}):")
            for line in incomparable[:12]:
                print(f"    {line}")
            print("    a shard is checkable only against the stimulus it was recorded "
                  "with; load that scope in isolation to check it")
        if drift:
            print(f"\n  DRIFT against the recorded shards ({checked} machine(s) "
                  f"compared):")
            for line in drift[:20]:
                print(f"    {line}")
            return 1
        if not checked:
            # Nothing was comparable, so nothing was verified. Saying "no drift"
            # here is the unreachable-verifier failure this gate exists to avoid.
            print("\n  nothing checked: no shard matched this universe's stimulus")
            return 0
        print(f"\n  no drift across {checked} machines checked")
        return 0

    if args.write and args.factory:
        SHARD_DIR.mkdir(parents=True, exist_ok=True)
        shard = shards.get(args.factory, {"machines": {}, "counts": {}})
        doc = {
            "schemaVersion": "2.0.0", "scope": f"factory:{args.factory}", "quorum": QUORUM_NAME,
            "generatedBy": "scripts/record-ces-contracts.py",
            "stimulus": {
                "model": "corpus-interned test sources (composed ISRESeed)",
                "internedSources": report["internedSources"], "armed": report["armed"],
                "seedDepth": report["seedDepth"], "steps": report["steps"],
                "stepWindowMs": args.step_window_ms, "residentMachines": len(resident),
                "sourcelessMachines": report.get("sourcelessMachines", {}).get(order[0], []),
                "isolated": True,
                "completionPoint": "GET /api/engine/steps/:n/pair (RealityEngine_CI#375)",
            },
            "corpusFingerprint": factory_fingerprint(args.factory),
            "instances": order,
            "counts": shard["counts"], "machines": shard["machines"],
            "registryPolicy": ("machine-factory package: not admitted, so outside the cesgen registry "
                               "(RealityEngine_Machines domains/ces-contract-registry.json); a record of "
                               "what the voters did with the package as it stood, checked non-gating "
                               "by --check --factory"),
        }
        (SHARD_DIR / f"factory-{args.factory}.json").write_text(
            json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"  wrote factory-{args.factory}.json ({len(shard['machines'])} machines)")
        return 1 if shard["counts"].get("disagreement") else 0

    if args.write and args.corpus:
        SHARD_DIR.mkdir(parents=True, exist_ok=True)
        machines, candidates = split_candidates(shards, corpus)
        counts: dict[str, int] = {}
        for entry in machines.values():
            counts[entry["verdict"]] = counts.get(entry["verdict"], 0) + 1
        cand_counts: dict[str, int] = {}
        for entry in candidates.values():
            cand_counts[entry["verdict"]] = cand_counts.get(entry["verdict"], 0) + 1
        doc = {
            "schemaVersion": "2.0.0", "scope": f"corpus:{args.corpus}", "quorum": QUORUM_NAME,
            "generatedBy": "scripts/record-ces-contracts.py",
            "stimulus": {
                "model": "corpus-interned test sources (composed ISRESeed)",
                "internedSources": report["internedSources"], "armed": report["armed"],
                "seedDepth": report["seedDepth"], "steps": report["steps"],
                "stepWindowMs": args.step_window_ms, "residentMachines": len(resident),
                "isolated": True,
                "completionPoint": "GET /api/engine/steps/:n/pair (RealityEngine_CI#375)",
            },
            "corpusFingerprint": corpus_fingerprint(
                [scope_files[n] for n in machines if n in scope_files]),
            "instances": order,
            "counts": counts, "machines": machines,
        }
        if candidates:
            doc["candidates"] = candidates
            doc["candidateCounts"] = cand_counts
            doc["candidatePolicy"] = ("machine-factory candidates: recorded, outside corpusFingerprint and counts, "
                                      "and compared non-gating by --check until admitted")
        (SHARD_DIR / f"corpus-{args.corpus}.json").write_text(
            json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"  wrote corpus-{args.corpus}.json ({len(machines)} machines"
              + (f", {len(candidates)} candidates" if candidates else "") + ")")
        if cand_counts.get("disagreement"):
            print(f"  candidate disagreement ({cand_counts['disagreement']}), not gating: see `candidates`")
        return 1 if counts.get("disagreement") else 0

    if args.write:
        SHARD_DIR.mkdir(parents=True, exist_ok=True)
        for domain, shard in shards.items():
            doc = {
                "schemaVersion": "2.0.0",
                "scope": f"domain:{domain}",
                "quorum": QUORUM_NAME,
                "generatedBy": "scripts/record-ces-contracts.py",
                "stimulus": {
                    "model": "corpus-interned test sources (composed ISRESeed)",
                    "internedSources": report["internedSources"],
                    "armed": report["armed"],
                    "seedDepth": report["seedDepth"],
                    "steps": report["steps"],
                    "stepWindowMs": args.step_window_ms,
                    "residentMachines": len(resident),
                    "sourcelessMachines": report.get("sourcelessMachines", {}).get(order[0], []),
                    "isolated": bool(args.only),
                    "completionPoint": "GET /api/engine/steps/:n/pair (RealityEngine_CI#375)",
                },
                "corpusFingerprint": corpus_fingerprint(
                    [scope_files[n] for n in shard["machines"] if n in scope_files]),
                "instances": order,
                "counts": shard["counts"],
                "machines": shard["machines"],
            }
            (SHARD_DIR / f"domain-{domain}.json").write_text(
                json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"  wrote {len(shards)} shards to {SHARD_DIR.relative_to(REPO_ROOT)}/")

    return 1 if total["disagreement"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
