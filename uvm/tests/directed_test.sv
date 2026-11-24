// Every directed vector, back to back, out_ready always high.
class directed_test extends mx_base_test;
  `uvm_component_utils(directed_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
  virtual function void set_knobs();
    cfg.vec = "vectors/directed.vec";
    cfg.ready_mode = READY_ALWAYS;
    cfg.gap_max = 0;
  endfunction
endclass
