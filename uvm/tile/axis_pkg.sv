// AXI4-Stream UVM agent (written here; no external VIP). Master role: driver presents sequence items. Slave role:
// a ready generator drives TREADY. Both roles have a monitor that publishes accepted beats.
// Timing convention as in uvm/mx_pkg.sv: drive 1 ns after posedge, sample at negedge.
package axis_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"

  typedef logic [1055:0] axis_data_t;

  // Shared bench state. epoch is bumped before a reset takes effect; master drivers drop items from an older
  // epoch, so the upstream abandons a cut job. in_reset pauses the job thread for both resets. hard_reset is
  // aresetn only: the C monitor may see a stalled TVALID fall only then. SOFT_RESET is not a hard reset.
  class axis_ctl extends uvm_object;
    `uvm_object_utils(axis_ctl)
    int unsigned epoch;
    bit          in_reset;
    bit          hard_reset;
    function new(string name = "axis_ctl"); super.new(name); endfunction
  endclass

  class axis_item extends uvm_sequence_item;
    `uvm_object_utils(axis_item)
    axis_data_t  data;
    bit          last;
    int unsigned gap;      // idle cycles before the beat is presented (master)
    int unsigned epoch;
    int          job;      // job index, for messages
    int unsigned step;
    function new(string name = "axis_item"); super.new(name); endfunction
    function string convert2string();
      return $sformatf("job %0d step %0d last %0d data %0h", job, step, last, data[31:0]);
    endfunction
  endclass

  typedef uvm_sequencer #(axis_item) axis_sequencer;

  class axis_cfg extends uvm_object;
    `uvm_object_utils(axis_cfg)
    bit          master = 1;
    // slave ready generator: TREADY high with probability p_ready %; with probability stall_pm per mille per cycle a
    // long stall of stall_min..stall_max cycles starts.
    int unsigned p_ready = 100;
    int unsigned stall_pm = 0;
    int unsigned stall_min = 20, stall_max = 200;
    function new(string name = "axis_cfg"); super.new(name); endfunction
  endclass

  class axis_master_driver extends uvm_driver #(axis_item);
    `uvm_component_utils(axis_master_driver)
    virtual axis_if vif;
    axis_ctl ctl;
    int unsigned dropped;
    function new(string name, uvm_component parent); super.new(name, parent); endfunction

    task run_phase(uvm_phase phase);
      bit hs;
      vif.tvalid = 1'b0;
      vif.tlast  = 1'b0;
      vif.tdata  = '0;
      @(posedge vif.clk); #1;
      forever begin
        seq_item_port.try_next_item(req);
        if (req == null) begin
          vif.tvalid = 1'b0;
          @(posedge vif.clk); #1;
          continue;
        end
        if (req.epoch != ctl.epoch) begin dropped++; seq_item_port.item_done(); continue; end
        repeat (req.gap) begin vif.tvalid = 1'b0; @(posedge vif.clk); #1; end
        vif.tvalid = 1'b1;
        vif.tdata  = req.data;
        vif.tlast  = req.last;
        forever begin
          @(negedge vif.clk);
          if (req.epoch != ctl.epoch) begin  // reset under way: withdraw the beat
            vif.tvalid = 1'b0;
            dropped++;
            @(posedge vif.clk); #1;
            break;
          end
          hs = vif.tready;
          @(posedge vif.clk); #1;
          if (hs) break;
        end
        seq_item_port.item_done();
      end
    endtask
  endclass

  class axis_ready_driver extends uvm_component;
    `uvm_component_utils(axis_ready_driver)
    virtual axis_if vif;
    axis_cfg cfg;
    function new(string name, uvm_component parent); super.new(name, parent); endfunction

    task run_phase(uvm_phase phase);
      int unsigned stall;
      vif.tready = 1'b0;
      forever begin
        @(posedge vif.clk); #1;
        if (stall == 0 && cfg.stall_pm != 0 && $urandom_range(999) < cfg.stall_pm)
          stall = $urandom_range(cfg.stall_max, cfg.stall_min);
        if (stall != 0) begin vif.tready = 1'b0; stall--; end
        else vif.tready = ($urandom_range(99) < cfg.p_ready);
      end
    endtask
  endclass

  // Publishes every accepted beat. In the slave role it also checks that TDATA/TLAST hold while TVALID && !TREADY
  // and that TVALID does not fall before the beat is taken. Only hard_reset (aresetn) is exempt: SOFT_RESET must
  // keep a stalled C beat. Stall lengths are published too.
  class axis_monitor extends uvm_monitor;
    `uvm_component_utils(axis_monitor)
    virtual axis_if vif;
    axis_ctl ctl;
    bit check_hold;
    uvm_analysis_port #(axis_item) ap;
    uvm_analysis_port #(int)       stall_ap;
    function new(string name, uvm_component parent);
      super.new(name, parent);
      ap = new("ap", this);
      stall_ap = new("stall_ap", this);
    endfunction

    task run_phase(uvm_phase phase);
      bit held = 0;
      axis_data_t hd;
      bit hl;
      int stall = 0;
      axis_item it;
      forever begin
        @(negedge vif.clk);
        if (vif.tvalid === 1'b1) begin
          if (check_hold && held && (vif.tdata !== hd || vif.tlast !== hl) && !ctl.hard_reset)
            `uvm_error("AXIS", $sformatf("%s: beat changed while stalled", get_full_name()))
          if (vif.tready === 1'b1) begin
            it = axis_item::type_id::create("it");
            it.data = vif.tdata;
            it.last = vif.tlast;
            ap.write(it);
            if (stall != 0) stall_ap.write(stall);
            held = 0;
            stall = 0;
          end else begin
            held = 1; hd = vif.tdata; hl = vif.tlast;
            stall++;
          end
        end else begin
          if (check_hold && held && !ctl.hard_reset)
            `uvm_error("AXIS", $sformatf("%s: TVALID dropped while stalled", get_full_name()))
          held = 0;
          stall = 0;
        end
      end
    endtask
  endclass

  class axis_agent extends uvm_agent;
    `uvm_component_utils(axis_agent)
    axis_cfg cfg;
    axis_ctl ctl;
    virtual axis_if vif;
    axis_sequencer     sqr;
    axis_master_driver drv;
    axis_ready_driver  rdy;
    axis_monitor       mon;
    function new(string name, uvm_component parent); super.new(name, parent); endfunction

    function void build_phase(uvm_phase phase);
      if (!uvm_config_db#(virtual axis_if)::get(this, "", "vif", vif))
        `uvm_fatal("AXIS", "no vif")
      mon = axis_monitor::type_id::create("mon", this);
      if (cfg.master) begin
        sqr = axis_sequencer::type_id::create("sqr", this);
        drv = axis_master_driver::type_id::create("drv", this);
      end else
        rdy = axis_ready_driver::type_id::create("rdy", this);
    endfunction

    function void connect_phase(uvm_phase phase);
      mon.vif = vif;
      mon.ctl = ctl;
      mon.check_hold = !cfg.master;
      if (cfg.master) begin
        drv.vif = vif;
        drv.ctl = ctl;
        drv.seq_item_port.connect(sqr.seq_item_export);
      end else begin
        rdy.vif = vif;
        rdy.cfg = cfg;
      end
    endfunction
  endclass
endpackage
