#!/usr/bin/env bash
# Phase-2 mutation run for one ARCH. The unmodified design (baseline) and each HEAD mutant whose header names this
# ARCH are extracted with git archive into build/mut_a<ARCH>[_noprops]/<name>/ (a dirty worktree cannot leak in),
# the patch is applied with git apply (no fuzz), and tools/mut_classify.py from that archive classifies the result.
#   tools/mutation.sh [--noprops] [ARCH] [patch ...]
# With no patches, the ARCH-matching mutants/m*.patch files in HEAD are used. Named patches must be in HEAD.
# --noprops passes PROPS=0 to cocotb and UVM (black-box checkers). Formal always compiles the properties.
# UVM tests are the lines of uvm/tests.list at HEAD. Summary: build/mut_a<ARCH>[_noprops]/summary.md
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/tools/mut_lib.sh"
mut_init

NOPROPS=0
if [ "${1:-}" = "--noprops" ]; then NOPROPS=1; shift; fi
ARCH=${1:-1}
shift || true

OUT_DIR="$ROOT/build/mut_a$ARCH"
[ "$NOPROPS" = 1 ] && OUT_DIR="${OUT_DIR}_noprops"
mut_open_summary "$OUT_DIR" "commit $HEAD_SHA, ARCH=$ARCH, noprops=$NOPROPS"

list=$(mut_archive_lines uvm/tests.list) || { echo "cannot read uvm/tests.list at $HEAD_SHA" >&2; exit 1; }
mapfile -t UVM_TESTS <<< "$list"
[ ${#UVM_TESTS[@]} -gt 0 ] || { echo "uvm/tests.list at $HEAD_SHA is empty" >&2; exit 1; }
TASKS=(prove_a"$ARCH" bmc_a"$ARCH")

if [ $# -eq 0 ]; then
  mapfile -t PATCHES < <(mut_select_patches 'mutants/m*.patch' ARCH "$ARCH")
else
  PATCHES=()
  for arg in "$@"; do
    rel="mutants/$(basename "$arg")"
    git -C "$ROOT" cat-file -e "$HEAD_SHA:$rel" 2>/dev/null || {
      echo "patch $rel is not in HEAD ($HEAD_SHA)" >&2
      exit 1
    }
    PATCHES+=("$rel")
  done
fi

run_one() {  # name, repo-relative patch or empty
  local name=$1 rel=$2 t0=$SECONDS
  MUT_NAME=$name
  mut_extract "$name" || { echo "$name: extract failed" >&2; exit 1; }
  if [ -n "$rel" ] && ! mut_apply "$rel"; then
    mut_simple_row "$name" "PATCH FAILED"
    echo "$name $((SECONDS - t0))s" >&2
    return 0
  fi
  mut_cocotb "$S/cocotb.log" "ARCH=$ARCH"
  local t
  for t in "${UVM_TESTS[@]}"; do
    mut_uvm "$S/uvm_$t.log" bash "$S/scripts/run-uvm.sh" "$t" "$ARCH" 1
  done
  mut_run "$name" "$MUT_FORMAL_TIMEOUT" "$S/formal.log" bash "$S/scripts/formal.sh" "${TASKS[@]}"
  mut_classify_row "$name" "$SUM" python3 "$S/tools/mut_classify.py" \
    "$name" "$S" "$ARCH" "${UVM_TESTS[@]}" -- "${TASKS[@]}"
  echo "$name $((SECONDS - t0))s" >&2
}

run_one baseline ""
for rel in "${PATCHES[@]}"; do
  run_one "$(basename "$rel" .patch)" "$rel"
done
echo "summary: $SUM"
echo "elapsed_s=$SECONDS"
