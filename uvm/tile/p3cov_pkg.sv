// Phase-3 functional coverage counters shared by the bound protocol probe (p3cov_bind.sv) and the UVM
// environment. tile_cov prints every counter as "[P3COV] <bin> <count>". Data bins (dot8.*, acc.*) are not
// counted here: tools/coverage_report_tile.py classifies them from the jobs the scoreboard checked.
// dut_inflight and c_pkt are the probe's view of the DUT, so a test can wait for a real reset state (M6).
package p3cov_pkg;
  int unsigned hits[string];
  logic [11:0] dut_inflight;   // pend is 11 bits; +1 for a k-step in progress
  bit          c_pkt;

  function automatic void hit(string bin);
    if (hits.exists(bin)) hits[bin]++;
    else hits[bin] = 1;
  endfunction

  function automatic void publish(logic [11:0] inflight, bit pkt);
    dut_inflight = inflight;
    c_pkt = pkt;
  endfunction
endpackage
