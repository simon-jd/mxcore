// mx_tile_axi: mx_tile with AXI4-Stream data and AXI4-Lite control, contracts/mx_tile.md section 5.
//
// Input: s_axis_a / s_axis_b carry one k-step each (4 blocks in the slot layout of mx_tile). The streams are joined:
// both TREADY = ENABLE && tile.in_ready && a.TVALID && b.TVALID, so both beats are taken in the same cycle. Jobs are
// framed by the k-step counter against KB = KMINUS1 + 1, latched when the first k-step of a job is taken; TLAST is
// only checked (ERR bit set when TLAST differs from "step == KB-1"), never used for framing.
// Output: the 16 C words of each job leave m_axis_c as 16 beats, C[0][0] first, TLAST on the 16th. A 512-bit
// serializer register takes the tile result when it is empty or sending its last beat, so results stream back to back.
// Status: BUSY = a job has taken k-steps but not its last; OUT_PENDING = a job's last k-step was taken but its 16th
// beat not yet sent; JOBS counts 16th beats.
// SOFT_RESET (CTRL[1]) is a one-cycle datapath pulse. It drops a job in progress and a tile result not yet presented
// on m_axis_c. A C packet already presented is kept through its 16 beats and TLAST: TVALID is not withdrawn without
// a handshake, and a beat may transfer during the pulse. BUSY clears. pend is reseeded with c_v && !job_sent, so
// OUT_PENDING stays 1 until that packet's TLAST (0 when the pulse itself is the 16th beat). JOBS clears and does not
// count a 16th beat in the pulse. Only aresetn drops a stalled TVALID. KMINUS1 is kept; ENABLE and ERR clear in
// mx_csr. aresetn resets everything.
module mx_tile_axi #(
  parameter  int FMT = 0,                        // 0: MXFP4, 1: E4M3, 2: E5M2
  localparam int EW  = (FMT == 0) ? 128 : 256,
  localparam int BW  = EW + 8
) (
  input  logic            aclk,
  input  logic            aresetn,               // synchronous, active low
  input  logic            s_axis_a_tvalid,
  output logic            s_axis_a_tready,
  input  logic [4*BW-1:0] s_axis_a_tdata,
  input  logic            s_axis_a_tlast,
  input  logic            s_axis_b_tvalid,
  output logic            s_axis_b_tready,
  input  logic [4*BW-1:0] s_axis_b_tdata,
  input  logic            s_axis_b_tlast,
  output logic            m_axis_c_tvalid,
  input  logic            m_axis_c_tready,
  output logic [31:0]     m_axis_c_tdata,
  output logic            m_axis_c_tlast,
  input  logic            s_axil_awvalid,
  output logic            s_axil_awready,
  input  logic [7:0]      s_axil_awaddr,
  input  logic [2:0]      s_axil_awprot,         // ignored
  input  logic            s_axil_wvalid,
  output logic            s_axil_wready,
  input  logic [31:0]     s_axil_wdata,
  input  logic [3:0]      s_axil_wstrb,
  output logic            s_axil_bvalid,
  input  logic            s_axil_bready,
  output logic [1:0]      s_axil_bresp,
  input  logic            s_axil_arvalid,
  output logic            s_axil_arready,
  input  logic [7:0]      s_axil_araddr,
  input  logic [2:0]      s_axil_arprot,         // ignored
  output logic            s_axil_rvalid,
  input  logic            s_axil_rready,
  output logic [31:0]     s_axil_rdata,
  output logic [1:0]      s_axil_rresp
);
  logic        enable, soft_reset, busy, out_pending;
  logic [9:0]  kminus1;
  logic [31:0] jobs;
  logic [1:0]  err_set;

  mx_csr #(.FMT(FMT)) u_csr (
    .clk(aclk), .rst_n(aresetn),
    .awvalid(s_axil_awvalid), .awready(s_axil_awready), .awaddr(s_axil_awaddr),
    .wvalid(s_axil_wvalid), .wready(s_axil_wready), .wdata(s_axil_wdata), .wstrb(s_axil_wstrb),
    .bvalid(s_axil_bvalid), .bready(s_axil_bready), .bresp(s_axil_bresp),
    .arvalid(s_axil_arvalid), .arready(s_axil_arready), .araddr(s_axil_araddr),
    .rvalid(s_axil_rvalid), .rready(s_axil_rready), .rdata(s_axil_rdata), .rresp(s_axil_rresp),
    .enable, .soft_reset, .kminus1, .busy, .out_pending, .jobs, .err_set);

  wire rst_n = aresetn && !soft_reset;   // datapath reset

  // ---- stream join and framing ----------------------------------------------------------------------------------
  logic         t_in_ready, t_out_valid, t_out_ready;
  logic [511:0] t_out_c;
  logic [9:0]   step, kb_q;
  wire  [9:0]   kb_m1 = (step == 10'd0) ? kminus1 : kb_q;
  wire          last  = (step == kb_m1);
  wire          take  = enable && t_in_ready && s_axis_a_tvalid && s_axis_b_tvalid;

  assign s_axis_a_tready = take;
  assign s_axis_b_tready = take;
  assign err_set = take ? {s_axis_b_tlast != last, s_axis_a_tlast != last} : 2'b00;
  assign busy    = (step != 10'd0);

  mx_tile #(.FMT(FMT)) u_tile (
    .clk(aclk), .rst_n,
    .in_valid(take), .in_ready(t_in_ready), .in_last(last),
    .a_blks(s_axis_a_tdata), .b_blks(s_axis_b_tdata),
    .out_valid(t_out_valid), .out_ready(t_out_ready), .out_c(t_out_c));

  // ---- result serializer ----------------------------------------------------------------------------------------
  logic         c_v;
  logic [3:0]   beat;
  logic [511:0] c_buf;
  logic [10:0]  pend;                   // jobs between last k-step and 16th beat (tile depth is far below 2^11)
  // aresetn, not the datapath reset: SOFT_RESET must not withdraw TVALID or take a beat the master has dropped.
  wire          beat_hs  = c_v && aresetn && m_axis_c_tready;
  wire          job_sent = beat_hs && (beat == 4'd15);

  assign t_out_ready     = !c_v || job_sent;
  assign m_axis_c_tvalid = c_v && aresetn;
  assign m_axis_c_tdata  = c_buf[beat*32 +: 32];
  assign m_axis_c_tlast  = (beat == 4'd15);
  assign out_pending     = (pend != 11'd0);

  always_ff @(posedge aclk) begin
    if (!aresetn) begin
      step <= '0;
      c_v  <= 1'b0;
      beat <= '0;
      jobs <= '0;
      pend <= '0;
    end else if (soft_reset) begin
      // Presented packet stays. A 16th beat in this cycle completes it and is not counted in JOBS.
      step <= '0;
      jobs <= '0;
      pend <= {10'b0, c_v && !job_sent};
      if (beat_hs) beat <= beat + 4'd1;   // wraps to 0 after the 16th
      if (job_sent) c_v <= 1'b0;
    end else begin
      if (take) begin
        if (step == 10'd0) kb_q <= kminus1;
        step <= last ? 10'd0 : step + 10'd1;
      end
      pend <= pend + 11'(take && last) - 11'(job_sent);
      if (beat_hs) beat <= beat + 4'd1;   // wraps to 0 after the 16th
      if (job_sent) jobs <= jobs + 32'd1;
      if (t_out_valid && t_out_ready) begin
        c_buf <= t_out_c;
        c_v   <= 1'b1;
      end else if (job_sent) begin
        c_v <= 1'b0;
      end
    end
  end

  /* verilator lint_off UNUSEDSIGNAL */
  wire unused = ^{s_axil_awprot, s_axil_arprot};
  /* verilator lint_on UNUSEDSIGNAL */

endmodule
