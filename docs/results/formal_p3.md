# Phase-3 formal results (mx_dot8, mx_tile_axi)

Command: `scripts/formal.sh p3`, run on 2026-11-25 on home-ubuntu.
Tools: SymbiYosys, yosys-slang, smtbmc with yices.
Logs are in `build/formal/<task>.log`.

| task | file | mode, depth | design | result | time |
|---|---|---|---|---|---:|
| prove_f1 | mx_dot8.sby | k-induction, 5 | mx_dot8 FMT=1 (E4M3), MXP_SAFETY_ONLY | PASS | 1 s |
| bmc_f1 | mx_dot8.sby | BMC, 7 | mx_dot8 FMT=1, incl. p_bounded_latency | PASS | 0 s |
| cover_f1 | mx_dot8.sby | cover, 12 | mx_dot8 FMT=1 | PASS (4/4 covers reached) | 1 s |
| prove_f2 | mx_dot8.sby | k-induction, 5 | mx_dot8 FMT=2 (E5M2) | PASS | 1 s |
| bmc_f2 | mx_dot8.sby | BMC, 7 | mx_dot8 FMT=2 | PASS | 1 s |
| cover_f2 | mx_dot8.sby | cover, 12 | mx_dot8 FMT=2 | PASS | 1 s |
| tile_prove_f0 | mx_tile.sby | k-induction, 4 | mx_tile_axi FMT=0, stubbed PEs | PASS | 1 s |
| tile_prove_f1 | mx_tile.sby | k-induction, 4 | mx_tile_axi FMT=1, stubbed PEs | PASS | 1 s |
| tile_bmc_f0 | mx_tile.sby | BMC, 12 | mx_tile_axi FMT=0, real PEs (16 mx_dot + fp32_add) | PASS | 215 s |
| tile_cover_f0 | mx_tile.sby | cover, 48 | mx_tile_axi FMT=0, stubbed PEs | PASS (all covers reached) | 5 s |

## Properties

All properties are clocked immediate assertions over explicit history registers, following the style of
`rtl/mx_dot_props.sv`.

- **`rtl/mx_dot8_props.sv`**, bound into mx_dot8. These restate the mx_dot properties:
  - `p_out_stable`, `p_no_spurious_out`, `p_reset_clears_now` and `p_reset_clears_next`;
  - `p_bounded_latency`, a BMC-only property;
  - the helper invariants `h_count` and `h_front`.
  - mx_dot8 has 3 stages (latency `LAT = 3`), so the count of held transactions is
    skid + stage 0 + stage 1 + output, at most 4.
    The prove depth is 5 and the BMC depth is 7 (LAT + 4).
- **`rtl/mx_tile_axi_props.sv`, module `mx_csr_props`**, bound into mx_csr (AXI4-Lite):
  - `p_bvalid_stable` and `p_rvalid_stable`, with the payload held;
  - `p_one_wr_resp` and `p_one_rd_resp`: exactly one response per accepted request;
  - `p_ro_id` and `p_ro_config`: the read-only registers ignore writes;
  - covers: a read and a write of each of the 7 registers, plus SLVERR on both channels.
- **`rtl/mx_tile_axi_props.sv`, module `mx_tile_axi_props`**, bound into mx_tile_axi:
  - `p_axis_c_stable` and `p_axis_c_tlast` (TLAST on every 16th C beat);
  - `p_in_enable` and `p_in_join`;
  - `p_reset_clears_now` and `p_reset_clears_next`;
  - `p_jobs_step` and `p_results_le_jobs`;
  - covers: a take, a finished job, a C stall, and two jobs.

## Scope and limits

- **Stubbed PEs.** With `MX_FORMAL_STUB_PE`, mx_pe instantiates `formal/mx_dot_stub.sv` instead of mx_dot or mx_dot8,
  and the accumulator adder becomes an XOR.
  - The stub has the same ports and the same handshake as the real units:
    - a skid register, stage 1 and an output register;
    - a registered `in_ready`;
    - latency 2, matching mx_dot ARCH=1 (FMT 0).
    - With `S0 = 1` (FMT 1, 2) there is one more stage in front of stage 1, matching the 3-stage pipelined mx_dot8:
      latency 3, with at most 4 transactions held.
  - Its result is a 32-bit tag of the inputs.
  - 16 multiplier trees are out of reach for k-induction. The real units' handshake is proved separately (mx_dot.sby,
    mx_dot8.sby), and `tile_bmc_f0` checks every tile property with the real MXFP4 PEs to depth 12.
- **`p_results_le_jobs` is not checked by k-induction.** It relates the C-beat count to the jobs started, and the
  tile's internal job counter carries no invariant linking the two, so the property is not inductive. It is compiled
  out of the prove tasks with `MXT_INDUCTIVE_ONLY`. **Correction (refactor review I3):** `tile_bmc_f0` (depth 12)
  can never reach a 16th C beat; the earliest is step 24. So no formal task checks this property, and only
  simulation does. A deeper stubbed-PE BMC task is added in refactor step 4.
- **Simulation.** The same bound properties run in every simulation with the real PEs:
  - the cocotb suites `cocotb8` (FMT 1, 2), `cocotb-tile` and `cocotb-axi` (FMT 0, 1, 2): 8/8 runs pass;
  - `uvm-tile-all` (FMT 0, 1, 2; Verilator `--assert`): 24/24 runs pass, with no assertion failures.

## Negative checks

I made two temporary edits to `rtl/mx_tile_axi.sv` and ran `tile_prove_f0`. Both failed, then I restored the file
with `git checkout`:
- forcing the C skid's `t_out_ready = 1` (data lost under backpressure) failed on `p_axis_c_stable`;
- TLAST at beat 14 instead of 15 failed on `p_axis_c_tlast`.

Task 20 adds the phase-3 seeded-bug set (mutation.md).
