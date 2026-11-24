// UVM environment for mx_dot: file-driven sequences (expected values come only from the vector files written by
// model/gen_vectors.py), timing-only randomisation, in-order scoreboard, functional coverage.
package mx_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"

  typedef enum int {READY_ALWAYS, READY_P50, READY_BURSTY, READY_LONG} ready_mode_e;

  // ----------------------------------------------------------------------------------------------------------
  // Configuration / knobs (set by the test, overridable by plusargs)
  // ----------------------------------------------------------------------------------------------------------
  class mx_cfg extends uvm_object;
    `uvm_object_utils(mx_cfg)
    virtual mx_dot_if vif;
    string       vec        = "vectors/directed.vec";
    int unsigned max_items  = 0;    // 0 = whole file
    int unsigned gap_max    = 0;    // inter-transaction gap, cycles
    int unsigned gap_zero_pct = 100; // percentage of back-to-back transactions
    ready_mode_e ready_mode = READY_ALWAYS;
    int unsigned stall_min  = 1;    // BURSTY / LONG stall lengths
    int unsigned stall_max  = 8;
    int unsigned long_stall_min = 50;
    int unsigned long_stall_pct = 10;  // LONG: share of stalls that are >= long_stall_min
    int unsigned n_resets   = 0;    // reset_inflight_test: resets issued while transactions are in flight
    int unsigned drain_timeout = 20000;
    function new(string name = "mx_cfg");
      super.new(name);
    endfunction
    function void copy_knobs(mx_cfg o);
      vif = o.vif; vec = o.vec; max_items = o.max_items; gap_max = o.gap_max; gap_zero_pct = o.gap_zero_pct;
      ready_mode = o.ready_mode; stall_min = o.stall_min; stall_max = o.stall_max;
      long_stall_min = o.long_stall_min; long_stall_pct = o.long_stall_pct; n_resets = o.n_resets;
      drain_timeout = o.drain_timeout;
    endfunction
    function void apply_plusargs();
      int unsigned v;
      string s;
      if ($value$plusargs("VEC=%s", s)) vec = s;
      if ($value$plusargs("N=%d", v)) max_items = v;
      if ($value$plusargs("RESETS=%d", v)) n_resets = v;
    endfunction
  endclass

  // ----------------------------------------------------------------------------------------------------------
  // Transaction
  // ----------------------------------------------------------------------------------------------------------
  class mx_item extends uvm_sequence_item;
    `uvm_object_utils(mx_item)
    bit [127:0]  a, b;
    bit [7:0]    sa, sb;
    bit [31:0]   expected;   // from the vector file
    bit [31:0]   actual;     // observed
    int unsigned line;       // line number in the vector file
    int unsigned gap;        // idle cycles before driving
    bit          is_reset;   // monitor marker: reset seen this cycle
    function new(string name = "mx_item");
      super.new(name);
    endfunction
    function string key();
      return $sformatf("%032h%02h%032h%02h", a, sa, b, sb);
    endfunction
    function string convert2string();
      return $sformatf("line %0d a=%032h sa=%02h b=%032h sb=%02h exp=%08h", line, a, sa, b, sb, expected);
    endfunction
  endclass

  // timing knobs randomised under constraints
  class mx_gap;
    rand bit          zero;
    rand int unsigned gap;
    int unsigned max_gap, zero_pct;
    constraint c_zero { zero dist {1'b1 := zero_pct, 1'b0 := 100 - zero_pct}; }
    constraint c_gap  { max_gap == 0 -> zero; zero -> gap == 0; !zero -> gap inside {[1:max_gap]}; }
  endclass

  class mx_stall;
    rand bit          long_one;
    rand int unsigned len;
    int unsigned smin, smax, lmin, lpct;
    constraint c_long { long_one dist {1'b1 := lpct, 1'b0 := 100 - lpct}; }
    constraint c_len  { long_one -> len inside {[lmin:lmin + 30]}; !long_one -> len inside {[smin:smax]}; }
  endclass

  function automatic string fp32_str(bit [31:0] v);
    return $sformatf("%08h(s=%0d e=%02h m=%06h)", v, v[31], v[30:23], v[22:0]);
  endfunction

  // ----------------------------------------------------------------------------------------------------------
  // Expected-value table: filled by the sequence from the vector file, looked up by the scoreboard
  // ----------------------------------------------------------------------------------------------------------
  class mx_expect_db extends uvm_object;
    `uvm_object_utils(mx_expect_db)
    bit [31:0]   exp_of[string];
    int unsigned line_of[string];
    function new(string name = "mx_expect_db");
      super.new(name);
    endfunction
  endclass

  // ----------------------------------------------------------------------------------------------------------
  // Sequence: one item per vector line
  // ----------------------------------------------------------------------------------------------------------
  class mx_file_seq extends uvm_sequence #(mx_item);
    `uvm_object_utils(mx_file_seq)
    mx_cfg       cfg;
    mx_expect_db db;
    int unsigned n_sent;
    function new(string name = "mx_file_seq");
      super.new(name);
    endfunction

    task body();
      int fd, n, lineno;
      string line;
      bit [127:0] a, b;
      bit [7:0] sa, sb;
      bit [31:0] e;
      mx_gap g = new;
      g.max_gap = cfg.gap_max;
      g.zero_pct = cfg.gap_max == 0 ? 100 : cfg.gap_zero_pct;
      fd = $fopen(cfg.vec, "r");
      if (fd == 0) `uvm_fatal("SEQ", {"cannot open vector file ", cfg.vec})
      lineno = 0;
      while (!$feof(fd) && (cfg.max_items == 0 || n_sent < cfg.max_items)) begin
        line = "";
        if ($fgets(line, fd) == 0) break;
        lineno++;
        if (line.len() < 77 || line.substr(0, 0) == "#") continue;
        n = $sscanf(line, "%h %h %h %h %h", a, sa, b, sb, e);
        if (n != 5) `uvm_fatal("SEQ", $sformatf("%s:%0d: bad line", cfg.vec, lineno))
        req = mx_item::type_id::create("req");
        req.a = a; req.sa = sa; req.b = b; req.sb = sb; req.expected = e; req.line = lineno;
        if (!g.randomize()) `uvm_fatal("SEQ", "gap randomize failed")
        req.gap = g.gap;
        db.exp_of[req.key()] = e;
        db.line_of[req.key()] = lineno;
        start_item(req);
        finish_item(req);
        n_sent++;
      end
      $fclose(fd);
      `uvm_info("SEQ", $sformatf("sent %0d items from %s", n_sent, cfg.vec), UVM_LOW)
    endtask
  endclass

  // ----------------------------------------------------------------------------------------------------------
  // Input agent: driver + monitor
  // ----------------------------------------------------------------------------------------------------------
  class mx_driver extends uvm_driver #(mx_item);
    `uvm_component_utils(mx_driver)
    virtual mx_dot_if vif;
    function new(string name, uvm_component parent);
      super.new(name, parent);
    endfunction
    task run_phase(uvm_phase phase);
      bit acc;
      vif.in_valid = 1'b0;
      vif.a_elems = '0; vif.b_elems = '0; vif.a_scale = '0; vif.b_scale = '0;
      @(posedge vif.clk); #1;
      forever begin
        seq_item_port.get_next_item(req);
        vif.in_valid = 1'b0;
        repeat (req.gap) begin @(posedge vif.clk); #1; end
        vif.in_valid = 1'b1;
        vif.a_elems = req.a; vif.a_scale = req.sa; vif.b_elems = req.b; vif.b_scale = req.sb;
        do begin
          @(negedge vif.clk);
          acc = vif.rst_n && vif.in_ready;
          @(posedge vif.clk); #1;
        end while (!acc);
        vif.in_valid = 1'b0;
        seq_item_port.item_done();
      end
    endtask
  endclass

  class mx_in_monitor extends uvm_monitor;
    `uvm_component_utils(mx_in_monitor)
    virtual mx_dot_if vif;
    uvm_analysis_port #(mx_item) ap;
    function new(string name, uvm_component parent);
      super.new(name, parent);
      ap = new("ap", this);
    endfunction
    task run_phase(uvm_phase phase);
      mx_item t;
      forever begin
        @(negedge vif.clk);
        if (vif.rst_n !== 1'b1) begin
          t = mx_item::type_id::create("rst");
          t.is_reset = 1;
          ap.write(t);
        end else if (vif.in_valid && vif.in_ready) begin
          t = mx_item::type_id::create("in");
          t.a = vif.a_elems; t.sa = vif.a_scale; t.b = vif.b_elems; t.sb = vif.b_scale;
          ap.write(t);
        end
      end
    endtask
  endclass

  class mx_in_agent extends uvm_agent;
    `uvm_component_utils(mx_in_agent)
    uvm_sequencer #(mx_item) sqr;
    mx_driver     drv;
    mx_in_monitor mon;
    function new(string name, uvm_component parent);
      super.new(name, parent);
    endfunction
    function void build_phase(uvm_phase phase);
      sqr = uvm_sequencer#(mx_item)::type_id::create("sqr", this);
      drv = mx_driver::type_id::create("drv", this);
      mon = mx_in_monitor::type_id::create("mon", this);
    endfunction
    function void connect_phase(uvm_phase phase);
      drv.seq_item_port.connect(sqr.seq_item_export);
    endfunction
  endclass

  // ----------------------------------------------------------------------------------------------------------
  // Output agent: out_ready driver (backpressure patterns) + monitor (handshakes, stability, reset checks)
  // ----------------------------------------------------------------------------------------------------------
  class mx_ready_driver extends uvm_component;
    `uvm_component_utils(mx_ready_driver)
    virtual mx_dot_if vif;
    mx_cfg cfg;
    function new(string name, uvm_component parent);
      super.new(name, parent);
    endfunction
    task run_phase(uvm_phase phase);
      mx_stall st = new;
      int unsigned on_len;
      st.smin = cfg.stall_min; st.smax = cfg.stall_max;
      st.lmin = cfg.long_stall_min;
      st.lpct = cfg.ready_mode == READY_LONG ? cfg.long_stall_pct : 0;
      vif.out_ready = 1'b1;
      @(posedge vif.clk); #1;
      forever begin
        case (cfg.ready_mode)
          READY_ALWAYS: begin vif.out_ready = 1'b1; @(posedge vif.clk); #1; end
          READY_P50:    begin vif.out_ready = $urandom_range(0, 1); @(posedge vif.clk); #1; end
          default: begin  // BURSTY / LONG: ready bursts, then a constrained-random stall
            on_len = $urandom_range(1, 24);
            vif.out_ready = 1'b1;
            repeat (on_len) begin @(posedge vif.clk); #1; end
            if (!st.randomize()) `uvm_fatal("RDY", "stall randomize failed")
            vif.out_ready = 1'b0;
            repeat (st.len) begin @(posedge vif.clk); #1; end
          end
        endcase
      end
    endtask
  endclass

  class mx_out_monitor extends uvm_monitor;
    `uvm_component_utils(mx_out_monitor)
    virtual mx_dot_if vif;
    uvm_analysis_port #(mx_item) ap;
    function new(string name, uvm_component parent);
      super.new(name, parent);
      ap = new("ap", this);
    endfunction
    task run_phase(uvm_phase phase);
      mx_item t;
      bit stalled = 0, prev_rst = 0;
      bit [31:0] held;
      forever begin
        @(negedge vif.clk);
        if (vif.rst_n !== 1'b1 || prev_rst) begin
          if (vif.out_valid === 1'b1) `uvm_error("OUTMON", "out_valid high during reset or on the cycle after it")
          stalled = 0;
        end else begin
          if (stalled && (vif.out_valid !== 1'b1 || vif.out_fp32 !== held))
            `uvm_error("OUTMON", $sformatf("output changed during stall: %08h -> valid=%b %08h", held,
                                           vif.out_valid, vif.out_fp32))
          if (vif.out_valid && vif.out_ready) begin
            t = mx_item::type_id::create("out");
            t.actual = vif.out_fp32;
            ap.write(t);
          end
          stalled = vif.out_valid && !vif.out_ready;
          held = vif.out_fp32;
        end
        prev_rst = (vif.rst_n !== 1'b1);
      end
    endtask
  endclass

  // reset generator: initial reset plus on-demand pulses (driven 1 ns after the edge like the other drivers)
  class mx_reset_driver extends uvm_component;
    `uvm_component_utils(mx_reset_driver)
    virtual mx_dot_if vif;
    function new(string name, uvm_component parent);
      super.new(name, parent);
    endfunction
    task pulse(int unsigned cycles);
      vif.rst_n = 1'b0;
      repeat (cycles) begin @(posedge vif.clk); #1; end
      vif.rst_n = 1'b1;
    endtask
    task run_phase(uvm_phase phase);
      vif.rst_n = 1'b0;
      repeat (4) @(posedge vif.clk);
      #1 vif.rst_n = 1'b1;
    endtask
  endclass

  // ----------------------------------------------------------------------------------------------------------
  // Scoreboard: in-order compare; reset flushes accepted-but-undelivered transactions
  // ----------------------------------------------------------------------------------------------------------
  `uvm_analysis_imp_decl(_in)
  `uvm_analysis_imp_decl(_out)

  class mx_scoreboard extends uvm_scoreboard;
    `uvm_component_utils(mx_scoreboard)
    uvm_analysis_imp_in  #(mx_item, mx_scoreboard) in_imp;
    uvm_analysis_imp_out #(mx_item, mx_scoreboard) out_imp;
    uvm_analysis_port #(mx_item) matched_ap;  // checked transactions (inputs + actual) to coverage
    mx_expect_db db;
    mx_item q[$];
    int unsigned n_in, n_out, n_ok, n_bad, n_dropped, n_resets;
    bit in_reset;
    function new(string name, uvm_component parent);
      super.new(name, parent);
      in_imp = new("in_imp", this);
      out_imp = new("out_imp", this);
      matched_ap = new("matched_ap", this);
    endfunction
    function int unsigned pending();
      return q.size();
    endfunction
    function void write_in(mx_item t);
      if (t.is_reset) begin
        if (!in_reset) n_resets++;
        n_dropped += q.size();
        q.delete();
        in_reset = 1;
        return;
      end
      in_reset = 0;
      if (!db.exp_of.exists(t.key())) begin
        `uvm_error("SB", {"accepted input not in the vector file: ", t.key()})
        return;
      end
      t.expected = db.exp_of[t.key()];
      t.line = db.line_of[t.key()];
      q.push_back(t);
      n_in++;
    endfunction
    function void write_out(mx_item o);
      mx_item t;
      n_out++;
      if (q.size() == 0) begin
        `uvm_error("SB", $sformatf("spurious output %s", fp32_str(o.actual)))
        return;
      end
      t = q.pop_front();
      t.actual = o.actual;
      if (t.actual === t.expected) n_ok++;
      else begin
        n_bad++;
        if (n_bad <= 10)
          `uvm_error("SB", $sformatf("mismatch #%0d: %s\n    expected %s\n    actual   %s", n_bad,
                                     t.convert2string(), fp32_str(t.expected), fp32_str(t.actual)))
      end
      matched_ap.write(t);
    endfunction
    function void check_phase(uvm_phase phase);
      if (q.size() != 0) `uvm_error("SB", $sformatf("%0d accepted transactions never produced a result", q.size()))
      if (n_bad != 0) `uvm_error("SB", $sformatf("%0d mismatches", n_bad))
      if (n_ok == 0) `uvm_error("SB", "no results compared")
    endfunction
    function void report_phase(uvm_phase phase);
      `uvm_info("SB", $sformatf("accepted=%0d outputs=%0d ok=%0d mismatches=%0d dropped_by_reset=%0d resets=%0d",
                                n_in, n_out, n_ok, n_bad, n_dropped, n_resets), UVM_NONE)
    endfunction
  endclass

  // ----------------------------------------------------------------------------------------------------------
  // Coverage (docs/coverage_plan.md). Classification only; expected values are never computed here.
  // ----------------------------------------------------------------------------------------------------------
  typedef enum int {R_NAN, R_ZERO_CANCEL, R_ZERO_ALLZERO, R_NORMAL, R_SUBNORMAL, R_SIGNED_ZERO, R_INF} res_class_e;

  class mx_coverage extends uvm_subscriber #(mx_item);
    `uvm_component_utils(mx_coverage)
    virtual mx_dot_if vif;
    // sampled fields
    res_class_e  rc;
    bit          res_sign;
    int          tie;        // 0 none, 1 rounds up, 2 rounds down
    int          nan_side;   // 0 none, 1 A, 2 B, 3 both
    int          smax;       // 0 other, 1 +4608, 2 -4608
    int unsigned stall_len;
    int unsigned inflight_at_reset;
    bit          b2b;

    covergroup cg_result;
      cp_class: coverpoint rc;
      cp_sign_zero: coverpoint res_sign iff (rc == R_SIGNED_ZERO) { bins pos = {0}; bins neg = {1}; }
      cp_sign_inf: coverpoint res_sign iff (rc == R_INF) { bins pos = {0}; bins neg = {1}; }
      cp_tie: coverpoint tie { bins up = {1}; bins down = {2}; }
      cp_nan_side: coverpoint nan_side { bins a_only = {1}; bins b_only = {2}; bins both = {3}; }
      cp_smax: coverpoint smax { bins pos = {1}; bins neg = {2}; }
    endgroup

    covergroup cg_stall;
      cp_len: coverpoint stall_len { bins s1_2 = {[1:2]}; bins s3_49 = {[3:49]}; bins s50_up = {[50:$]}; }
    endgroup

    covergroup cg_reset;
      cp_inflight: coverpoint inflight_at_reset { bins none = {0}; bins one = {1}; bins two_plus = {[2:$]}; }
    endgroup

    covergroup cg_accept;
      cp_b2b: coverpoint b2b { bins back_to_back = {1}; bins after_gap = {0}; }
    endgroup

    function new(string name, uvm_component parent);
      super.new(name, parent);
      cg_result = new;
      cg_stall = new;
      cg_reset = new;
      cg_accept = new;
    endfunction

    static function int q_of(bit [3:0] c);
      int m[8] = '{0, 1, 2, 3, 4, 6, 8, 12};
      return c[3] ? -m[c[2:0]] : m[c[2:0]];
    endfunction

    // result classification from the checked transaction
    function void write(mx_item t);
      int s, mag, e9, r;
      bit allzero = 1;
      bit [31:0] v = t.expected;
      s = 0;
      for (int i = 0; i < 32; i++) begin
        int p = q_of(t.a[4*i +: 4]) * q_of(t.b[4*i +: 4]);
        s += p;
        if (p != 0) allzero = 0;
      end
      e9 = t.sa + t.sb;
      nan_side = (t.sa == 8'hFF ? 1 : 0) + (t.sb == 8'hFF ? 2 : 0);
      smax = s == 4608 ? 1 : (s == -4608 ? 2 : 0);
      res_sign = v[31];
      if (nan_side != 0) rc = R_NAN;
      else if (s == 0) rc = allzero ? R_ZERO_ALLZERO : R_ZERO_CANCEL;
      else if (v[30:23] == 8'hFF) rc = R_INF;
      else if (v[30:23] != 0) rc = R_NORMAL;
      else if (v[22:0] != 0) rc = R_SUBNORMAL;
      else rc = R_SIGNED_ZERO;
      // exact tie between two subnormal neighbours: |S|·2^(e9-107) has fraction exactly 1/2
      tie = 0;
      mag = s < 0 ? -s : s;
      if (nan_side == 0 && s != 0 && e9 < 107 && e9 > 93) begin
        r = 107 - e9;
        if (((mag >> (r - 1)) & 1) == 1 && (mag & ((1 << (r - 1)) - 1)) == 0)
          tie = ((mag >> r) & 1) ? 1 : 2;
      end
      cg_result.sample();
    endfunction

    // protocol coverage straight from the pins
    task run_phase(uvm_phase phase);
      int unsigned stall = 0, inflight = 0;
      bit prev_acc = 0, in_rst = 0;
      forever begin
        @(negedge vif.clk);
        if (vif.rst_n !== 1'b1) begin
          if (!in_rst) begin inflight_at_reset = inflight; cg_reset.sample(); end
          in_rst = 1; inflight = 0; stall = 0; prev_acc = 0;
          continue;
        end
        in_rst = 0;
        if (vif.out_valid && !vif.out_ready) stall++;
        else if (stall != 0) begin stall_len = stall; cg_stall.sample(); stall = 0; end
        if (vif.out_valid && vif.out_ready) inflight--;
        if (vif.in_valid && vif.in_ready) begin
          inflight++;
          b2b = prev_acc;
          cg_accept.sample();
          prev_acc = 1;
        end else prev_acc = 0;
      end
    endtask

    function void report_phase(uvm_phase phase);
      `uvm_info("COV", $sformatf("result %0.1f%%  stall %0.1f%%  reset %0.1f%%  accept %0.1f%%",
                                 cg_result.get_coverage(), cg_stall.get_coverage(), cg_reset.get_coverage(),
                                 cg_accept.get_coverage()), UVM_NONE)
    endfunction
  endclass

  // ----------------------------------------------------------------------------------------------------------
  // Environment
  // ----------------------------------------------------------------------------------------------------------
  class mx_env extends uvm_env;
    `uvm_component_utils(mx_env)
    mx_cfg          cfg;
    mx_expect_db    db;
    mx_in_agent     in_agent;
    mx_ready_driver rdy;
    mx_out_monitor  out_mon;
    mx_reset_driver rst;
    mx_scoreboard   sb;
    mx_coverage     cov;
    function new(string name, uvm_component parent);
      super.new(name, parent);
    endfunction
    function void build_phase(uvm_phase phase);
      if (!uvm_config_db#(mx_cfg)::get(this, "", "cfg", cfg)) `uvm_fatal("ENV", "no cfg")
      db = mx_expect_db::type_id::create("db");
      in_agent = mx_in_agent::type_id::create("in_agent", this);
      rdy = mx_ready_driver::type_id::create("rdy", this);
      out_mon = mx_out_monitor::type_id::create("out_mon", this);
      rst = mx_reset_driver::type_id::create("rst", this);
      sb = mx_scoreboard::type_id::create("sb", this);
      cov = mx_coverage::type_id::create("cov", this);
    endfunction
    function void connect_phase(uvm_phase phase);
      in_agent.drv.vif = cfg.vif;
      in_agent.mon.vif = cfg.vif;
      rdy.vif = cfg.vif; rdy.cfg = cfg;
      out_mon.vif = cfg.vif;
      rst.vif = cfg.vif;
      cov.vif = cfg.vif;
      sb.db = db;
      in_agent.mon.ap.connect(sb.in_imp);
      out_mon.ap.connect(sb.out_imp);
      sb.matched_ap.connect(cov.analysis_export);
    endfunction
  endclass

  // ----------------------------------------------------------------------------------------------------------
  // Base test: build cfg from knobs, run the file sequence, drain, report
  // ----------------------------------------------------------------------------------------------------------
  class mx_base_test extends uvm_test;
    `uvm_component_utils(mx_base_test)
    mx_cfg cfg;
    mx_env env;
    function new(string name, uvm_component parent);
      super.new(name, parent);
    endfunction
    virtual function void set_knobs();
    endfunction
    function void build_phase(uvm_phase phase);
      cfg = mx_cfg::type_id::create("cfg");
      if (!uvm_config_db#(virtual mx_dot_if)::get(this, "", "vif", cfg.vif)) `uvm_fatal("TEST", "no vif")
      set_knobs();
      cfg.apply_plusargs();
      uvm_config_db#(mx_cfg)::set(this, "env", "cfg", cfg);
      env = mx_env::type_id::create("env", this);
    endfunction
    virtual task stimulus(mx_file_seq seq);
      seq.start(env.in_agent.sqr);
    endtask
    task run_phase(uvm_phase phase);
      mx_file_seq seq = mx_file_seq::type_id::create("seq");
      int unsigned t;
      phase.raise_objection(this);
      seq.cfg = cfg;
      seq.db = env.db;
      wait (cfg.vif.rst_n === 1'b1);
      stimulus(seq);
      t = 0;
      while (env.sb.pending() != 0 && t < cfg.drain_timeout) begin @(posedge cfg.vif.clk); t++; end
      repeat (20) @(posedge cfg.vif.clk);
      phase.drop_objection(this);
    endtask
    function void report_phase(uvm_phase phase);
      uvm_report_server rs = uvm_report_server::get_server();
      int errs = rs.get_severity_count(UVM_ERROR) + rs.get_severity_count(UVM_FATAL);
      `uvm_info("TEST", $sformatf("%s %s vec=%s", get_type_name(), errs == 0 ? "MXDOT TEST PASSED" :
                                  "MXDOT TEST FAILED", cfg.vec), UVM_NONE)
    endfunction
  endclass

endpackage
