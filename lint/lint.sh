#!/usr/bin/env bash
# Lint every ARCH and FMT configuration: verilator --lint-only -Wall over the RTL and its props.
# --lint-only -Wall already exits non-zero on a warning. -Werror-WIDTH* and -Werror-PIN* make a WIDTH or
# PIN warning a failure even if some later waiver were added for it. Waivers live in lint/waive.vlt,
# one comment each. WIDTH and PIN are not waived.
set -uo pipefail
source "$(dirname "$0")/../scripts/env.sh"
cd "$MXROOT"
mkdir -p build/lint

fail=0
run() {
  local name="$1"
  shift
  local log="build/lint/${name}.log"
  if verilator --lint-only -Wall \
      -Werror-WIDTH -Werror-WIDTHTRUNC -Werror-WIDTHEXPAND \
      -Werror-PINMISSING -Werror-PINCONNECTEMPTY -Werror-PINNOCONNECT \
      lint/waive.vlt \
      "$@" > "$log" 2>&1; then
    echo "$name: PASS"
  else
    echo "$name: FAIL"
    cat "$log"
    fail=1
  fi
}

# mx_dot is elaborated on its own so ARCH=0 is linted. The tile instantiates only ARCH=1.
run arch0 --top-module mx_dot -GARCH=0 rtl/mx_dot.sv rtl/mx_dot_props.sv
run arch1 --top-module mx_dot -GARCH=1 rtl/mx_dot.sv rtl/mx_dot_props.sv

# FMT 0 uses mx_dot. FMT 1 and 2 use mx_dot8. mx_pe_props is bound from its own file.
run fmt0 --top-module mx_tile_axi -GFMT=0 \
  rtl/mx_dot.sv rtl/mx_dot_props.sv rtl/fp32_add.sv rtl/mx_pe.sv rtl/mx_pe_props.sv \
  rtl/mx_tile.sv rtl/mx_csr.sv rtl/mx_tile_axi.sv rtl/mx_tile_axi_props.sv \
  uvm/tile/p3cov_pkg.sv uvm/tile/p3cov_bind.sv
run fmt1 --top-module mx_tile_axi -GFMT=1 \
  rtl/mx_dot8.sv rtl/mx_dot8_props.sv rtl/fp32_add.sv rtl/mx_pe.sv rtl/mx_pe_props.sv \
  rtl/mx_tile.sv rtl/mx_csr.sv rtl/mx_tile_axi.sv rtl/mx_tile_axi_props.sv \
  uvm/tile/p3cov_pkg.sv uvm/tile/p3cov_bind.sv
run fmt2 --top-module mx_tile_axi -GFMT=2 \
  rtl/mx_dot8.sv rtl/mx_dot8_props.sv rtl/fp32_add.sv rtl/mx_pe.sv rtl/mx_pe_props.sv \
  rtl/mx_tile.sv rtl/mx_csr.sv rtl/mx_tile_axi.sv rtl/mx_tile_axi_props.sv \
  uvm/tile/p3cov_pkg.sv uvm/tile/p3cov_bind.sv

exit "$fail"
