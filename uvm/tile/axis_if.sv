// AXI4-Stream interface for the mx_tile_axi UVM bench. TDATA is sized for the widest beat (FMT 1/2: 4 x 264 bits);
// tb_tile connects the low 4*BW bits (A/B) or 32 bits (C).
interface axis_if (input logic clk);
  logic          tvalid;
  logic          tready;
  logic [1055:0] tdata;
  logic          tlast;
endinterface
