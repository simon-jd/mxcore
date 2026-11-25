#!/usr/bin/env bash
# Phase-3 mutation run for one FMT: the unmodified design (baseline) and each mutants/p3_*.patch whose header names
# this FMT. As in tools/mutation.sh, HEAD is extracted with git archive into build/mut_p3_f<FMT>/<name>/ (uncommitted
# edits cannot leak in), the patch is applied with `git apply` (no fuzz), and tools/mut_classify_p3.py classifies the
# result (caught / missed / invalid; the baseline must be clean).
# Target-aware: the checkers run for a mutant depend on the file it patches (the baseline runs all of them):
#   rtl/mx_dot8.sv              cocotb dot8_f<FMT> (FMT 1, 2), tile, axi; UVM tile; formal mx_dot8 + tile tasks
#   rtl/fp32_add.sv             cocotb fp32_add, tile, axi;              UVM tile; formal tile_bmc_f0 (FMT 0)
#   rtl/mx_pe.sv, mx_tile.sv    cocotb tile, axi;                        UVM tile; formal tile tasks
#   rtl/mx_tile_axi.sv, mx_csr  cocotb axi;                              UVM tile; formal tile tasks
# Formal tile tasks for FMT: tile_prove_f<FMT> (FMT 0, 1; stubbed PEs) and tile_bmc_f0 (FMT 0; real PEs). For FMT 2
# the tile has no formal task (the stubbed proof does not depend on FMT beyond the bus width; see formal_p3.md).
#   tools/mutation_p3.sh FMT [patch ...]
# Summary: build/mut_p3_f<FMT>/summary.md (first line: the commit); logs: build/mut_p3_f<FMT>/<name>/*.log
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FMT=${1:?FMT 0, 1 or 2}
shift
PATCHES=("$@")
[ ${#PATCHES[@]} -eq 0 ] && PATCHES=("$ROOT"/mutants/p3_*.patch)
UVM_TESTS=(csr_hw_reset_test csr_access_test tile_directed_test tile_random_test tile_backpressure_test
           tile_reset_test tile_err_test tile_corner_test)
OUT="$ROOT/build/mut_p3_f$FMT"
mkdir -p "$OUT"
SUM="$OUT/summary.md"
HEAD_SHA=$(git -C "$ROOT" rev-parse --short=12 HEAD)
{ echo "commit $HEAD_SHA, FMT=$FMT"
  echo "| mutant | result | cocotb failures | UVM failures | formal failures |"
  echo "|---|---|---|---|---|"; } > "$SUM"
if ! git -C "$ROOT" diff --quiet HEAD -- rtl mutants tests uvm scripts tools formal vectors Makefile; then
  echo "note: uncommitted changes are ignored; the run uses HEAD ($HEAD_SHA)"
fi

tile_tasks() {
  case $FMT in 0) echo tile_prove_f0 tile_bmc_f0 ;; 1) echo tile_prove_f1 ;; *) ;; esac
}

run_one() {  # name, patch-or-empty
  local name=$1 patch=$2 S="$OUT/$1" file=all
  local -a coc=() tasks=()
  rm -rf "$S"; mkdir -p "$S"
  git -C "$ROOT" archive "$HEAD_SHA" | tar -x -C "$S"
  ln -s "$ROOT/.tools" "$S/.tools"
  ln -s "$ROOT/.venv" "$S/.venv"
  if [ -n "$patch" ]; then
    if ! (cd "$S" && git apply "$patch") > "$S/patch.log" 2>&1; then
      echo "| $name | PATCH FAILED | | | |" >> "$SUM"; echo "$name: PATCH FAILED"; return
    fi
    file=$(sed -nE 's|^\+\+\+ b/rtl/([a-z0-9_]+)\.sv$|\1|p' "$patch" | head -1)
  fi
  case $file in
    all)      coc=(tile axi fp32_add); [ "$FMT" != 0 ] && coc+=(dot8)
              [ "$FMT" != 0 ] && tasks+=("prove_f$FMT" "bmc_f$FMT")
              read -ra t <<< "$(tile_tasks)"; tasks+=("${t[@]}") ;;
    mx_dot8)  coc=(dot8 tile axi); tasks=("prove_f$FMT" "bmc_f$FMT")
              read -ra t <<< "$(tile_tasks)"; tasks+=("${t[@]}") ;;
    fp32_add) coc=(fp32_add tile axi); [ "$FMT" = 0 ] && tasks=(tile_bmc_f0) ;;
    mx_pe|mx_tile) coc=(tile axi); read -ra tasks <<< "$(tile_tasks)" ;;
    *)        coc=(axi); read -ra tasks <<< "$(tile_tasks)" ;;
  esac
  local -a dirs=()
  for c in "${coc[@]}"; do
    local top dir
    case $c in
      dot8) top=mx_dot8; dir=dot8_f$FMT ;; tile) top=mx_tile; dir=tile_f$FMT ;;
      axi) top=mx_tile_axi; dir=axi_f$FMT ;; fp32_add) top=fp32_add; dir=fp32_add ;;
    esac
    dirs+=("$dir")
    ( cd "$S" && PATH="$ROOT/.venv/bin:$PATH" make -s -C tests/cocotb TOP="$top" FMT="$FMT" ) > "$S/cocotb_$dir.log" 2>&1
  done
  for t in "${UVM_TESTS[@]}"; do
    bash "$S/scripts/run-uvm-tile.sh" "$t" "$FMT" 1 > "$S/uvm_$t.log" 2>&1
  done
  [ ${#tasks[@]} -gt 0 ] && bash "$S/scripts/formal.sh" "${tasks[@]}" > "$S/formal.log" 2>&1
  local row
  row=$(python3 "$ROOT/tools/mut_classify_p3.py" "$name" "$S" --cocotb "${dirs[@]}" --uvm "${UVM_TESTS[@]}" \
        --formal "${tasks[@]}")
  echo "$row" >> "$SUM"
  echo "$row"
}

run_one baseline ""
for p in "${PATCHES[@]}"; do
  tag=$(head -1 "$p" | sed -nE 's/^Mutant [^ ]+ \[FMT ([0-9,]+)\]:.*/\1/p')
  case ",$tag," in *",$FMT,"*) run_one "$(basename "$p" .patch)" "$p" ;; *) echo "skip $(basename "$p") (FMT $tag)" ;; esac
done
echo "summary: $SUM"
