// fp32_add: IEEE 754 binary32 addition, round to nearest ties to even, subnormals kept (no flush), contracts/mx_tile.md
// section 4. Combinational; the tile PE registers the result.
//   - any NaN operand, or +Inf + -Inf -> canonical qNaN 0x7FC00000 (payloads are not propagated);
//   - an exact zero sum is +0, except (-0) + (-0) = -0;
//   - overflow rounds to ±Inf.
// Datapath: order the operands by magnitude, align the smaller significand with guard/round/sticky bits (3 extra
// bits; everything shifted out is ORed into the sticky bit), add or subtract, find the leading one, and round once.
// The result LSB sits 23 bits below the leading one, but not below the 2^-149 grid (subnormals); a carry out of the
// rounded significand moves into the exponent field (smallest normal, next binade, or Inf).
module fp32_add (
  input  logic [31:0] x,
  input  logic [31:0] y,
  output logic [31:0] z
);

  always_comb begin
    logic        x_nan, y_nan, x_inf, y_inf, swap, sa, sb, sub, guard, sticky, up;
    logic [30:0] big, lil;
    logic [7:0]  ea, eb;          // effective exponents (subnormal: 1)
    logic [23:0] ma, mb;
    logic [8:0]  d;
    logic [26:0] al, lost_mask;   // aligned smaller significand with G, R, S
    logic [27:0] sum, kept;
    int          p, be, lsb, ef;
    logic [31:0] bits;

    x_nan = (x[30:23] == 8'hFF) && (x[22:0] != 23'd0);
    y_nan = (y[30:23] == 8'hFF) && (y[22:0] != 23'd0);
    x_inf = (x[30:0] == 31'h7F80_0000);
    y_inf = (y[30:0] == 31'h7F80_0000);

    swap  = y[30:0] > x[30:0];
    big   = swap ? y[30:0] : x[30:0];
    lil   = swap ? x[30:0] : y[30:0];
    sa    = swap ? y[31] : x[31];
    sb    = swap ? x[31] : y[31];
    sub   = sa ^ sb;

    ea = (big[30:23] == 8'd0) ? 8'd1 : big[30:23];
    eb = (lil[30:23] == 8'd0) ? 8'd1 : lil[30:23];
    ma = {big[30:23] != 8'd0, big[22:0]};
    mb = {lil[30:23] != 8'd0, lil[22:0]};
    d  = 9'(ea) - 9'(eb);

    lost_mask = (27'd1 << d) - 27'd1;           // d >= 27: all ones (the shift gives 0)
    if (d >= 9'd27) al = {26'd0, mb != 24'd0};
    else            al = ({mb, 3'b000} >> d) | {26'd0, |({mb, 3'b000} & lost_mask)};
    sum = sub ? {1'b0, ma, 3'b000} - {1'b0, al} : {1'b0, ma, 3'b000} + {1'b0, al};

    p = 0;
    for (int i = 0; i < 28; i++) if (sum[i]) p = i;
    be  = int'(ea) + p - 26;                     // biased exponent if the result is normal
    lsb = p - 23;
    if (4 - int'(ea) > lsb) lsb = 4 - int'(ea);  // sum bit (4 - ea) has weight 2^-149
    if (lsb <= 0) begin
      kept   = sum << (-lsb);
      guard  = 1'b0;
      sticky = 1'b0;
    end else begin
      kept   = sum >> lsb;
      guard  = sum[lsb-1];
      sticky = |(sum & ((28'd1 << (lsb - 1)) - 28'd1));
    end
    up   = guard & (sticky | kept[0]);
    ef   = (be >= 1) ? be - 1 : 0;              // normal: the hidden bit at 23 adds one to the field
    bits = (32'(ef) << 23) + 32'(kept[23:0]) + 32'(up);

    if (x_nan || y_nan || (x_inf && y_inf && (x[31] != y[31]))) z = 32'h7FC0_0000;
    else if (x_inf)                                               z = x;
    else if (y_inf)                                               z = y;
    else if (sum == 28'd0)                                        z = {sa & sb, 31'd0};
    else if (be >= 255)                                           z = {sa, 8'hFF, 23'd0};
    else                                                          z = {sa, bits[30:0]};
  end

endmodule
