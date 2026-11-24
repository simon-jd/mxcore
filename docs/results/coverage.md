# Functional coverage (UVM)

Produced by `make uvm-all ARCH=N SEED=1 && make coverage ARCH=N`, using:

- Verilator 5.055 (OSS CAD Suite 2026-11-24, `5.055 devel rev v5.054-374-gb3a6da96b`);
- UVM 1800.2-2017 1.0 (antmicro/uvm-verilator 795b5f2).

Source: the commit `h1: coverage plan, SVA and formal` (parent b04bfbc). The bins are defined in
`docs/coverage_plan.md`. Counts are hits per test (seed 1), plus the merged total.

Tests:

- `directed_test`: all 1276 directed vectors, back to back.
- `random_test`: the first 20000 lines of `random_s1.vec`, with random input gaps and `out_ready` high 50% of
  cycles.
- `backpressure_test`: the directed set plus 5000 random vectors, with bursty `out_ready`; 15% of stalls last 50 to
  80 cycles.
- `reset_inflight_test`: 3000 random vectors and 40 resets of 1 to 3 cycles, alternating between exactly one and at
  least two transactions in flight.

All four tests pass with 0 UVM_ERROR, with the bound assertions (`rtl/mx_dot_props.sv`) active (`--assert`).

## ARCH=1

| required bin | backpressure_test_s1 | directed_test_s1 | random_test_s1 | reset_inflight_test_s1 | total |
|---|---:|---:|---:|---:|---:|
| result NaN | 464 | 105 | 1481 | 195 | 2245 |
| result +0 from cancellation | 430 | 5 | 1709 | 231 | 2375 |
| result +0 from all-zero products | 338 | 69 | 1072 | 162 | 1641 |
| result normal | 3892 | 461 | 13607 | 2035 | 19995 |
| result subnormal | 694 | 507 | 760 | 111 | 2072 |
| result +Inf | 197 | 48 | 628 | 94 | 967 |
| result -Inf | 166 | 12 | 631 | 94 | 903 |
| subnormal tie rounds up | 79 | 75 | 23 | 1 | 178 |
| subnormal tie rounds down | 82 | 80 | 13 | 1 | 176 |
| rounds to +0 (underflow) | 57 | 42 | 57 | 10 | 166 |
| rounds to -0 (underflow) | 38 | 27 | 55 | 4 | 124 |
| scale NaN on A only | 230 | 48 | 739 | 104 | 1121 |
| scale NaN on B only | 217 | 48 | 714 | 85 | 1064 |
| scale NaN on both | 17 | 9 | 28 | 6 | 60 |
| S = +4608 | 113 | 113 | 0 | 0 | 226 |
| S = -4608 | 50 | 50 | 0 | 0 | 100 |
| output stall 3..49 cycles (data checked stable) | 370 | 0 | 2486 | 197 | 3053 |
| output stall >= 50 cycles (data checked stable) | 64 | 0 | 0 | 0 | 64 |
| reset with 1 in flight | 0 | 0 | 0 | 20 | 20 |
| reset with >= 2 in flight | 0 | 0 | 0 | 20 | 20 |
| back-to-back acceptance | 5770 | 1275 | 7221 | 1869 | 16135 |
| [cover] 3 consecutive stalled cycles | 6292 | 0 | 4974 | 512 | 11778 |
| [cover] pipeline full | 7249 | 0 | 12837 | 659 | 20745 |
| [cover] reset while >= 2 held | 0 | 0 | 0 | 26 | 26 |
| [cover] bounded latency met | 5282 | 1276 | 5074 | 2350 | 13982 |

Required bins hit: 25/25.
