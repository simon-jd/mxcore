// Protocol properties for mx_tile_axi (contracts/mx_tile.md section 5), bound into mx_tile_axi and its mx_csr.
// Used by formal/mx_tile.sby and, with --assert, by the UVM simulation (uvm/tile, real PEs).
// Clocked immediate assertions over explicit history registers, as in mx_dot_props.sv.
//
// mx_csr_props (AXI4-Lite), gated by seen_reset (aresetn seen low):
//   p_bvalid_stable / p_rvalid_stable  a stalled response keeps VALID and its payload (RDATA, xRESP)
//   p_one_wr_resp / p_one_rd_resp      at most one accepted AW, W, AR without its response; a response only for an
//                                      accepted request (counted here, helpers h_* tie the counts to the slave state)
//   p_ro_id / p_ro_config              a read of ID / CONFIG returns the constant whatever was written before
// mx_tile_axi_props (streams and datapath), gated by seen_reset:
//   p_axis_c_stable    C TVALID && !TREADY: TVALID, TDATA, TLAST held next cycle, including across SOFT_RESET.
//                      aresetn may drop TVALID (AXI4-Stream reset). SOFT_RESET may not.
//   p_axis_c_tlast     TLAST on every 16th C beat since aresetn, including one that transfers in the SOFT_RESET pulse
//   p_in_enable        no input TREADY without ENABLE;  p_in_join  A and B TREADY equal, only with both TVALID
//   p_reset_clears_now no tile output while the datapath reset is low
//   p_cvalid_in_reset  m_axis_c TVALID is low while aresetn is low (not merely while the datapath reset is low)
//   p_reset_clears_next_aresetn / p_reset_clears_next_soft
//                      the cycle after aresetn: no tile output, no C beat, JOBS is 0, done_once is 0.
//                      the cycle after SOFT_RESET: no tile output, JOBS is 0, and TVALID equals the packet that
//                      survived the pulse (c_v && !job_sent sampled then). h_n16 and p_axis_c_tlast are checked
//                      in the pulse cycle itself, which is a real C transfer cycle.
//   p_jobs_step        JOBS changes only by +1 on a 16th C beat (or to 0 by reset). The pulse cycle is not a step.
//   p_results_le_jobs  a 16th C beat only when more jobs were started than finished since reset.
//                      open_jobs is seeded from the presented packet on SOFT_RESET (c_v && !job_sent).
//                      Not inductive: checked by BMC and in simulation only (MXT_INDUCTIVE_ONLY).
//   p_busy / p_pend_ghost / p_out_pending
//                      BUSY and the pend count, checked against ghost registers updated from take/last/job_sent/
//                      c_v only. OUT_PENDING is pend != 0, including the reseed on SOFT_RESET.
//   p_step_in_job      step stays <= the latched K-1. This is what makes p_busy k-inductive: a free step of
//                      1023 with kb_q 0 wraps on take and clears BUSY while the ghost sets it. Unreachable.

module mx_csr_props (
  input logic        clk,
  input logic        rst_n,
  input logic        awvalid, awready, wvalid, wready, bvalid, bready, arvalid, arready, rvalid, rready,
  input logic [7:0]  awaddr, araddr,
  input logic [1:0]  bresp, rresp,
  input logic [31:0] rdata,
  input logic        aw_h, w_h
);
  /* verilator lint_off PROCASSINIT */
  logic       seen_reset = 1'b0;
  logic [1:0] aw_out = '0, w_out = '0, ar_out = '0;
  logic [5:0] r_word = '0;                // word address of the accepted read
  logic       past_bstall = 1'b0, past_rstall = 1'b0;
  logic [1:0] past_bresp, past_rresp;
  logic [31:0] past_rdata;
  logic [5:0] aw_word = '0;
  /* verilator lint_on PROCASSINIT */
  wire aw_hs = awvalid && awready, w_hs = wvalid && wready, b_hs = bvalid && bready;
  wire ar_hs = arvalid && arready, r_hs = rvalid && rready;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      seen_reset <= 1'b1;
      aw_out <= '0; w_out <= '0; ar_out <= '0;
    end else begin
      aw_out <= aw_out + 2'(aw_hs) - 2'(b_hs);
      w_out  <= w_out + 2'(w_hs) - 2'(b_hs);
      ar_out <= ar_out + 2'(ar_hs) - 2'(r_hs);
      if (ar_hs) r_word <= araddr[7:2];
      if (aw_hs) aw_word <= awaddr[7:2];
    end
    past_bstall <= seen_reset && rst_n && bvalid && !bready;
    past_rstall <= seen_reset && rst_n && rvalid && !rready;
    past_bresp  <= bresp;
    past_rresp  <= rresp;
    past_rdata  <= rdata;
  end

  always_ff @(posedge clk) begin
    if (seen_reset && rst_n) begin
      h_aw: assert (aw_out == 2'(aw_h) + 2'(bvalid));
      h_w:  assert (w_out == 2'(w_h) + 2'(bvalid));
      h_ar: assert (ar_out == 2'(rvalid));
      p_one_wr_resp: assert (aw_out <= 2'd1 && w_out <= 2'd1 && (!bvalid || (aw_out == 2'd1 && w_out == 2'd1)));
      p_one_rd_resp: assert (ar_out <= 2'd1 && (!rvalid || ar_out == 2'd1));
      if (rvalid && r_word == 6'd0) p_ro_id: assert (rdata == 32'h4D58_5431 && rresp == 2'b00);
      if (rvalid && r_word == 6'd1) p_ro_config: assert (rdata[31:12] == 20'd0 && rdata[11:4] == 8'h44 &&
                                                         rdata[3:2] == 2'd0 && rresp == 2'b00);
    end
    // aresetn may drop a response (the outputs are gated with aresetn). Otherwise a stall holds it.
    if (past_bstall) p_bvalid_stable: assert (!rst_n || (bvalid && bresp == past_bresp));
    if (past_rstall) p_rvalid_stable: assert (!rst_n || (rvalid && rresp == past_rresp && rdata == past_rdata));
    if (!rst_n) p_no_resp_in_reset: assert (!bvalid && !rvalid);
  end

  // reachability: every register read and written with OKAY, and SLVERR on both channels
  for (genvar r = 0; r < 7; r++) begin : g_reg
    always_ff @(posedge clk) begin
      c_rd: cover (seen_reset && rst_n && r_hs && r_word == 6'(r) && rresp == 2'b00);
      c_wr: cover (seen_reset && rst_n && b_hs && aw_word == 6'(r) && bresp == 2'b00);
    end
  end
  always_ff @(posedge clk) begin
    c_slverr_rd: cover (seen_reset && rst_n && r_hs && rresp == 2'b10);
    c_slverr_wr: cover (seen_reset && rst_n && b_hs && bresp == 2'b10);
  end
endmodule

module mx_tile_axi_props (
  input logic        aclk,
  input logic        aresetn,
  input logic        rst_n,               // datapath reset (aresetn && !soft_reset)
  input logic        enable,
  input logic        s_axis_a_tvalid, s_axis_a_tready, s_axis_b_tvalid, s_axis_b_tready,
  input logic        m_axis_c_tvalid, m_axis_c_tready, m_axis_c_tlast,
  input logic [31:0] m_axis_c_tdata,
  input logic        take, last, t_out_valid, c_v, beat_hs, job_sent,
  input logic [9:0]  step, kb_q,
  input logic [3:0]  beat,
  input logic [31:0] jobs,
  input logic        busy, out_pending,
  input logic [10:0] pend
);
  /* verilator lint_off PROCASSINIT */
  logic        seen_reset = 1'b0;
  logic [3:0]  n16 = '0;                  // C beats since aresetn, mod 16 (SOFT_RESET does not clear it)
  logic [7:0]  open_jobs = '0;            // jobs started - jobs finished since reset (saturating)
  logic        past_stall = 1'b0, past_rst = 1'b0, past_arst = 1'b0, past_run = 1'b0, past_sent = 1'b0;
  logic        past_keep = 1'b0;          // c_v && !job_sent from the previous cycle (the packet SOFT_RESET keeps)
  logic [31:0] past_data, past_jobs;
  logic        past_tlast;
  logic        done_once = 1'b0;          // cleared by aresetn; a pre-reset job must not satisfy c_two_jobs
  logic [10:0] pend_g = '0;               // ghost of pend: last-k-steps not yet finished, reseeded on SOFT_RESET
  logic        busy_g = 1'b0;             // ghost of BUSY, from take/last only
  /* verilator lint_on PROCASSINIT */

  always_ff @(posedge aclk) begin
    if (!aresetn) begin
      seen_reset <= 1'b1;
      n16        <= '0;
      open_jobs  <= '0;
      done_once  <= 1'b0;
      pend_g     <= '0;
      busy_g     <= 1'b0;
    end else begin
      if (beat_hs) n16 <= n16 + 4'd1;
      if (!rst_n) begin
        // Presented packet that does not finish on this pulse stays one open job. A 16th beat in the pulse
        // finishes it, so it is not left open (pend uses the same expression).
        open_jobs <= {7'b0, c_v && !job_sent};
        pend_g    <= {10'b0, c_v && !job_sent};
        busy_g    <= 1'b0;
      end else begin
        if (take && step == 10'd0 && !job_sent && open_jobs != 8'hFF) open_jobs <= open_jobs + 8'd1;
        else if (!(take && step == 10'd0) && job_sent && open_jobs != 8'd0) open_jobs <= open_jobs - 8'd1;
        if (seen_reset && job_sent) done_once <= 1'b1;
        pend_g <= pend_g + 11'(take && last) - 11'(job_sent);
        if (take) busy_g <= !last;
      end
    end
    // aresetn, not rst_n: a stall that crosses SOFT_RESET still has to hold. aresetn drops TVALID, so it is not
    // recorded as a stall.
    past_stall <= seen_reset && aresetn && m_axis_c_tvalid && !m_axis_c_tready;
    past_data  <= m_axis_c_tdata;
    past_tlast <= m_axis_c_tlast;
    past_rst   <= !rst_n;
    past_arst  <= !aresetn;
    past_keep  <= c_v && !job_sent;
    past_run   <= seen_reset && rst_n;
    past_sent  <= job_sent;
    past_jobs  <= jobs;
  end

  always_ff @(posedge aclk) begin
    if (seen_reset && aresetn) begin
      // The pulse is a C transfer cycle: n16 and TLAST are checked here, not only while rst_n is high.
      h_n16: assert (n16 == beat);
      if (m_axis_c_tvalid) p_axis_c_tlast: assert (m_axis_c_tlast == (n16 == 4'd15));
      if (s_axis_a_tready) p_in_enable: assert (enable);
      p_in_join: assert (s_axis_a_tready == s_axis_b_tready && (!s_axis_a_tready || (s_axis_a_tvalid &&
                                                                                    s_axis_b_tvalid)));
    end
    if (seen_reset && rst_n) begin
`ifndef MXT_INDUCTIVE_ONLY
      if (job_sent) p_results_le_jobs: assert (open_jobs != 8'd0);
`endif
    end
    if (past_stall) p_axis_c_stable: assert (!aresetn || (m_axis_c_tvalid && m_axis_c_tdata == past_data &&
                                                          m_axis_c_tlast == past_tlast));
    if (seen_reset && !rst_n) p_reset_clears_now: assert (!t_out_valid);
    if (seen_reset && !aresetn) p_cvalid_in_reset: assert (!m_axis_c_tvalid);
    if (seen_reset && past_arst) p_reset_clears_next_aresetn:
      assert (!t_out_valid && !m_axis_c_tvalid && jobs == 32'd0 && !done_once);
    if (seen_reset && past_rst && !past_arst) p_reset_clears_next_soft:
      assert (!t_out_valid && jobs == 32'd0 && (!aresetn || m_axis_c_tvalid == past_keep));
    if (past_run && rst_n) p_jobs_step: assert (jobs == (past_sent ? past_jobs + 32'd1 : past_jobs));
    if (seen_reset && aresetn) begin
      // Unsigned step <= kb_q. step == 0 holds for any kb_q, and a running job stops at the latched K-1, so it
      // never wraps the 10-bit counter. Assumed by k-induction of p_busy.
      p_step_in_job: assert (step <= kb_q);
      p_busy: assert (busy == busy_g);
      p_pend_ghost: assert (pend == pend_g);
      p_out_pending: assert (out_pending == (pend_g != 11'd0));
    end

    c_take:     cover (seen_reset && rst_n && take);
    c_job_done: cover (seen_reset && rst_n && job_sent);
    c_c_stall:  cover (past_stall && rst_n);
    c_two_jobs: cover (seen_reset && rst_n && job_sent && done_once);
    c_soft_keep: cover (seen_reset && aresetn && past_rst && !past_arst && m_axis_c_tvalid);
    c_soft_pulse_beat: cover (seen_reset && aresetn && !rst_n && beat_hs && !job_sent);
  end
endmodule

bind mx_csr mx_csr_props u_props (.*);
bind mx_tile_axi mx_tile_axi_props u_props (.*);
