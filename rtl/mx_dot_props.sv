// Protocol properties for mx_dot (contracts/mx_dot.md), bound into every mx_dot instance.
// Used by formal/mx_dot.sby (SymbiYosys + yosys-slang) and, with --assert, by the UVM simulation.
//
//   p_out_stable       a stalled output (out_valid && !out_ready) keeps out_valid and out_fp32 next cycle
//                      unless reset is asserted
//   p_no_spurious_out  an output handshake only happens when an accepted transaction is outstanding since reset
//   p_reset_clears     out_valid and in_ready are low while rst_n is low, and out_valid is low on the cycle after
//   p_bounded_latency  with out_ready high and no reset, a transaction accepted at edge t gives out_valid at t+LAT
//
// h_* are helper invariants tying the outstanding count to the design's state; they make the safety properties
// inductive. Everything is gated by seen_reset: the contract requires a reset before use.
module mx_dot_props #(parameter int ARCH = 1) (
  input logic        clk,
  input logic        rst_n,
  input logic        in_valid,
  input logic        in_ready,
  input logic        out_valid,
  input logic        out_ready,
  input logic [31:0] out_fp32,
  input logic        s1_v,
  input logic        o_v,
  input logic [1:0]  n_front,
  input logic        front_ok
);
  localparam int LAT = (ARCH == 1) ? 2 : 6;

  /* verilator lint_off PROCASSINIT */  // initial values define the formal initial state
  logic       seen_reset = 1'b0;
  logic [2:0] outstanding = '0;
  wire        in_hs  = in_valid && in_ready;
  wire        out_hs = out_valid && out_ready;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      seen_reset  <= 1'b1;
      outstanding <= '0;
    end else begin
      outstanding <= outstanding + 3'(in_hs) - 3'(out_hs);
    end
  end

  wire [2:0] held = 3'(n_front) + 3'(s1_v) + 3'(o_v);

  // History registers (the pinned yosys-slang rejects concurrent-SVA implication and repetition, so each property is
  // a clocked immediate assertion over explicit history; the same file runs unchanged in Verilator).
  logic        past_stall = 1'b0;  // previous edge: seen_reset && out_valid && !out_ready
  logic [31:0] past_data;
  logic        past_rst = 1'b0;    // previous edge: !rst_n
  logic [LAT:1] lat_track = '0;    // lat_track[i]: accepted i edges ago with out_ready (and rst_n) high since
  logic [1:0]  stall_run = '0;     // consecutive stalled edges, saturating at 3
  logic        past_busy = 1'b0;   // previous edge: held >= 2

  always_ff @(posedge clk) begin
    past_stall <= seen_reset && out_valid && !out_ready;
    past_data  <= out_fp32;
    past_rst   <= !rst_n;
    lat_track  <= {lat_track[LAT-1:1] & {(LAT-1){rst_n && out_ready}}, seen_reset && in_hs && out_ready};
    stall_run  <= (seen_reset && rst_n && out_valid && !out_ready) ? (stall_run == 2'd3 ? 2'd3 : stall_run + 2'd1)
                                                                    : 2'd0;
    past_busy  <= seen_reset && rst_n && held >= 3'd2;
  end

  always_ff @(posedge clk) begin
    if (seen_reset && rst_n) h_count: assert (outstanding == held);
    if (seen_reset)          h_front: assert (front_ok);

    if (past_stall) p_out_stable: assert (!rst_n || (out_valid && out_fp32 == past_data));

    if (seen_reset && out_hs) p_no_spurious_out: assert (outstanding != 3'd0);

    if (!rst_n)   p_reset_clears_now:  assert (!out_valid && !in_ready);
    if (past_rst) p_reset_clears_next: assert (!out_valid);

`ifndef MXP_SAFETY_ONLY
    if (lat_track[LAT] && rst_n) p_bounded_latency: assert (out_valid);
`endif

    // reachability (formal cover mode; simulation coverage)
    c_stall3:     cover (stall_run == 2'd3);
    c_full:       cover (seen_reset && rst_n && held == ((ARCH == 1) ? 3'd3 : 3'd4));
    c_reset_busy: cover (past_busy && !rst_n);
    c_latency:    cover (lat_track[LAT] && rst_n && out_valid);
  end
endmodule

bind mx_dot mx_dot_props #(.ARCH(ARCH)) u_props (.*);
