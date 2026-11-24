# mx_dot timing constraints (ASAP7 units: ps). Clock period from MX_CLK_PS (default 1000 ps = 1.0 GHz).
# Inputs and outputs get 20% of the period as external delay, like the ORFS ASAP7 examples.
current_design mx_dot

set clk_period 1000
if {[info exists ::env(MX_CLK_PS)]} { set clk_period $::env(MX_CLK_PS) }
set clk_io_pct 0.2

create_clock -name core_clock -period $clk_period [get_ports clk]
set non_clock_inputs [all_inputs -no_clocks]
set_input_delay  [expr {$clk_period * $clk_io_pct}] -clock core_clock $non_clock_inputs
set_output_delay [expr {$clk_period * $clk_io_pct}] -clock core_clock [all_outputs]
