// mx_pe: one processing element of mx_tile (contracts/mx_tile.md sections 4 and 5).
// A block dot unit (mx_dot ARCH=1, latency 2, for FMT 0; mx_dot8, latency 3, otherwise; both with a registered
// in_ready), followed by the FP32 accumulator acc = fp32_add_rne(acc, d) (fp32_add_rne(+0, d) at the first k-step
// of a job) and a one-entry result register that holds the finished C value.
//
// Each accepted k-step pushes its (first, last) tag into a 4-entry FIFO; the tag at the head belongs to the result
// at the dot unit's output. mx_dot holds at most 3 transactions (skid, stage 1, output register), mx_dot8 at most 4
// (with stage 0); with 4 held, a push only happens in the cycle of a pop, which frees the head slot it overwrites.
// A result with a non-last tag is always consumed into acc. A result with the last tag goes to the result register,
// so the dot unit is held only while the result register is full and not being read. The next job's k-steps
// therefore accumulate while a finished C waits to be read.
module mx_pe #(
  parameter  int FMT = 0,
  localparam int EW  = (FMT == 0) ? 128 : 256,   // element bits of one block
  localparam int BW  = EW + 8                    // block bits: elements + scale
) (
  input  logic          clk,
  input  logic          rst_n,          // synchronous, active low
  input  logic          in_valid,
  output logic          in_ready,
  input  logic          in_first,       // first k-step of a job
  input  logic          in_last,        // last k-step of a job
  input  logic [BW-1:0] a_blk,          // elements [EW-1:0], scale [EW+7:EW]
  input  logic [BW-1:0] b_blk,
  output logic          res_valid,
  input  logic          res_ready,
  output logic [31:0]   res
);

  logic        d_valid, d_ready;
  logic [31:0] d;

`ifdef MX_FORMAL_STUB_PE
  // Formal only (formal/mx_tile.sby): same handshake and latency, data reduced to a tag (formal/mx_dot_stub.sv).
  mx_dot_stub #(.EW(EW), .S0(FMT != 0)) u_dot (
    .clk, .rst_n, .in_valid, .in_ready,
    .a_elems(a_blk[EW-1:0]), .a_scale(a_blk[EW+7:EW]), .b_elems(b_blk[EW-1:0]), .b_scale(b_blk[EW+7:EW]),
    .out_valid(d_valid), .out_ready(d_ready), .out_fp32(d));
`else
  if (FMT == 0) begin : g_fp4
    mx_dot #(.ARCH(1)) u_dot (
      .clk, .rst_n, .in_valid, .in_ready,
      .a_elems(a_blk[EW-1:0]), .a_scale(a_blk[EW+7:EW]), .b_elems(b_blk[EW-1:0]), .b_scale(b_blk[EW+7:EW]),
      .out_valid(d_valid), .out_ready(d_ready), .out_fp32(d));
  end else begin : g_fp8
    mx_dot8 #(.FMT(FMT)) u_dot (
      .clk, .rst_n, .in_valid, .in_ready,
      .a_elems(a_blk[EW-1:0]), .a_scale(a_blk[EW+7:EW]), .b_elems(b_blk[EW-1:0]), .b_scale(b_blk[EW+7:EW]),
      .out_valid(d_valid), .out_ready(d_ready), .out_fp32(d));
  end
`endif

  // tag FIFO
  logic [3:0] f_first, f_last;       // one bit per slot
  logic [1:0] wp, rp;
  /* verilator lint_off UNUSEDSIGNAL */
  logic [2:0] cnt;                   // occupancy, for assertions only (<= 4 by the dot unit's capacity)
  /* verilator lint_on UNUSEDSIGNAL */
  wire push = in_valid && in_ready;
  wire pop  = d_valid && d_ready;
  wire h_first = f_first[rp];
  wire h_last  = f_last[rp];

  // accumulator and result register
  logic        res_v;
  logic [31:0] acc;
  logic [31:0] sum;

`ifdef MX_FORMAL_STUB_PE
  assign sum = (h_first ? 32'h0000_0000 : acc) ^ d;   // formal stub of the FP32 adder
`else
  fp32_add u_add (.x(h_first ? 32'h0000_0000 : acc), .y(d), .z(sum));
`endif

  assign d_ready   = !h_last || !res_v || res_ready;
  assign res_valid = res_v && rst_n;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      wp    <= '0;
      rp    <= '0;
      cnt   <= '0;
      res_v <= 1'b0;
    end else begin
      if (push) begin
        f_first[wp] <= in_first;
        f_last[wp]  <= in_last;
        wp          <= wp + 2'd1;
      end
      if (pop) rp <= rp + 2'd1;
      cnt <= cnt + 3'(push) - 3'(pop);
      if (res_valid && res_ready) res_v <= 1'b0;
      if (pop) begin
        if (h_last) begin
          res   <= sum;
          res_v <= 1'b1;
        end else begin
          acc <= sum;
        end
      end
    end
  end

endmodule
