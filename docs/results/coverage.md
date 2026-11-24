# Functional coverage (UVM)

Produced by `make uvm-all ARCH=N SEED=1 && make coverage ARCH=N`, using:

- Verilator 5.055 (OSS CAD Suite 2026-11-24, `5.055 devel rev v5.054-374-gb3a6da96b`);
- UVM 1800.2-2017 1.0 (antmicro/uvm-verilator 795b5f2).

Source: ARCH=1 from the commit `h1: coverage plan, SVA and formal` (parent b04bfbc); ARCH=0 from the commit
`h1: ARCH=0 micro-architecture` (parent 2c92d21). The bins are defined in
`docs/coverage_plan.md`. Counts are hits per test (seed 1), plus the merged total.

Tests:

- `directed_test`: all 1276 directed vectors, back to back.
- `random_test`: the first 20000 lines of `random_s1.vec`, with random input gaps and `out_ready` high 50% of
  cycles.
- `backpressure_test`: the directed set plus 5000 random vectors, with bursty `out_ready`; 15% of stalls last 50 to
  80 cycles.
- `reset_inflight_test`: 3000 random vectors and 40 resets of 1 to 3 cycles, alternating between exactly one and at
  least two transactions in flight.

For both ARCH values, all four tests pass with 0 UVM_ERROR, with the bound assertions (`rtl/mx_dot_props.sv`) active (`--assert`).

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

## ARCH=0

| required bin | backpressure_test_s1 | directed_test_s1 | random_test_s1 | reset_inflight_test_s1 | total |
|---|---:|---:|---:|---:|---:|
| result NaN | 464 | 105 | 1481 | 199 | 2249 |
| result +0 from cancellation | 430 | 5 | 1709 | 234 | 2378 |
| result +0 from all-zero products | 338 | 69 | 1072 | 165 | 1644 |
| result normal | 3892 | 461 | 13607 | 2040 | 20000 |
| result subnormal | 694 | 507 | 760 | 108 | 2069 |
| result +Inf | 197 | 48 | 628 | 90 | 963 |
| result -Inf | 166 | 12 | 631 | 91 | 900 |
| subnormal tie rounds up | 79 | 75 | 23 | 1 | 178 |
| subnormal tie rounds down | 82 | 80 | 13 | 1 | 176 |
| rounds to +0 (underflow) | 57 | 42 | 57 | 10 | 166 |
| rounds to -0 (underflow) | 38 | 27 | 55 | 3 | 123 |
| scale NaN on A only | 230 | 48 | 739 | 106 | 1123 |
| scale NaN on B only | 217 | 48 | 714 | 87 | 1066 |
| scale NaN on both | 17 | 9 | 28 | 6 | 60 |
| S = +4608 | 113 | 113 | 0 | 0 | 226 |
| S = -4608 | 50 | 50 | 0 | 0 | 100 |
| output stall 3..49 cycles (data checked stable) | 846 | 0 | 2482 | 310 | 3638 |
| output stall >= 50 cycles (data checked stable) | 161 | 0 | 0 | 0 | 161 |
| reset with 1 in flight | 0 | 0 | 0 | 20 | 20 |
| reset with >= 2 in flight | 0 | 0 | 0 | 20 | 20 |
| back-to-back acceptance (excluded) | 0 | 0 | 0 | 0 | 0 |
| [cover] 3 consecutive stalled cycles | 14786 | 0 | 4987 | 690 | 20463 |
| [cover] pipeline full | 11339 | 0 | 489 | 6 | 11834 |
| [cover] reset while >= 2 held | 0 | 0 | 0 | 24 | 24 |
| [cover] bounded latency met | 2569 | 1276 | 327 | 1452 | 5624 |

Required bins hit: 24/24.
Excluded for ARCH=0: back-to-back acceptance (ARCH=0 accepts one block per 4 cycles; two acceptances are never on consecutive cycles (in_ready drops after an acceptance)).

ARCH=0 accepts one block per 4 cycles, so input gaps and the stall pattern of each test give different
histograms from ARCH=1, but every required bin is hit.
