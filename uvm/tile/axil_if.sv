// AXI4-Lite interface (32-bit data, 8-bit address) for the mx_tile_axi UVM bench. aresetn lives here too: the bench
// drives it and every agent watches it.
interface axil_if (input logic clk);
  logic        aresetn;
  logic        awvalid, awready;
  logic [7:0]  awaddr;
  logic        wvalid, wready;
  logic [31:0] wdata;
  logic [3:0]  wstrb;
  logic        bvalid, bready;
  logic [1:0]  bresp;
  logic        arvalid, arready;
  logic [7:0]  araddr;
  logic        rvalid, rready;
  logic [31:0] rdata;
  logic [1:0]  rresp;
endinterface
