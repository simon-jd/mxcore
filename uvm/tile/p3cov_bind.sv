// Coverage probes bound into the RTL (observe only; they drive nothing). Bins are named counters in p3cov_pkg.

// ---- mx_dot8: FP8 data bins (one probe per PE). Input classes are taken when stage 1 loads (shadowed alongside
// s1, which holds one block); the rounding class is recomputed from s1 when the output register loads, and the
// result class is read from o_d one cycle later.
module mx_dot8_cov #(parameter int FMT = 1, parameter int SW = 42, parameter int U = 9) (
  input logic                 clk, rst_n, adv, src_v, s1_v, s1_nan, s1_inf,
  input logic [255:0]         src_a, src_b,
  input logic [7:0]           src_sa, src_sb,
  input logic signed [SW-1:0] s1_s,
  input logic [8:0]           s1_e,
  input logic [31:0]          o_d
);
  import p3cov_pkg::*;
  localparam logic [127:0] IMAX = (FMT == 1) ? 128'd229376 : 128'd3758096384;   // max |I(x)|: 448*2^9, 57344*2^16
  localparam logic [127:0] SMAX = 128'd32 * IMAX * IMAX;

  function automatic bit is_nan(logic [7:0] c);
    return (FMT == 1) ? (c[6:0] == 7'h7F) : (c[6:0] > 7'h7C);
  endfunction
  function automatic bit is_inf(logic [7:0] c); return (FMT == 2) && (c[6:0] == 7'h7C); endfunction
  function automatic bit is_zero(logic [7:0] c); return c[6:0] == 7'h00; endfunction
  function automatic bit is_sub(logic [7:0] c);
    return (FMT == 1) ? (c[6:3] == 4'h0 && c[2:0] != 3'h0) : (c[6:2] == 5'h00 && c[1:0] != 2'h0);
  endfunction

  string cls_s1, cls_out;   // input-side class of the block in s1 / of the block in o_d ("" = finite)
  bit    pend;

  always @(posedge clk) begin
    string cls;
    bit en, i0, ip, in_, mx, sub;
    if (!rst_n) pend <= 0;
    else begin
      if (adv && src_v) begin
        en = 0; i0 = 0; ip = 0; in_ = 0; mx = 0; sub = 0;
        for (int i = 0; i < 32; i++) begin
          logic [7:0] a, b;
          a = src_a[8*i +: 8];
          b = src_b[8*i +: 8];
          en |= is_nan(a) || is_nan(b);
          i0 |= (is_inf(a) && is_zero(b)) || (is_inf(b) && is_zero(a));
          if ((is_inf(a) && !is_zero(b) && !is_nan(b)) || (is_inf(b) && !is_zero(a) && !is_nan(a))) begin
            if (a[7] ^ b[7]) in_ = 1; else ip = 1;
          end
          mx  |= (FMT == 1) && (a[6:0] == 7'h7E || b[6:0] == 7'h7E);
          sub |= is_sub(a) || is_sub(b);
        end
        if (mx) hit("dot8.e4m3_0x7E_element");
        if (sub) hit("dot8.subnormal_element");
        // if/else, not ?: (Verilator pads string ?: results to a common length)
        if (src_sa == 8'hFF || src_sb == 8'hFF) cls = "nan_scale";
        else if (en) cls = "nan_element";
        else if (i0) cls = "nan_inf_times_0";
        else if (ip && in_) cls = "nan_opposite_inf";
        else if (ip || in_) cls = "inf_element";
        else cls = "";
        cls_s1 <= cls;
      end
      if (adv && s1_v) begin
        cls_out <= cls_s1;
        pend <= 1;
        if (!s1_nan && !s1_inf && s1_s != '0) begin
          logic [SW-1:0] mag;
          int p, lsb;
          bit g, st, k0;
          mag = s1_s[SW-1] ? SW'(-s1_s) : SW'(s1_s);
          if (128'(mag) == SMAX) begin if (s1_s[SW-1]) hit("dot8.max_abs_S_neg"); else hit("dot8.max_abs_S_pos"); end
          p = 0;
          for (int i = 0; i < SW; i++) if (mag[i]) p = i;
          lsb = p - 23;
          if (105 + 2 * U - int'(s1_e) > lsb) lsb = 105 + 2 * U - int'(s1_e);
          if (lsb > 0 && lsb <= SW && p + int'(s1_e) - 127 - 2 * U < 255) begin
            g  = mag[lsb-1];
            st = (lsb >= 2) ? |(mag & ((SW'(1) << (lsb - 1)) - SW'(1))) : 1'b0;
            k0 = (lsb < SW) ? mag[lsb] : 1'b0;
            if (g && !st && p + int'(s1_e) - 127 - 2 * U >= 1) begin if (k0) hit("dot8.tie_normal_up"); else hit("dot8.tie_normal_down"); end
            if (!g && st) hit("dot8.sticky_only");
            if (g && st) hit("dot8.guard_and_sticky");
          end
        end
      end else pend <= 0;
      if (pend) begin
        if (cls_out != "") hit({"dot8.", cls_out});
        else if (o_d[30:23] == 8'hFF) hit("dot8.inf_overflow");
        else if (o_d[30:23] == 8'h00 && o_d[22:0] != 0) hit("dot8.subnormal");
        else if (o_d[30:0] == 0) begin if (o_d[31]) hit("dot8.neg_zero"); else hit("dot8.pos_zero"); end
        else hit("dot8.normal");
      end
    end
  end
endmodule

// ---- mx_pe: FP32 accumulation bins
module mx_pe_cov (
  input logic        clk, rst_n, pop, h_first, h_last,
  input logic [31:0] acc, d, sum
);
  import p3cov_pkg::*;
  always @(posedge clk) if (rst_n && pop) begin
    if (d == 32'h8000_0000) hit("acc.neg_zero_block");
    if (!h_first && sum == 32'h0 && acc[30:0] != 0) hit("acc.cancel_to_pos_zero");
    if (!h_last && sum[30:23] == 8'h00 && sum[22:0] != 0) hit("acc.subnormal_partial_sum");
    if (!h_first && sum[30:0] == 31'h7F80_0000 && acc[30:23] != 8'hFF && d[30:23] != 8'hFF) hit("acc.overflow_to_inf");
    if (!h_first && d[30:23] == 8'hFF && d[22:0] != 0) hit("acc.nan_mid_k");
  end
endmodule

// ---- mx_tile_axi: tile and AXI bins
module mx_axi_cov (
  input logic       aclk, rst_n, take, last, a_tlast, b_tlast, enable, c_v, csr_do_wr,
  input logic [9:0] step, kb_m1,
  input logic [5:0] csr_wa
);
  import p3cov_pkg::*;
  bit en_q, prev_last_take;
  always @(posedge aclk) begin
    if (rst_n) begin
      if (take && step == 0) begin
        if (kb_m1 == 0) hit("tile.kb_1");
        if (kb_m1 >= 31) hit("tile.kb_ge_32");
        if (prev_last_take) hit("tile.back_to_back_jobs");
      end
      if (take && c_v) hit("tile.drain_overlaps_accumulation");
      if (take && a_tlast && !last) hit("axi.a_tlast_early");
      if (take && !a_tlast && last) hit("axi.a_tlast_late");
      if (take && b_tlast && !last) hit("axi.b_tlast_early");
      if (take && !b_tlast && last) hit("axi.b_tlast_late");
      if (en_q && !enable && step != 0) hit("axi.enable_off_mid_job");
      if (!en_q && enable && step != 0) hit("axi.enable_on_mid_job");
      if (csr_do_wr && csr_wa == 6'd3 && step != 0) hit("axi.kminus1_written_while_busy");
    end
    en_q <= enable;
    prev_last_take <= take && last;
  end
endmodule

module p3cov_binds;
endmodule

bind mx_dot8 mx_dot8_cov #(.FMT(FMT), .SW(SW), .U(U)) u_p3cov (
  .clk(clk), .rst_n(rst_n), .adv(adv), .src_v(src_v), .s1_v(s1_v), .s1_nan(s1_nan), .s1_inf(s1_inf), .src_a(src_a),
  .src_b(src_b), .src_sa(src_sa), .src_sb(src_sb), .s1_s(s1_s), .s1_e(s1_e), .o_d(o_d));
bind mx_pe mx_pe_cov u_p3cov (
  .clk(clk), .rst_n(rst_n), .pop(pop), .h_first(h_first), .h_last(h_last), .acc(acc), .d(d), .sum(sum));
bind mx_tile_axi mx_axi_cov u_p3cov (
  .aclk(aclk), .rst_n(rst_n), .take(take), .last(last), .a_tlast(s_axis_a_tlast), .b_tlast(s_axis_b_tlast),
  .enable(enable), .c_v(c_v), .csr_do_wr(u_csr.do_wr), .step(step), .kb_m1(kb_m1), .csr_wa(u_csr.wa));
