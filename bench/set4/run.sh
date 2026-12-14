#!/bin/bash
# Runs the pre-registered set 4 (bench/PREREGISTRATION-v6-set4.md), one repository at a time.
# No tuning: whatever comes out is kept. Clones are deleted after each run.
#
#   FREEZE=<commit> bench/set4/run.sh               every drawn project of bench/set4/repos.txt
#   FREEZE=<commit> bench/set4/run.sh OWNER/NAME..  only these (drawn or reserve), in this order
#   FREEZE=<commit> bench/set4/run.sh --reserve py  the next reserve of a language, only if a
#                                                   project of that language failed a hard filter
#   bench/set4/run.sh --preflight                   checks and the environment record, nothing else
#
# Environment: WORK (default $HOME/set4), FREEZE (required: the freeze commit, a prefix is
# enough), PYTHON (default python3), NODE_PATH (default /tmp/tsc/node_modules, where `typescript` is),
# CAP (default "2026-12-12 23:59:59 +0000"), SINCE (default 2024-12-13), MIN_COMMITS (default 300),
# REPOS (default bench/set4/repos.txt), REQUIRE_DETECTORS (the controls the harness must expose). FREEZE=TEST skips the commit checks, for the unit test only;
# it is written into env.txt and the log, so such a run cannot be mistaken for the real one.
#
# Files in $WORK: pins.txt (slug sha commits size), env.txt, log.txt, attempted.txt, skipped.txt,
# results/NAME.{json,rows.jsonl,txt} with NAME = OWNER__NAME, results/NAME.done once finished.
#
# Portable to bash 3.2 and BSD tools (macOS): no mapfile, nproc, free or GNU timeout is needed. The
# commands are the same; only the way the machine is described and the time limit is applied differ.
set -u
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
WORK=${WORK:-$HOME/set4}
PYTHON=${PYTHON:-python3}
CAP=${CAP:-"2026-12-12 23:59:59 +0000"}
CAP_DATE=${CAP%% *}
SINCE=${SINCE:-2024-12-13}
MIN_COMMITS=${MIN_COMMITS:-300}
export NODE_PATH=${NODE_PATH:-/tmp/tsc/node_modules}
export PATH="$PATH:/usr/local/go/bin"
REPOS=${REPOS:-$ROOT/bench/set4/repos.txt}
TOOLS=$ROOT/bench/set4/set4_tools.py
mkdir -p "$WORK/results" "$WORK/repos"
LOG=$WORK/log.txt
say() { echo "$(date -u +%FT%TZ) $*" | tee -a "$LOG"; }

# Number of CPUs and memory in MB, for env.txt only. GNU nproc/free do not exist on macOS.
ncpu() { getconf _NPROCESSORS_ONLN 2> /dev/null || sysctl -n hw.ncpu 2> /dev/null || nproc 2> /dev/null || echo unknown; }
mem_mb() {
  local bytes
  if [ -r /proc/meminfo ]; then
    awk '/^MemTotal:/ {printf "%d\n", $2 / 1024; exit}' /proc/meminfo
  elif bytes=$(sysctl -n hw.memsize 2> /dev/null) && [ -n "$bytes" ]; then
    echo $((bytes / 1048576))
  else
    echo unknown
  fi
}

# with_timeout SECONDS COMMAND...: GNU timeout, or gtimeout (coreutils on macOS), or no limit.
with_timeout() {
  local seconds=$1; shift
  if command -v timeout > /dev/null; then timeout "$seconds" "$@"
  elif command -v gtimeout > /dev/null; then gtimeout "$seconds" "$@"
  else "$@"
  fi
}

preflight() {
  [ -n "${FREEZE:-}" ] || { echo "FREEZE is not set (the freeze commit of the pre-registration)"; return 1; }
  head=$(git -C "$ROOT" rev-parse HEAD)
  if [ "$FREEZE" != "TEST" ]; then
    case "$head" in "$FREEZE"*) ;; *) echo "checkout is $head, not the freeze commit $FREEZE"; return 1;; esac
    if [ -n "$(git -C "$ROOT" status --porcelain -- src bench)" ]; then
      echo "src/ or bench/ has uncommitted changes"; return 1
    fi
  fi
  ( cd "$ROOT" && PYTHONPATH=$ROOT/src NEED="${REQUIRE_DETECTORS:-cogni cogni-no-renames cogni-no-signatures line-search line-search+moves}" \
      $PYTHON - <<'PY' ) || return 1
import os
import sys
from cogni.detectors import DETECTORS
missing = sorted(set(os.environ["NEED"].split()) - set(DETECTORS))
if missing:
    sys.exit(f"the harness lacks detectors {missing}: wrong checkout")
PY
  {
    echo "date $(date -u +%FT%TZ)"
    echo "freeze $head (FREEZE=$FREEZE)"
    echo "python $($PYTHON -V 2>&1)"
    echo "node $(node -v 2>&1)"
    echo "typescript $(node -e "console.log(require('typescript').version)" 2>&1 | tail -1)"
    echo "go $(go version 2>&1)"
    echo "git $(git --version)"
    echo "tree-sitter $($PYTHON -c "import importlib.metadata as m; print(m.version('tree-sitter'))" 2>&1 | tail -1)"
    echo "tree-sitter-go $($PYTHON -c "import importlib.metadata as m; print(m.version('tree-sitter-go'))" 2>&1 | tail -1)"
    echo "machine $(uname -sr) cpus=$(ncpu) mem_mb=$(mem_mb)"
  } > "$WORK/env.txt"
  ( cd "$ROOT" && PYTHONPATH=$ROOT/src $PYTHON -c "import cogni.golang as g, sys; sys.exit(0 if g.available() else 1)" ) \
    || echo "note: the Go grammar is not installed: Go projects will fail (pip install 'cogni-memory[go]')"
  command -v gh > /dev/null || { echo "gh is missing: the metadata filters cannot be applied"; return 1; }
  return 0
}

lang_of() { awk -v s="$1" '$2 == s {print $1; exit}' "$REPOS"; }
role_of() { awk -v s="$1" '$2 == s {print $3; exit}' "$REPOS"; }

harness() { # lang dir out
  local lang=$1 dir=$2 out=$3 script
  case $lang in py) script=stalebench.py;; ts) script=stalebench_ts.py;; js) script=stalebench_js.py;; go) script=stalebench_go.py;; esac
  ( cd "$ROOT" && export PYTHONPATH=$ROOT/src && with_timeout 21600 $PYTHON bench/$script "$dir" \
      --bases 8 --horizons 25 100 400 --per-kind 25 --seed 0 --out "$out" )
}

run_one() { # slug
  local slug=$1 lang role name dir meta sha count size
  lang=$(lang_of "$slug"); role=$(role_of "$slug")
  [ -n "$lang" ] || { say "UNKNOWN $slug is not in repos.txt"; return 1; }
  name=${slug/\//__}; dir=$WORK/repos/$name
  [ -f "$WORK/results/$name.done" ] && { say "already done $slug"; return 0; }
  echo "$slug $role" >> "$WORK/attempted.txt"
  say "metadata $slug ($lang, $role)"
  meta=$(gh api "repos/$slug" 2>> "$LOG" | $PYTHON "$TOOLS" prefilter --lang "$lang" --cap "$CAP_DATE")
  rc=$?
  say "  $meta"
  if [ $rc -ne 0 ]; then echo "$slug $meta" >> "$WORK/skipped.txt"; return 3; fi
  say "clone $slug"
  rm -rf "$dir"
  git clone -q "https://github.com/$slug" "$dir" >> "$LOG" 2>&1 \
    || { say "CLONE FAILED $slug"; echo "$slug FILTER clone failed" >> "$WORK/skipped.txt"; return 3; }
  sha=$(git -C "$dir" rev-list -1 --first-parent --before="$CAP" HEAD)
  [ -n "$sha" ] || { say "NO COMMIT before the cap in $slug"; echo "$slug FILTER no commit before the cap" >> "$WORK/skipped.txt"; rm -rf "$dir"; return 3; }
  git -C "$dir" checkout -q -B bench-head "$sha"
  count=$(git -C "$dir" rev-list --first-parent --count --since="$SINCE" --until="$CAP" "$sha")
  size=$(du -sm "$dir" | cut -f1)
  echo "$slug $sha $count ${size}MB" >> "$WORK/pins.txt"
  say "pinned $slug $sha first-parent-commits-in-2-years=$count size=${size}MB"
  if [ "$count" -lt "$MIN_COMMITS" ]; then
    say "FILTER 4 failed: $count < $MIN_COMMITS first-parent commits"
    echo "$slug FILTER 4 first-parent commits $count" >> "$WORK/skipped.txt"; rm -rf "$dir"; return 3
  fi
  say "run $slug"
  harness "$lang" "$dir" "$WORK/results/$name.json" > "$WORK/results/$name.txt" 2>&1
  rc=$?
  say "done $slug rc=$rc"
  if [ $rc -eq 0 ] && [ -s "$WORK/results/$name.rows.jsonl" ]; then touch "$WORK/results/$name.done"; fi
  rm -rf "$dir"
  return $rc
}

if [ "${1:-}" = "--preflight" ]; then preflight; exit $?; fi
mkdir "$WORK/.lock" 2> /dev/null || { echo "another run holds $WORK/.lock"; exit 1; }
trap 'rmdir "$WORK/.lock"' EXIT
preflight || exit 1

if [ "${1:-}" = "--reserve" ]; then
  pick=$($PYTHON "$TOOLS" next-reserve "${2:?language: py ts js go}" --repos "$REPOS" --work "$WORK")
  [ -n "$pick" ] || { say "no reserve of $2 may be used now (no unreplaced filter failure, or none left)"; exit 1; }
  say "reserve for $2: $pick"
  run_one "$pick"; exit $?
fi

if [ $# -gt 0 ]; then
  list=("$@")
else
  list=()
  while IFS= read -r slug; do list+=("$slug"); done < <(awk '$3 == "drawn" {print $2}' "$REPOS")
fi
for slug in ${list[@]+"${list[@]}"}; do run_one "$slug"; done
say "ALL DONE"
