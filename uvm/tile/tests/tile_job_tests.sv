// Job tests: jobs from vectors, timing randomised on A, B and C, CSR programmed through the register model.

class tile_directed_test extends tile_base_test;
  `uvm_component_utils(tile_directed_test)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual function void configure();
    cfg.tvec = $sformatf("vectors/p3/tile_f%0d_directed.tvec", FMT);
    cfg.p_gap = 30; cfg.a_gap_max = 3; cfg.b_gap_max = 3; cfg.c_p_ready = 70;
  endfunction
  virtual task body(); load_jobs(); run_jobs(jobs); run_kb_gt_64(); endtask
endclass

class tile_random_test extends tile_base_test;
  `uvm_component_utils(tile_random_test)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual function void configure();
    cfg.p_gap = 40; cfg.a_gap_max = 6; cfg.b_gap_max = 2; cfg.c_p_ready = 60;
  endfunction
  virtual task body();
    tile_job h1[$], h2[$];
    bit done;
    load_jobs();
    // first half: A slower than B; second half: B slower than A
    foreach (jobs[i]) if (i < jobs.size() / 2) h1.push_back(jobs[i]); else h2.push_back(jobs[i]);
    fork
      begin
        run_jobs(h1);
        cfg.a_gap_max = 2; cfg.b_gap_max = 6;
        run_jobs(h2);
        done = 1;
      end
      // ENABLE dropped for a while at random points (inputs pause, results keep draining), always restored
      while (!done) begin
        clk_n($urandom_range(600, 150));
        if (!done) begin
          reg_write(env.regs.ctrl, 0);
          clk_n($urandom_range(40, 3));
          reg_write(env.regs.ctrl, 1);
        end
      end
    join
  endtask
endclass

// Directed FP8/FP4 corner blocks (model/gen_vectors8.py corner_tile): KB=1 jobs with 4 corner blocks on the
// diagonal, run back to back with the C side mostly ready.
class tile_corner_test extends tile_base_test;
  `uvm_component_utils(tile_corner_test)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual function void configure();
    cfg.tvec = $sformatf("vectors/p3/tile_f%0d_corner.tvec", FMT);
    cfg.p_gap = 5; cfg.a_gap_max = 1; cfg.b_gap_max = 1; cfg.c_p_ready = 85;
  endfunction
  virtual task body(); load_jobs(); run_jobs(jobs); endtask
endclass

class tile_backpressure_test extends tile_base_test;
  `uvm_component_utils(tile_backpressure_test)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual function void configure();
    cfg.njobs = 80;
    cfg.p_gap = 10; cfg.a_gap_max = 2; cfg.b_gap_max = 2;
    cfg.c_p_ready = 90; cfg.c_stall_pm = 15; cfg.c_stall_min = 20; cfg.c_stall_max = 300;
  endfunction
  virtual task body(); load_jobs(); run_jobs(jobs); endtask
endclass

// aresetn drops every in-flight job, including a C packet already on m_axis_c. SOFT_RESET drops jobs that are
// not yet presented and keeps a presented packet through its 16 beats and TLAST. Drivers withdraw a cut job.
class tile_reset_test extends tile_base_test;
  `uvm_component_utils(tile_reset_test)
  int unsigned n_resets = 24;
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual function void configure();
    cfg.njobs = 150;
    cfg.p_gap = 30; cfg.c_p_ready = 70;
  endfunction
  task one_reset(int kind);
    // Covergroup only. The probe owns reset.* and reads DUT inflight at the edge, not the scoreboard queue.
    env.cov.sample_reset(kind, p3cov_pkg::dut_inflight);
    if (kind == 1) soft_reset(); else hw_reset($urandom_range(6, 1));
  endtask
  virtual task body();
    bit done = 0;
    int unsigned saved_ready;
    load_jobs();
    saved_ready = env.c_ag.cfg.p_ready;
    fork
      begin run_jobs(jobs); done = 1; end
      for (int n = 0; n < n_resets && !done; n++) begin
        int unsigned w = $urandom_range(1200, 100);
        for (int c = 0; c < w && !done; c++) clk_n(1);
        // n % 3 == 0: hold C until the DUT has >= 2 jobs in flight. Kind is n % 2, so both kinds get one.
        // n == 1 is soft: hold C until a packet is presented, so SOFT_RESET lands during that packet.
        if (!done && (n % 3 == 0 || n == 1)) begin
          env.c_ag.cfg.p_ready = 0;
          for (int c = 0; c < 20000 && !done; c++) begin
            if (n % 3 == 0 && p3cov_pkg::dut_inflight >= 2) break;
            if (n == 1 && p3cov_pkg::c_pkt) break;
            clk_n(1);
          end
        end
        // n == 2 (hard) and n == 5 (soft): a long A/B gap with C stalled keeps inflight == 1 while the
        // soft-reset register write is in flight, so the edge still sees one job.
        if (!done && (n == 2 || n == 5)) begin
          int stable = 0;
          env.c_ag.cfg.p_ready = 0;
          cfg.p_gap = 100;
          cfg.a_gap_max = 800;
          cfg.b_gap_max = 800;
          for (int c = 0; c < 20000 && !done && stable < 8; c++) begin
            clk_n(1);
            if (p3cov_pkg::dut_inflight == 1) stable++;
            else stable = 0;
          end
        end
        if (!done) one_reset(n % 2);
        env.c_ag.cfg.p_ready = saved_ready;
        cfg.p_gap = 30;
        cfg.a_gap_max = 3;
        cfg.b_gap_max = 3;
      end
    join
    env.c_ag.cfg.p_ready = saved_ready;
    drain();
    check_jobs_reg();
    // resets while idle: DUT inflight is 0, not the scoreboard queue
    for (int c = 0; c < 1000 && p3cov_pkg::dut_inflight != 0; c++) clk_n(1);
    one_reset(1);
    one_reset(0);
    // and a final job after both
    jobs = jobs[0:1];
    run_jobs(jobs);
  endtask
endclass

// TLAST errors: the job still completes; ERR is predicted, mirrored with check, then cleared with W1C.
class tile_err_test extends tile_base_test;
  `uvm_component_utils(tile_err_test)
  function new(string name, uvm_component parent); super.new(name, parent); endfunction
  virtual function void configure();
    cfg.tvec = $sformatf("vectors/p3/tile_f%0d_directed.tvec", FMT);
    cfg.p_gap = 20; cfg.c_p_ready = 80;
  endfunction

  // ERR's fields are volatile (hardware sets them), and mirror(UVM_CHECK) skips volatile fields, so the read value
  // is compared here explicitly (mutant p3_csr_err_w1s showed the mirror check was vacuous).
  task check_err(bit [1:0] exp);
    uvm_reg_data_t v;
    reg_read(env.regs.err, v);
    if (v[1:0] !== exp) `uvm_error("ERR", $sformatf("ERR read %02b, expected %02b", v[1:0], exp))
    void'(env.regs.err.predict(exp));
  endtask

  task one(tile_job j, int a_at, int b_at, bit [1:0] clear);
    tile_job q[$];
    bit [1:0] e;
    j.a_last_at = a_at;
    j.b_last_at = b_at;
    e = j.err_bits();
    q.push_back(j);
    run_jobs(q);
    drain();
    check_err(e);
    reg_write(env.regs.err, clear);      // W1C: the predictor clears the written-1 bits in the mirror
    check_err(e & ~clear);
    if ((e & ~clear) != 0) begin reg_write(env.regs.err, 3); check_err(0); end
    `uvm_info("ERR", $sformatf("job %0d kb %0d a_last_at %0d b_last_at %0d: ERR %0b checked", j.idx, j.kb, a_at,
                               b_at, e), UVM_LOW)
  endtask

  virtual task body();
    tile_job k1, kn[$];
    load_jobs();
    foreach (jobs[i]) if (jobs[i].kb == 1 && k1 == null) k1 = jobs[i]; else if (jobs[i].kb >= 3) kn.push_back(jobs[i]);
    if (k1 == null || kn.size() < 4) `uvm_fatal("ERR", "directed file lacks KB=1 / KB>=3 jobs")
    one(kn[0], 0, kn[0].kb - 1, 2'b01);              // A TLAST early
    one(kn[1], kn[1].kb - 1, -1, 2'b10);             // B TLAST missing
    one(kn[2], -1, 1, 2'b01);                        // both wrong; clear A only, then B
    one(k1, -1, 0, 2'b11);                           // KB=1, A TLAST missing
    one(kn[3], kn[3].kb - 1, kn[3].kb - 1, 2'b11);   // clean job: ERR stays 0
  endtask
endclass
