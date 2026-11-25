// Phase-3 functional coverage: named bin counters shared by the bound RTL probes (p3cov_bind.sv) and the UVM
// environment. tile_cov prints every counter as "[P3COV] <bin> <count>" at the end of a test;
// tools/coverage_report_tile.py adds them up over the tests of one FMT and checks them against the plan
// (docs/coverage_plan.md, "Phase 3").
package p3cov_pkg;
  int unsigned hits[string];
  function automatic void hit(string bin);
    if (hits.exists(bin)) hits[bin]++;
    else hits[bin] = 1;
  endfunction
endpackage
