// Formal-only cover of a later acceptance on mx_dot. rtl/mx_dot_props.sv is frozen, so the cover cannot live
// there. Compiled only by the bmc and cover tasks in formal/mx_dot.sby.
// c_later_acc is the second firing of the same condition as c_latency: the back-to-back acceptance for ARCH=1,
// and the next block (one acceptance every 4 cycles) for ARCH=0.
module mx_dot_later_cover #(parameter int ARCH = 1) (
  input logic clk,
  input logic rst_n,
  input logic in_valid,
  input logic in_ready,
  input logic out_valid,
  input logic out_ready
);
  localparam int LAT = (ARCH == 1) ? 2 : 6;

  /* verilator lint_off PROCASSINIT */
  logic         seen_reset = 1'b0;
  logic         saw_lat = 1'b0;
  logic [LAT:1] lat_track = '0;
  /* verilator lint_on PROCASSINIT */

  wire in_hs = in_valid && in_ready;

  always_ff @(posedge clk) begin
    if (!rst_n) seen_reset <= 1'b1;
    lat_track <= {lat_track[LAT-1:1] & {(LAT-1){rst_n && out_ready}}, seen_reset && in_hs && out_ready};
    if (!rst_n) saw_lat <= 1'b0;
    else if (lat_track[LAT] && rst_n && out_valid) saw_lat <= 1'b1;
  end

  always_ff @(posedge clk) begin
    c_later_acc: cover (saw_lat && lat_track[LAT] && rst_n && out_valid);
  end
endmodule

bind mx_dot mx_dot_later_cover #(.ARCH(ARCH)) u_later (.*);
