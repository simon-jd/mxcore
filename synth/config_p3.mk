# ORFS design config for the phase-3 designs on ASAP7 (mx_dot8, mx_tile_axi). Used by scripts/synth.sh inside the
# pinned openroad/orfs image, with the repository mounted read-only at /mx. MX_TOP selects the top, MX_FMT its FMT
# parameter, MX_CLK_PORT the clock port and MX_CLK_PS the clock period (both read by constraint_p3.sdc).
# Properties (*_props.sv) are not synthesised.
export PLATFORM        = asap7
export DESIGN_NAME     = $(MX_TOP)
export DESIGN_NICKNAME = $(MX_TOP)_f$(MX_FMT)

export SYNTH_HDL_FRONTEND = slang
ifeq ($(MX_TOP),mx_dot8)
export VERILOG_FILES      = /mx/rtl/mx_dot8.sv
else
# mx_pe picks mx_dot (FMT 0) or mx_dot8 (FMT 1, 2); the other one is not elaborated.
export VERILOG_FILES      = /mx/rtl/mx_dot.sv /mx/rtl/mx_dot8.sv /mx/rtl/fp32_add.sv /mx/rtl/mx_pe.sv \
                            /mx/rtl/mx_tile.sv /mx/rtl/mx_csr.sv /mx/rtl/mx_tile_axi.sv
endif
export VERILOG_TOP_PARAMS = FMT $(MX_FMT)
export SDC_FILE           = /mx/synth/constraint_p3.sdc

export CORE_UTILIZATION  = 40
export CORE_ASPECT_RATIO = 1
export CORE_MARGIN       = 2
export PLACE_DENSITY     = 0.60
