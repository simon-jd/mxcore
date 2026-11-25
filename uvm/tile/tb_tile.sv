`timescale 1ns/1ps
// UVM bench top for mx_tile_axi (FMT from +define+FMT).
module tb_tile;
  import uvm_pkg::*;
  import mx_tile_tests_pkg::*;
  localparam int FMT = `FMT;
  localparam int BW  = ((FMT == 0) ? 128 : 256) + 8;

  logic clk = 1'b0;
  always #5 clk = ~clk;  // 100 MHz

  axis_if a_if (clk);
  axis_if b_if (clk);
  axis_if c_if (clk);
  axil_if l_if (clk);

  assign c_if.tdata[1055:32] = '0;

  mx_tile_axi #(.FMT(FMT)) dut (
    .aclk(clk), .aresetn(l_if.aresetn),
    .s_axis_a_tvalid(a_if.tvalid), .s_axis_a_tready(a_if.tready), .s_axis_a_tdata(a_if.tdata[4*BW-1:0]),
    .s_axis_a_tlast(a_if.tlast),
    .s_axis_b_tvalid(b_if.tvalid), .s_axis_b_tready(b_if.tready), .s_axis_b_tdata(b_if.tdata[4*BW-1:0]),
    .s_axis_b_tlast(b_if.tlast),
    .m_axis_c_tvalid(c_if.tvalid), .m_axis_c_tready(c_if.tready), .m_axis_c_tdata(c_if.tdata[31:0]),
    .m_axis_c_tlast(c_if.tlast),
    .s_axil_awvalid(l_if.awvalid), .s_axil_awready(l_if.awready), .s_axil_awaddr(l_if.awaddr),
    .s_axil_awprot(3'b000),
    .s_axil_wvalid(l_if.wvalid), .s_axil_wready(l_if.wready), .s_axil_wdata(l_if.wdata), .s_axil_wstrb(l_if.wstrb),
    .s_axil_bvalid(l_if.bvalid), .s_axil_bready(l_if.bready), .s_axil_bresp(l_if.bresp),
    .s_axil_arvalid(l_if.arvalid), .s_axil_arready(l_if.arready), .s_axil_araddr(l_if.araddr),
    .s_axil_arprot(3'b000),
    .s_axil_rvalid(l_if.rvalid), .s_axil_rready(l_if.rready), .s_axil_rdata(l_if.rdata), .s_axil_rresp(l_if.rresp)
  );

  initial begin
    l_if.aresetn = 1'b0;
    uvm_config_db#(virtual axis_if)::set(null, "uvm_test_top.env.a_ag", "vif", a_if);
    uvm_config_db#(virtual axis_if)::set(null, "uvm_test_top.env.b_ag", "vif", b_if);
    uvm_config_db#(virtual axis_if)::set(null, "uvm_test_top.env.c_ag", "vif", c_if);
    uvm_config_db#(virtual axil_if)::set(null, "uvm_test_top.env.l_ag", "vif", l_if);
    run_test();
  end
endmodule
