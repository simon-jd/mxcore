#!/usr/bin/env bash
# Build (once per ARCH) and run one UVM test on Verilator.
#   scripts/run-uvm.sh TEST ARCH [SEED] [extra plusargs...]
# Logs: build/uvm/archN/build.log, build/uvm/archN/TEST_sSEED.log; coverage: build/uvm/archN/TEST_sSEED.dat
set -uo pipefail
source "$(dirname "$0")/env.sh"
TEST=${1:?test name}
ARCH=${2:-1}
SEED=${3:-1}
shift $(( $# < 3 ? $# : 3 ))
OUT="$MXROOT/build/uvm/arch$ARCH"
mkdir -p "$OUT"
cd "$MXROOT"
SRCS=(uvm/mx_dot_if.sv rtl/mx_dot.sv rtl/mx_dot_props.sv uvm/mx_pkg.sv uvm/mx_tests_pkg.sv uvm/tb_top.sv)
STAMP="$OUT/obj_dir/Vtb_top"
need_build=0
[ -x "$STAMP" ] || need_build=1
for f in "${SRCS[@]}" uvm/tests/*.sv; do [ "$f" -nt "$STAMP" ] && need_build=1; done
if [ "$need_build" = 1 ]; then
  echo "building ARCH=$ARCH (log $OUT/build.log)"
  verilator --binary -j "$(nproc)" --timing --coverage --assert --timescale 1ns/1ps -Wno-fatal -Wno-lint -Wno-style \
    --Mdir "$OUT/obj_dir" --top-module tb_top -o Vtb_top \
    +incdir+"$UVM_HOME" +incdir+uvm +define+UVM_NO_DPI +define+ARCH="$ARCH" \
    "$UVM_HOME/uvm_pkg.sv" "${SRCS[@]}" > "$OUT/build.log" 2>&1
  rc=$?
  if [ $rc -ne 0 ]; then echo "BUILD FAILED rc=$rc"; grep -E '%Error' "$OUT/build.log" | head -20; exit $rc; fi
fi
LOG="$OUT/${TEST}_s$SEED.log"
"$STAMP" +UVM_TESTNAME="$TEST" +verilator+seed+"$SEED" +verilator+coverage+file+"$OUT/${TEST}_s$SEED.dat" "$@" > "$LOG" 2>&1
rc=$?
grep -E 'MXDOT TEST|\[SB\] accepted|\[COV\]|UVM_ERROR :|UVM_FATAL :' "$LOG" | sed 's/^/  /'
grep -m 12 -E '^UVM_(ERROR|FATAL) [^:]' "$LOG" | sed 's/^/  /'
if [ $rc -ne 0 ] || ! grep -q 'MXDOT TEST PASSED' "$LOG" || ! grep -qE 'UVM_ERROR :\s+0' "$LOG" || ! grep -qE 'UVM_FATAL :\s+0' "$LOG"; then
  echo "FAIL $TEST ARCH=$ARCH seed=$SEED (rc=$rc, log $LOG)"; exit 1
fi
echo "PASS $TEST ARCH=$ARCH seed=$SEED"
