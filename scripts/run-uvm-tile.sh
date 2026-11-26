#!/usr/bin/env bash
# Build (once per FMT) and run one mx_tile_axi UVM test on Verilator.
#   scripts/run-uvm-tile.sh TEST FMT [SEED] [extra plusargs...]
# Logs: build/uvm/tile_fN/build.log, build/uvm/tile_fN/TEST_sSEED.log; coverage: build/uvm/tile_fN/TEST_sSEED.dat
set -uo pipefail
source "$(dirname "$0")/env.sh"
TEST=${1:?test name}
FMT=${2:-1}
SEED=${3:-1}
shift $(( $# < 3 ? $# : 3 ))
OUT="$MXROOT/build/uvm/tile_f$FMT"
mkdir -p "$OUT"
cd "$MXROOT"
RTL=(rtl/mx_dot.sv rtl/mx_dot_props.sv rtl/mx_dot8.sv rtl/mx_dot8_props.sv rtl/fp32_add.sv rtl/mx_pe.sv rtl/mx_pe_props.sv rtl/mx_tile.sv
     rtl/mx_csr.sv rtl/mx_tile_axi.sv rtl/mx_tile_axi_props.sv)
TB=(uvm/tile/p3cov_pkg.sv uvm/tile/p3cov_bind.sv uvm/tile/axis_if.sv uvm/tile/axil_if.sv uvm/tile/axis_pkg.sv uvm/tile/axil_pkg.sv uvm/tile/mx_tile_pkg.sv
    uvm/tile/mx_tile_tests_pkg.sv uvm/tile/tb_tile.sv)
STAMP="$OUT/obj_dir/Vtb_tile"
need_build=0
[ -x "$STAMP" ] || need_build=1
for f in "${RTL[@]}" "${TB[@]}" uvm/tile/mx_tile_regs.sv uvm/tile/tests/*.sv; do [ "$f" -nt "$STAMP" ] && need_build=1; done
if [ "$need_build" = 1 ]; then
  echo "building FMT=$FMT (log $OUT/build.log)"
  verilator --binary -j "$(nproc)" --timing --coverage --assert --timescale 1ns/1ps -Wno-fatal -Wno-lint -Wno-style \
    --Mdir "$OUT/obj_dir" --top-module tb_tile -o Vtb_tile \
    +incdir+"$UVM_HOME" +incdir+uvm/tile +define+UVM_NO_DPI +define+FMT="$FMT" \
    "$UVM_HOME/uvm_pkg.sv" "${RTL[@]}" "${TB[@]}" > "$OUT/build.log" 2>&1
  rc=$?
  if [ $rc -ne 0 ]; then echo "BUILD FAILED rc=$rc"; grep -E '%Error' "$OUT/build.log" | head -20; exit $rc; fi
fi
LOG="$OUT/${TEST}_s$SEED.log"
"$STAMP" +UVM_TESTNAME="$TEST" +verilator+seed+"$SEED" +verilator+coverage+file+"$OUT/${TEST}_s$SEED.dat" "$@" > "$LOG" 2>&1
rc=$?
grep -E 'MXTILE TEST|\[SB\]|\[COV\]|UVM_ERROR :|UVM_FATAL :' "$LOG" | sed 's/^/  /'
grep -m 12 -E '^UVM_(ERROR|FATAL) [^:]' "$LOG" | sed 's/^/  /'
if [ $rc -ne 0 ] || ! grep -q 'MXTILE TEST PASSED' "$LOG" || ! grep -qE 'UVM_ERROR :\s+0' "$LOG" || ! grep -qE 'UVM_FATAL :\s+0' "$LOG"; then
  echo "FAIL $TEST FMT=$FMT seed=$SEED (rc=$rc, log $LOG)"; exit 1
fi
echo "PASS $TEST FMT=$FMT seed=$SEED"
