// mx_csr: AXI4-Lite slave (32-bit data, 8-bit address) and the mx_tile_axi register file, contracts/mx_tile.md
// section 5.
// AW and W are accepted independently (each has a one-entry holding register); the write is performed and BRESP
// returned once both are held; one outstanding transaction per channel. Responses: OKAY, or SLVERR for an unmapped
// address (byte address above 0x18). Writes to RO registers are ignored (OKAY). WSTRB is honoured per byte.
//
//  0x00 ID      RO  0x4D585431          0x10 STATUS  RO  [0] BUSY, [1] OUT_PENDING (inputs from the datapath)
//  0x04 CONFIG  RO  FMT | 4<<4 | 4<<8   0x14 JOBS    RO  jobs whose 16th C beat has been sent (input)
//  0x08 CTRL    RW  [0] ENABLE, [1] SOFT_RESET (write 1: one-cycle pulse on soft_reset, reads 0)
//  0x0C KMINUS1 RW  [9:0]               0x18 ERR     W1C [0] A_TLAST, [1] B_TLAST (set by err_set)
//
// SOFT_RESET clears ENABLE and ERR (STATUS and JOBS are cleared in the datapath); KMINUS1 keeps its value. A write
// that sets SOFT_RESET leaves ENABLE cleared whatever bit 0 says.
module mx_csr #(parameter int FMT = 0) (
  input  logic        clk,
  input  logic        rst_n,
  // AXI4-Lite slave
  input  logic        awvalid,
  output logic        awready,
  input  logic [7:0]  awaddr,
  input  logic        wvalid,
  output logic        wready,
  input  logic [31:0] wdata,
  input  logic [3:0]  wstrb,
  output logic        bvalid,
  input  logic        bready,
  output logic [1:0]  bresp,
  input  logic        arvalid,
  output logic        arready,
  input  logic [7:0]  araddr,
  output logic        rvalid,
  input  logic        rready,
  output logic [31:0] rdata,
  output logic [1:0]  rresp,
  // register interface
  output logic        enable,
  output logic        soft_reset,     // one-cycle pulse
  output logic [9:0]  kminus1,
  input  logic        busy,
  input  logic        out_pending,
  input  logic [31:0] jobs,
  input  logic [1:0]  err_set         // sticky ERR bits to set this cycle
);
  localparam logic [1:0] OKAY = 2'b00, SLVERR = 2'b10;

  function automatic logic mapped(input logic [5:0] word);
    return word <= 6'd6;
  endfunction

  logic        aw_h, w_h, bvalid_q, rvalid_q;
  logic [7:0]  aw_a;
  logic [31:0] w_d;
  logic [3:0]  w_s;
  logic [1:0]  err;

  // BVALID/RVALID are low the whole time aresetn is low, including before the resetting edge (AXI4-Lite).
  // The holding flops stay so a response accepted before reset is not forgotten by the ready equations.
  assign bvalid  = bvalid_q && rst_n;
  assign rvalid  = rvalid_q && rst_n;
  assign awready = !aw_h && !bvalid_q;
  assign wready  = !w_h && !bvalid_q;
  assign arready = !rvalid_q;

  wire do_wr = aw_h && w_h && !bvalid_q;
  wire [5:0] wa = aw_a[7:2];

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      aw_h       <= 1'b0;
      w_h        <= 1'b0;
      bvalid_q   <= 1'b0;
      rvalid_q   <= 1'b0;
      enable     <= 1'b0;
      soft_reset <= 1'b0;
      kminus1    <= '0;
      err        <= '0;
    end else begin
      soft_reset <= 1'b0;
      if (awvalid && awready) begin
        aw_h <= 1'b1;
        aw_a <= awaddr;
      end
      if (wvalid && wready) begin
        w_h <= 1'b1;
        w_d <= wdata;
        w_s <= wstrb;
      end
      if (bvalid && bready) bvalid_q <= 1'b0;

      // write
      if (do_wr) begin
        aw_h   <= 1'b0;
        w_h    <= 1'b0;
        bvalid_q <= 1'b1;
        bresp  <= mapped(aw_a[7:2]) ? OKAY : SLVERR;
        if (w_s[0]) begin
          if (wa == 6'd2) begin
            enable     <= w_d[0] && !w_d[1];
            soft_reset <= w_d[1];
          end
          if (wa == 6'd3) kminus1[7:0] <= w_d[7:0];
        end
        if (w_s[1] && wa == 6'd3) kminus1[9:8] <= w_d[9:8];
      end

      // ERR: set wins over W1C; SOFT_RESET clears it and ENABLE
      if (soft_reset) begin
        err    <= '0;
        enable <= 1'b0;
      end else begin
        err <= (err & ~((do_wr && wa == 6'd6 && w_s[0]) ? w_d[1:0] : 2'b00)) | err_set;
      end

      // read
      if (rvalid && rready) rvalid_q <= 1'b0;
      if (arvalid && arready) begin
        rvalid_q <= 1'b1;
        rresp  <= mapped(araddr[7:2]) ? OKAY : SLVERR;
        unique case (araddr[7:2])
          6'd0:    rdata <= 32'h4D58_5431;
          6'd1:    rdata <= 32'(FMT) | (32'd4 << 4) | (32'd4 << 8);
          6'd2:    rdata <= {31'd0, enable};
          6'd3:    rdata <= {22'd0, kminus1};
          6'd4:    rdata <= {30'd0, out_pending, busy};
          6'd5:    rdata <= jobs;
          6'd6:    rdata <= {30'd0, err};
          default: rdata <= 32'd0;
        endcase
      end
    end
  end

  /* verilator lint_off UNUSEDSIGNAL */
  wire unused = ^{aw_a[1:0], w_d[31:10], w_s[3:2]};
  /* verilator lint_on UNUSEDSIGNAL */

endmodule
