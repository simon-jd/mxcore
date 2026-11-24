# ORFS design config for mx_dot on ASAP7. Used by scripts/synth.sh inside the pinned openroad/orfs image, with the
# repository mounted read-only at /mx. MX_ARCH selects the micro-architecture, MX_CLK_PS the clock period
# (read by constraint.sdc).
export PLATFORM        = asap7
export DESIGN_NAME     = mx_dot
export DESIGN_NICKNAME = mx_dot_arch$(MX_ARCH)

export SYNTH_HDL_FRONTEND = slang
export VERILOG_FILES      = /mx/rtl/mx_dot.sv
export VERILOG_TOP_PARAMS = ARCH $(MX_ARCH)
export SDC_FILE           = /mx/synth/constraint.sdc

export CORE_UTILIZATION  = 40
export CORE_ASPECT_RATIO = 1
export CORE_MARGIN       = 2
export PLACE_DENSITY     = 0.60
