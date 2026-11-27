# Functional coverage (UVM)

Produced at commit `93a717b70768700cdd691539d4a0727370d80110` (dirty: false).

Command: `make uvm-all ARCH=1 SEED=1 && make coverage ARCH=1` and `make uvm-all ARCH=0 SEED=1 && make coverage ARCH=0`.

Tools:
- Verilator: Verilator 5.055 devel rev v5.054-374-gb3a6da96b (mod)
- Yosys: Yosys 0.71+101 (git sha1 c20ecc62a, Release, Clang /usr/bin/clang++ 21.1.8)
- SymbiYosys: SBY v0.71-7-gb21f778
- Yices: Yices 2.8.0
- Python: Python 3.12.15
- UVM: 795b5f263c5d440c26e6d3598b406d44dd23fbd9

The four tests in `uvm/tests.list` each printed `MXDOT TEST PASSED` with `UVM_ERROR : 0` and `UVM_FATAL : 0`, for ARCH 1 and ARCH 0, seed 1. Counts below are the Verilator coverage points merged by `tools/coverage_report.py` (the bodies of `build/uvm/coverage_arch1.md` and `build/uvm/coverage_arch0.md` from that run).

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
