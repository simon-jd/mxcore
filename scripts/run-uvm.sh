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
TOP=tb_top
MARKER="MXDOT TEST PASSED"
DEFINE="+define+ARCH=$ARCH"
TAG="ARCH=$ARCH"
SHOW='MXDOT TEST|\[SB\] accepted|\[COV\]|UVM_ERROR :|UVM_FATAL :'
INC=(+incdir+uvm)
# tools/mutation.sh strips the token " rtl/mx_dot_props.sv" for the noprops run. Keep it in this list.
SRCS=(uvm/mx_dot_if.sv rtl/mx_dot.sv rtl/mx_dot_props.sv uvm/mx_pkg.sv uvm/mx_tests_pkg.sv uvm/tb_top.sv)
DEPS=(uvm/tests/*.sv)
# shellcheck disable=SC1091
source "$(dirname "$0")/uvm-lib.sh"
