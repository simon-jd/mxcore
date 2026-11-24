// Resets asserted while results are in flight: alternately with exactly one and with two or more accepted
// transactions pending, reset lengths 1..3 cycles. The scoreboard drops pending transactions on reset; the
// output monitor checks out_valid stays low during and right after reset; results accepted afterwards must match.
class reset_inflight_test extends mx_base_test;
  `uvm_component_utils(reset_inflight_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
  virtual function void set_knobs();
    cfg.vec = "vectors/random_s1.vec";
    cfg.max_items = 3000;
    cfg.ready_mode = READY_BURSTY;
    cfg.stall_min = 1;
    cfg.stall_max = 6;
    cfg.gap_max = 2;
    cfg.gap_zero_pct = 70;
    cfg.n_resets = 40;
  endfunction
  virtual task stimulus(mx_file_seq seq);
    bit done = 0;
    fork
      begin seq.start(env.in_agent.sqr); done = 1; end
      begin
        for (int i = 0; i < cfg.n_resets && !done; i++) begin
          int unsigned want = (i % 2 == 0) ? 1 : 2;
          repeat ($urandom_range(20, 60)) @(posedge cfg.vif.clk);
          while (!done && (i % 2 == 0 ? env.sb.pending() != 1 : env.sb.pending() < want))
            @(posedge cfg.vif.clk);
          if (done) break;
          #1 env.rst.pulse($urandom_range(1, 3));
        end
      end
    join
  endtask
  function void check_phase(uvm_phase phase);
    super.check_phase(phase);
    if (env.sb.n_resets < 2) `uvm_error("TEST", $sformatf("only %0d resets issued", env.sb.n_resets))
    if (env.sb.n_dropped == 0) `uvm_error("TEST", "no in-flight transaction was dropped by a reset")
  endfunction
endclass
