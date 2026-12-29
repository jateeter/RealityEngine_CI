#!/usr/bin/env bash
# Unit tests for scripts/lib/kline_restart.py's containerized-lane paths
# (RealityEngine_CI#1198): the voters' stores copied out of a K-line volume,
# and a runtime with no native build reported not evaluable rather than
# failed or passed. A stub `docker` on PATH stands in for the install; no
# container, image or network.
set -euo pipefail
CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin" "$TMP/volume/u-1"
printf '{"format":"re-kline/4"}\n' > "$TMP/volume/u-1/segment-0.jsonl"
# docker ps --filter volume=V names a container only for the volume "klines";
# docker cp CONTAINER:/mnt/<uuid> DEST copies from $TMP/volume/<uuid>.
cat > "$TMP/bin/docker" <<STUB
#!/usr/bin/env bash
case "\$1" in
  ps) [ "\$3" = "volume=klines" ] && echo re-cpp-1; exit 0 ;;
  cp) src="\${2#*:/mnt/}"; [ -d "$TMP/volume/\$src" ] || { echo "no such path \$src" >&2; exit 1; }
      cp -R "$TMP/volume/\$src" "\$3" ;;
esac
STUB
chmod +x "$TMP/bin/docker"
PATH="$TMP/bin:$PATH" RE_TLS=on python3 - "$CI_DIR/scripts/lib" "$TMP" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import kline_restart as K
tmp = Path(sys.argv[2])
passed = failed = 0
def check(ok, what):
    global passed, failed
    print(("  PASS: " if ok else "  FAIL: ") + what)
    passed, failed = passed + bool(ok), failed + (not ok)

missed = K.stage_from_volume("klines", "/mnt", ["u-1", "u-2"], tmp / "staged")
check((tmp / "staged" / "u-1" / "segment-0.jsonl").is_file(), "a voter's store is copied out of the K-line volume")
check(list(missed) == ["u-2"] and "u-2" in missed["u-2"], "a store the volume lacks is named, not invented")
none = K.stage_from_volume("other", "/mnt", ["u-1"], tmp / "none")
check(none == {"u-1": "no running container mounts other"}, "no container on the volume names every store missed")

get = lambda url: (200, {"instance": "U-1"})
r = K.check("go", tmp / "no-repo", {"re_url": "https://127.0.0.1:1"}, tmp / "staged", "", get, tmp)
check("not built" in r.get("notEvaluable", "") and r["failures"] == [], "a runtime with no native build is not evaluable, not failed")
print(f"{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
PY
