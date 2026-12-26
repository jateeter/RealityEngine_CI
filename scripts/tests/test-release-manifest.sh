#!/usr/bin/env bash
# Unit tests for scripts/release-manifest.py — no engines, no network: remotes
# are local bare repos and the registry is a stub (RE_IMAGETOOLS).
set -euo pipefail

CI_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TOOL="$CI_DIR/scripts/release-manifest.py"

PASS=0; FAIL=0

assert_eq() {
  local actual="$1" expected="$2" label="$3"
  if [ "$actual" = "$expected" ]; then
    echo "  PASS: $label"; PASS=$((PASS+1))
  else
    echo "  FAIL: $label"
    echo "        expected: $(echo "$expected" | head -c 200)"
    echo "        actual:   $(echo "$actual"   | head -c 200)"
    FAIL=$((FAIL+1))
  fi
}

assert_contains() {
  local haystack="$1" needle="$2" label="$3"
  case "$haystack" in
    *"$needle"*) echo "  PASS: $label"; PASS=$((PASS+1)) ;;
    *) echo "  FAIL: $label"
       echo "        expected to contain: $needle"
       echo "        actual: $(echo "$haystack" | head -c 300)"
       FAIL=$((FAIL+1)) ;;
  esac
}

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# ── Fixtures ────────────────────────────────────────────────────────────────
# Shaped as scripts/regression-test.sh records provenance. The terminal status
# vocabulary is that harness's: "completed" on success, "failed" otherwise
# (regression-test.sh:817-819). It is deliberately not "passed" — that is the
# per-command vocabulary, and an earlier draft of this tool assumed it, which
# meant it refused every green run.
#
# A run here is a certifying one unless told otherwise: the local-containerized
# lane (E1), every required stage passed in reports/regression-status.json (the
# structured record), and reports/images.json naming the image it ran.

SHA_A="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
SHA_B="bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
DIGEST="sha256:1111111111111111111111111111111111111111111111111111111111111111"
REQUIRED=(transport-probe service-inventory trajectory-parity universal-vectors machine-set-parity export-parity pe-step-contract engine-process-parity mcp acs-a2a local-ai pim-mirror healthkit-bridge)

# The release gate reads the link inventory (#729). The committed one is not yet
# compliant, so the generate cases read a compliant copy: every link compliant
# with mTLS, probed on every lane it lists.
COMPLIANT_INVENTORY="$TMP/compliant-inventory.json"
python3 - "$CI_DIR/config/transport-inventory.json" "$COMPLIANT_INVENTORY" <<'EOF'
import json, sys
inv = json.load(open(sys.argv[1]))
for l in inv["links"]:
    l["status"], l["mtls"] = "compliant", True
    l["probe"] = {lane: {"verdict": "compliant", "mtls": True} for lane in l["lanes"]}
    l.pop("deficiency", None)
json.dump(inv, open(sys.argv[2], "w"))
EOF
export RELEASE_TRANSPORT_INVENTORY="$COMPLIANT_INVENTORY"

# $1=dir $2=status $3=worktreeSha $4=originMainSha [$5=profile] [$6=RepoB worktreeSha]
make_run() {
  local profile="${5:-local-containerized}" b_sha="${6:-$SHA_B}"
  mkdir -p "$1/reports/follower-ts"
  printf '{"follower":"ts-1","stages":{"trajectory":"agrees"}}\n' > "$1/reports/follower-ts/summary.json"
  cat > "$1/manifest.json" <<EOF
{
  "runId": "$(basename "$1")",
  "status": "$2",
  "profile": "$profile",
  "engineSpec": "${RUN_ENGINE_SPEC:-cpp:1,lsp:1,scala:1,rust:1,go:1}",
  "serviceInventoryStatus": "passed",
  "coverage": { "localAI": true, "openclaw": true, "machineCorpus": "regression" },
  "repos": [
    { "name": "RepoA", "remoteUrl": "https://example.org/RepoA",
      "worktreeSha": "$3", "originMainSha": "$4", "buildStatus": "passed" },
    { "name": "RepoB", "remoteUrl": "https://example.org/RepoB",
      "worktreeSha": "$b_sha", "originMainSha": "$b_sha", "buildStatus": "passed" }
  ]
}
EOF
  python3 - "$1/reports/regression-status.json" "${REQUIRED[@]}" <<'EOF'
import json, sys
stages = {name: {"exit": 0, "status": "passed"} for name in sys.argv[2:]}
stages["arbiter-sweep"] = {"exit": 0, "status": "skipped", "reason": "not requested"}
json.dump({"stages": stages, "build": {"status": "passed"}, "deployment": {"status": "passed"}},
          open(sys.argv[1], "w"))
EOF
  printf '{"status":"passed"}\n' > "$1/reports/mqtt-yuma-cpp-1.json"
  printf '{"images":[{"name":"re-a","repo":"RepoA","revision":"%s","ref":"ghcr.io/x/re-a","digest":"%s"}]}\n' \
    "$3" "$DIGEST" > "$1/reports/images.json"
}

# Edit a run's structured stage results: $1=dir $2=python statement on `stages`/`doc`.
edit_status() {
  python3 - "$1/reports/regression-status.json" "$2" <<'EOF'
import json, sys
doc = json.load(open(sys.argv[1])); stages = doc["stages"]
exec(sys.argv[2])
json.dump(doc, open(sys.argv[1], "w"))
EOF
}

# The candidate images file: $1=path [$2=revision] [$3=digest] [$4=pushed]
make_images() {
  printf '{"tag":"release-v9.9.9-rc1","registry":"ghcr.io/x","platform":"linux/arm64","pushed":%s,"images":[{"name":"re-a","repo":"RepoA","revision":"%s","ref":"ghcr.io/x/re-a","digest":"%s"}]}\n' \
    "${4:-true}" "${2:-$SHA_A}" "${3-$DIGEST}" > "$1"
}

field() { python3 -c "import json,sys;m=json.load(open(sys.argv[1]));print(eval(sys.argv[2]))" "$1" "$2"; }

# generate, keeping its exit code: $@ = generate arguments
gen() { set +e; OUT="$(python3 "$TOOL" generate "$@" 2>&1)"; CODE=$?; set -e; }

HK=(--omission "arbiter-sweep=not requested for this release")

echo "release-manifest generate"

make_run "$TMP/green" "completed" "$SHA_A" "$SHA_A"
make_images "$TMP/images.json"

# A green certifying run pins cleanly.
gen --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9-rc1 --out "$TMP/green.json"
assert_eq "$CODE" "0" "a certifying run on its candidate images generates"
assert_contains "$OUT" "2 repos pinned" "green run pins every repo"
assert_eq "$(field "$TMP/green.json" "m['repos'][0]['sha']")" "$SHA_A" "pins the commit the build used"
assert_eq "$(field "$TMP/green.json" "m['version']")" "release-v9.9.9-rc1" "records the release version"
assert_eq "$(field "$TMP/green.json" "'provisional' in m")" "False" "a green manifest is not marked provisional"
assert_eq "$(field "$TMP/green.json" "m['images'][0]['digest']")" "$DIGEST" "records every image digest (F2)"
assert_eq "$(field "$TMP/green.json" "len(m['imagesFile']['sha256'])")" "64" "records the images file's sha256"
assert_eq "$(field "$TMP/green.json" "m['certifiedBy']['stageResults']['pim-mirror']['status']")" "passed" \
          "records the structured stage results"
assert_eq "$(field "$TMP/green.json" "m['certifiedBy']['omissions']['arbiter-sweep']")" "not requested for this release" \
          "records each omission's reason"
OUT="$(python3 "$TOOL" check --manifest "$TMP/green.json" 2>&1)"; CODE=$?
assert_eq "$CODE" "0" "check accepts an eligible candidate manifest"
assert_contains "$OUT" "is eligible" "check says so"

# D1: application releases are tagged release-vN.M.Z. A component-style vN.M.Z
# (localHealthkitBridge carries its own v0.1.0) is refused at generation, and
# `untagged`, the placeholder every regression run uses, is accepted with no
# evidence at all.
gen --run-dir "$TMP/green" --version v9.9.9 --out "$TMP/semver.json"
assert_eq "$CODE" "2" "refuses a component-style vN.M.Z version"
assert_contains "$OUT" "release-vN.M.Z" "names the required form"
assert_eq "$([ -f "$TMP/semver.json" ] && echo exists || echo absent)" "absent" \
          "writes nothing for a refused version"
make_run "$TMP/hosted" "completed" "$SHA_A" "$SHA_A" hosted
printf '{"failures":["boom"]}\n' > "$TMP/hosted/reports/mcp-smoke.json"
gen --run-dir "$TMP/hosted" --version untagged --out "$TMP/untagged.json"
assert_contains "$OUT" "repos pinned" "accepts 'untagged', the regression run's placeholder"
assert_eq "$(field "$TMP/untagged.json" "m['certifiedBy']['stages']['mcp-smoke']")" "failed" \
          "reads per-stage status from the reports"

# ...and cut-release.sh refuses a manifest whose version is not an application
# tag before it looks at, let alone tags, any repository.
set +e
OUT="$(bash "$CI_DIR/scripts/cut-release.sh" --manifest "$TMP/untagged.json" 2>&1)"
CODE=$?
set -e
assert_eq "$([ "$CODE" -ne 0 ] && echo refused || echo accepted)" "refused" \
          "cut-release refuses an untagged manifest"
assert_contains "$OUT" "not an application release tag" "cut-release says why"

# A failed run is refused rather than pinned silently.
make_run "$TMP/red" "failed" "$SHA_A" "$SHA_A"
gen --run-dir "$TMP/red" --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9-rc1 --out "$TMP/red.json"
assert_eq "$CODE" "2" "refuses to pin from a failed run"
assert_contains "$OUT" "refusing to pin" "says why it refused"
assert_eq "$([ -f "$TMP/red.json" ] && echo exists || echo absent)" "absent" \
          "writes nothing when it refuses"

# The override is explicit and self-documenting, and check refuses its result.
gen --run-dir "$TMP/red" --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9-rc1 --out "$TMP/red.json" --allow-unverified
assert_contains "$OUT" "provisional" "override announces the manifest is provisional"
assert_contains "$(cat "$TMP/red.json")" "\"provisional\"" "records the override in the manifest"
set +e; OUT="$(python3 "$TOOL" check --manifest "$TMP/red.json" 2>&1)"; CODE=$?; set -e
assert_eq "$CODE" "1" "check refuses a provisional manifest"
assert_contains "$OUT" "provisional manifest" "names the provisional marker"

# Building something other than the branch tip must be visible, not averaged away.
make_run "$TMP/drifted" "completed" "$SHA_A" "cccccccccccccccccccccccccccccccccccccccc"
gen --run-dir "$TMP/drifted" --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9-rc1 --out "$TMP/d.json"
assert_eq "$CODE" "2" "refuses when the build and the branch tip disagree"
assert_contains "$OUT" "but origin/main was" "names the disagreement"

# RELEASE.md §2 merges the images file and install.sh into RealityEngine_CI's main
# before E1, so E1 sees main past the built commit. Release data alone between
# them pins; anything else is still a disagreement.
CIREPO="$TMP/ci-repo"
git init -q "$CIREPO"
gitc() { git -C "$CIREPO" -c user.name=t -c user.email=t@example.org "$@"; }
mkdir -p "$CIREPO/scripts" "$CIREPO/release/candidates" "$CIREPO/releases"
echo base > "$CIREPO/scripts/tool.sh"; echo 'RELEASE_TAG=a' > "$CIREPO/install.sh"
gitc add -A; gitc commit -qm base
CI_BUILT="$(git -C "$CIREPO" rev-parse HEAD)"
echo '{}' > "$CIREPO/release/candidates/x.images.json"; echo '{}' > "$CIREPO/releases/x.json"
echo 'RELEASE_TAG=b' > "$CIREPO/install.sh"
gitc add -A; gitc commit -qm "release data"
CI_DATA_TIP="$(git -C "$CIREPO" rev-parse HEAD)"
echo changed > "$CIREPO/scripts/tool.sh"
gitc add -A; gitc commit -qm "code"
CI_CODE_TIP="$(git -C "$CIREPO" rev-parse HEAD)"

# $1=dir $2=origin/main at the run: a green run whose RepoA is RealityEngine_CI built at CI_BUILT.
make_ci_run() {
  make_run "$1" "completed" "$CI_BUILT" "$2"
  python3 - "$1/manifest.json" "$1/reports/images.json" "$CIREPO" <<'EOF'
import json, sys
m = json.load(open(sys.argv[1]))
m["repos"][0].update(name="RealityEngine_CI", sourcePath=sys.argv[3])
json.dump(m, open(sys.argv[1], "w"))
i = json.load(open(sys.argv[2])); i["images"][0]["repo"] = "RealityEngine_CI"
json.dump(i, open(sys.argv[2], "w"))
EOF
}
make_images "$TMP/ci-images.json" "$CI_BUILT"
python3 - "$TMP/ci-images.json" <<'EOF'
import json, sys
i = json.load(open(sys.argv[1])); i["images"][0]["repo"] = "RealityEngine_CI"
json.dump(i, open(sys.argv[1], "w"))
EOF

make_ci_run "$TMP/ci-data" "$CI_DATA_TIP"
gen --run-dir "$TMP/ci-data" --images "$TMP/ci-images.json" "${HK[@]}" --version release-v9.9.9-rc1 --out "$TMP/ci-data.json"
assert_eq "$CODE" "0" "pins when RealityEngine_CI's main moved only by release data"
assert_eq "$(field "$TMP/ci-data.json" "m['repos'][0]['sha']")" "$CI_BUILT" "and pins the built commit, not main"
assert_eq "$(field "$TMP/ci-data.json" "sorted(m['repos'][0]['releaseDataAhead'])")" \
          "['install.sh', 'release/candidates/x.images.json', 'releases/x.json']" "and records the release data it moved by"

make_ci_run "$TMP/ci-code" "$CI_CODE_TIP"
gen --run-dir "$TMP/ci-code" --images "$TMP/ci-images.json" "${HK[@]}" --version release-v9.9.9-rc1 --out "$TMP/ci-code.json"
assert_eq "$CODE" "2" "refuses when RealityEngine_CI's main moved by anything else"
assert_contains "$OUT" "but origin/main was" "and names the disagreement"

# A status the harness never emits is uncertified, not assumed good.
make_run "$TMP/odd" "passed" "$SHA_A" "$SHA_A"
gen --run-dir "$TMP/odd" --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9-rc1 --out "$TMP/odd.json"
assert_eq "$CODE" "2" "an unrecognised run status is refused, not guessed"
assert_contains "$OUT" "certified runs report 'completed'" "names the status it expects"

echo "release eligibility (E4)"

# Each refusal: $1=label $2=expected text, then the generate arguments.
refuses() {
  local label="$1" expect="$2"; shift 2
  gen "$@" --out "$TMP/refused.json"
  assert_eq "$CODE" "2" "refuses: $label"
  assert_contains "$OUT" "$expect" "names it: $label"
}

refuses "no images" "a release includes its images" \
  --run-dir "$TMP/green" "${HK[@]}" --version release-v9.9.9-rc1

make_images "$TMP/nodigest.json" "$SHA_A" ""
refuses "an image with no digest" "image re-a: no digest" \
  --run-dir "$TMP/green" --images "$TMP/nodigest.json" "${HK[@]}" --version release-v9.9.9-rc1

make_images "$TMP/otherrev.json" "dddddddddddddddddddddddddddddddddddddddd"
refuses "an image revision that differs from its pin" "differs from RepoA's pin" \
  --run-dir "$TMP/green" --images "$TMP/otherrev.json" "${HK[@]}" --version release-v9.9.9-rc1

make_images "$TMP/otherdigest.json" "$SHA_A" "sha256:2222222222222222222222222222222222222222222222222222222222222222"
refuses "images the certifying run did not run" "ran sha256:1111" \
  --run-dir "$TMP/green" --images "$TMP/otherdigest.json" "${HK[@]}" --version release-v9.9.9-rc1

make_images "$TMP/unpushed.json" "$SHA_A" "$DIGEST" false
refuses "an images file never pushed" "was not pushed" \
  --run-dir "$TMP/green" --images "$TMP/unpushed.json" "${HK[@]}" --version release-v9.9.9-rc1

make_run "$TMP/native-only" "completed" "$SHA_A" "$SHA_A" local
refuses "the E1 lane missing (a native run as the certifying run)" "not 'local-containerized'" \
  --run-dir "$TMP/native-only" --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9-rc1

make_run "$TMP/pimskip" "completed" "$SHA_A" "$SHA_A"
edit_status "$TMP/pimskip" "stages['pim-mirror'] = {'status': 'skipped', 'reason': 'no POD'}"
refuses "pim-mirror skipped, even with an omission" "pim-mirror is skipped (required; D2)" \
  --run-dir "$TMP/pimskip" --images "$TMP/images.json" "${HK[@]}" --omission "pim-mirror=no POD" --version release-v9.9.9-rc1

# The HealthKit bridge is required from release-v0.0.2 (owner, 2026-11-19,
# #808): a skipped device leg is refused even with an omission, as v0.0.1's A10
# was accepted.
make_run "$TMP/hkskip" "completed" "$SHA_A" "$SHA_A"
edit_status "$TMP/hkskip" "stages['healthkit-bridge'] = {'status': 'skipped', 'reason': 'no connected iPhone'}"
refuses "healthkit-bridge skipped, even with an omission" "healthkit-bridge is skipped (required)" \
  --run-dir "$TMP/hkskip" --images "$TMP/images.json" "${HK[@]}" --omission "healthkit-bridge=A10: no iPhone" --version release-v9.9.9-rc1

# OpenClaw is sunset in v0.0.3 (#847, A13/A14): acs-a2a is the required
# agent-gateway stage, while a skipped openclaw stage is accepted when recorded
# with --omission and still refused if left undecided.
make_run "$TMP/no-openclaw" "completed" "$SHA_A" "$SHA_A"
edit_status "$TMP/no-openclaw" "stages['openclaw'] = {'status': 'skipped', 'reason': 'not requested (--no-openclaw)'}"
gen --run-dir "$TMP/no-openclaw" --images "$TMP/images.json" "${HK[@]}" \
  --omission "openclaw=OpenClaw sunset (#847); replaced by localLangChainStack over A2A (acs-a2a)" \
  --version release-v9.9.9-rc1 --out "$TMP/no-openclaw.json"
assert_eq "$CODE" "0" "openclaw skipped with an omission is accepted (#847)"
refuses "openclaw skipped with no recorded omission" "openclaw is skipped with no recorded decision" \
  --run-dir "$TMP/no-openclaw" --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9-rc1

make_run "$TMP/no-a2a" "completed" "$SHA_A" "$SHA_A"
edit_status "$TMP/no-a2a" "stages['acs-a2a'] = {'status': 'skipped', 'reason': 'skipped'}"
refuses "acs-a2a skipped, even with an omission" "acs-a2a is skipped (required)" \
  --run-dir "$TMP/no-a2a" --images "$TMP/images.json" "${HK[@]}" --omission "acs-a2a=skipped" --version release-v9.9.9-rc1

make_run "$TMP/pimfail" "completed" "$SHA_A" "$SHA_A"
edit_status "$TMP/pimfail" "stages['pim-mirror']['status'] = 'failed'"
refuses "pim-mirror failed" "pim-mirror is failed" \
  --run-dir "$TMP/pimfail" --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9-rc1

make_run "$TMP/noparity" "completed" "$SHA_A" "$SHA_A"
edit_status "$TMP/noparity" "del stages['export-parity']"
refuses "a required stage missing" "required stage export-parity is missing" \
  --run-dir "$TMP/noparity" --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9-rc1

make_run "$TMP/newparity" "completed" "$SHA_A" "$SHA_A"
edit_status "$TMP/newparity" "stages['widget-parity'] = {'status': 'skipped', 'reason': 'x'}"
refuses "any parity stage not passed, required list or not" "widget-parity is skipped (required)" \
  --run-dir "$TMP/newparity" --images "$TMP/images.json" "${HK[@]}" --omission "widget-parity=x" --version release-v9.9.9-rc1

refuses "a skipped stage with no recorded decision" "arbiter-sweep is skipped with no recorded decision" \
  --run-dir "$TMP/green" --images "$TMP/images.json" --version release-v9.9.9-rc1

make_run "$TMP/nostatus" "completed" "$SHA_A" "$SHA_A"
rm "$TMP/nostatus/reports/regression-status.json"
refuses "no structured stage results (never stage-results.tsv)" "the E1 lane is missing" \
  --run-dir "$TMP/nostatus" --images "$TMP/images.json" --version release-v9.9.9-rc1

make_run "$TMP/badreport" "completed" "$SHA_A" "$SHA_A"
printf '{"failures":["boom"]}\n' > "$TMP/badreport/reports/mcp-smoke.json"
refuses "a failed stage report" "report mcp-smoke is failed" \
  --run-dir "$TMP/badreport" --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9-rc1

# A release, not a candidate, needs the native lane at the same commits (F1).
refuses "a release without the native lane" "the native lane is missing" \
  --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9

# TypeScript is required; historical Rust/Go report fixtures below also
# verify generic follower evidence remains readable. Both now vote (#839).
add_followers() {  # add_followers <run dir> <rust stages json> <go stages json|-> [rust exit] [go exit]
  local dir="$1"
  : > "$dir/reports/follower-results.tsv"
  mkdir -p "$dir/reports/follower-rust"
  echo "{\"follower\":\"rust-1\",\"stages\":$2}" > "$dir/reports/follower-rust/summary.json"
  printf 'rust-1\t%s\n' "${4:-0}" >> "$dir/reports/follower-results.tsv"
  if [ "$3" != "-" ]; then
    mkdir -p "$dir/reports/follower-go"
    echo "{\"follower\":\"go-1\",\"stages\":$3}" > "$dir/reports/follower-go/summary.json"
    printf 'go-1\t%s\n' "${5:-0}" >> "$dir/reports/follower-results.tsv"
  fi
}
AGREE='{"trajectory":"agrees","export":"agrees","reset-contract":"agrees"}'

make_run "$TMP/native" "completed" "$SHA_A" "$SHA_A" local
add_followers "$TMP/native" "$AGREE" "$AGREE"
gen --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/native" \
  --version release-v9.9.9 --out "$TMP/release.json"
assert_eq "$CODE" "0" "a release with both lanes generates"
assert_eq "$(field "$TMP/release.json" "m['certifiedBy']['native']['runId']")" "native" "records the native run"
OUT="$(python3 "$TOOL" check --manifest "$TMP/release.json" 2>&1)"; CODE=$?
assert_eq "$CODE" "0" "check accepts the release"
assert_contains "$OUT" "native run native" "check names both lanes"

echo "followers block the release (#842)"
make_run "$TMP/nf-differs" "completed" "$SHA_A" "$SHA_A" local
add_followers "$TMP/nf-differs" '{"trajectory":"differs","export":"agrees"}' "$AGREE" 1
refuses "a follower that differs" "follower rust-1: trajectory: differs" \
  --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/nf-differs" --version release-v9.9.9

make_run "$TMP/nf-unsup" "completed" "$SHA_A" "$SHA_A" local
add_followers "$TMP/nf-unsup" "$AGREE" '{"trajectory":"agrees","export":"unsupported"}'
refuses "a follower that is unsupported on a stage" "follower go-1: export: unsupported" \
  --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/nf-unsup" --version release-v9.9.9

make_run "$TMP/nf-unavail" "completed" "$SHA_A" "$SHA_A" local
add_followers "$TMP/nf-unavail" "$AGREE" '{}' 0 3
refuses "a follower lane that was unavailable" "follower go-1: follower lane exit 3 (unavailable)" \
  --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/nf-unavail" --version release-v9.9.9

make_run "$TMP/nf-nocompare" "completed" "$SHA_A" "$SHA_A" local
add_followers "$TMP/nf-nocompare" '{"trajectory":"agrees","mqtt-yuma":"not-compared"}' "$AGREE"
refuses "a follower stage nobody compared" "follower rust-1: mqtt-yuma: not-compared" \
  --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/nf-nocompare" --version release-v9.9.9

make_run "$TMP/nf-none" "completed" "$SHA_A" "$SHA_A" local
gen --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/nf-none" \
  --version release-v9.9.9 --out "$TMP/nf-none.json"
assert_eq "$CODE" "0" "TypeScript alone satisfies the required follower set (#842)"
rm "$TMP/nf-none/reports/follower-ts/summary.json"
refuses "missing TypeScript follower" "follower ts-1: not run" \
  --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/nf-none" --version release-v9.9.9

echo "every voter must have run (5-of-5, #839)"
RUN_ENGINE_SPEC="cpp:1,lsp:1,scala:1,rust:1" make_run "$TMP/v-nogo" "completed" "$SHA_A" "$SHA_A" local
refuses "a native lane without go" "native: run v-nogo engine spec 'cpp:1,lsp:1,scala:1,rust:1' lacks go" \
  --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/v-nogo" --version release-v9.9.9
RUN_ENGINE_SPEC="cpp:1,lsp:1,scala:1" make_run "$TMP/v-three" "completed" "$SHA_A" "$SHA_A" local
refuses "a native lane on the v1.0 quorum alone" "lacks rust, go; the quorum is 5-of-5" \
  --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/v-three" --version release-v9.9.9
RUN_ENGINE_SPEC="cpp:1,lsp:1,scala:1,rust:0,go:1" make_run "$TMP/v-rust0" "completed" "$SHA_A" "$SHA_A" local-containerized
refuses "an E1 run that starts zero rust instances" "lacks rust" \
  --run-dir "$TMP/v-rust0" --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9

RUN_ENGINE_SPEC="cpp:1,lsp:1,scala:1" make_run "$TMP/nf-old" "completed" "$SHA_A" "$SHA_A" local
RUN_ENGINE_SPEC="cpp:1,lsp:1,scala:1" make_run "$TMP/green-old" "completed" "$SHA_A" "$SHA_A"
gen --run-dir "$TMP/green-old" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/nf-old" \
  --version release-v0.0.2 --out "$TMP/old-release.json"
assert_eq "$CODE" "0" "a release before v0.0.3 is judged 3-of-3, by neither the follower nor the voter gate"

make_run "$TMP/native-red" "failed" "$SHA_A" "$SHA_A" local
refuses "a native lane that did not complete" "native: run native-red status is 'failed'" \
  --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/native-red" --version release-v9.9.9

make_run "$TMP/native-drift" "completed" "$SHA_A" "$SHA_A" local "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
add_followers "$TMP/native-drift" "$AGREE" "$AGREE"
refuses "a native lane at other commits, undecided" "RepoB ran at eeeeeeeeeeee, not the pin" \
  --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/native-drift" --version release-v9.9.9
gen --run-dir "$TMP/green" --images "$TMP/images.json" "${HK[@]}" --native-run-dir "$TMP/native-drift" \
  --native-drift "RepoB=docs only" --version release-v9.9.9 --out "$TMP/drift.json"
assert_eq "$CODE" "0" "a decided native drift generates"
assert_eq "$(field "$TMP/drift.json" "m['certifiedBy']['native']['drift']['RepoB']['reason']")" "docs only" \
          "records the drift and its reason"

# check re-derives eligibility from the manifest alone: an edited manifest is refused.
python3 - "$TMP/release.json" "$TMP/edited.json" <<'EOF'
import json, sys
m = json.load(open(sys.argv[1])); m["images"][0]["revision"] = "f" * 40
json.dump(m, open(sys.argv[2], "w"))
EOF
set +e; OUT="$(python3 "$TOOL" check --manifest "$TMP/edited.json" 2>&1)"; CODE=$?; set -e
assert_eq "$CODE" "1" "check refuses a manifest edited after generation"
assert_contains "$OUT" "differs from RepoA's pin" "names the edit"

echo "release-manifest published"

# Remote tags: a bare origin per repo. Registry tags: a stub imagetools that
# answers from a file of "ref digest" lines.
PUBWS="$TMP/pubws"
mkdir -p "$PUBWS"
for r in RepoA RepoB; do
  git init -q --bare "$PUBWS/$r.git"
  git -C "$PUBWS" clone -q "$PUBWS/$r.git" "$r" 2>/dev/null
  git -C "$PUBWS/$r" config user.email t@example.org
  git -C "$PUBWS/$r" config user.name Test
  echo one > "$PUBWS/$r/f"; git -C "$PUBWS/$r" add f; git -C "$PUBWS/$r" commit -qm one
  git -C "$PUBWS/$r" push -q origin HEAD:main
done
PA="$(git -C "$PUBWS/RepoA" rev-parse HEAD)"; PB="$(git -C "$PUBWS/RepoB" rev-parse HEAD)"
python3 - "$TMP/release.json" "$TMP/pub.json" "$PA" "$PB" <<'EOF'
import json, sys
m = json.load(open(sys.argv[1]))
m["repos"] = [{"name": "RepoA", "sha": sys.argv[3]}, {"name": "RepoB", "sha": sys.argv[4]}]
m["images"][0]["revision"] = sys.argv[3]
json.dump(m, open(sys.argv[2], "w"))
EOF
REG="$TMP/registry.txt"
cat > "$TMP/imagetools" <<'EOF'
#!/usr/bin/env bash
ref="${!#}"
hit="$(awk -v r="$ref" '$1 == r { print $2 }' "$STUB_REGISTRY")"
[ -n "$hit" ] && { echo "$hit"; exit 0; }
echo "ERROR: $ref: not found" >&2; exit 1
EOF
chmod +x "$TMP/imagetools"
export RE_IMAGETOOLS="$TMP/imagetools" STUB_REGISTRY="$REG"
pub() { set +e; OUT="$(python3 "$TOOL" published --manifest "$TMP/pub.json" --workspace "$PUBWS" "$@" 2>&1)"; CODE=$?; set -e; }

echo "ghcr.io/x/re-a@$DIGEST $DIGEST" > "$REG"
pub --expect absent-or-equal
assert_eq "$CODE" "0" "nothing tagged yet: clear to cut"
pub --expect equal
assert_eq "$CODE" "1" "nothing tagged yet: not published"
assert_contains "$OUT" "origin has no release-v9.9.9" "names the missing remote tag"
assert_contains "$OUT" "ghcr.io/x/re-a:release-v9.9.9 does not exist" "names the missing image tag"

: > "$REG"
pub --expect absent-or-equal
assert_eq "$CODE" "1" "refuses when the candidate digest is gone from the registry"
assert_contains "$OUT" "is not in ghcr.io/x/re-a" "names the missing candidate"

git -C "$PUBWS/RepoB" commit -q --allow-empty -m two
git -C "$PUBWS/RepoB" tag -a release-v9.9.9 -m x HEAD
git -C "$PUBWS/RepoB" push -q origin refs/tags/release-v9.9.9
printf 'ghcr.io/x/re-a@%s %s\nghcr.io/x/re-a:release-v9.9.9 sha256:%s\n' "$DIGEST" "$DIGEST" "$(printf '3%.0s' {1..64})" > "$REG"
pub --expect absent-or-equal
assert_eq "$CODE" "1" "refuses a remote tag at another commit, and an image tag at another digest"
assert_contains "$OUT" "RepoB: origin has release-v9.9.9 at" "names the remote tag collision"
assert_contains "$OUT" "re-a: ghcr.io/x/re-a:release-v9.9.9 is sha256:3333" "names the image tag collision"

git -C "$PUBWS/RepoB" push -q --delete origin release-v9.9.9
git -C "$PUBWS/RepoB" tag -d release-v9.9.9 >/dev/null
for r in RepoA RepoB; do
  git -C "$PUBWS/$r" tag -a release-v9.9.9 -m x "$(field "$TMP/pub.json" "[x['sha'] for x in m['repos'] if x['name']=='$r'][0]")"
  git -C "$PUBWS/$r" push -q origin refs/tags/release-v9.9.9
done
printf 'ghcr.io/x/re-a@%s %s\nghcr.io/x/re-a:release-v9.9.9 %s\n' "$DIGEST" "$DIGEST" "$DIGEST" > "$REG"
pub --expect equal
assert_eq "$CODE" "0" "published: every tag and image resolves to the manifest"
assert_contains "$OUT" "3/3" "counts every repo tag and image"

printf '#!/usr/bin/env bash\necho "ERROR: unauthorized" >&2; exit 1\n' > "$TMP/imagetools"
pub --expect absent-or-equal
assert_eq "$CODE" "1" "a registry that cannot be read fails, it is not read as absent"
assert_contains "$OUT" "cannot inspect" "says the registry could not be checked"
unset RE_IMAGETOOLS STUB_REGISTRY

echo "cut-release.sh"

CUT="$CI_DIR/scripts/cut-release.sh"
cut() { set +e; OUT="$(bash "$CUT" --manifest "$@" 2>&1)"; CODE=$?; set -e; }
export RE_IMAGETOOLS="$TMP/imagetools" STUB_REGISTRY="$REG"
cat > "$TMP/imagetools" <<'EOF'
#!/usr/bin/env bash
ref="${!#}"
hit="$(awk -v r="$ref" '$1 == r { print $2 }' "$STUB_REGISTRY")"
[ -n "$hit" ] && { echo "$hit"; exit 0; }
echo "ERROR: $ref: not found" >&2; exit 1
EOF
echo "ghcr.io/x/re-a@$DIGEST $DIGEST" > "$REG"

# A fresh version, with RepoB back at its pin.
git -C "$PUBWS/RepoB" reset -q --hard "$PB"
python3 - "$TMP/pub.json" "$TMP/cut.json" <<'EOF'
import json, sys
m = json.load(open(sys.argv[1])); m["version"] = "release-v9.9.8"
json.dump(m, open(sys.argv[2], "w"))
EOF

cut "$TMP/edited.json" --workspace "$PUBWS"
assert_eq "$CODE" "1" "refuses an ineligible manifest"
assert_contains "$OUT" "the manifest is not eligible" "says the manifest is not eligible"

cut "$TMP/cut.json" --workspace "$PUBWS"
assert_eq "$CODE" "0" "an eligible manifest rehearses cleanly"
assert_contains "$OUT" "would tag RepoA" "the dry run names what it would tag"
assert_eq "$(git -C "$PUBWS/RepoA" tag -l release-v9.9.8)" "" "the dry run tags nothing"

# A repo whose main moved on is cut from a git worktree at its pin, where .git
# is a file, not a directory.
WTWS="$TMP/wtws"
mkdir -p "$WTWS"
ln -s "$PUBWS/RepoA" "$WTWS/RepoA"
git -C "$PUBWS/RepoB" worktree add -q --detach "$WTWS/RepoB" "$PB"
cut "$TMP/cut.json" --workspace "$WTWS"
assert_eq "$CODE" "0" "a repo checked out as a git worktree is cut like any other"
assert_contains "$OUT" "would tag RepoB" "the worktree repo is tagged, not skipped"
git -C "$PUBWS/RepoB" worktree remove "$WTWS/RepoB"

# A collision on a remote stops the cut before any local tag.
git -C "$PUBWS/RepoA" tag -a release-v9.9.8 -m x "$PA"
git -C "$PUBWS/RepoA" push -q origin refs/tags/release-v9.9.8
git -C "$PUBWS/RepoA" tag -d release-v9.9.8 >/dev/null
git -C "$PUBWS/RepoB" commit -q --allow-empty -m three
git -C "$PUBWS/RepoB" tag -a release-v9.9.8 -m x HEAD
git -C "$PUBWS/RepoB" push -q origin refs/tags/release-v9.9.8
git -C "$PUBWS/RepoB" tag -d release-v9.9.8 >/dev/null
git -C "$PUBWS/RepoB" reset -q --hard "$PB"
cut "$TMP/cut.json" --workspace "$PUBWS" --execute
assert_eq "$CODE" "1" "refuses a tag already on a remote at another commit"
assert_contains "$OUT" "RepoB: origin has release-v9.9.8 at" "names the remote collision"
assert_eq "$(git -C "$PUBWS/RepoA" tag -l release-v9.9.8)" "" "creates no local tag when it refuses"
git -C "$PUBWS/RepoA" push -q --delete origin release-v9.9.8
git -C "$PUBWS/RepoB" push -q --delete origin release-v9.9.8

# A push the remote rejects is a failed publication, not a warning.
printf '#!/bin/sh\necho "tags are frozen" >&2\nexit 1\n' > "$PUBWS/RepoB.git/hooks/pre-receive"
chmod +x "$PUBWS/RepoB.git/hooks/pre-receive"
cut "$TMP/cut.json" --workspace "$PUBWS" --execute --push
assert_eq "$CODE" "1" "a rejected push fails the cut"
assert_contains "$OUT" "not pushed to 1 repo(s): RepoB" "names every repo that was not pushed"
assert_contains "$OUT" "pushed RepoA" "still reports the repos that were pushed"
assert_contains "$(git -C "$PUBWS/RepoA" tag -l --format='%(contents)' release-v9.9.8)" \
  "local-containerized lane" "the tag text comes from the manifest, not a fixed profile"
rm "$PUBWS/RepoB.git/hooks/pre-receive"
unset RE_IMAGETOOLS STUB_REGISTRY

echo "release-manifest verify"

# A real workspace: two git repos, one at the pinned commit and one moved on.
WS="$TMP/ws"
mkdir -p "$WS/RepoA" "$WS/RepoB"
for r in RepoA RepoB; do
  git -C "$WS/$r" init -q
  git -C "$WS/$r" config user.email t@example.org
  git -C "$WS/$r" config user.name Test
  echo one > "$WS/$r/f"; git -C "$WS/$r" add f; git -C "$WS/$r" commit -qm one
done
A_SHA="$(git -C "$WS/RepoA" rev-parse HEAD)"
B_SHA="$(git -C "$WS/RepoB" rev-parse HEAD)"

cat > "$TMP/pin.json" <<EOF
{ "schemaVersion": 1, "version": "v1.0.0",
  "certifiedBy": { "runId": "test-run-1", "status": "passed" },
  "repos": [
    { "name": "RepoA", "sha": "$A_SHA" },
    { "name": "RepoB", "sha": "$B_SHA" }
  ] }
EOF

OUT="$(python3 "$TOOL" verify --manifest "$TMP/pin.json" --workspace "$WS" 2>&1)"; CODE=$?
assert_eq "$CODE" "0" "clean workspace verifies"
assert_contains "$OUT" "matching: 2/2" "reports every repo matching"

# Move one repo on.
echo two > "$WS/RepoB/f"; git -C "$WS/RepoB" commit -qam two
set +e
OUT="$(python3 "$TOOL" verify --manifest "$TMP/pin.json" --workspace "$WS" 2>&1)"; CODE=$?
set -e
assert_eq "$CODE" "1" "drifted workspace fails"
assert_contains "$OUT" "RepoB: HEAD" "names the drifted repo"
assert_contains "$OUT" "matching: 1/2" "still counts the matching repo"

# Uncommitted changes at the right commit are drift too — the tree is not the commit.
git -C "$WS/RepoB" reset -q --hard "$B_SHA"
echo dirty > "$WS/RepoB/f"
set +e
OUT="$(python3 "$TOOL" verify --manifest "$TMP/pin.json" --workspace "$WS" 2>&1)"; CODE=$?
set -e
assert_eq "$CODE" "1" "uncommitted changes count as drift"
assert_contains "$OUT" "modified tracked file" "explains the dirty tree"

OUT="$(python3 "$TOOL" verify --manifest "$TMP/pin.json" --workspace "$WS" --allow-dirty 2>&1)"; CODE=$?
assert_eq "$CODE" "0" "--allow-dirty tolerates it"

# Untracked files are build output, not divergence from the commit.
git -C "$WS/RepoB" checkout -q -- f
touch "$WS/RepoB/compile_commands.json" "$WS/RepoB/.DS_Store"
OUT="$(python3 "$TOOL" verify --manifest "$TMP/pin.json" --workspace "$WS" 2>&1)"; CODE=$?
assert_eq "$CODE" "0" "untracked files are not drift"
assert_contains "$OUT" "matching: 2/2" "untracked files leave the repo matching"
rm -f "$WS/RepoB/compile_commands.json" "$WS/RepoB/.DS_Store"

# A pinned commit absent from the checkout must not read as clean.
git -C "$WS/RepoB" checkout -q -- f
cat > "$TMP/absent.json" <<EOF
{ "schemaVersion": 1, "version": "v1.0.0",
  "certifiedBy": { "runId": "r", "status": "passed" },
  "repos": [ { "name": "RepoA", "sha": "dddddddddddddddddddddddddddddddddddddddd" } ] }
EOF
set +e
OUT="$(python3 "$TOOL" verify --manifest "$TMP/absent.json" --workspace "$WS" 2>&1)"; CODE=$?
set -e
assert_eq "$CODE" "1" "a commit missing from the checkout is drift"
assert_contains "$OUT" "is not in this checkout" "says the commit is absent"

# A repo that is not checked out at all.
cat > "$TMP/missing.json" <<EOF
{ "schemaVersion": 1, "version": "v1.0.0",
  "certifiedBy": { "runId": "r", "status": "passed" },
  "repos": [ { "name": "RepoZ", "sha": "$A_SHA" } ] }
EOF
set +e
OUT="$(python3 "$TOOL" verify --manifest "$TMP/missing.json" --workspace "$WS" 2>&1)"; CODE=$?
set -e
assert_eq "$CODE" "1" "a missing repo fails verification"
assert_contains "$OUT" "not checked out" "names the missing repo"

echo
echo "the transport gate (#729)"
# An inventory with one link short of the profile: a green run's manifest is
# refused, and the reason names the gate. (The committed inventory is
# compliant since 2026-11-13, so a broken copy stands in for it.)
NONCOMPLIANT_INVENTORY="$TMP/transport-inventory.noncompliant.json"
python3 - "$COMPLIANT_INVENTORY" "$NONCOMPLIANT_INVENTORY" <<'EOF2'
import json, sys
inv = json.load(open(sys.argv[1]))
link = inv["links"][0]
link["status"], link["mtls"] = "tls", False
link["probe"] = {lane: {"verdict": "tls", "mtls": False} for lane in link["lanes"]}
json.dump(inv, open(sys.argv[2], "w"))
EOF2
set +e
OUT="$(RELEASE_TRANSPORT_INVENTORY="$NONCOMPLIANT_INVENTORY" python3 "$CI_DIR/scripts/release-manifest.py" generate --run-dir "$TMP/green" \
  --images "$TMP/images.json" "${HK[@]}" --version release-v9.9.9-rc1 --out "$TMP/transport.json" 2>&1)"; CODE=$?
set -e
assert_eq "$([ "$CODE" -ne 0 ] && echo refused)" "refused" "a non-compliant inventory makes the release ineligible"
assert_contains "$OUT" "transport: the link inventory is not compliant under re-transport-2026.11" "and names the transport gate"
assert_eq "$(field "$TMP/green.json" "m['transport']['profileId']")" "re-transport-2026.11" "the manifest records the profile the release runs under"

echo "passed: $PASS  failed: $FAIL"
[ "$FAIL" -eq 0 ]
