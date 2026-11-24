// Random vectors (seed-1 file), random input gaps, out_ready 50 %.
class random_test extends mx_base_test;
  `uvm_component_utils(random_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
  virtual function void set_knobs();
    cfg.vec = "vectors/random_s1.vec";
    cfg.max_items = 20000;
    cfg.ready_mode = READY_P50;
    cfg.gap_max = 3;
    cfg.gap_zero_pct = 60;
  endfunction
endclass
