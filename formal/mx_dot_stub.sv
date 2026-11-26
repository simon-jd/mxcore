// Formal-only stand-in for mx_dot / mx_dot8 inside mx_pe (define MX_FORMAL_STUB_PE, formal/mx_tile.sby).
// Same ports and the same control as the real unit: skid register, stage 1, output register, registered in_ready,
// latency 2, at most 3 transactions held (mx_dot ARCH=1); with S0 = 1 one more stage in front of stage 1, latency 3,
// at most 4 held (mx_dot8). But the result is a 32-bit tag of the inputs instead of the block dot product, so 16
// PEs fit in k-induction. The real dot units' handshake is proved separately (formal/mx_dot.sby, mx_dot8.sby).
module mx_dot_stub #(parameter int EW = 128, parameter bit S0 = 0) (
  input  logic          clk,
  input  logic          rst_n,
  input  logic          in_valid,
  output logic          in_ready,
  input  logic [EW-1:0] a_elems,
  input  logic [7:0]    a_scale,
  input  logic [EW-1:0] b_elems,
  input  logic [7:0]    b_scale,
  output logic          out_valid,
  input  logic          out_ready,
  output logic [31:0]   out_fp32
);
  logic        s0_v, s1_v, o_v, rdy_q, skid_v;
  logic [31:0] s0_d, s1_d, o_d, skid_d;
  wire  [31:0] tag = {a_scale, b_scale, a_elems[7:0], b_elems[7:0]};
  wire adv = !o_v || out_ready;
  wire acc = in_valid && rdy_q;
  wire src_v = skid_v || acc;
  wire [31:0] src_d = skid_v ? skid_d : tag;
  wire        f_v   = S0 ? s0_v : src_v;   // what enters stage 1
  wire [31:0] f_d   = S0 ? s0_d : src_d;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      rdy_q  <= 1'b0;
      skid_v <= 1'b0;
      s0_v   <= 1'b0;
      s1_v   <= 1'b0;
      o_v    <= 1'b0;
    end else begin
      if (adv) begin
        s0_v   <= S0 && src_v;
        if (src_v) s0_d <= src_d;
        s1_v   <= f_v;
        skid_v <= 1'b0;
        if (f_v) s1_d <= f_d;
        o_v <= s1_v;
        if (s1_v) o_d <= s1_d;
      end else if (acc) begin
        skid_v <= 1'b1;
        skid_d <= tag;
      end
      rdy_q <= adv ? 1'b1 : !(skid_v || acc);
    end
  end

  assign in_ready  = rdy_q && rst_n;
  assign out_valid = o_v && rst_n;
  assign out_fp32  = o_d;

  /* verilator lint_off UNUSEDSIGNAL */
  wire unused = ^{a_elems, b_elems};
  /* verilator lint_on UNUSEDSIGNAL */
endmodule
