// UVM environment for mx_tile_axi: jobs from vectors/p3/tile_f<FMT>_*.tvec, AXI4-Stream A/B masters, C slave,
// AXI4-Lite agent with the register model (frontdoor, explicit prediction), scoreboard, coverage, base test.
`ifndef FMT
  `define FMT 1
`endif
package mx_tile_pkg;
  import uvm_pkg::*;
  import axis_pkg::*;
  import axil_pkg::*;
  `include "uvm_macros.svh"

  localparam int FMT = `FMT;
  localparam int EW  = (FMT == 0) ? 128 : 256;
  localparam int BW  = EW + 8;

  `include "mx_tile_regs.sv"

  // ---------------------------------------------------------------- jobs
  class tile_job extends uvm_object;
    `uvm_object_utils(tile_job)
    int         idx;
    int         kb;
    string      name;
    axis_data_t a[$], b[$];
    bit [31:0]  c[16];
    // TLAST injection: step index carrying TLAST (-1: never). Default kb-1 (correct).
    int         a_last_at, b_last_at;
    // 0: the test built this job. The scoreboard still checks C, and the offline report does not classify it.
    bit         in_file = 1;
    function new(string name = "tile_job"); super.new(name); endfunction
    function bit [1:0] err_bits();
      return {b_last_at != kb - 1, a_last_at != kb - 1};
    endfunction
  endclass

  // .tvec format: contracts/mx_tile.md section 6
  function automatic void read_tvec(string path, ref tile_job q[$]);
    int fd, n, kb;
    string line, tag;
    tile_job j;
    logic [255:0] e[8];
    logic [7:0]   s[8];
    axis_data_t   va, vb;
    fd = $fopen(path, "r");
    if (fd == 0) begin `uvm_fatal("TVEC", {"cannot open ", path}) return; end
    while ($fgets(line, fd)) begin
      if (line.len() < 2 || line[0] == "#") continue;
      if (line[0] == "j") begin
        j = tile_job::type_id::create("job");
        n = $sscanf(line, "j %d", kb);
        j.kb = kb;
        j.idx = q.size();
        j.a_last_at = kb - 1;
        j.b_last_at = kb - 1;
        j.name = (line[line.len() - 1] == "\n") ? line.substr(0, line.len() - 2) : line;
        q.push_back(j);
      end else if (line[0] == "k") begin
        n = $sscanf(line, "k %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h",
                    e[0], s[0], e[1], s[1], e[2], s[2], e[3], s[3], e[4], s[4], e[5], s[5], e[6], s[6], e[7], s[7]);
        if (n != 16) `uvm_fatal("TVEC", {"bad k line: ", line})
        va = '0; vb = '0;
        for (int k = 0; k < 4; k++) begin
          va |= axis_data_t'({s[k], e[k][EW-1:0]}) << (k * BW);
          vb |= axis_data_t'({s[4+k], e[4+k][EW-1:0]}) << (k * BW);
        end
        q[$].a.push_back(va);
        q[$].b.push_back(vb);
      end else if (line[0] == "c") begin
        j = q[$];
        n = $sscanf(line, "c %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h", j.c[0], j.c[1], j.c[2], j.c[3],
                    j.c[4], j.c[5], j.c[6], j.c[7], j.c[8], j.c[9], j.c[10], j.c[11], j.c[12], j.c[13], j.c[14], j.c[15]);
        if (n != 16 || j.a.size() != j.kb) `uvm_fatal("TVEC", $sformatf("bad job %0d in %s", j.idx, path))
      end
    end
    $fclose(fd);
  endfunction

  class tile_cfg extends uvm_object;
    `uvm_object_utils(tile_cfg)
    string       tvec;
    int unsigned njobs = 0;               // 0: all jobs of the file
    int unsigned p_gap = 30;              // % of beats preceded by idle cycles
    int unsigned a_gap_max = 3, b_gap_max = 3;
    int unsigned c_p_ready = 70, c_stall_pm = 0, c_stall_min = 20, c_stall_max = 200;
    bit          pipeline_k = 1;          // write the next job's KMINUS1 while the current job runs
    function new(string name = "tile_cfg"); super.new(name); endfunction
  endclass

  // ---------------------------------------------------------------- scoreboard
  class tile_sb extends uvm_component;
    `uvm_component_utils(tile_sb)
    uvm_analysis_imp #(axis_item, tile_sb) c_imp;
    axis_ctl     ctl;
    tile_job     exp[$];
    int unsigned beat, jobs_since_reset, jobs_checked, words, dropped_jobs;
    string       tvec;
    function new(string name, uvm_component parent); super.new(name, parent); c_imp = new("c_imp", this); endfunction

    function void push(tile_job j, int unsigned epoch);
      if (epoch == ctl.epoch) exp.push_back(j);
    endfunction

    function void flush();
      dropped_jobs += exp.size();
      exp.delete();
      beat = 0;
      jobs_since_reset = 0;
    endfunction

    // After SOFT_RESET the monitor has already published a beat that transferred in the pulse (negedge inside
    // the pulse, before the write returns). presented is m_axis_c TVALID after the edge that ends the pulse.
    function void keep_presented(bit presented);
      jobs_since_reset = 0;
      if (presented) begin
        if (exp.size() == 0)
          `uvm_error("SB", "SOFT_RESET left a C packet the scoreboard does not expect")
        else begin
          dropped_jobs += exp.size() - 1;
          exp = exp[0:0];
        end
      end else begin
        if (beat != 0)
          `uvm_error("SB", $sformatf("SOFT_RESET cut a presented C packet at beat %0d", beat))
        dropped_jobs += exp.size();
        exp.delete();
        beat = 0;
      end
    endfunction

    function void write(axis_item it);
      tile_job j;
      if (ctl.hard_reset) return;
      if (exp.size() == 0) begin `uvm_error("SB", $sformatf("unexpected C beat %08h", it.data[31:0])) return; end
      j = exp[0];
      if (it.data[31:0] !== j.c[beat])
        `uvm_error("SB", $sformatf("job %0d (%s) C[%0d][%0d]: got %08h expected %08h", j.idx, j.name, beat / 4,
                                   beat % 4, it.data[31:0], j.c[beat]))
      if (it.last !== (beat == 15))
        `uvm_error("SB", $sformatf("job %0d beat %0d: TLAST %0d", j.idx, beat, it.last))
      words++;
      beat++;
      if (beat == 16) begin
        void'(exp.pop_front());
        beat = 0;
        jobs_since_reset++;
        jobs_checked++;
        // Offline coverage counts a file job only: the report classifies dot8.* and acc.* from the file and index.
        if (j.in_file) $display("[SB] checked %s %0d", tvec, j.idx);
      end
    endfunction
  endclass

  // ---------------------------------------------------------------- coverage
  `uvm_analysis_imp_decl(_csr)
  `uvm_analysis_imp_decl(_stall)
  class tile_cov extends uvm_component;
    `uvm_component_utils(tile_cov)
    uvm_analysis_imp_csr #(axil_item, tile_cov) csr_imp;
    uvm_analysis_imp_stall #(int, tile_cov)     stall_imp;
    int unsigned kb, err, stall, addr, wr, resp, rkind, inflight, skew;

    covergroup cg_job;
      cp_kb: coverpoint kb { bins one = {1}; bins few = {[2:3]}; bins mid = {[4:15]}; bins many = {[16:1024]}; }
      cp_err: coverpoint err { bins none = {0}; bins a = {1}; bins b = {2}; bins both = {3}; }
    endgroup
    covergroup cg_stall;
      cp_len: coverpoint stall { bins one = {1}; bins short = {[2:7]}; bins mid = {[8:63]}; bins long = {[64:$]}; }
    endgroup
    covergroup cg_csr;
      cp_addr: coverpoint addr { bins regs[] = {[0:6]}; bins unmapped = {[7:63]}; }
      cp_wr: coverpoint wr;
      cp_resp: coverpoint resp { bins okay = {0}; bins slverr = {2}; }
      x_addr_wr: cross cp_addr, cp_wr;
    endgroup
    covergroup cg_reset;
      cp_kind: coverpoint rkind { bins aresetn = {0}; bins soft_rst = {1}; }
      cp_inflight: coverpoint inflight { bins idle = {0}; bins one = {1}; bins more = {[2:$]}; }
      x_kind_inflight: cross cp_kind, cp_inflight;
    endgroup
    // skew: cycles the earlier stream waited for the other at a k-step: 0 together, 1..2 A first, 3..4 B first
    covergroup cg_skew;
      cp_skew: coverpoint skew { bins same = {0}; bins a_short = {1}; bins a_long = {2}; bins b_short = {3};
                                 bins b_long = {4}; }
    endgroup

    function new(string name, uvm_component parent);
      super.new(name, parent);
      csr_imp = new("csr_imp", this);
      stall_imp = new("stall_imp", this);
      cg_job = new(); cg_stall = new(); cg_csr = new(); cg_reset = new(); cg_skew = new();
    endfunction
    function void write_csr(axil_item it);
      string names[7] = '{"ID", "CONFIG", "CTRL", "KMINUS1", "STATUS", "JOBS", "ERR"};
      addr = it.addr[7:2]; wr = it.write; resp = it.resp;
      cg_csr.sample();
      if (resp == 3) return;  // aborted by reset: no response
      if (addr < 7 && resp == 0) p3cov_pkg::hit({it.write ? "csr.wr." : "csr.rd.", names[addr]});
      if (addr >= 7 && resp == 2) begin
        if (it.write) p3cov_pkg::hit("csr.slverr_wr"); else p3cov_pkg::hit("csr.slverr_rd");
      end
    endfunction
    function void write_stall(int n);
      stall = n; cg_stall.sample();
      if (n >= 3) p3cov_pkg::hit("axi.c_stall_ge_3");
      if (n >= 50) p3cov_pkg::hit("axi.c_stall_ge_50");
    endfunction
    function void sample_job(int k, bit [1:0] e); kb = k; err = e; cg_job.sample(); endfunction
    // Named reset.* bins are counted by the bound probe from DUT state. Sampling here as well would double-count.
    function void sample_reset(int kind, int n);
      rkind = kind; inflight = n; cg_reset.sample();
    endfunction
    function void sample_skew(int wa, int wb);
      skew = (wa == 0 && wb == 0) ? 0 : (wa != 0) ? ((wa < 4) ? 1 : 2) : ((wb < 4) ? 3 : 4);
      cg_skew.sample();
      if (skew == 0) p3cov_pkg::hit("axi.a_b_same_cycle");
      else if (skew <= 2) p3cov_pkg::hit("axi.a_first");
      else p3cov_pkg::hit("axi.b_first");
    endfunction
    function void report_phase(uvm_phase phase);
      foreach (p3cov_pkg::hits[b]) $display("[P3COV] %s %0d", b, p3cov_pkg::hits[b]);
      `uvm_info("COV", $sformatf("job %.1f%% stall %.1f%% csr %.1f%% reset %.1f%% skew %.1f%%",
                                 cg_job.get_coverage(), cg_stall.get_coverage(), cg_csr.get_coverage(),
                                 cg_reset.get_coverage(), cg_skew.get_coverage()), UVM_NONE)
    endfunction
  endclass

  // ---------------------------------------------------------------- env
  class tile_env extends uvm_env;
    `uvm_component_utils(tile_env)
    tile_cfg   cfg;
    axis_ctl   ctl;
    axis_agent a_ag, b_ag, c_ag;
    axil_agent l_ag;
    mx_tile_regs     regs;
    reg2axil_adapter adapter;
    uvm_reg_predictor #(axil_item) pred;
    tile_sb    sb;
    tile_cov   cov;
    virtual axis_if avif, bvif;
    virtual axil_if lvif;
    function new(string name, uvm_component parent); super.new(name, parent); endfunction

    function void build_phase(uvm_phase phase);
      axis_cfg ac;
      if (cfg == null) cfg = tile_cfg::type_id::create("cfg");
      ctl = axis_ctl::type_id::create("ctl");
      a_ag = axis_agent::type_id::create("a_ag", this);
      b_ag = axis_agent::type_id::create("b_ag", this);
      c_ag = axis_agent::type_id::create("c_ag", this);
      a_ag.cfg = axis_cfg::type_id::create("a_cfg");
      b_ag.cfg = axis_cfg::type_id::create("b_cfg");
      ac = axis_cfg::type_id::create("c_cfg");
      ac.master = 0;
      ac.p_ready = cfg.c_p_ready;
      ac.stall_pm = cfg.c_stall_pm;
      ac.stall_min = cfg.c_stall_min;
      ac.stall_max = cfg.c_stall_max;
      c_ag.cfg = ac;
      a_ag.ctl = ctl; b_ag.ctl = ctl; c_ag.ctl = ctl;
      l_ag = axil_agent::type_id::create("l_ag", this);
      regs = mx_tile_regs::type_id::create("regs");
      regs.build();
      adapter = reg2axil_adapter::type_id::create("adapter");
      pred = uvm_reg_predictor#(axil_item)::type_id::create("pred", this);
      sb = tile_sb::type_id::create("sb", this);
      cov = tile_cov::type_id::create("cov", this);
      sb.ctl = ctl;
      if (!uvm_config_db#(virtual axis_if)::get(this, "a_ag", "vif", avif)) `uvm_fatal("ENV", "no A vif")
      if (!uvm_config_db#(virtual axis_if)::get(this, "b_ag", "vif", bvif)) `uvm_fatal("ENV", "no B vif")
      if (!uvm_config_db#(virtual axil_if)::get(this, "l_ag", "vif", lvif)) `uvm_fatal("ENV", "no AXI-Lite vif")
    endfunction

    function void connect_phase(uvm_phase phase);
      regs.default_map.set_sequencer(l_ag.sqr, adapter);
      regs.default_map.set_auto_predict(0);
      pred.map = regs.default_map;
      pred.adapter = adapter;
      l_ag.mon.ap.connect(pred.bus_in);
      l_ag.mon.ap.connect(cov.csr_imp);
      c_ag.mon.ap.connect(sb.c_imp);
      c_ag.mon.stall_ap.connect(cov.stall_imp);
    endfunction

    // A/B join skew for coverage: how long one stream's TVALID waited for the other's before a k-step
    task run_phase(uvm_phase phase);
      int wa, wb;
      forever begin
        @(negedge avif.clk);
        if (avif.tvalid && avif.tready) begin cov.sample_skew(wa, wb); wa = 0; wb = 0; end
        else begin
          if (avif.tvalid && !bvif.tvalid) wa++;
          if (bvif.tvalid && !avif.tvalid) wb++;
        end
      end
    endtask
  endclass

  // ---------------------------------------------------------------- sequences
  class beats_seq extends uvm_sequence #(axis_item);
    `uvm_object_utils(beats_seq)
    tile_job     job;
    bit          is_b;
    int unsigned epoch, p_gap, gap_max;
    bit          first_done;
    function new(string name = "beats_seq"); super.new(name); endfunction
    task body();
      axis_item it;
      for (int s = 0; s < job.kb; s++) begin
        it = axis_item::type_id::create("it");
        start_item(it);
        it.data  = is_b ? job.b[s] : job.a[s];
        it.last  = (s == (is_b ? job.b_last_at : job.a_last_at));
        it.gap   = ($urandom_range(99) < p_gap) ? $urandom_range(gap_max, 1) : 0;
        it.epoch = epoch;
        it.job   = job.idx;
        it.step  = s;
        finish_item(it);
        if (s == 0) first_done = 1;
      end
    endtask
  endclass

  // raw AXI-Lite access (bypasses the register model; the predictor still sees it)
  class axil_raw_seq extends uvm_sequence #(axil_item);
    `uvm_object_utils(axil_raw_seq)
    bit write;
    bit [7:0] addr;
    bit [31:0] data;
    bit [3:0] strb = 4'hF;
    bit [1:0] resp;
    function new(string name = "axil_raw_seq"); super.new(name); endfunction
    task body();
      axil_item it = axil_item::type_id::create("it");
      start_item(it);
      it.write = write; it.addr = addr; it.data = data; it.strb = strb;
      it.aw_delay = $urandom_range(3); it.w_delay = $urandom_range(3);
      finish_item(it);
      resp = it.resp;
      data = it.data;
    endtask
  endclass

  // ---------------------------------------------------------------- base test
  class tile_base_test extends uvm_test;
    `uvm_component_utils(tile_base_test)
    tile_env env;
    tile_cfg cfg;
    tile_job jobs[$];
    int unsigned min_words = 1;    // a test that checks no C data sets 0
    function new(string name, uvm_component parent); super.new(name, parent); endfunction

    virtual function void configure(); endfunction   // tests set cfg fields here

    function void build_phase(uvm_phase phase);
      int unsigned v;
      string s;
      cfg = tile_cfg::type_id::create("cfg");
      cfg.tvec = $sformatf("vectors/p3/tile_f%0d_random_s1.tvec", FMT);
      configure();
      if ($value$plusargs("TVEC=%s", s)) cfg.tvec = s;
      if ($value$plusargs("NJOBS=%d", v)) cfg.njobs = v;
      env = tile_env::type_id::create("env", this);
      env.cfg = cfg;
    endfunction

    task clk_n(int n); repeat (n) @(posedge env.lvif.clk); #1; endtask

    function bit live(int unsigned e); return e == env.ctl.epoch && !env.ctl.in_reset; endfunction

    task reg_write(uvm_reg r, uvm_reg_data_t v, int unsigned e = 0, bit chk = 1);
      uvm_status_e st;
      r.write(st, v);
      if (st != UVM_IS_OK && chk && live(e)) `uvm_error("CSR", $sformatf("write %s failed", r.get_name()))
    endtask

    task reg_read(uvm_reg r, output uvm_reg_data_t v);
      uvm_status_e st;
      r.read(st, v);
      if (st != UVM_IS_OK) `uvm_error("CSR", $sformatf("read %s failed", r.get_name()))
    endtask

    task raw(bit write, bit [7:0] addr, inout bit [31:0] data, output bit [1:0] resp, input bit [3:0] strb = 4'hF);
      axil_raw_seq q = axil_raw_seq::type_id::create("raw");
      q.write = write; q.addr = addr; q.data = data; q.strb = strb;
      q.start(env.l_ag.sqr);
      data = q.data;
      resp = q.resp;
    endtask

    task hw_reset(int cycles = 5);
      env.ctl.in_reset = 1;
      env.ctl.hard_reset = 1;
      env.ctl.epoch++;
      env.sb.flush();
      env.lvif.aresetn = 1'b0;
      clk_n(cycles);
      env.lvif.aresetn = 1'b1;
      env.regs.reset();
      clk_n(2);
      env.ctl.hard_reset = 0;
      env.ctl.in_reset = 0;
    endtask

    task soft_reset();
      bit presented;
      env.ctl.in_reset = 1;
      env.ctl.epoch++;
      // hard_reset stays 0: the hold check and the scoreboard stay on. The pulse-cycle beat, if TREADY is high,
      // is published at the negedge inside the pulse, before reg_write returns (#1 after the ending edge).
      reg_write(env.regs.ctrl, 2, 0, 0);
      presented = env.c_ag.vif.tvalid === 1'b1;
      env.sb.keep_presented(presented);
      void'(env.regs.err.predict(0));
      void'(env.regs.jobs.predict(0));
      void'(env.regs.status.predict(presented ? 32'h2 : 32'h0));
      clk_n(3);
      env.ctl.in_reset = 0;
    endtask

    // Runs jobs back to back. CSR are (re)programmed through the register model after any reset; KMINUS1 for the
    // next job is written once the current job's first k-step has been taken (it is latched at job start).
    task run_jobs(tile_job q[$]);
      int unsigned prog_epoch = '1, e;
      int cur_k = -1;
      foreach (q[i]) begin
        beats_seq sa, sb_;
        while (env.ctl.in_reset) clk_n(1);
        e = env.ctl.epoch;
        if (e != prog_epoch) begin
          reg_write(env.regs.ctrl, 1, e);
          reg_write(env.regs.kminus1, q[i].kb - 1, e);
          cur_k = q[i].kb - 1;
          prog_epoch = e;
        end else if (cur_k != q[i].kb - 1) begin
          reg_write(env.regs.kminus1, q[i].kb - 1, e);
          cur_k = q[i].kb - 1;
        end
        if (!live(e)) continue;
        env.sb.push(q[i], e);
        env.cov.sample_job(q[i].kb, q[i].err_bits());
        sa = beats_seq::type_id::create("sa");
        sb_ = beats_seq::type_id::create("sb");
        sa.job = q[i]; sb_.job = q[i]; sb_.is_b = 1;
        sa.epoch = e; sb_.epoch = e;
        sa.p_gap = cfg.p_gap; sb_.p_gap = cfg.p_gap;
        sa.gap_max = cfg.a_gap_max; sb_.gap_max = cfg.b_gap_max;
        fork
          sa.start(env.a_ag.sqr);
          sb_.start(env.b_ag.sqr);
          if (cfg.pipeline_k && i + 1 < q.size() && q[i + 1].kb - 1 != cur_k) begin
            while (!sa.first_done && live(e)) clk_n(1);
            if (live(e)) begin
              reg_write(env.regs.kminus1, q[i + 1].kb - 1, e);
              cur_k = q[i + 1].kb - 1;
            end
          end
        join
      end
    endtask

    task drain(int unsigned max_cycles = 200000);
      int unsigned n = 0;
      while (env.sb.exp.size() != 0 && n < max_cycles) begin clk_n(1); n++; end
      if (env.sb.exp.size() != 0) `uvm_error("SB", $sformatf("%0d jobs still expected at the end", env.sb.exp.size()))
    endtask

    task check_jobs_reg();
      uvm_reg_data_t v;
      reg_read(env.regs.jobs, v);
      if (v != env.sb.jobs_since_reset)
        `uvm_error("SB", $sformatf("JOBS register %0d, scoreboard %0d", v, env.sb.jobs_since_reset))
      else `uvm_info("SB", $sformatf("JOBS register = %0d (matches)", v), UVM_LOW)
    endtask

    // tile_f*_random_s1.tvec already has KB 100 and KB 1024 (indexes 300 and 301). tile_random_test runs the
    // whole file, so those two starts hit tile.kb_gt_64. This job is the directed test's hit: one all-zero
    // KB = 65 (KMINUS1 = 64). Every element is 0, so each block dot is +0 and the 16 C words are +0
    // (model.tileref.tile_ref, FMT 0/1/2).
    task run_kb_gt_64();
      tile_job z = tile_job::type_id::create("kb65");
      tile_job q[$];
      z.kb = 65;
      z.in_file = 0;
      z.a_last_at = 64;
      z.b_last_at = 64;
      z.name = "kb65-zero";
      for (int k = 0; k < z.kb; k++) begin
        z.a.push_back('0);
        z.b.push_back('0);
      end
      q.push_back(z);
      run_jobs(q);
    endtask

    function void load_jobs();
      read_tvec(cfg.tvec, jobs);
      if (cfg.njobs != 0 && jobs.size() > cfg.njobs) jobs = jobs[0:cfg.njobs - 1];
      `uvm_info("TEST", $sformatf("%0d jobs from %s", jobs.size(), cfg.tvec), UVM_LOW)
    endfunction

    virtual task body(); endtask

    task run_phase(uvm_phase phase);
      phase.raise_objection(this);
      // Set after build: the scoreboard does not exist until the env's build_phase has run.
      env.sb.tvec = cfg.tvec;
      env.lvif.aresetn = 1'b0;
      hw_reset(5);
      body();
      drain();
      check_jobs_reg();
      clk_n(10);
      phase.drop_objection(this);
    endtask

    function void report_phase(uvm_phase phase);
      uvm_report_server rs = uvm_report_server::get_server();
      int errs = rs.get_severity_count(UVM_ERROR) + rs.get_severity_count(UVM_FATAL);
      `uvm_info("SB", $sformatf("jobs checked %0d, C words %0d, jobs dropped by reset %0d, beats withdrawn %0d",
                                env.sb.jobs_checked, env.sb.words, env.sb.dropped_jobs,
                                env.a_ag.drv.dropped + env.b_ag.drv.dropped), UVM_NONE)
      if (errs == 0 && env.sb.words >= min_words) `uvm_info("TEST", "MXTILE TEST PASSED", UVM_NONE)
      else `uvm_info("TEST", "MXTILE TEST FAILED", UVM_NONE)
    endfunction
  endclass
endpackage
