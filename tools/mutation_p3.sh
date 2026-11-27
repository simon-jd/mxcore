#!/usr/bin/env bash
# Phase-3 mutation run for one FMT. The unmodified design (baseline) and each HEAD mutant whose header names this
# FMT are extracted with git archive into build/mut_p3_f<FMT>/<name>/, the patch is applied with git apply, and
# tools/mut_classify_p3.py from that archive classifies the result.
# Which checkers run depends on the file the patch touches (the baseline runs all of them):
#   rtl/mx_dot8.sv              cocotb dot8_f<FMT> (FMT 1, 2), tile, axi; UVM tile; formal mx_dot8 + tile tasks
#   rtl/fp32_add.sv             cocotb fp32_add, tile, axi;              UVM tile; formal tile_bmc_f0 (FMT 0)
#   rtl/mx_pe.sv, mx_tile.sv    cocotb tile, axi;                        UVM tile; formal tile tasks
#   rtl/mx_tile_axi.sv, mx_csr  cocotb axi;                              UVM tile; formal tile tasks
# Formal tile tasks: tile_prove_f<FMT> (FMT 0, 1) and tile_bmc_f0 (FMT 0). FMT 2 has no tile formal task, so the
# formal cell is n/a: no task applies. n/a is not "the file was replaced in the formal model".
#   tools/mutation_p3.sh FMT [patch ...]
# UVM tests are the lines of uvm/tile/tests.list at HEAD. Summary: build/mut_p3_f<FMT>/summary.md
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/tools/mut_lib.sh"
mut_init

FMT=${1:?FMT 0, 1 or 2}
shift

mut_open_summary "$ROOT/build/mut_p3_f$FMT" "commit $HEAD_SHA, FMT=$FMT"

list=$(mut_archive_lines uvm/tile/tests.list) || {
  echo "cannot read uvm/tile/tests.list at $HEAD_SHA" >&2
  exit 1
}
mapfile -t UVM_TESTS <<< "$list"
[ ${#UVM_TESTS[@]} -gt 0 ] || { echo "uvm/tile/tests.list at $HEAD_SHA is empty" >&2; exit 1; }

if [ $# -eq 0 ]; then
  mapfile -t PATCHES < <(mut_select_patches 'mutants/p3_*.patch' FMT "$FMT")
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

tile_tasks() {
  case $FMT in
    0) echo tile_prove_f0 tile_bmc_f0 ;;
    1) echo tile_prove_f1 ;;
    *) ;;
  esac
}

run_one() {  # name, repo-relative patch or empty
  local name=$1 rel=$2 file=all t0=$SECONDS
  local -a coc=() tasks=() t=()
  MUT_NAME=$name
  if [ -n "$rel" ]; then
    file=$(mut_patched_rtl "$rel")
  fi
  case $file in
    all)
      coc=(tile axi fp32_add)
      [ "$FMT" != 0 ] && coc+=(dot8)
      [ "$FMT" != 0 ] && tasks+=("prove_f$FMT" "bmc_f$FMT")
      read -ra t <<< "$(tile_tasks)" || true
      tasks+=("${t[@]}")
      ;;
    mx_dot8)
      coc=(dot8 tile axi)
      tasks=("prove_f$FMT" "bmc_f$FMT")
      read -ra t <<< "$(tile_tasks)" || true
      tasks+=("${t[@]}")
      ;;
    fp32_add)
      coc=(fp32_add tile axi)
      [ "$FMT" = 0 ] && tasks=(tile_bmc_f0)
      ;;
    mx_pe | mx_tile)
      coc=(tile axi)
      read -ra tasks <<< "$(tile_tasks)" || true
      ;;
    *)
      coc=(axi)
      read -ra tasks <<< "$(tile_tasks)" || true
      ;;
  esac
  mut_extract "$name" || { echo "$name: extract failed" >&2; exit 1; }
  if [ -n "$rel" ] && ! mut_apply "$rel"; then
    mut_simple_row "$name" "PATCH FAILED"
    echo "$name $((SECONDS - t0))s" >&2
    return 0
  fi
  local -a dirs=()
  local c top dir
  for c in "${coc[@]}"; do
    case $c in
      dot8) top=mx_dot8; dir=dot8_f$FMT ;;
      tile) top=mx_tile; dir=tile_f$FMT ;;
      axi) top=mx_tile_axi; dir=axi_f$FMT ;;
      fp32_add) top=fp32_add; dir=fp32_add ;;
    esac
    dirs+=("$dir")
    mut_cocotb "$S/cocotb_$dir.log" "TOP=$top" "FMT=$FMT"
  done
  local u
  for u in "${UVM_TESTS[@]}"; do
    mut_uvm "$S/uvm_$u.log" bash "$S/scripts/run-uvm-tile.sh" "$u" "$FMT" 1
  done
  if [ ${#tasks[@]} -gt 0 ]; then
    mut_run "$name" "$MUT_FORMAL_TIMEOUT" "$S/formal.log" bash "$S/scripts/formal.sh" "${tasks[@]}"
  fi
  mut_classify_row "$name" "$SUM" python3 "$S/tools/mut_classify_p3.py" \
    "$name" "$S" --cocotb "${dirs[@]}" --uvm "${UVM_TESTS[@]}" --formal "${tasks[@]}"
  echo "$name $((SECONDS - t0))s" >&2
}

run_one baseline ""
for rel in "${PATCHES[@]}"; do
  run_one "$(basename "$rel" .patch)" "$rel"
done
echo "summary: $SUM"
echo "elapsed_s=$SECONDS"
