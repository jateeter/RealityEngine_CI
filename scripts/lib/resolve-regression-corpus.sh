#!/usr/bin/env bash
# Shared 4-step standalone regression corpus resolver (RealityEngine_CI#1024).
# Contract: config/STANDALONE_CORPUS_CONTRACT.md.
#
# Usage (sourced or executed):
#   eval "$(scripts/lib/resolve-regression-corpus.sh --repo-root "$PWD")"
#   trap 'rm -rf "${RESOLVED_TMP_DIRS:-}"' EXIT
#
# Emits shell assignments on stdout:
#   RESOLVED_MANIFEST
#   RESOLVED_MANIFEST_SOURCE
#   RESOLVED_MANIFEST_SHA256
#   RESOLVED_MACHINES_DIR
#   RESOLVED_CORPUS_SOURCE
#   RESOLVED_FILE_COUNT
#   RESOLVED_EXCLUDED_COUNT
#   RESOLVED_SUMMARY
#   RESOLVED_TMP_ROOT
#
# Warnings (off-origin/main siblings) and errors go to stderr.
set -euo pipefail

_rrc_sha256() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

_rrc_inspect_sibling() {
  local name="$1"
  local repo_dir="$2"
  local commit branch counts behind ahead
  commit="$(git -C "$repo_dir" rev-parse --short=12 HEAD 2>/dev/null || true)"
  if [ -z "$commit" ]; then
    printf 'WARNING: sibling %s (%s): not a git checkout\n' "$name" "$repo_dir" >&2
    printf 'unknown'
    return 0
  fi
  branch="$(git -C "$repo_dir" rev-parse --abbrev-ref HEAD 2>/dev/null || printf 'detached')"
  counts="$(git -C "$repo_dir" rev-list --left-right --count origin/main...HEAD 2>/dev/null || true)"
  if [ -z "$counts" ]; then
    printf 'WARNING: sibling %s at %s (branch %s): origin/main ref unavailable\n' "$name" "$commit" "$branch" >&2
    printf '%s' "$commit"
    return 0
  fi
  behind="$(awk '{print $1}' <<<"$counts")"
  ahead="$(awk '{print $2}' <<<"$counts")"
  if [ "$branch" != "main" ] || [ "$behind" != "0" ] || [ "$ahead" != "0" ]; then
    printf 'WARNING: sibling %s is not at origin/main: commit=%s branch=%s behind=%s ahead=%s\n' \
      "$name" "$commit" "$branch" "$behind" "$ahead" >&2
  fi
  printf '%s' "$commit"
}

_rrc_sparse_fetch() {
  local repo_url="$1"
  local target_dir="$2"
  shift 2
  if ! git clone --quiet --depth 1 --filter=blob:none --sparse --branch main "$repo_url" "$target_dir" 2>/dev/null; then
    rm -rf "$target_dir"
    git clone --quiet --depth 1 --sparse --branch main "$repo_url" "$target_dir"
  fi
  git -C "$target_dir" sparse-checkout set --no-cone "$@"
  git -C "$target_dir" rev-parse --short=12 HEAD
}

resolve_regression_corpus() {
  local repo_root="$PWD"
  local workspace=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --repo-root) repo_root="$2"; shift 2 ;;
      --workspace) workspace="$2"; shift 2 ;;
      -h|--help)
        sed -n '2,22p' "${BASH_SOURCE[0]}"
        return 0
        ;;
      *)
        printf 'resolve-regression-corpus.sh: unknown argument: %s\n' "$1" >&2
        return 2
        ;;
    esac
  done

  if [ -z "$workspace" ]; then
    workspace="${RE_WORKSPACE_ROOT:-}"
  fi
  if [ -z "$workspace" ]; then
    workspace="$(cd "$repo_root/.." && pwd)"
    if [ ! -d "$workspace/RealityEngine_Machines" ] && [ -d "$repo_root/../../../../RealityEngine_Machines" ]; then
      workspace="$(cd "$repo_root/../../../.." && pwd)"
    fi
  fi

  local upstream_ci="${RE_UPSTREAM_CI_REPO:-https://github.com/jateeter/RealityEngine_CI.git}"
  local upstream_machines="${RE_UPSTREAM_MACHINES_REPO:-https://github.com/jateeter/RealityEngine_Machines.git}"
  local no_upstream="${RE_CORPUS_NO_UPSTREAM:-0}"
  local tmp_root=""

  local manifest_path="" manifest_source=""
  if [ -n "${RE_CORPUS_MANIFEST:-}" ]; then
    if [ ! -f "$RE_CORPUS_MANIFEST" ]; then
      printf 'ERROR: RE_CORPUS_MANIFEST unreadable: %s\n' "$RE_CORPUS_MANIFEST" >&2
      return 1
    fi
    manifest_path="$RE_CORPUS_MANIFEST"
    manifest_source="env:$manifest_path"
  elif [ -f "$workspace/RealityEngine_CI/config/regression-corpus.txt" ]; then
    local ci_commit
    ci_commit="$(_rrc_inspect_sibling "RealityEngine_CI" "$workspace/RealityEngine_CI")"
    manifest_path="$workspace/RealityEngine_CI/config/regression-corpus.txt"
    manifest_source="sibling:$ci_commit"
  else
    if [ "$no_upstream" = "1" ]; then
      printf 'UNAVAILABLE: manifest not found under %s/RealityEngine_CI and upstream fetch disabled\n' "$workspace" >&2
      return 1
    fi
    tmp_root="$(mktemp -d "${TMPDIR:-/tmp}/re-corpus-resolve.XXXXXX")"
    local ci_commit
    if ! ci_commit="$(_rrc_sparse_fetch "$upstream_ci" "$tmp_root/ci" "/config/regression-corpus.txt")"; then
      rm -rf "$tmp_root"
      printf 'UNAVAILABLE: failed to fetch manifest from %s\n' "$upstream_ci" >&2
      return 1
    fi
    manifest_path="$tmp_root/ci/config/regression-corpus.txt"
    manifest_source="upstream:$ci_commit"
  fi

  local manifest_sha256
  manifest_sha256="$(_rrc_sha256 "$manifest_path")"

  local entries=()
  local line
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line#"${line%%[![:space:]]*}"}"
    line="${line%"${line##*[![:space:]]}"}"
    [ -z "$line" ] && continue
    case "$line" in
      \#*) continue ;;
    esac
    entries+=("$line")
  done < "$manifest_path"

  if [ "${#entries[@]}" -eq 0 ]; then
    [ -n "$tmp_root" ] && rm -rf "$tmp_root"
    printf 'ERROR: manifest %s declared 0 entries\n' "$manifest_path" >&2
    return 1
  fi

  local machines_dir="" corpus_source=""
  if [ -n "${RE_MACHINES_DIR:-}" ]; then
    if [ ! -d "$RE_MACHINES_DIR" ]; then
      [ -n "$tmp_root" ] && rm -rf "$tmp_root"
      printf 'ERROR: RE_MACHINES_DIR unreadable: %s\n' "$RE_MACHINES_DIR" >&2
      return 1
    fi
    machines_dir="$RE_MACHINES_DIR"
    corpus_source="env:$machines_dir"
  elif [ -d "$workspace/RealityEngine_Machines/machines" ]; then
    local m_commit
    m_commit="$(_rrc_inspect_sibling "RealityEngine_Machines" "$workspace/RealityEngine_Machines")"
    machines_dir="$workspace/RealityEngine_Machines/machines"
    corpus_source="sibling:$m_commit"
  else
    if [ "$no_upstream" = "1" ]; then
      [ -n "$tmp_root" ] && rm -rf "$tmp_root"
      printf 'UNAVAILABLE: corpus not found under %s/RealityEngine_Machines and upstream fetch disabled\n' "$workspace" >&2
      return 1
    fi
    [ -z "$tmp_root" ] && tmp_root="$(mktemp -d "${TMPDIR:-/tmp}/re-corpus-resolve.XXXXXX")"
    local sparse_paths=("/semantics-manifest.json")
    local entry
    for entry in "${entries[@]}"; do
      sparse_paths+=("/machines/$entry")
    done
    local m_commit
    if ! m_commit="$(_rrc_sparse_fetch "$upstream_machines" "$tmp_root/machines" "${sparse_paths[@]}")"; then
      rm -rf "$tmp_root"
      printf 'UNAVAILABLE: failed to fetch corpus from %s\n' "$upstream_machines" >&2
      return 1
    fi
    machines_dir="$tmp_root/machines/machines"
    corpus_source="upstream:$m_commit"
  fi

  local file_count=0 excluded_count=0 entry
  for entry in "${entries[@]}"; do
    if [ -f "$machines_dir/$entry" ]; then
      file_count=$((file_count + 1))
    else
      case "$entry" in
        domains/*)
          [ -n "$tmp_root" ] && rm -rf "$tmp_root"
          printf 'ERROR: manifest entry %s missing from corpus %s\n' "$entry" "$machines_dir" >&2
          return 1
          ;;
        *)
          excluded_count=$((excluded_count + 1))
          ;;
      esac
    fi
  done

  if [ "$file_count" -eq 0 ]; then
    [ -n "$tmp_root" ] && rm -rf "$tmp_root"
    printf 'ERROR: manifest %s matched 0 files in %s (refusing count-based fallback)\n' "$manifest_path" "$machines_dir" >&2
    return 1
  fi

  local summary
  summary="corpus-replay: manifest=${manifest_source} sha256=${manifest_sha256} corpus=${corpus_source} files=${file_count} excluded=${excluded_count}"

  printf 'RESOLVED_MANIFEST=%q\n' "$manifest_path"
  printf 'RESOLVED_MANIFEST_SOURCE=%q\n' "$manifest_source"
  printf 'RESOLVED_MANIFEST_SHA256=%q\n' "$manifest_sha256"
  printf 'RESOLVED_MACHINES_DIR=%q\n' "$machines_dir"
  printf 'RESOLVED_CORPUS_SOURCE=%q\n' "$corpus_source"
  printf 'RESOLVED_FILE_COUNT=%q\n' "$file_count"
  printf 'RESOLVED_EXCLUDED_COUNT=%q\n' "$excluded_count"
  printf 'RESOLVED_SUMMARY=%q\n' "$summary"
  printf 'RESOLVED_TMP_ROOT=%q\n' "$tmp_root"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  resolve_regression_corpus "$@"
fi
