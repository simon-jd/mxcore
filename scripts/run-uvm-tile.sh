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
TOP=tb_tile
MARKER="MXTILE TEST PASSED"
DEFINE="+define+FMT=$FMT"
TAG="FMT=$FMT"
SHOW='MXTILE TEST|\[SB\]|\[COV\]|UVM_ERROR :|UVM_FATAL :'
INC=(+incdir+uvm/tile)
SRCS=(rtl/mx_dot.sv rtl/mx_dot_props.sv rtl/mx_dot8.sv rtl/mx_dot8_props.sv rtl/fp32_add.sv rtl/mx_pe.sv
      rtl/mx_pe_props.sv rtl/mx_tile.sv rtl/mx_csr.sv rtl/mx_tile_axi.sv rtl/mx_tile_axi_props.sv
      uvm/tile/p3cov_pkg.sv uvm/tile/p3cov_bind.sv uvm/tile/axis_if.sv uvm/tile/axil_if.sv
      uvm/tile/axis_pkg.sv uvm/tile/axil_pkg.sv uvm/tile/mx_tile_pkg.sv uvm/tile/mx_tile_tests_pkg.sv
      uvm/tile/tb_tile.sv)
DEPS=(uvm/tile/mx_tile_regs.sv uvm/tile/tests/*.sv)
# shellcheck disable=SC1091
source "$(dirname "$0")/uvm-lib.sh"
