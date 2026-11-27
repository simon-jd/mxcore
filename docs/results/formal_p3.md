# Phase-3 formal results (mx_dot8, mx_tile_axi)

Produced at commit `93a717b70768700cdd691539d4a0727370d80110` (dirty: false).

Command: `bash scripts/formal.sh p3`.

Tools:
- Verilator: Verilator 5.055 devel rev v5.054-374-gb3a6da96b (mod)
- Yosys: Yosys 0.71+101 (git sha1 c20ecc62a, Release, Clang /usr/bin/clang++ 21.1.8)
- SymbiYosys: SBY v0.71-7-gb21f778
- Yices: Yices 2.8.0
- Python: Python 3.12.15
- UVM: 795b5f263c5d440c26e6d3598b406d44dd23fbd9

Engine `smtbmc yices`. Logs are `build/formal/<task>.log`. Depths are the task depths in `formal/mx_dot8.sby`, `formal/mx_tile.sby` and `formal/mx_dot_stub.sby`. Times are the seconds printed by `scripts/formal.sh`.

| task | file | mode, depth | design | result | time |
|---|---|---|---|---|---:|
| prove_f1 | mx_dot8.sby | k-induction, 5 | mx_dot8 FMT=1 (E4M3), `MXP_SAFETY_ONLY` | PASS | 0 s |
| bmc_f1 | mx_dot8.sby | BMC, 11 | mx_dot8 FMT=1, including `p_bounded_latency` and `p_capacity` | PASS | 2 s |
| cover_f1 | mx_dot8.sby | cover, 12 | mx_dot8 FMT=1 | PASS (5/5 covers) | 1 s |
| prove_f2 | mx_dot8.sby | k-induction, 5 | mx_dot8 FMT=2 (E5M2), `MXP_SAFETY_ONLY` | PASS | 1 s |
| bmc_f2 | mx_dot8.sby | BMC, 11 | mx_dot8 FMT=2 | PASS | 1 s |
| cover_f2 | mx_dot8.sby | cover, 12 | mx_dot8 FMT=2 | PASS (5/5 covers) | 2 s |
| tile_prove_f0 | mx_tile.sby | k-induction, 4 | mx_tile_axi FMT=0, stubbed PEs, `MXT_INDUCTIVE_ONLY` | PASS | 1 s |
| tile_prove_f1 | mx_tile.sby | k-induction, 4 | mx_tile_axi FMT=1, stubbed PEs, `MXT_INDUCTIVE_ONLY` | PASS | 1 s |
| tile_bmc_f0 | mx_tile.sby | BMC, 12 | mx_tile_axi FMT=0, real PEs (16 mx_dot + fp32_add) | PASS | 13 s |
| tile_bmc_stub_f0 | mx_tile.sby | BMC, 26 | mx_tile_axi FMT=0, stubbed PEs, `p_results_le_jobs` included | PASS | 15 s |
| tile_cover_f0 | mx_tile.sby | cover, 48 | mx_tile_axi FMT=0, stubbed PEs | PASS (23/23 covers) | 7 s |
| stub_bmc_lat2 | mx_dot_stub.sby | BMC, 9 | mx_dot_stub, `S0=0`, LAT 2, capacity 3 | PASS | 0 s |
| stub_bmc_lat3 | mx_dot_stub.sby | BMC, 11 | mx_dot_stub, `S0=1`, LAT 3, capacity 4 | PASS | 1 s |

## Properties

- **`rtl/mx_dot8_props.sv`**, bound into mx_dot8. Same handshake properties as mx_dot (`p_out_stable`, `p_no_spurious_out`, `p_reset_clears_now`, `p_reset_clears_next`, BMC-only `p_bounded_latency` and `p_capacity`, helpers `h_count` and `h_front`). Latency is 3, so the prove depth is 5 and the BMC depth is 11 (latency + capacity + 4). `cover_f1` and `cover_f2` each reached `c_latency` and `c_reset_busy` at step 6, `c_later_acc` and `c_full` at step 7, and `c_stall3` at step 9.
- **`rtl/mx_tile_axi_props.sv`, `mx_csr_props`**. `p_one_wr_resp` asserts `aw_out <= 1 && w_out <= 1 && (!bvalid || (aw_out == 1 && w_out == 1))`. `p_one_rd_resp` asserts `ar_out <= 1 && (!rvalid || ar_out == 1)`. That is at most one outstanding response. Neither property is a liveness check: they do not require that a response eventually appears.
- **`rtl/mx_tile_axi_props.sv`, `mx_tile_axi_props`**. Protocol properties include `p_axis_c_stable`, `p_axis_c_tlast`, `p_in_enable`, `p_in_join`, `p_reset_clears_now`, `p_reset_clears_next`, `p_jobs_step` and `p_results_le_jobs`. Prove tasks compile with `MXT_INDUCTIVE_ONLY`, which leaves `p_results_le_jobs` out because it is not inductive. `tile_bmc_f0` (real PEs, depth 12) does not reach a 16th C beat. `tile_bmc_stub_f0` (stubbed PEs, depth 26, no `MXT_INDUCTIVE_ONLY`) does check `p_results_le_jobs`. `tile_cover_f0` reached `c_16th_c` in `formal/mx_tile_c16_cover.sv` at step 24, `c_job_done` at step 24, and `c_two_jobs` at step 40. All 23 covers in that task were reached.
- **`formal/mx_dot_stub.sby`**. `stub_bmc_lat2` and `stub_bmc_lat3` BMC the stub alone, with `p_bounded_latency` and `p_capacity` enabled. Depth is latency + capacity + 4 (9 and 11).

The same bound properties are enabled in simulation (`--assert`). On this commit, `make uvm-tile-all` for FMT 0, 1 and 2 (seed 1) was 24/24 `MXTILE TEST PASSED` with no assertion failure reported by those runs.
