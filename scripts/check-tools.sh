#!/usr/bin/env bash
# Phase-0 toolchain checks. Usage: scripts/check-tools.sh [uvm|sby|orfs|all]  (logs under build/)
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$MXROOT"
what="${1:-all}"
J="$(nproc)"

check_uvm() {
  local O=build/uvm-example E=.tools/uvm-example
  mkdir -p "$O"
  verilator -Wno-fatal --binary -j "$J" --Mdir "$O/obj_dir" --top-module tbench_top \
    +incdir+"$UVM_HOME" +define+UVM_NO_DPI +incdir+"$E" \
    "$UVM_HOME/uvm_pkg.sv" "$E/sig_pkg.sv" "$E/tb.sv" > "$O/build.log" 2>&1
  "$O/obj_dir/Vtbench_top" +UVM_TESTNAME=sig_model_test > "$O/run.log" 2>&1
  grep -E 'UVM_(ERROR|FATAL) *: *[0-9]+' "$O/run.log"
  grep -qE 'UVM_ERROR *: *0' "$O/run.log" && grep -qE 'UVM_FATAL *: *0' "$O/run.log"
  echo "uvm example: PASS"
}

check_sby() {
  sby --help > /dev/null
  yosys -m slang -p 'help read_slang' > /dev/null
  echo "sby + slang: OK"
}

check_orfs() {
  local O="$MXROOT/build/orfs-gcd"
  mkdir -p "$O"
  docker run --rm -u "$(id -u):$(id -g)" -v "$O:/out" openroad/orfs:latest bash -c '
    set -e; cd /OpenROAD-flow-scripts/flow
    make DESIGN_CONFIG=./designs/asap7/gcd/config.mk WORK_HOME=/out/work > /out/flow.log 2>&1
    ls /out/work/results/asap7/gcd/base/6_final.gds' > "$O/check.log" 2>&1
  tail -1 "$O/check.log"
  echo "orfs asap7 gcd: PASS"
}

case "$what" in
  uvm) check_uvm ;; sby) check_sby ;; orfs) check_orfs ;;
  all) verilator --version; check_sby; check_uvm; check_orfs ;;
esac
