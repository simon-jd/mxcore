# Full regression from a clean checkout, phases 1-3

Command: `make regress MUTATION=1` (= `bash scripts/regress.sh --mutation`), run once with `MXCORE_CONTRACTS` set, on home-ubuntu, from 2026-11-27T01:54:29-08:00 to 2026-11-27T04:01:21-08:00.
Clean checkout tested: `c40529406b573b6c050788b8b1c92bd2ebf2ad98` (h1p3: regress runs the noprops mutation on the recorded subsets). regress.sh clones HEAD into `build/clean/`, detaches the clone at that sha, checks that the clone's HEAD is that sha, and runs every step there. This file was committed after the run; it is not an input of any step.

Result: **`regress: PASS, 7613 s`** (2 h 6 min).

Tools: the pins of `scripts/env.sh` (the clone links this checkout's `.tools` and `.venv`); versions as printed by `tools/provenance.py` on the same host right after the run:
- Verilator: Verilator 5.055 devel rev v5.054-374-gb3a6da96b (mod)
- Yosys: Yosys 0.71+101 (git sha1 c20ecc62a, Release, Clang /usr/bin/clang++ 21.1.8)
- SymbiYosys: SBY v0.71-7-gb21f778
- Yices: Yices 2.8.0
- Python: Python 3.12.15
- UVM: 795b5f263c5d440c26e6d3598b406d44dd23fbd9
- ORFS image (not used by regress; synthesis is `scripts/synth.sh`): `openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124`

Every step, in order, with its time as printed by regress.sh:

| step | what it runs | result | time (s) |
|---|---|---|---:|
| model-tests | pytest suite (`make test`), contract required | PASS | 257 |
| lint | `make lint` (verilator -Wall, ARCH 0/1, FMT 0/1/2) | PASS | 1 |
| cocotb_a1 | `make cocotb ARCH=1` | PASS | 8 |
| uvm-all_a1 | `make uvm-all ARCH=1 SEED=1` | PASS | 87 |
| coverage_a1 | `make coverage ARCH=1 SEED=1` | PASS | 1 |
| uvm-random_a1_s2 | `make uvm TEST=random_test ARCH=1 SEED=2` | PASS | 38 |
| uvm-random_a1_s3 | `make uvm TEST=random_test ARCH=1 SEED=3` | PASS | 36 |
| formal_a1 | `make formal ARCH=1` | PASS | 4 |
| cocotb_a0 | `make cocotb ARCH=0` | PASS | 8 |
| uvm-all_a0 | `make uvm-all ARCH=0 SEED=1` | PASS | 82 |
| coverage_a0 | `make coverage ARCH=0 SEED=1` | PASS | 0 |
| uvm-random_a0_s2 | `make uvm TEST=random_test ARCH=0 SEED=2` | PASS | 36 |
| uvm-random_a0_s3 | `make uvm TEST=random_test ARCH=0 SEED=3` | PASS | 34 |
| formal_a0 | `make formal ARCH=0` | PASS | 3 |
| cocotb8_f1 | `make cocotb8 FMT=1` | PASS | 8 |
| cocotb8_f2 | `make cocotb8 FMT=2` | PASS | 10 |
| cocotb-add | `make cocotb-add` | PASS | 8 |
| cocotb-tile_f0 | `make cocotb-tile FMT=0` | PASS | 15 |
| cocotb-axi_f0 | `make cocotb-axi FMT=0` | PASS | 15 |
| cocotb-tile_f1 | `make cocotb-tile FMT=1` | PASS | 17 |
| cocotb-axi_f1 | `make cocotb-axi FMT=1` | PASS | 18 |
| cocotb-tile_f2 | `make cocotb-tile FMT=2` | PASS | 22 |
| cocotb-axi_f2 | `make cocotb-axi FMT=2` | PASS | 22 |
| uvm-tile-all_f0 | `make uvm-tile-all FMT=0 SEED=1` | PASS | 43 |
| uvm-tile-all_f1 | `make uvm-tile-all FMT=1 SEED=1` | PASS | 52 |
| uvm-tile-all_f2 | `make uvm-tile-all FMT=2 SEED=1` | PASS | 59 |
| coverage-p3 | `make coverage-p3` (UVM tile tests FMT 0-2, bins checked against coverage_p3.md) | PASS | 96 |
| formal-p3 | `scripts/formal.sh p3` | PASS | 58 |
| mutation_a1 | `tools/mutation.sh 1` | PASS | 714 |
| mutation-check_a1 | `tools/check_mutation.py` on that summary against docs/results/mutation.md | PASS | 0 |
| mutation_a0 | `tools/mutation.sh 0` | PASS | 886 |
| mutation-check_a0 | `tools/check_mutation.py` on that summary against docs/results/mutation.md | PASS | 0 |
| mutation-noprops_a1 | `tools/mutation.sh --noprops 1` on m5, m6, m8 (the mutants of the black-box table) | PASS | 400 |
| mutation-noprops-check_a1 | `tools/check_mutation.py` on that summary against docs/results/mutation.md | PASS | 0 |
| mutation-noprops_a0 | `tools/mutation.sh --noprops 0` on m5, m6, m9-m12 (the mutants of the black-box table) | PASS | 731 |
| mutation-noprops-check_a0 | `tools/check_mutation.py` on that summary against docs/results/mutation.md | PASS | 0 |
| mutation-p3_f0 | `tools/mutation_p3.sh 0` | PASS | 1029 |
| mutation-p3-check_f0 | `tools/check_mutation.py` on that summary against docs/results/mutation.md | PASS | 0 |
| mutation-p3_f1 | `tools/mutation_p3.sh 1` | PASS | 1235 |
| mutation-p3-check_f1 | `tools/check_mutation.py` on that summary against docs/results/mutation.md | PASS | 0 |
| mutation-p3_f2 | `tools/mutation_p3.sh 2` | PASS | 1579 |
| mutation-p3-check_f2 | `tools/check_mutation.py` on that summary against docs/results/mutation.md | PASS | 0 |

Each mutation-check step compares the fresh `summary.md` of the run before it with the recorded table in `docs/results/mutation.md`: a clean baseline, no invalid or unclassified row, and every row equal. So the phase-2 (ARCH 1 and 0, with and without the bound properties) and phase-3 (FMT 0, 1, 2) mutation tables are re-derived by this run.

UVM test lines printed at the end of the run:

- PASS directed_test ARCH=0 seed=1
- PASS random_test ARCH=0 seed=1
- PASS backpressure_test ARCH=0 seed=1
- PASS reset_inflight_test ARCH=0 seed=1
- PASS directed_test ARCH=1 seed=1
- PASS random_test ARCH=1 seed=1
- PASS backpressure_test ARCH=1 seed=1
- PASS reset_inflight_test ARCH=1 seed=1
- PASS csr_hw_reset_test FMT=0 seed=1
- PASS csr_access_test FMT=0 seed=1
- PASS tile_directed_test FMT=0 seed=1
- PASS tile_random_test FMT=0 seed=1
- PASS tile_backpressure_test FMT=0 seed=1
- PASS tile_reset_test FMT=0 seed=1
- PASS tile_err_test FMT=0 seed=1
- PASS tile_corner_test FMT=0 seed=1
- PASS csr_hw_reset_test FMT=1 seed=1
- PASS csr_access_test FMT=1 seed=1
- PASS tile_directed_test FMT=1 seed=1
- PASS tile_random_test FMT=1 seed=1
- PASS tile_backpressure_test FMT=1 seed=1
- PASS tile_reset_test FMT=1 seed=1
- PASS tile_err_test FMT=1 seed=1
- PASS tile_corner_test FMT=1 seed=1
- PASS csr_hw_reset_test FMT=2 seed=1
- PASS csr_access_test FMT=2 seed=1
- PASS tile_directed_test FMT=2 seed=1
- PASS tile_random_test FMT=2 seed=1
- PASS tile_backpressure_test FMT=2 seed=1
- PASS tile_reset_test FMT=2 seed=1
- PASS tile_err_test FMT=2 seed=1
- PASS tile_corner_test FMT=2 seed=1

Formal task lines:

- prove_a0: PASS (1 s)
- bmc_a0: PASS (2 s)
- cover_a0: PASS (0 s)
- prove_a1: PASS (1 s)
- bmc_a1: PASS (2 s)
- cover_a1: PASS (1 s)
- prove_f1: PASS (1 s)
- bmc_f1: PASS (2 s)
- cover_f1: PASS (1 s)
- prove_f2: PASS (1 s)
- bmc_f2: PASS (2 s)
- cover_f2: PASS (1 s)
- tile_prove_f0: PASS (1 s)
- tile_prove_f1: PASS (2 s)
- tile_bmc_f0: PASS (17 s)
- tile_bmc_stub_f0: PASS (20 s)
- tile_cover_f0: PASS (10 s)
- stub_bmc_lat2: PASS (0 s)
- stub_bmc_lat3: PASS (0 s)
