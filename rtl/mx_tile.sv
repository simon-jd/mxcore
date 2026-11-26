// mx_tile: 4x4 output-stationary MX matrix tile, contracts/mx_tile.md section 5.
// FMT 0: MXFP4 (PE = mx_dot ARCH=1), 1: E4M3, 2: E5M2 (PE = mx_dot8). C[i][j] = fold of fp32_add_rne from +0 over
// the block results d(i,j,k), k = 0 .. KB-1, in order (section 4).
//
// Structure: one input register stage holds the accepted k-step (A row blocks, B column blocks, first, last); it
// broadcasts A slot i to the 4 PEs of row i and B slot j to the 4 PEs of column j. All 16 PEs (rtl/mx_pe.sv) see
// the same control, so their in_ready / res_valid are equal by construction; the tile uses the AND. Each PE has a
// one-entry result register, so the finished C of one job waits there while the next job accumulates.
//
// Timing (no backpressure; L = dot-unit latency, 2 for FMT 0 and 3 for FMT 1, 2): a k-step accepted in cycle c
// reaches the dot units in cycle c+1, its block results leave them in cycle c+1+L, and acc is updated at the end of
// that cycle. For KB = 1 (or the last k-step of any job), out_valid is high with the job's C in cycle c+2+L (c+4 for
// FMT 0, c+5 for FMT 1, 2; contracts/mx_tile.md section 7). Throughput: one k-step per cycle; a C result per cycle when KB = 1.
//
// Handshake: in_ready = input register empty or moving into the PEs (no combinational path from out_ready). out_valid
// stays high and out_c stable while out_ready is low. Reset is synchronous, active low; in-progress jobs and
// results not yet taken are dropped. out_valid and in_ready are low during reset. out_valid stays low the cycle
// after reset, because the PE valids are cleared. in_ready is high that cycle: the input register was cleared.
module mx_tile #(
  parameter  int FMT = 0,                        // 0: MXFP4 (PE = mx_dot ARCH=1), 1: E4M3, 2: E5M2 (PE = mx_dot8)
  localparam int EW  = (FMT == 0) ? 128 : 256,   // element bits of one block
  localparam int BW  = EW + 8                    // block bits: elements + scale
) (
  input  logic            clk,
  input  logic            rst_n,             // synchronous, active low
  input  logic            in_valid,
  output logic            in_ready,
  input  logic            in_last,           // this k-step is the last of its job
  input  logic [4*BW-1:0] a_blks,            // A row i block in slot i, B column j block in slot j:
  input  logic [4*BW-1:0] b_blks,            //   slot s = bits [s*BW +: BW]; elements in [EW-1:0], scale in [EW+7:EW]
  output logic            out_valid,
  input  logic            out_ready,
  output logic [511:0]    out_c              // C[i][j] at bits [(4i+j)*32 +: 32]
);

  if (FMT < 0 || FMT > 2) begin : g_bad
    initial $fatal(1, "mx_tile: FMT=%0d not supported", FMT);
  end

  // input register stage
  logic            r_v, r_first, r_last, first_q;
  logic [4*BW-1:0] r_a, r_b;
  logic [15:0]     pe_rdy, pe_v;
  wire             pes_rdy = &pe_rdy;
  wire             r_free  = !r_v || pes_rdy;     // the register is empty or its k-step enters the PEs now
  wire             acc_in  = in_valid && in_ready;

  assign in_ready = r_free && rst_n;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      r_v     <= 1'b0;
      first_q <= 1'b1;
    end else begin
      if (r_free) r_v <= acc_in;
      if (acc_in) begin
        r_a     <= a_blks;
        r_b     <= b_blks;
        r_first <= first_q;
        r_last  <= in_last;
        first_q <= in_last;
      end
    end
  end

  // 16 PEs
  wire out_take = out_valid && out_ready;

  for (genvar i = 0; i < 4; i++) begin : g_row
    for (genvar j = 0; j < 4; j++) begin : g_col
      mx_pe #(.FMT(FMT)) u_pe (
        .clk, .rst_n,
        .in_valid (r_v),                // held until taken; every PE takes it in the same cycle
        .in_ready (pe_rdy[4*i+j]),
        .in_first (r_first),
        .in_last  (r_last),
        .a_blk    (r_a[i*BW +: BW]),
        .b_blk    (r_b[j*BW +: BW]),
        .res_valid(pe_v[4*i+j]),
        .res_ready(out_take),
        .res      (out_c[(4*i+j)*32 +: 32]));
    end
  end

  assign out_valid = (&pe_v) && rst_n;

endmodule
