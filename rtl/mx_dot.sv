// mx_dot: MXFP4 (OCP MX v1.0) 32-element dot product, contracts/mx_dot.md.
//
// Arithmetic: q(x) = 2*value in {0,±1,±2,±3,±4,±6,±8,±12} (signed 5 bit); S = Σ q(a_i)·q(b_i) is exact in a signed
// 14-bit accumulator (|S| <= 32·144 = 4608 < 2^13); result = S·2^(sa+sb-256) rounded once to binary32 (RNE).
// A non-zero S has at most 13 significant bits, so normal results are exact; rounding happens only for subnormals
// (guard/sticky, ties to even) and for overflow (±Inf). S == 0 gives +0; a NaN scale gives 0x7FC00000.
//
// Micro-architecture
//   ARCH = 1: a whole block per cycle. Stage 1 = decode + 32 products + adder tree -> S register;
//             stage 2 = normalise/round -> output register.
//             Latency 2 cycles: a transaction presented (and accepted) in cycle c is on out_fp32 with out_valid in
//             cycle c+2 when out_ready is not holding the pipeline. Throughput 1 block/cycle.
//   ARCH = 0: 8 elements per cycle. The accepted block is held in an input register and the 8-lane datapath adds
//             one quarter per cycle into the S accumulator (4 cycles); then the same rounding stage.
//             Latency 6 cycles (accepted in cycle c -> out_valid in cycle c+6); a new block every 4 cycles
//             (in_ready is low while a block is in progress and rises for the cycle of its last quarter). A finished
//             S that cannot enter stage 1 (output stalled) waits in a one-entry holding register, so the
//             accumulator only stops when stage 1 and the holding register are both full.
//
// Handshake: the whole pipeline advances when the output register is empty or being read (adv). in_ready is a
// register (no combinational path from out_ready); an input accepted while the pipeline is stalled goes into a
// one-entry skid buffer (ARCH = 1). Reset is synchronous, active low, and clears every valid bit and in_ready;
// out_valid and in_ready are also gated by rst_n, so both are low during reset and on the cycle after it, and
// in-flight transactions are dropped.
module mx_dot #(parameter int ARCH = 1) (   // ARCH 1: one block per cycle; ARCH 0: 8 elements per cycle, 4 cycles per block
  input  logic         clk,
  input  logic         rst_n,                // synchronous, active low
  input  logic         in_valid,
  output logic         in_ready,
  input  logic [127:0] a_elems,
  input  logic [7:0]   a_scale,
  input  logic [127:0] b_elems,
  input  logic [7:0]   b_scale,
  output logic         out_valid,
  input  logic         out_ready,
  output logic [31:0]  out_fp32
);

  // ------------------------------------------------------------------------------------------------------------
  // Arithmetic
  // ------------------------------------------------------------------------------------------------------------

  // E2M1 code -> signed q = 2*value
  function automatic logic signed [4:0] q_of(input logic [3:0] c);
    logic [4:0] m;
    unique case (c[2:0])
      3'd0: m = 5'd0;
      3'd1: m = 5'd1;
      3'd2: m = 5'd2;
      3'd3: m = 5'd3;
      3'd4: m = 5'd4;
      3'd5: m = 5'd6;
      3'd6: m = 5'd8;
      3'd7: m = 5'd12;
    endcase
    return c[3] ? -$signed(m) : $signed(m);
  endfunction

  // Σ over 8 elements (lanes 4*k.. of 32-bit slices), balanced tree
  function automatic logic signed [13:0] sum8(input logic [31:0] a, input logic [31:0] b);
    logic signed [13:0] t [8];
    for (int i = 0; i < 8; i++) t[i] = 14'(q_of(a[4*i +: 4]) * q_of(b[4*i +: 4]));
    for (int w = 4; w >= 1; w = w / 2)
      for (int i = 0; i < w; i++) t[i] = t[2*i] + t[2*i+1];
    return t[0];
  endfunction

  // Round S * 2^(e9 - 256) once to binary32 (e9 = sa + sb, 0..508); nan -> canonical qNaN
  function automatic logic [31:0] to_fp32(input logic signed [13:0] s, input logic [8:0] e9, input logic nan);
    logic        sign;
    logic [12:0] mag;
    logic [12:0] sh, rem_mask;
    logic [3:0]  p;      // index of the leading one, 0..12
    logic signed [10:0] be;  // biased exponent if normal: p + e9 - 129
    logic [3:0]  r;      // right shift for subnormals, 1..13
    logic        guard, sticky;
    /* verilator lint_off UNUSEDSIGNAL */
    logic [23:0] m;      // bit 23 (carry into the exponent) is dropped: subnormal rounding never reaches 2^-126
    /* verilator lint_on UNUSEDSIGNAL */
    if (nan) return 32'h7FC0_0000;
    if (s == 14'sd0) return 32'h0000_0000;
    sign = s[13];
    mag  = sign ? 13'(-s) : 13'(s);
    p = 4'd0;
    for (int i = 0; i < 13; i++) if (mag[i]) p = 4'(i);
    be = 11'(p) + 11'(e9) - 11'sd129;
    if (be >= 11'sd255) return {sign, 8'hFF, 23'd0};
    if (be >= 11'sd1) return {sign, be[7:0], 23'({10'd0, mag} << (5'd23 - 5'(p)))};
    // subnormal: value in units of 2^-149 is mag * 2^(e9 - 107)
    if (e9 >= 9'd107) return {sign, 8'd0, 23'({10'd0, mag} << (e9 - 9'd107))};
    if (e9 <= 9'd93) return {sign, 31'd0};   // shift >= 14: |V| < 2^-150, rounds to zero
    r = 4'(9'd107 - e9);
    sh       = mag >> r;
    rem_mask = (13'd1 << (r - 4'd1)) - 13'd1;
    guard    = mag[r - 4'd1];
    sticky   = |(mag & rem_mask);
    m = 24'(sh) + 24'(guard & (sticky | sh[0]));
    return {sign, 8'd0, m[22:0]};
  endfunction

  // ------------------------------------------------------------------------------------------------------------
  // Shared back end: stage register s1 (S, e9, nan) -> rounding -> output register
  // ------------------------------------------------------------------------------------------------------------
  logic               s1_v;
  logic signed [13:0] s1_s;
  logic [8:0]         s1_e;
  logic               s1_nan;
  logic               o_v;
  logic [31:0]        o_d;
  logic               rdy_q;
  // Verification observability (read by rtl/mx_dot_props.sv through bind; no fan-out, removed by synthesis):
  logic [1:0]         n_front;   // transactions held by the front end
  logic               front_ok;  // front-end state invariant

  wire adv = !o_v || out_ready;  // output register empty or being consumed: everything may move
  wire acc = in_valid && rdy_q;  // transaction accepted this cycle

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      o_v <= 1'b0;
    end else if (adv) begin
      o_v <= s1_v;
      if (s1_v) o_d <= to_fp32(s1_s, s1_e, s1_nan);
    end
  end

  // Gated with rst_n so that no handshake completes on an edge where reset is sampled (sync reset would otherwise
  // leave the old registers visible during the first reset cycle).
  assign in_ready  = rdy_q && rst_n;
  assign out_valid = o_v && rst_n;
  assign out_fp32  = o_d;

  // ------------------------------------------------------------------------------------------------------------
  // Front ends
  // ------------------------------------------------------------------------------------------------------------
  if (ARCH == 1) begin : g_arch1
    logic         skid_v;
    logic [127:0] skid_a, skid_b;
    logic [7:0]   skid_sa, skid_sb;

    wire         src_v  = skid_v || acc;
    wire [127:0] src_a  = skid_v ? skid_a  : a_elems;
    wire [127:0] src_b  = skid_v ? skid_b  : b_elems;
    wire [7:0]   src_sa = skid_v ? skid_sa : a_scale;
    wire [7:0]   src_sb = skid_v ? skid_sb : b_scale;

    wire signed [13:0] s_full = (sum8(src_a[31:0],   src_b[31:0])   + sum8(src_a[63:32],  src_b[63:32]))
                              + (sum8(src_a[95:64],  src_b[95:64])  + sum8(src_a[127:96], src_b[127:96]));

    always_ff @(posedge clk) begin
      if (!rst_n) begin
        rdy_q  <= 1'b0;
        skid_v <= 1'b0;
        s1_v   <= 1'b0;
      end else begin
        if (adv) begin
          s1_v   <= src_v;
          skid_v <= 1'b0;
          if (src_v) begin
            s1_s   <= s_full;
            s1_e   <= 9'(src_sa) + 9'(src_sb);
            s1_nan <= (src_sa == 8'hFF) || (src_sb == 8'hFF);
          end
        end else if (acc) begin
          skid_v  <= 1'b1;
          skid_a  <= a_elems;
          skid_b  <= b_elems;
          skid_sa <= a_scale;
          skid_sb <= b_scale;
        end
        rdy_q <= adv ? 1'b1 : !(skid_v || acc);
      end
    end

    assign n_front  = {1'b0, skid_v};
    assign front_ok = !(skid_v && rdy_q) && (!skid_v || o_v);  // a full skid stops acceptance; it fills only on a stall
  end else if (ARCH == 0) begin : g_arch0
    // Input register holds the accepted block while the 8-lane datapath accumulates one quarter per cycle
    // (k = 0..3). The finished S goes to stage 1 if it is free, otherwise to a one-entry holding register f
    // (so the accumulator never waits on out_ready unless both stage 1 and f are full).
    logic         in_v;
    logic [1:0]   k;
    logic [127:0] blk_a, blk_b;
    logic [7:0]   blk_sa, blk_sb;
    logic signed [13:0] acc_s;
    logic         f_v;
    logic signed [13:0] f_s;
    logic [8:0]   f_e;
    logic         f_nan;

    wire [31:0] qa = blk_a[32*k +: 32];
    wire [31:0] qb = blk_b[32*k +: 32];
    wire signed [13:0] part  = sum8(qa, qb);
    wire signed [13:0] total = acc_s + part;               // valid when k == 3
    wire [8:0]   blk_e   = 9'(blk_sa) + 9'(blk_sb);
    wire         blk_nan = (blk_sa == 8'hFF) || (blk_sb == 8'hFF);

    wire s1_free = adv || !s1_v;                          // stage 1 may be loaded at this edge
    wire fin     = in_v && (k == 2'd3);                   // last quarter in this cycle
    wire step    = in_v && (k != 2'd3 || !f_v || s1_free); // the accumulator advances

    always_ff @(posedge clk) begin
      logic in_v_n, f_v_n;
      logic [1:0] k_n;
      if (!rst_n) begin
        rdy_q <= 1'b0;
        in_v  <= 1'b0;
        k     <= 2'd0;
        f_v   <= 1'b0;
        s1_v  <= 1'b0;
      end else begin
        in_v_n = in_v;
        k_n    = k;
        f_v_n  = f_v;
        // accumulator
        if (step) begin
          acc_s <= (k == 2'd0) ? part : acc_s + part;
          k_n = k + 2'd1;
          if (fin) in_v_n = 1'b0;
        end
        // stage 1 and the holding register (f is older than a block finishing now)
        if (s1_free) begin
          if (f_v) begin
            s1_v <= 1'b1; s1_s <= f_s; s1_e <= f_e; s1_nan <= f_nan;
            f_v_n = fin;  // a block finishing now takes f's place
          end else if (fin) begin
            s1_v <= 1'b1; s1_s <= total; s1_e <= blk_e; s1_nan <= blk_nan;
          end else begin
            s1_v <= 1'b0;
          end
        end else if (fin && !f_v) begin
          f_v_n = 1'b1;
        end
        if (fin && step && (f_v || !s1_free)) begin
          f_s <= total; f_e <= blk_e; f_nan <= blk_nan;
        end
        // accept a new block (rdy_q guarantees the input register is free at this edge)
        if (acc) begin
          in_v_n = 1'b1;
          k_n    = 2'd0;
          blk_a <= a_elems; blk_b <= b_elems; blk_sa <= a_scale; blk_sb <= b_scale;
        end
        in_v <= in_v_n;
        k    <= k_n;
        f_v  <= f_v_n;
        // ready for the next edge only if the input register is certain to be free then, whatever out_ready does
        rdy_q <= !in_v_n || (k_n == 2'd3 && !f_v_n);
      end
    end

    assign n_front  = 2'(in_v) + 2'(f_v);
    assign front_ok = (!rdy_q || !in_v || (k == 2'd3 && !f_v)) && (!f_v || (s1_v && o_v));
  end else begin : g_arch_bad
    initial $fatal(1, "mx_dot: ARCH=%0d not supported", ARCH);
  end

endmodule
