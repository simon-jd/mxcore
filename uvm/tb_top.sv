`timescale 1ns/1ps
module tb_top;
  import uvm_pkg::*;
  import mx_tests_pkg::*;
`ifndef ARCH
  `define ARCH 1
`endif
  logic clk = 1'b0;
  always #5 clk = ~clk;  // 100 MHz

  mx_dot_if vif (clk);

  mx_dot #(.ARCH(`ARCH)) dut (
    .clk(clk), .rst_n(vif.rst_n),
    .in_valid(vif.in_valid), .in_ready(vif.in_ready),
    .a_elems(vif.a_elems), .a_scale(vif.a_scale), .b_elems(vif.b_elems), .b_scale(vif.b_scale),
    .out_valid(vif.out_valid), .out_ready(vif.out_ready), .out_fp32(vif.out_fp32)
  );

  initial begin
    vif.rst_n = 1'b0;
    vif.in_valid = 1'b0;
    vif.out_ready = 1'b1;
    uvm_config_db#(virtual mx_dot_if)::set(null, "uvm_test_top", "vif", vif);
    run_test();
  end
endmodule
