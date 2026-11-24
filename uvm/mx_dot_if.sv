// Pin interface for mx_dot. TB timing convention (race-free under Verilator):
//   drivers change signals 1 ns after the rising edge; monitors sample on the falling edge, which sees exactly the
//   values present at the next rising edge (handshakes complete on that edge).
interface mx_dot_if (input logic clk);
  logic         rst_n;
  logic         in_valid;
  logic         in_ready;
  logic [127:0] a_elems;
  logic [7:0]   a_scale;
  logic [127:0] b_elems;
  logic [7:0]   b_scale;
  logic         out_valid;
  logic         out_ready;
  logic [31:0]  out_fp32;
endinterface
