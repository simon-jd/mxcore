#!/usr/bin/env bash
# Mutation run: for the unmodified design (baseline) and each mutants/*.patch whose header names this ARCH, extract
# HEAD (git archive, so uncommitted edits cannot leak in) to build/mut<suffix>/<name>/, apply the patch with
# `git apply` (no fuzz: a stale patch fails loudly), run the cocotb tests, the four UVM tests and the formal tasks
# for ARCH, and classify with tools/mut_classify.py (caught / missed / invalid; the baseline must be clean).
#   tools/mutation.sh [--noprops] [ARCH] [patch ...]
# Summary: build/mut_a<ARCH>[_noprops]/summary.md (first line: the commit); logs: build/mut_a<ARCH>/<name>/*.log
# --noprops: same without rtl/mx_dot_props.sv in the simulations (black-box checkers only).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NOPROPS=0
if [ "${1:-}" = "--noprops" ]; then NOPROPS=1; shift; fi
ARCH=${1:-1}
shift || true
PATCHES=("$@")
[ ${#PATCHES[@]} -eq 0 ] && PATCHES=("$ROOT"/mutants/*.patch)
UVM_TESTS=(directed_test random_test backpressure_test reset_inflight_test)
TASKS=("prove_a$ARCH" "bmc_a$ARCH")
OUT="$ROOT/build/mut_a$ARCH"; [ "$NOPROPS" = 1 ] && OUT="${OUT}_noprops"
mkdir -p "$OUT"
SUM="$OUT/summary.md"
HEAD_SHA=$(git -C "$ROOT" rev-parse --short=12 HEAD)
{ echo "commit $HEAD_SHA, ARCH=$ARCH, noprops=$NOPROPS"
  echo "| mutant | result | cocotb failures | UVM failures | formal failures |"
  echo "|---|---|---|---|---|"; } > "$SUM"
if ! git -C "$ROOT" diff --quiet HEAD -- rtl mutants tests uvm scripts tools formal Makefile; then
  echo "note: uncommitted changes are ignored; the run uses HEAD ($HEAD_SHA)"
fi

run_one() {  # name, patch-or-empty
  local name=$1 patch=$2 S="$OUT/$1"
  rm -rf "$S"; mkdir -p "$S"
  git -C "$ROOT" archive "$HEAD_SHA" | tar -x -C "$S"   # fixed at start: later commits do not leak in
  ln -s "$ROOT/.tools" "$S/.tools"
  ln -s "$ROOT/.venv" "$S/.venv"
  if [ -n "$patch" ] && ! (cd "$S" && git apply "$patch") > "$S/patch.log" 2>&1; then
    echo "| $name | PATCH FAILED | | | |" >> "$SUM"; echo "$name: PATCH FAILED"; return
  fi
  if [ "$NOPROPS" = 1 ]; then
    sed -i 's| \$(ROOT)/rtl/mx_dot_props.sv||' "$S/tests/cocotb/Makefile"
    sed -i 's| rtl/mx_dot_props.sv||' "$S/scripts/run-uvm.sh"
  fi
  ( cd "$S" && PATH="$ROOT/.venv/bin:$PATH" make -s -C tests/cocotb ARCH="$ARCH" ) > "$S/cocotb.log" 2>&1
  for t in "${UVM_TESTS[@]}"; do
    "$S/scripts/run-uvm.sh" "$t" "$ARCH" 1 > "$S/uvm_$t.log" 2>&1
  done
  "$S/scripts/formal.sh" "${TASKS[@]}" > "$S/formal.log" 2>&1
  local row
  row=$(python3 "$ROOT/tools/mut_classify.py" "$name" "$S" "$ARCH" "${UVM_TESTS[@]}" -- "${TASKS[@]}")
  echo "$row" >> "$SUM"
  echo "$row"
}

run_one baseline ""
for p in "${PATCHES[@]}"; do
  tag=$(head -1 "$p" | sed -nE 's/^Mutant [^ ]+ \[ARCH ([0-9,]+)\]:.*/\1/p')
  case ",$tag," in *",$ARCH,"*) run_one "$(basename "$p" .patch)" "$p" ;; *) echo "skip $(basename "$p") (ARCH $tag)" ;; esac
done
echo "summary: $SUM"
