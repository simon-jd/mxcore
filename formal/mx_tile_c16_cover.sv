// Formal-only cover of a 16th C beat, the antecedent of p_results_le_jobs (refactor review I3).
// The property stays in rtl/mx_tile_axi_props.sv. This cover is compiled by the tile cover task and by
// tile_bmc_stub_f0; the cover log records the step, and the BMC depth is past that step.
module mx_tile_c16_cover (
  input logic aclk,
  input logic aresetn,
  input logic rst_n,
  input logic job_sent
);
  /* verilator lint_off PROCASSINIT */
  logic seen_reset = 1'b0;
  /* verilator lint_on PROCASSINIT */

  always_ff @(posedge aclk) begin
    if (!aresetn) seen_reset <= 1'b1;
  end

  always_ff @(posedge aclk) begin
    c_16th_c: cover (seen_reset && rst_n && job_sent);
  end
endmodule

bind mx_tile_axi mx_tile_c16_cover u_c16 (.*);
