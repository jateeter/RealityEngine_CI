"""Conformance followers: runtimes measured against the quorum, never voting in it.

docs/QUORUM_CONTRACT.md section 1, "Conformance followers" (#607). A follower is
an instance carrying `"role": "follower"`. None is an engine today: Rust and Go,
the followers this was written for, vote since 2026-12-09 (#839), and Manager's
TypeScript PE, the one follower, has its own lane. A follower is held against
what the voters agree on and reported, but it can neither form nor break a
quorum:

- `voters()` is what every comparison stage reads. A follower in the instance
  data it is given is dropped there, before any composition or verdict, so a
  split among the voters stays a disagreement whatever the follower says.
- `follower_verdict()` is how the follower lane (`scripts/rust-conformance.sh`)
  reads one stage. It runs the stage twice -- the voters alone, then the voters
  with the follower presented as one more instance -- and judges the follower
  by the pair. The stage's own comparison is reused unchanged, so "agrees"
  means exactly what parity means for the voters.
- `declared_unsupported()` reads SURFACE_SPEC.md's ruled answer for a route a
  runtime does not implement (501 with `participation: "unsupported"`), so a
  surface the follower lacks is reported as that, never as "QUORUM NOT FORMED".

Usable as a module and as a CLI:

    followers.py split <registry.json> <voters.json> <joint.json>
        write the voters-only registry and the joint one (followers presented
        as ordinary instances); print the follower ids
    followers.py probe <url> <METHOD> <path> [<follower repo> <re|pe>]
        print "unsupported" when the route declares it, else "supported". A GET
        is asked live; any other method is never sent (an empty body pushes,
        resets, captures or enables on the follower) and is read from the
        follower's own recorded surface status instead (`recorded_status()`),
        printing "unrecorded" when the record has no such route
    followers.py verdict <voters_exit> <joint_exit> [unsupported-surface...]
        print the follower's verdict for one stage
    followers.py align-width <voters.json> <follower re_url>
        bring the follower's width up to the voters' (`align_width()`); print
        what it did; exit 1 when it cannot
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable
from urllib import error, request

sys.path.insert(0, str(Path(__file__).resolve().parent))
import re_tls  # noqa: E402
re_tls.install_lane_opener()  # the lane CA and harness certificate when RE_TLS=on (#729)

FOLLOWER = "follower"

# The closed set a follower's result for one stage can take.
AGREES = "agrees"              # the voters agree and the follower agrees with them
DIFFERS = "differs"            # the voters agree and the follower does not
UNSUPPORTED = "unsupported"    # the follower declares a surface the stage needs unimplemented
NOT_COMPARED = "not-compared"  # the voters do not agree: there is nothing to follow
VERDICTS = (AGREES, DIFFERS, UNSUPPORTED, NOT_COMPARED)


def is_follower(instance: dict[str, Any]) -> bool:
    return instance.get("role") == FOLLOWER


def voters(instances: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The instances that vote. A follower never does (QUORUM_CONTRACT.md section 1)."""
    return [i for i in instances if not is_follower(i)]


def followers(instances: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [i for i in instances if is_follower(i)]


def follower_verdict(voters_exit: int, joint_exit: int, unsupported: Iterable[str] = ()) -> str:
    """One stage's result for a follower, from the stage's two runs.

    The voters' run decides first. When the voters themselves do not agree there
    is no agreed behaviour to hold the follower to, so it is not compared --
    and the stage's verdict stays the voters' disagreement whatever the follower
    did. Only then does a declared-unsupported surface, and then the joint run,
    say anything about the follower.
    """
    if voters_exit != 0:
        return NOT_COMPARED
    if list(unsupported):
        return UNSUPPORTED
    return AGREES if joint_exit == 0 else DIFFERS


def declared_unsupported(re_url: str, method: str, path: str, timeout: int = 30) -> bool:
    """Whether the route answers SURFACE_SPEC.md's ruled `unsupported` declaration.

    `path` is concrete (`probe` for a parameter). Only the ruled shape counts: a
    501 whose body says `participation: "unsupported"`. Anything else -- a 2xx,
    a 400 for the probe's empty input, a 404 for an absent resource -- means the
    route is there, and the stage itself judges what it answers.
    """
    body = b"{}" if method in ("POST", "PUT", "PATCH") else None
    req = request.Request(f"{re_url.rstrip('/')}{path}", data=body, method=method,
                          headers={"Content-Type": "application/json"})
    try:
        with request.urlopen(req, timeout=timeout):
            return False
    except error.HTTPError as exc:
        if exc.code != 501:
            return False
        try:
            payload = json.loads(exc.read().decode("utf-8"))
        except ValueError:
            return False
        return isinstance(payload, dict) and payload.get("participation") == "unsupported"


# Statuses a follower records for a route that is there. Anything else
# (declared-unsupported, missing, unsupported) is a surface it does not serve.
PRESENT = ("implemented", "implemented-bad-envelope", "implemented-error")
UNRECORDED = "unrecorded"


def surface_record(repo: str | Path) -> dict[str, str]:
    """A follower's recorded route status, keyed `<LAYER> <METHOD> <path>` (LAYER
    RE, RE-phase2 or PE; the path as SURFACE_SPEC writes it, `:param` included).

    Each follower records it by probing its own binary in its own tests, at the
    commit the lane builds: Rust `conformance/surface-status.json`
    (`SURFACE_RECORD=1 cargo test --test surface`), Go
    `conformance/SURFACE_STATUS.md` (`go run ./cmd/refresh-surface`, a stale
    file failing `internal/surface`'s test).
    """
    repo = Path(repo)
    as_json = repo / "conformance" / "surface-status.json"
    if as_json.is_file():
        routes = json.loads(as_json.read_text(encoding="utf-8")).get("routes", {})
        return {k: (v or {}).get("status", "") for k, v in routes.items()}
    as_md = repo / "conformance" / "SURFACE_STATUS.md"
    out: dict[str, str] = {}
    if as_md.is_file():
        layer = None
        for line in as_md.read_text(encoding="utf-8").splitlines():
            heading = re.match(r"^## (\S+)\s*$", line)
            if heading:
                layer = heading.group(1)
                continue
            row = re.match(r"^\| `([A-Z]+) (\S+)` \|[^|]*\| ([^|]+?) \|", line)
            if row and layer:
                out[f"{layer} {row.group(1)} {row.group(2)}"] = row.group(3).strip()
    return out


def recorded_status(record: dict[str, str], layer: str, method: str, path: str) -> str | None:
    """The recorded status of concrete METHOD PATH on LAYER (`re` or `pe`), or None.

    The spec path matches segment by segment, a `:param` matching any one
    segment; where several match, the one with a literal segment at the first
    position they differ wins, as the engines route.
    """
    layers = ("RE", "RE-phase2") if layer.lower() == "re" else ("PE",)
    want = [s for s in path.split("/") if s]
    best: tuple[list[bool], str] | None = None
    for key, status in record.items():
        parts = key.split(" ", 2)
        if len(parts) != 3 or parts[0] not in layers or parts[1] != method:
            continue
        spec = [s for s in parts[2].split("/") if s]
        if len(spec) != len(want) or any(not a.startswith(":") and a != b for a, b in zip(spec, want)):
            continue
        rank = [not a.startswith(":") for a in spec]
        if best is None or rank > best[0]:
            best = (rank, status)
    return None if best is None else best[1]


def probe(url: str, method: str, path: str, repo: str | None = None, layer: str = "re") -> str:
    """`unsupported`, `supported` or `unrecorded` for one essential route.

    Only a GET reaches the follower. The probe used to POST `{}` to every
    non-GET route, which pushed a step (`POST /api/push`), reset the PE,
    captured a snapshot or enabled the MQTT bridge on the follower before the
    joint run (owner, 2026-11-28: the probe must not mutate). Those routes are
    read from the follower's recorded surface instead.
    """
    if method == "GET":
        return UNSUPPORTED if declared_unsupported(url, method, path) else "supported"
    if not repo:
        raise ValueError(f"{method} {path}: a non-GET probe reads the follower's record; pass its repo")
    status = recorded_status(surface_record(repo), layer, method, path)
    if status is None:
        return UNRECORDED
    return "supported" if status in PRESENT else UNSUPPORTED


def split_registry(document: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """(voters-only document, joint document, follower ids).

    The joint document lists every instance with the role removed, so a stage
    that does not know about followers compares the follower as one more
    runtime. That run is only ever read through `follower_verdict`.
    """
    instances = document.get("instances", [])
    voters_doc = {**document, "instances": voters(instances)}
    joint = [{k: v for k, v in i.items() if k != "role"} for i in instances]
    return voters_doc, {**document, "instances": joint}, [i["id"] for i in followers(instances)]


def _call(method: str, url: str, body: Any = None, timeout: int = 60) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    req = request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with request.urlopen(req, timeout=timeout) as response:
        raw = response.read()
    return json.loads(raw) if raw else None


def _width(re_url: str) -> int:
    return int(_call("GET", f"{re_url.rstrip('/')}/api/config")["eventDimension"])


def align_width(voters_registry: dict[str, Any], follower_re: str, limit: int = 64) -> tuple[bool, str]:
    """Bring the follower's universal width up to the voters'.

    A width never shrinks: every engine gives an added machine fresh cells
    above the current width and keeps them when the machine is deleted. A
    stage that adds a machine and deletes it again (snapshots' corpus-mismatch
    refusal) does so on the voters twice in the lane -- once alone, once in
    the joint run -- and on the follower once, so before a joint run the
    voters can be wider than the follower on lane history alone. The follower
    goes through the same history: the first machine by name, as that stage
    picks it, added and deleted until the widths meet. Wider than the voters,
    or overshooting them, is not aligned: the joint run then reports it.
    """
    urls = [i["re_url"] for i in voters(voters_registry.get("instances", [])) if i.get("re_url")]
    widths = {_width(u) for u in urls}
    if len(widths) != 1:
        return False, f"the voters' widths differ: {sorted(widths)}"
    target = widths.pop()
    base = follower_re.rstrip("/")
    now = _width(base)
    if now > target:
        return False, f"the follower is wider ({now}) than the voters ({target})"
    rounds = 0
    while now < target and rounds < limit:
        listing = _call("GET", f"{base}/api/machines")
        first = sorted(listing["machines"], key=lambda m: m["name"].encode())[0]
        full = _call("GET", f"{base}/api/machines/{first['id']}")["machine"]
        added = _call("POST", f"{base}/api/machines", full) or {}
        added_id = added.get("id") or (added.get("machine") or {}).get("id")
        if not added_id:
            return False, f"adding a copy of {first['name']!r} answered no id"
        _call("DELETE", f"{base}/api/machines/{added_id}")
        rounds += 1
        now = _width(base)
    if now != target:
        return False, f"after {rounds} add/delete round(s) the follower is at {now}, the voters at {target}"
    return True, f"aligned at {target}" + (f" after {rounds} add/delete round(s)" if rounds else "")


def main(argv: list[str]) -> int:
    if len(argv) >= 4 and argv[0] == "split":
        document = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        voters_doc, joint, ids = split_registry(document)
        Path(argv[2]).write_text(json.dumps(voters_doc, indent=2))
        Path(argv[3]).write_text(json.dumps(joint, indent=2))
        print("\n".join(ids))
        return 0
    if len(argv) in (4, 6) and argv[0] == "probe":
        try:
            print(probe(*argv[1:4], *argv[4:6]))
        except ValueError as exc:
            print(f"followers.py probe: {exc}", file=sys.stderr)
            return 2
        return 0
    if len(argv) == 3 and argv[0] == "align-width":
        ok, said = align_width(json.loads(Path(argv[1]).read_text(encoding="utf-8")), argv[2])
        print(said)
        return 0 if ok else 1
    if len(argv) >= 3 and argv[0] == "verdict":
        print(follower_verdict(int(argv[1]), int(argv[2]), argv[3:]))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
