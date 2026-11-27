# Formal results

Produced at commit `93a717b70768700cdd691539d4a0727370d80110` (dirty: false).

Command: `bash scripts/formal.sh`.

Tools:
- Verilator: Verilator 5.055 devel rev v5.054-374-gb3a6da96b (mod)
- Yosys: Yosys 0.71+101 (git sha1 c20ecc62a, Release, Clang /usr/bin/clang++ 21.1.8)
- SymbiYosys: SBY v0.71-7-gb21f778
- Yices: Yices 2.8.0
- Python: Python 3.12.15
- UVM: 795b5f263c5d440c26e6d3598b406d44dd23fbd9

Engine `smtbmc yices`. Logs are `build/formal/<task>.log`. Depths are the task depths in `formal/mx_dot.sby`. Times are the seconds printed by `scripts/formal.sh`.

## Properties (`rtl/mx_dot_props.sv`, bound into `mx_dot`)

| property | meaning |
|---|---|
| `p_out_stable` | a stalled output keeps `out_valid` and `out_fp32` |
| `p_no_spurious_out` | an output handshake only happens when a transaction is outstanding |
| `p_reset_clears_now` / `_next` | `out_valid` and `in_ready` are low in reset; `out_valid` is low on the edge after reset |
| `p_bounded_latency` | BMC only. An accept with `out_ready` high reaches `out_valid` at LAT (2 for ARCH=1, 6 for ARCH=0) |
| `h_count`, `h_front` | helper invariants that make the safety properties inductive |

`c_later_acc` lives in `formal/mx_dot_later.sv` (`rtl/mx_dot_props.sv` is unchanged). Prove tasks compile with `MXP_SAFETY_ONLY`, so they omit `p_bounded_latency`. BMC tasks include it. Cover depth is 16 (ARCH=1) and 24 (ARCH=0).

## Results

| ARCH | task | mode | depth | result | time |
|---|---|---|---|---|---:|
| 1 | `prove_a1` | k-induction | 6 | PASS | 0 s |
| 1 | `bmc_a1` | BMC, including `p_bounded_latency` | 9 | PASS | 3 s |
| 1 | `cover_a1` | cover | 16 | PASS | 1 s |
| 0 | `prove_a0` | k-induction | 6 | PASS | 1 s |
| 0 | `bmc_a0` | BMC, including `p_bounded_latency` | 14 | PASS | 2 s |
| 0 | `cover_a0` | cover | 24 | PASS | 1 s |

`cover_a1` reached all five covers: `c_latency` step 5, `c_full` step 6, `c_reset_busy` step 6, `c_stall3` step 8, and `c_later_acc` (`formal/mx_dot_later.sv`) step 6.

`cover_a0` reached all five: `c_latency` step 9, `c_reset_busy` step 9, `c_stall3` step 12, `c_later_acc` step 13, `c_full` step 16.
