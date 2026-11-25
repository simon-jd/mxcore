// AXI4-Lite master UVM agent and the register-model adapter (written here; no external VIP).
// One transaction at a time. A transaction caught by aresetn is abandoned (resp = 3) and not published.
package axil_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"

  localparam bit [1:0] OKAY = 2'd0, SLVERR = 2'd2, ABORTED = 2'd3;

  class axil_item extends uvm_sequence_item;
    `uvm_object_utils(axil_item)
    rand bit          write;
    rand bit [7:0]    addr;
    rand bit [31:0]   data;
    rand bit [3:0]    strb;
    rand int unsigned aw_delay, w_delay;   // cycles before AWVALID / WVALID
    bit [1:0]         resp;
    constraint c_delay { aw_delay inside {[0:3]}; w_delay inside {[0:3]}; }
    function new(string name = "axil_item"); super.new(name); strb = 4'hF; endfunction
    function string convert2string();
      return $sformatf("%s addr %02h data %08h strb %h resp %0d", write ? "WR" : "RD", addr, data, strb, resp);
    endfunction
  endclass

  typedef uvm_sequencer #(axil_item) axil_sequencer;

  class axil_driver extends uvm_driver #(axil_item);
    `uvm_component_utils(axil_driver)
    virtual axil_if vif;
    function new(string name, uvm_component parent); super.new(name, parent); endfunction

    // channels: 0 AW, 1 W, 2 AR (valid/ready); 3 B, 4 R (response)
    function void set_v(int ch, logic v);
      case (ch)
        0: vif.awvalid = v;
        1: vif.wvalid = v;
        2: vif.arvalid = v;
        3: vif.bready = v;
        default: vif.rready = v;
      endcase
    endfunction
    function logic get_r(int ch);
      case (ch)
        0: return vif.awready;
        1: return vif.wready;
        2: return vif.arready;
        3: return vif.bvalid;
        default: return vif.rvalid;
      endcase
    endfunction

    // valid/ready handshake on one channel; ok = 0 if aresetn fell
    task automatic hs(input int ch, input int unsigned delay, output bit ok);
      ok = 1;
      repeat (delay) begin @(posedge vif.clk); #1; end
      set_v(ch, 1'b1);
      forever begin
        @(negedge vif.clk);
        if (!vif.aresetn) begin set_v(ch, 1'b0); ok = 0; return; end
        if (get_r(ch)) begin @(posedge vif.clk); #1; set_v(ch, 1'b0); return; end
        @(posedge vif.clk); #1;
      end
    endtask

    task automatic resp_wait(input int ch, output bit ok);
      ok = 1;
      set_v(ch, 1'b1);
      forever begin
        @(negedge vif.clk);
        if (!vif.aresetn) begin set_v(ch, 1'b0); ok = 0; return; end
        if (get_r(ch)) begin
          if (ch == 3) req.resp = vif.bresp;
          else begin req.resp = vif.rresp; req.data = vif.rdata; end
          @(posedge vif.clk); #1;
          set_v(ch, 1'b0);
          return;
        end
        @(posedge vif.clk); #1;
      end
    endtask

    task run_phase(uvm_phase phase);
      bit ok_a, ok_b, ok_r;
      vif.awvalid = 0; vif.wvalid = 0; vif.bready = 0; vif.arvalid = 0; vif.rready = 0;
      vif.awaddr = 0; vif.wdata = 0; vif.wstrb = 0; vif.araddr = 0;
      forever begin
        seq_item_port.get_next_item(req);
        @(posedge vif.clk); #1;
        while (!vif.aresetn) begin @(posedge vif.clk); #1; end
        ok_r = 0;
        if (req.write) begin
          vif.awaddr = req.addr;
          vif.wdata  = req.data;
          vif.wstrb  = req.strb;
          fork
            hs(0, req.aw_delay, ok_a);
            hs(1, req.w_delay, ok_b);
          join
          if (ok_a && ok_b) resp_wait(3, ok_r);
          else begin vif.awvalid = 0; vif.wvalid = 0; end
        end else begin
          vif.araddr = req.addr;
          hs(2, 0, ok_a);
          if (ok_a) resp_wait(4, ok_r);
        end
        if (!ok_r) req.resp = ABORTED;
        seq_item_port.item_done();
      end
    endtask
  endclass

  // Rebuilds completed transactions from the five channels; feeds the uvm_reg_predictor and coverage.
  class axil_monitor extends uvm_monitor;
    `uvm_component_utils(axil_monitor)
    virtual axil_if vif;
    uvm_analysis_port #(axil_item) ap;
    function new(string name, uvm_component parent); super.new(name, parent); ap = new("ap", this); endfunction

    task run_phase(uvm_phase phase);
      bit [7:0]  awq[$], arq[$];
      bit [31:0] wq[$];
      bit [3:0]  sq[$];
      axil_item it;
      forever begin
        @(negedge vif.clk);
        if (!vif.aresetn) begin awq.delete(); arq.delete(); wq.delete(); sq.delete(); continue; end
        if (vif.awvalid && vif.awready) awq.push_back(vif.awaddr);
        if (vif.wvalid && vif.wready) begin wq.push_back(vif.wdata); sq.push_back(vif.wstrb); end
        if (vif.arvalid && vif.arready) arq.push_back(vif.araddr);
        if (vif.bvalid && vif.bready) begin
          if (awq.size() == 0 || wq.size() == 0) `uvm_error("AXIL", "B response without AW and W")
          else begin
            it = axil_item::type_id::create("it");
            it.write = 1; it.addr = awq.pop_front(); it.data = wq.pop_front(); it.strb = sq.pop_front();
            it.resp = vif.bresp;
            ap.write(it);
          end
        end
        if (vif.rvalid && vif.rready) begin
          if (arq.size() == 0) `uvm_error("AXIL", "R response without AR")
          else begin
            it = axil_item::type_id::create("it");
            it.write = 0; it.addr = arq.pop_front(); it.data = vif.rdata; it.strb = 4'hF; it.resp = vif.rresp;
            ap.write(it);
          end
        end
      end
    endtask
  endclass

  class axil_agent extends uvm_agent;
    `uvm_component_utils(axil_agent)
    virtual axil_if vif;
    axil_sequencer sqr;
    axil_driver    drv;
    axil_monitor   mon;
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    function void build_phase(uvm_phase phase);
      if (!uvm_config_db#(virtual axil_if)::get(this, "", "vif", vif)) `uvm_fatal("AXIL", "no vif")
      sqr = axil_sequencer::type_id::create("sqr", this);
      drv = axil_driver::type_id::create("drv", this);
      mon = axil_monitor::type_id::create("mon", this);
    endfunction
    function void connect_phase(uvm_phase phase);
      drv.vif = vif;
      mon.vif = vif;
      drv.seq_item_port.connect(sqr.seq_item_export);
    endfunction
  endclass

  class reg2axil_adapter extends uvm_reg_adapter;
    `uvm_object_utils(reg2axil_adapter)
    function new(string name = "reg2axil_adapter");
      super.new(name);
      supports_byte_enable = 1;
      provides_responses = 0;
    endfunction
    virtual function uvm_sequence_item reg2bus(const ref uvm_reg_bus_op rw);
      axil_item it = axil_item::type_id::create("it");
      it.write = (rw.kind == UVM_WRITE);
      it.addr = rw.addr[7:0];
      it.data = rw.data[31:0];
      it.strb = rw.byte_en[3:0];
      it.aw_delay = $urandom_range(2);
      it.w_delay = $urandom_range(2);
      return it;
    endfunction
    virtual function void bus2reg(uvm_sequence_item bus_item, ref uvm_reg_bus_op rw);
      axil_item it;
      if (!$cast(it, bus_item)) begin `uvm_fatal("ADAPT", "not an axil_item") return; end
      rw.kind = it.write ? UVM_WRITE : UVM_READ;
      rw.addr = it.addr;
      rw.data = it.data;
      rw.byte_en = it.strb;
      rw.status = (it.resp == OKAY) ? UVM_IS_OK : UVM_NOT_OK;
    endfunction
  endclass
endpackage
