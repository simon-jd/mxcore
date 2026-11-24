// Directed + random vectors under bursty out_ready with occasional stalls of 50+ cycles; inputs back to back.
class backpressure_test extends mx_base_test;
  `uvm_component_utils(backpressure_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
  virtual function void set_knobs();
    cfg.vec = "vectors/random_s1.vec";
    cfg.max_items = 5000;
    cfg.ready_mode = READY_LONG;
    cfg.stall_min = 1;
    cfg.stall_max = 10;
    cfg.long_stall_min = 50;
    cfg.long_stall_pct = 15;
    cfg.gap_max = 0;
    cfg.drain_timeout = 200000;
  endfunction
  virtual task stimulus(mx_file_seq seq);
    mx_file_seq d = mx_file_seq::type_id::create("dir");
    d.cfg = mx_cfg::type_id::create("dcfg");
    d.cfg.copy_knobs(cfg);
    d.cfg.vec = "vectors/directed.vec";
    d.cfg.max_items = 0;
    d.db = env.db;
    d.start(env.in_agent.sqr);
    seq.start(env.in_agent.sqr);
  endtask
endclass
