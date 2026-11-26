// Protocol properties for mx_dot8, bound into every mx_dot8 instance: the mx_dot properties of rtl/mx_dot_props.sv
// (contracts/mx_dot.md handshake, which mx_dot8 keeps) restated for mx_dot8's internals.
// Used by formal/mx_dot8.sby (SymbiYosys + yosys-slang) and, with --assert, by the UVM and cocotb simulations.
//
//   p_out_stable       a stalled output (out_valid && !out_ready) keeps out_valid and out_fp32 next cycle
//                      unless reset is asserted
//   p_no_spurious_out  an output handshake only happens when an accepted transaction is outstanding since reset
//   p_reset_clears     out_valid and in_ready are low while rst_n is low, and out_valid is low on the cycle after
//   p_bounded_latency  with out_ready high and no reset, a transaction accepted at edge t gives out_valid at t+LAT
//   p_capacity         at most CAPACITY transactions are held (skid + stage 0 + stage 1 + output)
//
// LAT and CAPACITY are parameters so the formal stub (formal/mx_dot_stub_bind.sv) can bind the same properties
// at LAT 2 / capacity 3 and LAT 3 / capacity 4. The mx_dot8 bind below uses the defaults, 3 and 4.
// h_* are helper invariants (outstanding count = skid + stage 0 + stage 1 + output register; skid state) that make the
// safety properties inductive. Everything is gated by seen_reset: the contract requires a reset before use.
module mx_dot8_props #(
  parameter int LAT = 3,
  parameter int CAPACITY = 4
) (
  input logic        clk,
  input logic        rst_n,
  input logic        in_valid,
  input logic        in_ready,
  input logic        out_valid,
  input logic        out_ready,
  input logic [31:0] out_fp32,
  input logic        s0_v,
  input logic        s1_v,
  input logic        o_v,
  input logic        skid_v,
  input logic        rdy_q
);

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

  wire [2:0] held     = 3'(skid_v) + 3'(s0_v) + 3'(s1_v) + 3'(o_v);
  wire       front_ok = !(skid_v && rdy_q) && (!skid_v || o_v);  // a full skid stops acceptance; fills only on a stall

  // history registers (clocked immediate assertions over explicit history, as in mx_dot_props.sv)
  logic         past_stall = 1'b0;
  logic [31:0]  past_data;
  logic         past_rst = 1'b0;
  logic [LAT:1] lat_track = '0;
  logic [1:0]   stall_run = '0;
  logic         past_busy = 1'b0;
  logic         saw_lat = 1'b0;   // a bounded-latency check has already fired since reset
  /* verilator lint_on PROCASSINIT */

  always_ff @(posedge clk) begin
    past_stall <= seen_reset && out_valid && !out_ready;
    past_data  <= out_fp32;
    past_rst   <= !rst_n;
    lat_track  <= {lat_track[LAT-1:1] & {(LAT-1){rst_n && out_ready}}, seen_reset && in_hs && out_ready};
    stall_run  <= (seen_reset && rst_n && out_valid && !out_ready) ? (stall_run == 2'd3 ? 2'd3 : stall_run + 2'd1)
                                                                    : 2'd0;
    past_busy  <= seen_reset && rst_n && held >= 3'd2;
    if (!rst_n) saw_lat <= 1'b0;
    else if (lat_track[LAT] && out_valid) saw_lat <= 1'b1;
  end

  always_ff @(posedge clk) begin
    if (seen_reset && rst_n) h_count: assert (outstanding == held);
    if (seen_reset)          h_front: assert (front_ok);

    if (past_stall) p_out_stable: assert (!rst_n || (out_valid && out_fp32 == past_data));

    if (seen_reset && out_hs) p_no_spurious_out: assert (outstanding != 3'd0);

    if (!rst_n)   p_reset_clears_now:  assert (!out_valid && !in_ready);
    if (past_rst) p_reset_clears_next: assert (!out_valid);

    if (seen_reset && rst_n) p_capacity: assert (held <= 3'(CAPACITY));

`ifndef MXP_SAFETY_ONLY
    if (lat_track[LAT] && rst_n) p_bounded_latency: assert (out_valid);
`endif

    c_stall3:     cover (stall_run == 2'd3);
    c_full:       cover (seen_reset && rst_n && held == 3'(CAPACITY));
    c_reset_busy: cover (past_busy && !rst_n);
    c_latency:    cover (lat_track[LAT] && rst_n && out_valid);
    // Second firing of the latency condition: a later acceptance, not the empty-pipeline one.
    c_later_acc:  cover (saw_lat && lat_track[LAT] && rst_n && out_valid);
  end
endmodule

// The stub tasks compile this file without mx_dot8 (formal/mx_dot_stub_bind.sv binds the stub instead).
`ifndef MX_STUB_PROPS
bind mx_dot8 mx_dot8_props #(.LAT(3), .CAPACITY(4)) u_props (.*);
`endif
