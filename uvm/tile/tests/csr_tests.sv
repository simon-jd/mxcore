// Register-model tests. uvm_reg_access_seq needs a backdoor (HDL paths, which need the DPI that UVM_NO_DPI turns
// off), so csr_access_test uses uvm_reg_bit_bash_seq (frontdoor only) plus its own CTRL, strobe and SLVERR checks.

class csr_hw_reset_test extends tile_base_test;
  `uvm_component_utils(csr_hw_reset_test)
  function new(string name, uvm_component parent); super.new(name, parent); min_words = 0; endfunction
  virtual task body();
    uvm_reg_hw_reset_seq seq = uvm_reg_hw_reset_seq::type_id::create("seq");
    seq.model = env.regs;
    seq.start(null);
  endtask
endclass

class csr_access_test extends tile_base_test;
  `uvm_component_utils(csr_access_test)
  function new(string name, uvm_component parent); super.new(name, parent); min_words = 0; endfunction

  task mirror_chk(uvm_reg r);
    uvm_status_e st;
    r.mirror(st, UVM_CHECK);
  endtask

  virtual task body();
    uvm_reg_bit_bash_seq bash = uvm_reg_bit_bash_seq::type_id::create("bash");
    bit [31:0] d;
    bit [1:0] resp;
    bit [7:0] um[4] = '{8'h1C, 8'h20, 8'h80, 8'hFC};
    bash.model = env.regs;
    bash.start(null);
    // CTRL (excluded from bit-bashing): ENABLE is RW, SOFT_RESET reads 0
    reg_write(env.regs.ctrl, 1); mirror_chk(env.regs.ctrl);
    reg_write(env.regs.ctrl, 0); mirror_chk(env.regs.ctrl);
    // KMINUS1 byte strobes, through raw AXI-Lite writes (the predictor applies the byte enables)
    reg_write(env.regs.kminus1, 'h3FF);
    d = 'h0000_0155; raw(1, 'h0C, d, resp, 4'b0010); mirror_chk(env.regs.kminus1);   // -> 0x1FF
    d = 'h0000_0000; raw(1, 'h0C, d, resp, 4'b0001); mirror_chk(env.regs.kminus1);   // -> 0x100
    d = 'hFFFF_FFFF; raw(1, 'h0C, d, resp, 4'b1100); mirror_chk(env.regs.kminus1);   // unchanged
    // JOBS is RO (bit bash skips it as volatile): a write answers OKAY and leaves the count alone
    d = 'hFFFF_FFFF; raw(1, 'h14, d, resp);
    if (resp != OKAY) `uvm_error("CSR", $sformatf("write JOBS: resp %0d, expected OKAY", resp))
    raw(0, 'h14, d, resp);
    if (resp != OKAY || d != 0) `uvm_error("CSR", $sformatf("JOBS after write: resp %0d data %08h", resp, d))
    // unmapped addresses answer SLVERR on both channels
    foreach (um[i]) begin
      bit [7:0] a = um[i];
      d = 'hA5A5_A5A5; raw(1, a, d, resp);
      if (resp != SLVERR) `uvm_error("CSR", $sformatf("write %02h: resp %0d, expected SLVERR", a, resp))
      raw(0, a, d, resp);
      if (resp != SLVERR) `uvm_error("CSR", $sformatf("read %02h: resp %0d, expected SLVERR", a, resp))
    end
    // nothing above changed the mapped registers
    mirror_chk(env.regs.id); mirror_chk(env.regs.config_r); mirror_chk(env.regs.kminus1);
  endtask
endclass
