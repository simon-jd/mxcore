# mxcore

`mx_dot` is a SystemVerilog unit that computes the dot product of two 32-element MXFP4 blocks (OCP MX v1.0). The
elements are E2M1 and each block has one E8M0 scale. The result is rounded once to FP32 (round to nearest even).
Its handshake is valid/ready with backpressure (`contracts/mx_dot.md`).

There are two micro-architectures, selected with the `ARCH` parameter:

- `ARCH=1`: 32 lanes, one block per cycle.
- `ARCH=0`: 8 lanes, one block per 4 cycles.

Both are verified bit-exact against an exact offline reference model and synthesized to ASAP7.

Phase 3 adds MXFP8 elements (E4M3 and E5M2) in a new `mx_dot8`, a 4×4 output-stationary `mx_tile` whose 16 PEs
accumulate block results in FP32 (`fp32_add`, K order, from +0), and an AXI4-Stream/AXI4-Lite top `mx_tile_axi`
(`contracts/mx_tile.md`). `mx_dot` itself is unchanged.

## The numbers

| | ARCH=1 | ARCH=0 |
|---|---:|---:|
| latency / cycles per block | 2 / 1 | 6 / 4 |
| ASAP7 post-route area at 1100 ps | 1094.9 µm² | 510.5 µm² |
| worst setup slack at 1100 ps | +4.2 ps | +16.4 ps |
| power (OpenROAD, default activity) | 3.25 mW | 1.90 mW |
| throughput per area | **8.30·10⁵ blocks/s/µm²** | 4.45·10⁵ blocks/s/µm² |
| fastest period met (50 ps sweep) | 1100 ps (fails 1050) | 1000 ps (lowest period run) |

The fastest period is the one where post-route slack is non-negative. The sweep started at 1000 ps, so ARCH=0
was not run below it (its slack there is +1.2 ps).

Verification (seed 1, both ARCH):

- **Reference vectors:** 1276 directed and 100000 random, with expected bits from an exact rational model
  (`model/mxref.py`). That model is itself checked against `ml_dtypes`.
- **cocotb:** 4/4 tests pass.
- **UVM on Verilator:** 4/4 tests pass with 0 UVM_ERROR: directed, random 20k, long backpressure, and reset with
  transactions in flight.
- **Coverage:** every required functional-coverage bin is hit: 25/25 for ARCH=1, and 24/24 for ARCH=0, which
  excludes one bin that is unreachable by design.
- **Formal (SymbiYosys):** the handshake properties are proved by k-induction, bounded latency is checked by BMC,
  and every cover is reached.
- **Seeded bugs:** 8/8 caught for ARCH=1 and 10/10 for ARCH=0. The black-box rerun with the assertions removed
  is recorded next to them.

Details: `docs/results/` (`coverage.md`, `formal.md`, `mutation.md`, `ppa.md`). Each number there states the
command, the tool versions and the commit it came from. The design discussion is in `docs/review/phase2.md`.

## Phase 3 numbers

ASAP7, post-route, from `docs/results/ppa_p3.md` (rendered from the JSON records in `docs/results/ppa_p3/`; each
record names its commit and the pinned ORFS image). Latency and blocks per cycle are `contracts/mx_tile.md`
section 7.

| | `mx_dot8` E4M3 | `mx_dot8` E5M2 | `mx_tile_axi` FMT 0 (MXFP4) | FMT 1 (E4M3) | FMT 2 (E5M2) |
|---|---:|---:|---:|---:|---:|
| fastest period met (50 ps sweep) | 1050 ps (fails 1000) | 1050 ps (fails 1000) | 1950 ps (fails 1900) | misses 1950 by 14.26 ps | misses 1950 by 42.16 ps |
| worst setup slack at that period | +11.74 ps | +6.44 ps | +18.62 ps | −14.26 ps | −42.16 ps |
| cell area | 2462.12 µm² | 3270.99 µm² | 20845.70 µm² | 42502.20 µm² | 54256.60 µm² |
| area per MAC | 76.941 µm² | 102.218 µm² | 40.714 µm² | 83.012 µm² | 105.970 µm² |
| power (OpenROAD, default activity) | 9.461 mW | 13.272 mW | 17.425 mW | 35.068 mW | 45.974 mW |
| latency / block dots per cycle | 3 / 1 | 3 / 1 | 5 / 16 | 6 / 16 | 6 / 16 |

The tile columns are all at 1950 ps. The tile clock is set by the per-PE single-cycle `fp32_add` accumulator
(critical path from the tag-FIFO read pointer through `fp32_add` into the PE's result register); the MXFP8 tiles
use the same accumulator. Area per MAC divides the whole cell area by 32 MACs per block dot (16 × 32 for the tile).

Verification of the phase-3 parts:

- The [host MXFP8 reference model](PERF_REPORT.md) evaluated 334 versus 112 tiles/s across six paired
  replays while preserving every output bit. The measurements cover the software oracle.
- **UVM on Verilator, with a UVM register model:** the 8 tile tests pass for FMT 0, 1 and 2 (24 runs, 0 UVM_ERROR),
  and **167/167** applicable phase-3 coverage bins are hit (`docs/results/coverage_p3.md`).
- **Formal:** all 13 phase-3 SymbiYosys tasks pass: k-induction for `mx_dot8` and the tile protocol, BMC with the
  real PEs, and every cover reached (`docs/results/formal_p3.md`).
- **Seeded bugs:** 12/12 caught for FMT 0, 14/14 for FMT 1 and 16/16 for FMT 2 (`docs/results/mutation.md`).
- **Clean-clone regression:** `make regress MUTATION=1` runs all of phases 1-3, including every mutation run and its
  check against `mutation.md` (`docs/results/regress.md`).

The phase-3 decisions, what was tried and the open questions are in `docs/review/phase3.md`.

## Running it

```sh
scripts/setup-tools.sh && uv sync        # pinned OSS CAD Suite + UVM into .tools/, Python env into .venv/
make test                                # reference-model unit tests
make cocotb ARCH=1                       # cocotb tests (ARCH=0 or 1)
make uvm-all ARCH=1 && make coverage ARCH=1
make formal ARCH=1                       # prove_a1, bmc_a1, cover_a1
scripts/synth.sh 1 1100                  # ORFS/ASAP7 in Docker -> build/synth/arch1_p1100/metrics.json
tools/mutation.sh 1                      # seeded-bug run
make cocotb8 FMT=1                       # phase 3: mx_dot8 (FMT 1 or 2); also cocotb-add, cocotb-tile, cocotb-axi
make coverage-p3                         # every UVM tile test for FMT 0, 1, 2, then the phase-3 coverage check
scripts/formal.sh p3                     # phase-3 formal tasks
tools/mutation_p3.sh 0                   # phase-3 seeded bugs (FMT 0, 1 or 2)
scripts/synth.sh mx_tile_axi 0 1950      # -> build/synth/mx_tile_axi_f0_p1950/metrics.json
make regress MUTATION=1                  # everything above (except synthesis) from a clean clone of HEAD
```

The pinned tool versions are listed in `docs/versions.md`.

## What was designed here, and what is reused

Designed and written in this repository:

- the RTL: `rtl/mx_dot.sv` (both micro-architectures), `rtl/mx_dot8.sv`, `rtl/fp32_add.sv`, `rtl/mx_pe.sv`,
  `rtl/mx_tile.sv`, `rtl/mx_csr.sv` and `rtl/mx_tile_axi.sv`, and the properties bound into them
  (`rtl/mx_dot_props.sv`, `rtl/mx_dot8_props.sv`, `rtl/mx_pe_props.sv`, `rtl/mx_tile_axi_props.sv`);
- the contract for the phase-3 parts, `contracts/mx_tile.md`;
- the exact reference models and vector generators (`model/mxref.py`, `model/mx8ref.py`, `model/tileref.py`,
  `model/gen_vectors.py`, `model/gen_vectors8.py`), the vector file reader and writer (`model/vecio.py`), the
  timing table reader (`model/timing.py`), and the vectors (`vectors/`, phase 3 in `vectors/p3/`);
- the cocotb tests and their shared bench (`tests/cocotb/`: `bench.py`, `common.py`, `axi.py` and a test file per
  unit), and the pytest suite (`tests/`);
- the whole UVM environment: `uvm/` for `mx_dot` (sequences, drivers, monitors, scoreboard, coverage, four tests)
  and `uvm/tile/` for the tile (AXI4-Stream and AXI4-Lite agents, the UVM register model, the coverage probe and
  eight tests), with the runners `scripts/run-uvm.sh`, `scripts/run-uvm-tile.sh` and `scripts/uvm-lib.sh`;
- the coverage plan (`docs/coverage_plan.md`) and reports (`tools/coverage_report.py`,
  `tools/coverage_report_tile.py`);
- the formal setup (`formal/*.sby`, the PE stub and covers in `formal/`, `scripts/formal.sh`) and lint
  (`lint/lint.sh`, `lint/waive.vlt`);
- the seeded bugs (`mutants/`) and the mutation tooling (`tools/gen_mutants.sh`, `tools/gen_mutants_p3.sh`,
  `tools/mutation.sh`, `tools/mutation_p3.sh`, `tools/mut_lib.sh`, `tools/mut_classify.py`,
  `tools/mut_classify_p3.py`, `tools/check_mutation.py`);
- the ORFS design configs and constraints (`synth/`), `scripts/synth.sh`, the metrics extraction
  (`tools/synth_metrics.py`), the phase-3 PPA report and records (`tools/ppa_report.py`), the hierarchical area
  script (`scripts/synth_area.sh`) and the STA path queries (`scripts/sta_paths.sh`);
- results provenance and freshness (`tools/provenance.py`), the clean-clone regression (`scripts/regress.sh`), the
  tool setup and checks (`scripts/setup-tools.sh`, `scripts/check-tools.sh`, `scripts/env.sh`,
  `scripts/check_results.py`, `scripts/check-bench-guards.sh`, `scripts/probe-verilator.sh` with
  `scripts/probe/probe.sv`) and
  `tools/vcd_table.py`.

Reused, unmodified:

- **UVM library:** IEEE 1800.2-2017 1.0 via Antmicro's `uvm-verilator`.
- **Verilator** 5.055, Yosys, yosys-slang, SymbiYosys and Yices, all from YosysHQ OSS CAD Suite 2026-11-24.
- **cocotb** 2.1.0.
- **OpenROAD-flow-scripts** and the ASAP7 platform, in the `openroad/orfs` Docker image.
- **`ml_dtypes`**, used only as an independent E2M1/E8M0 decoder to check the reference model.
