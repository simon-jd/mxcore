// Tag-FIFO occupancy for mx_pe, bound here so rtl/mx_pe.sv is not edited.
// cnt counts accepted k-steps that have not left the dot unit. Two-bit pointers: a count of 0 and a count
// of 4 both have wp == rp, and every other count is (wp - rp) mod 4.
// The capacity bound is the dot unit's holding capacity (3 for FMT 0, 4 for FMT 1 and 2).
//
// The encoding and the capacity bound are not k-inductive. An induction start can hold cnt == 4 with the
// dot empty and in_ready high, then accept, and cnt becomes 5 (tile_prove trace, g_row[3].g_col[3]).
// Reachable states do not: the dot refuses that accept. tile_bmc_f0 checks both from reset.
// They are compiled out of the prove tasks (MXT_INDUCTIVE_ONLY) and out of tile_bmc_stub_f0
// (MX_SKIP_PE_OCC). On that task the same asserts make BMC past a full pipeline not finish: step 21 was
// already at 6 minutes and still climbing, while the tile properties without them stay cheap.
// p_tag_fifo_count is the update rule. It is what the prove tasks check, and it is inductive.
module mx_pe_props #(parameter int FMT = 0) (
  input logic       clk,
  input logic       rst_n,
  input logic [2:0] cnt,
  input logic [1:0] wp,
  input logic [1:0] rp,
  input logic       push,
  input logic       pop
);
  localparam int CAP = (FMT == 0) ? 3 : 4;

  /* verilator lint_off PROCASSINIT */  // initial values define the formal initial state
  logic seen_reset = 1'b0;
`ifdef MXT_INDUCTIVE_ONLY
  logic       rst_q = 1'b0, push_q = 1'b0, pop_q = 1'b0;
  logic [2:0] cnt_q = '0;
  logic [1:0] wp_q = '0, rp_q = '0;
`endif
  /* verilator lint_on PROCASSINIT */

  always_ff @(posedge clk) begin
    if (!rst_n) seen_reset <= 1'b1;
`ifdef MXT_INDUCTIVE_ONLY
    rst_q  <= rst_n;
    push_q <= push;
    pop_q  <= pop;
    cnt_q  <= cnt;
    wp_q   <= wp;
    rp_q   <= rp;
`endif
  end

`ifndef MXT_INDUCTIVE_ONLY
  // BMC reads cnt, wp and rp. push and pop are the update inputs the prove tasks check.
  /* verilator lint_off UNUSEDSIGNAL */
  wire unused_hs = push ^ pop;
  /* verilator lint_on UNUSEDSIGNAL */
`endif

  always_ff @(posedge clk) begin
    if (seen_reset && rst_n) begin
`ifdef MXT_INDUCTIVE_ONLY
      // Occupancy counter tracks pushes and pops, and reset clears it.
      p_tag_fifo_count: assert (rst_q ? (cnt == cnt_q + 3'(push_q) - 3'(pop_q) &&
                                         wp  == wp_q + (push_q ? 2'd1 : 2'd0) &&
                                         rp  == rp_q + (pop_q  ? 2'd1 : 2'd0))
                                      : (cnt == '0 && wp == '0 && rp == '0));
`else
`ifndef MX_SKIP_PE_OCC
      // Encoding of that count in the pointers, and the dot unit's holding capacity.
      // tile_bmc_stub_f0 defines MX_SKIP_PE_OCC; tile_bmc_f0 checks these from reset.
      p_tag_fifo_occ: assert ((cnt == 3'd0 || cnt == 3'd4) ? wp == rp
                                                           : (cnt <= 3'd3 && cnt[1:0] == (wp - rp)));
      p_tag_fifo_cap: assert (cnt <= 3'(CAP));
`endif
`endif
    end
  end
endmodule

bind mx_pe mx_pe_props #(.FMT(FMT)) u_props (.*);
