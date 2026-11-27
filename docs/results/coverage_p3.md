Produced at commit `578c60ef153a32ed15012b3cd60e3b48cd9aa6a1` (dirty: false).

Command: `make uvm-tile-all FMT=0 SEED=1`, `make uvm-tile-all FMT=1 SEED=1`, `make uvm-tile-all FMT=2 SEED=1`, then `uv run python tools/coverage_report_tile.py --seed 1 --out <file>` (the file then copied here).

`make coverage-p3` regenerates the file as `build/coverage_p3.md` and exits non-zero if any bin's hit/unhit status differs from this file.

Tools:
- Verilator: Verilator 5.055 devel rev v5.054-374-gb3a6da96b (mod)
- Yosys: Yosys 0.71+101 (git sha1 c20ecc62a, Release, Clang /usr/bin/clang++ 21.1.8)
- SymbiYosys: SBY v0.71-7-gb21f778
- Yices: Yices 2.8.0
- Python: Python 3.12.15
- UVM: 795b5f263c5d440c26e6d3598b406d44dd23fbd9

All 8 tests in `uvm/tile/tests.list` passed for FMT 0, 1 and 2 (24 runs, `UVM_ERROR : 0`, `UVM_FATAL : 0`).

# Phase-3 functional coverage (mx_dot8, mx_pe, mx_tile_axi)

Protocol bins are the `[P3COV]` lines of the bound probe and the UVM environment. `dot8.*` and `acc.*` are classified offline by `tools/coverage_report_tile.py` with `model/mx8ref.py` and `model/tileref.py`, over the jobs the scoreboard logged as `[SB] checked <file> <index>`.

Tests: `uvm/tile/tests.list` (8 names), seed 1, one column per FMT.

**167/167 applicable bins hit.**


| bin | meaning | FMT 0 | FMT 1 | FMT 2 |
|---|---|---:|---:|---:|
| `dot8.normal` | block result is a normal FP32 | n/a | 274705 | 281788 |
| `dot8.subnormal` | block result is FP32 subnormal | n/a | 181 | 160 |
| `dot8.pos_zero` | block result +0 | n/a | 15288 | 16666 |
| `dot8.neg_zero` | block result -0 (a negative S underflows to zero; S==0 is +0) | n/a | 89 | 94 |
| `dot8.inf_overflow` | finite inputs, result rounds to Inf | n/a | 172 | 172 |
| `dot8.nan_scale` | scale 0xFF -> NaN | n/a | 145 | 143 |
| `dot8.nan_element` | NaN element -> NaN | n/a | 860 | 382 |
| `dot8.nan_inf_times_0` | Inf x 0 -> NaN (E5M2 only) | n/a | n/a | 46 |
| `dot8.nan_opposite_inf` | +Inf and -Inf products -> NaN (E5M2 only) | n/a | n/a | 3 |
| `dot8.inf_element` | Inf element -> signed Inf (E5M2 only) | n/a | n/a | 242 |
| `dot8.tie_normal_up` | exact tie, rounds up to even | n/a | 6220 | 689 |
| `dot8.tie_normal_down` | exact tie, stays even | n/a | 6367 | 655 |
| `dot8.guard_and_sticky` | guard and sticky set: rounds up | n/a | 76079 | 114136 |
| `dot8.sticky_only` | only sticky bits: rounds down | n/a | 76936 | 114138 |
| `dot8.max_abs_S_pos` | S = +32*IMAX^2 (largest sum) | n/a | 26 | 26 |
| `dot8.max_abs_S_neg` | S = -32*IMAX^2 | n/a | 22 | 22 |
| `dot8.e4m3_0x7E_element` | E4M3 max finite 448 used | n/a | 85422 | n/a |
| `dot8.subnormal_element` | FP8 subnormal element used | n/a | 228133 | 168921 |
| `acc.neg_zero_block` | a -0 block result enters the accumulator | 133 | 89 | 94 |
| `acc.cancel_to_pos_zero` | accumulation cancels to +0 | 49 | 48 | 48 |
| `acc.subnormal_partial_sum` | partial sum is FP32 subnormal | 47 | 37 | 36 |
| `acc.overflow_to_inf` | finite acc + finite block overflows to Inf | 16 | 16 | 16 |
| `acc.nan_mid_k` | NaN block result after the first k-step | 4 | 776 | 241 |
| `tile.kb_1` | job with KB = 1 | 330 | 188 | 193 |
| `tile.kb_ge_32` | job with KB >= 32 | 321 | 299 | 310 |
| `tile.kb_gt_64` | job with KB > 64 | 3 | 3 | 3 |
| `tile.back_to_back_jobs` | next job's first step right after the last step | 251 | 255 | 259 |
| `tile.drain_overlaps_accumulation` | k-step taken while C is still draining | 6549 | 6381 | 6567 |
| `axi.a_first` | A beat waits for B | 5006 | 4888 | 4895 |
| `axi.b_first` | B beat waits for A | 4839 | 4714 | 4831 |
| `axi.a_b_same_cycle` | A and B valid together | 9389 | 9042 | 9525 |
| `axi.c_stall_ge_3` | C TREADY low >= 3 cycles with TVALID | 417 | 422 | 421 |
| `axi.c_stall_ge_50` | C TREADY low >= 50 cycles with TVALID | 21 | 21 | 22 |
| `axi.a_tlast_early` | A TLAST before the last k-step | 1 | 1 | 1 |
| `axi.a_tlast_late` | A TLAST missing on the last k-step | 3 | 3 | 3 |
| `axi.b_tlast_early` | B TLAST before the last k-step | 1 | 1 | 1 |
| `axi.b_tlast_late` | B TLAST missing on the last k-step | 2 | 2 | 2 |
| `axi.enable_off_mid_job` | ENABLE cleared during a job | 70 | 71 | 70 |
| `axi.enable_on_mid_job` | ENABLE set again during a job | 70 | 71 | 70 |
| `axi.kminus1_written_while_busy` | KMINUS1 written while BUSY | 505 | 502 | 503 |
| `reset.aresetn.inflight_0` | aresetn with 0 job(s) in flight | 1 | 1 | 1 |
| `reset.aresetn.inflight_1` | aresetn with 1 job(s) in flight | 4 | 2 | 4 |
| `reset.aresetn.inflight_ge2` | aresetn with ge2 job(s) in flight | 3 | 5 | 4 |
| `reset.soft.inflight_0` | soft with 0 job(s) in flight | 1 | 1 | 1 |
| `reset.soft.inflight_1` | soft with 1 job(s) in flight | 3 | 2 | 3 |
| `reset.soft.inflight_ge2` | soft with ge2 job(s) in flight | 4 | 5 | 4 |
| `reset.soft_during_c` | SOFT_RESET while a C packet is presented | 4 | 6 | 4 |
| `csr.rd.ID` | read ID, OKAY | 66 | 66 | 66 |
| `csr.rd.CONFIG` | read CONFIG, OKAY | 66 | 66 | 66 |
| `csr.rd.CTRL` | read CTRL, OKAY | 3 | 3 | 3 |
| `csr.rd.KMINUS1` | read KMINUS1, OKAY | 69 | 69 | 69 |
| `csr.rd.STATUS` | read STATUS, OKAY | 60 | 60 | 60 |
| `csr.rd.JOBS` | read JOBS, OKAY | 10 | 10 | 10 |
| `csr.rd.ERR` | read ERR, OKAY | 71 | 71 | 71 |
| `csr.wr.ID` | write ID, OKAY | 64 | 64 | 64 |
| `csr.wr.CONFIG` | write CONFIG, OKAY | 64 | 64 | 64 |
| `csr.wr.CTRL` | write CTRL, OKAY | 183 | 183 | 182 |
| `csr.wr.KMINUS1` | write KMINUS1, OKAY | 627 | 618 | 615 |
| `csr.wr.STATUS` | write STATUS, OKAY | 60 | 60 | 60 |
| `csr.wr.JOBS` | write JOBS, OKAY | 1 | 1 | 1 |
| `csr.wr.ERR` | write ERR, OKAY | 66 | 66 | 66 |
| `csr.slverr_rd` | read of an unmapped address -> SLVERR | 4 | 4 | 4 |
| `csr.slverr_wr` | write of an unmapped address -> SLVERR | 4 | 4 | 4 |
