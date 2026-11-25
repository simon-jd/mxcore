// mx_dot8: MXFP8 (OCP MX v1.0) 32-element dot product, contracts/mx_tile.md sections 2 and 5.
// FMT = 1: E4M3 (bias 7, no Inf, NaN = S.1111.111), FMT = 2: E5M2 (bias 15, Inf = S.11111.00, NaN = S.11111.xx != 0).
// mx_dot (MXFP4) is a separate module and is not changed by this one.
//
// Arithmetic: every finite element is an integer I = x * 2^U (U = 9 for E4M3, 16 for E5M2): I = m for a
// subnormal, (lead + m) << (e - 1) otherwise. S = Σ I(a_i)·I(b_i) is exact in a signed SW-bit word (E4M3:
// |I| < 2^18, |S| < 2^41, SW = 42; E5M2: |I| < 2^32, |S| < 2^69, SW = 70). Each product is formed as a small mantissa
// product (4x4 or 3x3 bits) shifted left by the two exponents; the 32 products go through a balanced adder tree.
// Result = S·2^(sa + sb - 254 - 2U), rounded once to binary32 with RNE; S == 0 gives +0.
// Special values (in parallel with the sum, in this order): a NaN scale (0xFF) or a NaN element -> 0x7FC00000;
// Inf·0 or Infs of both product signs -> 0x7FC00000; otherwise any Inf product -> Inf with that product's sign.
//
// Micro-architecture (the ARCH = 1 organisation of mx_dot): stage 1 = decode + 32 products + adder tree + special
// flags -> S register; stage 2 = normalise/round -> output register.
// Latency 2 cycles: a transaction accepted in cycle c is on out_fp32 with out_valid in cycle c+2 when out_ready does
// not hold the pipeline. Throughput 1 block/cycle.
//
// Handshake (copied from the ARCH = 1 front end of mx_dot): the pipeline advances when the output register is empty
// or being read (adv). in_ready is a register; an input accepted while the pipeline is stalled goes into a one-entry
// skid buffer. Reset is synchronous, active low, clears every valid bit and in_ready; out_valid and in_ready are
// gated by rst_n, and in-flight transactions are dropped.
module mx_dot8 #(parameter int FMT = 1) (   // 1 = E4M3, 2 = E5M2
  input  logic         clk,
  input  logic         rst_n,                // synchronous, active low
  input  logic         in_valid,
  output logic         in_ready,
  input  logic [255:0] a_elems,              // element i in bits [8i+7:8i]
  input  logic [7:0]   a_scale,
  input  logic [255:0] b_elems,
  input  logic [7:0]   b_scale,
  output logic         out_valid,
  input  logic         out_ready,
  output logic [31:0]  out_fp32
);

  localparam bit E4 = (FMT == 1);
  localparam int U  = E4 ? 9 : 16;     // I unit exponent
  localparam int SW = E4 ? 42 : 70;    // signed width of S
  localparam int PW = E4 ? 36 : 64;    // product magnitude width
  localparam int MB = E4 ? 4 : 3;      // mantissa bits with the hidden bit
  localparam int EB = E4 ? 4 : 5;      // exponent field bits

  if (FMT != 1 && FMT != 2) begin : g_bad
    initial $fatal(1, "mx_dot8: FMT=%0d not supported", FMT);
  end

  // ------------------------------------------------------------------------------------------------------------
  // Decode
  // ------------------------------------------------------------------------------------------------------------
  typedef struct packed {
    logic          sign;
    logic [MB-1:0] mant;   // with hidden bit; 0 for zero
    logic [4:0]    sh;     // left shift of the mantissa (e - 1, or 0 for subnormals)
    logic          nan;
    logic          inf;
    logic          zero;
  } elem_t;

  function automatic elem_t dec(input logic [7:0] c);
    elem_t         d;
    logic [EB-1:0] e;
    logic [MB-2:0] m;
    e = c[6 -: EB];
    m = c[MB-2:0];
    d.sign = c[7];
    d.zero = (c[6:0] == 7'd0);
    if (E4) begin
      d.nan = (c[6:0] == 7'h7F);
      d.inf = 1'b0;
    end else begin
      d.nan = (e == '1) && (m != '0);
      d.inf = (e == '1) && (m == '0);
    end
    d.mant = (e == '0) ? {1'b0, m} : {1'b1, m};
    d.sh   = (e == '0) ? 5'd0 : 5'(e - 1'b1);
    return d;
  endfunction

  // signed product I(a)·I(b) of two finite elements (Inf/NaN lanes are don't-care: the special flags win)
  function automatic logic signed [SW-1:0] prod(input elem_t a, input elem_t b);
    logic [2*MB-1:0] mm;
    logic [PW-1:0]   mag;
    mm  = a.mant * b.mant;
    mag = PW'(mm) << (6'(a.sh) + 6'(b.sh));
    return (a.sign ^ b.sign) ? -$signed(SW'(mag)) : $signed(SW'(mag));
  endfunction

  typedef struct packed {
    logic signed [SW-1:0] s;
    logic                 nan;
    logic                 inf;
    logic                 isign;
  } dot_t;

  function automatic dot_t dot(input logic [255:0] a, input logic [255:0] b, input logic [7:0] sa,
                               input logic [7:0] sb);
    dot_t                 r;
    logic signed [SW-1:0] t [32];
    elem_t                x, y;
    logic                 nan, inf_p, inf_n;
    nan   = (sa == 8'hFF) || (sb == 8'hFF);
    inf_p = 1'b0;
    inf_n = 1'b0;
    for (int i = 0; i < 32; i++) begin
      x    = dec(a[8*i +: 8]);
      y    = dec(b[8*i +: 8]);
      t[i] = prod(x, y);
      nan  = nan || x.nan || y.nan || (x.inf && y.zero) || (y.inf && x.zero);
      if (x.inf || y.inf) begin
        if (x.sign ^ y.sign) inf_n = 1'b1;
        else                 inf_p = 1'b1;
      end
    end
    for (int w = 16; w >= 1; w = w / 2)
      for (int i = 0; i < w; i++) t[i] = t[2*i] + t[2*i+1];
    r.s     = t[0];
    r.nan   = nan || (inf_p && inf_n);
    r.inf   = inf_p || inf_n;
    r.isign = inf_n;
    return r;
  endfunction

  // Round S * 2^(e9 - 254 - 2U) once to binary32 (e9 = sa + sb, 0..508), RNE
  function automatic logic [31:0] to_fp32(input logic signed [SW-1:0] s, input logic [8:0] e9);
    logic          sign;
    logic [SW-1:0] mag, kept;
    int            p, be, lsb, eb;
    logic          guard, sticky, up;
    logic [31:0]   bits;
    if (s == '0) return 32'h0000_0000;
    sign = s[SW-1];
    mag  = sign ? SW'(-s) : SW'(s);
    p = 0;
    for (int i = 0; i < SW; i++) if (mag[i]) p = i;
    be = p + int'(e9) - 127 - 2 * U;          // biased exponent if the result is normal
    if (be >= 255) return {sign, 8'hFF, 23'd0};
    // position (in mag) of the result LSB: 24 bits below the leading one, but not below the 2^-149 grid
    lsb = p - 23;
    if (105 + 2 * U - int'(e9) > lsb) lsb = 105 + 2 * U - int'(e9);
    if (lsb > SW) lsb = SW;                   // everything below half an ulp of 2^-149: rounds to zero
    if (lsb <= 0) begin
      kept   = mag << (-lsb);
      guard  = 1'b0;
      sticky = 1'b0;
    end else begin
      kept   = mag >> lsb;
      guard  = (lsb - 1 < SW) ? mag[lsb-1] : 1'b0;
      sticky = |(mag & ((SW'(1) << (lsb - 1)) - SW'(1)));
    end
    up = guard & (sticky | kept[0]);
    eb = (be >= 1) ? be - 1 : 0;              // normal: kept has its hidden bit at 23, which adds one to the field
    // a carry out of the significand moves into the exponent field (smallest normal, next binade, or Inf at 255)
    bits = (32'(eb) << 23) + 32'(kept[23:0]) + 32'(up);
    return {sign, bits[30:0]};
  endfunction

  // ------------------------------------------------------------------------------------------------------------
  // Pipeline
  // ------------------------------------------------------------------------------------------------------------
  logic                 s1_v;
  logic signed [SW-1:0] s1_s;
  logic [8:0]           s1_e;
  logic                 s1_nan, s1_inf, s1_isign;
  logic                 o_v;
  logic [31:0]          o_d;
  logic                 rdy_q;
  logic                 skid_v;
  logic [255:0]         skid_a, skid_b;
  logic [7:0]           skid_sa, skid_sb;

  wire adv = !o_v || out_ready;  // output register empty or being consumed: everything may move
  wire acc = in_valid && rdy_q;  // transaction accepted this cycle

  wire         src_v  = skid_v || acc;
  wire [255:0] src_a  = skid_v ? skid_a  : a_elems;
  wire [255:0] src_b  = skid_v ? skid_b  : b_elems;
  wire [7:0]   src_sa = skid_v ? skid_sa : a_scale;
  wire [7:0]   src_sb = skid_v ? skid_sb : b_scale;
  dot_t        d1;
  assign d1 = dot(src_a, src_b, src_sa, src_sb);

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
          s1_s     <= d1.s;
          s1_e     <= 9'(src_sa) + 9'(src_sb);
          s1_nan   <= d1.nan;
          s1_inf   <= d1.inf;
          s1_isign <= d1.isign;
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

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      o_v <= 1'b0;
    end else if (adv) begin
      o_v <= s1_v;
      if (s1_v) o_d <= s1_nan ? 32'h7FC0_0000 : s1_inf ? {s1_isign, 8'hFF, 23'd0} : to_fp32(s1_s, s1_e);
    end
  end

  // Gated with rst_n so that no handshake completes on an edge where reset is sampled.
  assign in_ready  = rdy_q && rst_n;
  assign out_valid = o_v && rst_n;
  assign out_fp32  = o_d;

endmodule
