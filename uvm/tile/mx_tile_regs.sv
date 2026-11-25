// UVM register model of the mx_tile_axi CSR block (contracts/mx_tile.md section 5). Included by mx_tile_pkg.sv.
// Fields: configure(parent, size, lsb, access, volatile, reset, has_reset, is_rand, individually_accessible).

class mx_reg_id extends uvm_reg;
  `uvm_object_utils(mx_reg_id)
  uvm_reg_field id;
  function new(string name = "ID"); super.new(name, 32, UVM_NO_COVERAGE); endfunction
  virtual function void build();
    id = uvm_reg_field::type_id::create("id");
    id.configure(this, 32, 0, "RO", 0, 32'h4D585431, 1, 0, 1);
  endfunction
endclass

class mx_reg_config extends uvm_reg;
  `uvm_object_utils(mx_reg_config)
  uvm_reg_field fmt, rows, cols;
  function new(string name = "CONFIG"); super.new(name, 32, UVM_NO_COVERAGE); endfunction
  virtual function void build();
    fmt  = uvm_reg_field::type_id::create("fmt");
    rows = uvm_reg_field::type_id::create("rows");
    cols = uvm_reg_field::type_id::create("cols");
    fmt.configure(this, 2, 0, "RO", 0, FMT, 1, 0, 0);
    rows.configure(this, 4, 4, "RO", 0, 4, 1, 0, 0);
    cols.configure(this, 4, 8, "RO", 0, 4, 1, 0, 0);
  endfunction
endclass

class mx_reg_ctrl extends uvm_reg;
  `uvm_object_utils(mx_reg_ctrl)
  rand uvm_reg_field enable;
  uvm_reg_field soft_reset;  // write 1: one-cycle pulse; reads 0 (WO: never compared)
  function new(string name = "CTRL"); super.new(name, 32, UVM_NO_COVERAGE); endfunction
  virtual function void build();
    enable     = uvm_reg_field::type_id::create("enable");
    soft_reset = uvm_reg_field::type_id::create("soft_reset");
    enable.configure(this, 1, 0, "RW", 0, 0, 1, 1, 0);
    soft_reset.configure(this, 1, 1, "WO", 0, 0, 1, 0, 0);
  endfunction
endclass

class mx_reg_kminus1 extends uvm_reg;
  `uvm_object_utils(mx_reg_kminus1)
  // KB-1 is [9:0]; modelled as one field per byte because UVM predicts byte enables per field (a field is updated
  // only as a whole), while the RTL honours WSTRB per byte.
  rand uvm_reg_field kb_m1_lo, kb_m1_hi;
  function new(string name = "KMINUS1"); super.new(name, 32, UVM_NO_COVERAGE); endfunction
  virtual function void build();
    kb_m1_lo = uvm_reg_field::type_id::create("kb_m1_lo");
    kb_m1_hi = uvm_reg_field::type_id::create("kb_m1_hi");
    kb_m1_lo.configure(this, 8, 0, "RW", 0, 0, 1, 1, 0);
    kb_m1_hi.configure(this, 2, 8, "RW", 0, 0, 1, 1, 0);
  endfunction
endclass

class mx_reg_status extends uvm_reg;
  `uvm_object_utils(mx_reg_status)
  uvm_reg_field busy, out_pending;
  function new(string name = "STATUS"); super.new(name, 32, UVM_NO_COVERAGE); endfunction
  virtual function void build();
    busy        = uvm_reg_field::type_id::create("busy");
    out_pending = uvm_reg_field::type_id::create("out_pending");
    busy.configure(this, 1, 0, "RO", 1, 0, 1, 0, 0);
    out_pending.configure(this, 1, 1, "RO", 1, 0, 1, 0, 0);
  endfunction
endclass

class mx_reg_jobs extends uvm_reg;
  `uvm_object_utils(mx_reg_jobs)
  uvm_reg_field count;
  function new(string name = "JOBS"); super.new(name, 32, UVM_NO_COVERAGE); endfunction
  virtual function void build();
    count = uvm_reg_field::type_id::create("count");
    count.configure(this, 32, 0, "RO", 1, 0, 1, 0, 1);
  endfunction
endclass

class mx_reg_err extends uvm_reg;
  `uvm_object_utils(mx_reg_err)
  uvm_reg_field a_tlast, b_tlast;
  function new(string name = "ERR"); super.new(name, 32, UVM_NO_COVERAGE); endfunction
  virtual function void build();
    a_tlast = uvm_reg_field::type_id::create("a_tlast");
    b_tlast = uvm_reg_field::type_id::create("b_tlast");
    a_tlast.configure(this, 1, 0, "W1C", 1, 0, 1, 0, 0);
    b_tlast.configure(this, 1, 1, "W1C", 1, 0, 1, 0, 0);
  endfunction
endclass

class mx_tile_regs extends uvm_reg_block;
  `uvm_object_utils(mx_tile_regs)
  mx_reg_id      id;
  mx_reg_config  config_r;
  rand mx_reg_ctrl    ctrl;
  rand mx_reg_kminus1 kminus1;
  mx_reg_status  status;
  mx_reg_jobs    jobs;
  mx_reg_err     err;
  function new(string name = "mx_tile_regs"); super.new(name, UVM_NO_COVERAGE); endfunction

  virtual function void build();
    id       = mx_reg_id::type_id::create("ID");
    config_r = mx_reg_config::type_id::create("CONFIG");
    ctrl     = mx_reg_ctrl::type_id::create("CTRL");
    kminus1  = mx_reg_kminus1::type_id::create("KMINUS1");
    status   = mx_reg_status::type_id::create("STATUS");
    jobs     = mx_reg_jobs::type_id::create("JOBS");
    err      = mx_reg_err::type_id::create("ERR");
    id.configure(this);       id.build();
    config_r.configure(this); config_r.build();
    ctrl.configure(this);     ctrl.build();
    kminus1.configure(this);  kminus1.build();
    status.configure(this);   status.build();
    jobs.configure(this);     jobs.build();
    err.configure(this);      err.build();
    default_map = create_map("map", 'h0, 4, UVM_LITTLE_ENDIAN, 1);
    default_map.add_reg(id,       'h00, "RO");
    default_map.add_reg(config_r, 'h04, "RO");
    default_map.add_reg(ctrl,     'h08, "RW");
    default_map.add_reg(kminus1,  'h0C, "RW");
    default_map.add_reg(status,   'h10, "RO");
    default_map.add_reg(jobs,     'h14, "RO");
    default_map.add_reg(err,      'h18, "RW");
    // Bit-bashing CTRL would pulse SOFT_RESET (which also clears ENABLE): CTRL is checked by csr_access_test's own
    // ENABLE write/read instead.
    // NO_REG_BIT_BASH_TEST (not NO_REG_TESTS) so csr_hw_reset_test still checks CTRL's reset value.
    uvm_resource_db#(bit)::set({"REG::", ctrl.get_full_name()}, "NO_REG_BIT_BASH_TEST", 1, this);
    lock_model();
  endfunction
endclass
