#!/usr/bin/env bash
# Toolchain checks. Usage: scripts/check-tools.sh [versions|uvm|sby|orfs|all]  (logs under build/)
#   versions  the installed OSS CAD Suite release (its VERSION file) and what `verilator --version` and `yosys -V`
#             print equal the pins in scripts/env.sh; fails on a mismatch. Offline; also run first by uvm, sby, all.
#   uvm       builds and runs the Antmicro UVM example with the pinned Verilator and UVM
#   sby       sby and the yosys-slang plugin load
#   orfs      the ORFS asap7 gcd flow, RTL to GDS, in the pinned image (Docker)
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$MXROOT"
what="${1:-all}"
J="$(nproc)"

check_versions() {
  local bad=0 got
  got="$(cat .tools/oss-cad-suite/VERSION 2>/dev/null || echo "none (no .tools/oss-cad-suite/VERSION)")"
  if [ "$got" != "${OCS_DATE//-/}" ]; then
    echo "OSS CAD Suite: installed $got, pinned ${OCS_DATE//-/}"; bad=1
  fi
  got="$(verilator --version 2>&1 || true)"
  if [ "$got" != "$VERILATOR_VERSION" ]; then
    echo "verilator --version: got '$got', pinned '$VERILATOR_VERSION'"; bad=1
  fi
  got="$(yosys -V 2>&1 || true)"
  if [ "$got" != "$YOSYS_VERSION" ]; then
    echo "yosys -V: got '$got', pinned '$YOSYS_VERSION'"; bad=1
  fi
  if [ "$bad" != 0 ]; then
    echo "versions: MISMATCH with the pins in scripts/env.sh (scripts/setup-tools.sh installs them)" >&2
    return 1
  fi
  echo "versions: OK (OSS CAD Suite $OCS_DATE; $VERILATOR_VERSION; $YOSYS_VERSION)"
}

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
  docker run --rm -u "$(id -u):$(id -g)" -v "$O:/out" "$ORFS_IMAGE" bash -c '
    set -e; cd /OpenROAD-flow-scripts/flow
    make DESIGN_CONFIG=./designs/asap7/gcd/config.mk WORK_HOME=/out/work > /out/flow.log 2>&1
    ls /out/work/results/asap7/gcd/base/6_final.gds' > "$O/check.log" 2>&1
  tail -1 "$O/check.log"
  echo "orfs asap7 gcd: PASS"
}

case "$what" in
  versions) check_versions ;;
  uvm) check_versions; check_uvm ;;
  sby) check_versions; check_sby ;;
  orfs) check_orfs ;;
  all) check_versions; check_sby; check_uvm; check_orfs ;;
  *) echo "usage: scripts/check-tools.sh [versions|uvm|sby|orfs|all]" >&2; exit 2 ;;
esac
