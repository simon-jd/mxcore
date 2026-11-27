// Protocol coverage probe bound into mx_tile_axi. It drives nothing. Data bins are classified offline.
// The module stays in this bind file (p3cov_*.sv is what `make lint` compiles); the name is the probe's.

/* verilator lint_off DECLFILENAME */
module mx_axi_cov (
  input logic        aclk, rst_n, aresetn, take, last, a_tlast, b_tlast, enable, c_v, csr_do_wr,
  input logic [9:0]  step, kb_m1,
  input logic [10:0] pend,
  input logic [5:0]  csr_wa
);
  import p3cov_pkg::*;
  bit          en_q, prev_last_take;
  // 0 until rst_n has been seen high, so a power-on edge is not a reset bin. The initial block, not a
  // declaration initialiser, so +verilator+rand+reset+2 does not leave a 1 here (PROCASSINIT).
  bit          running_q;
  initial running_q = 1'b0;
  // pend + (step != 0). Combinational, so a falling rst_n samples the pre-NBA inflight (M6).
  wire [11:0]  n_inf = {1'b0, pend} + {11'b0, step != 10'd0};

  always @(posedge aclk) begin
    if (running_q && !rst_n) begin
      string kind, slot;
      if (aresetn) kind = "soft";
      else kind = "aresetn";
      if (n_inf == 12'd0) slot = "0";
      else if (n_inf == 12'd1) slot = "1";
      else slot = "ge2";
      hit({"reset.", kind, ".inflight_", slot});
      if (aresetn && c_v) hit("reset.soft_during_c");
    end
    if (rst_n) begin
      if (take && step == 10'd0) begin
        if (kb_m1 == 10'd0) hit("tile.kb_1");
        if (kb_m1 >= 10'd31) hit("tile.kb_ge_32");
        if (kb_m1 >= 10'd64) hit("tile.kb_gt_64");   // KB = kminus1+1 > 64
        if (prev_last_take) hit("tile.back_to_back_jobs");
      end
      if (take && c_v) hit("tile.drain_overlaps_accumulation");
      if (take && a_tlast && !last) hit("axi.a_tlast_early");
      if (take && !a_tlast && last) hit("axi.a_tlast_late");
      if (take && b_tlast && !last) hit("axi.b_tlast_early");
      if (take && !b_tlast && last) hit("axi.b_tlast_late");
      if (en_q && !enable && step != 10'd0) hit("axi.enable_off_mid_job");
      if (!en_q && enable && step != 10'd0) hit("axi.enable_on_mid_job");
      if (csr_do_wr && csr_wa == 6'd3 && step != 10'd0) hit("axi.kminus1_written_while_busy");
      publish(n_inf, c_v);
      running_q <= 1'b1;
    end else begin
      publish(12'd0, 1'b0);
      running_q <= 1'b0;
    end
    en_q <= enable;
    prev_last_take <= take && last;
  end
endmodule
/* verilator lint_on DECLFILENAME */

bind mx_tile_axi mx_axi_cov u_p3cov (
  .aclk(aclk), .rst_n(rst_n), .aresetn(aresetn), .take(take), .last(last),
  .a_tlast(s_axis_a_tlast), .b_tlast(s_axis_b_tlast), .enable(enable), .c_v(c_v),
  .csr_do_wr(u_csr.do_wr), .step(step), .kb_m1(kb_m1), .pend(pend), .csr_wa(u_csr.wa));
