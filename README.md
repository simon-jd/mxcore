# mxcore

`mx_dot` is a SystemVerilog unit that computes the dot product of two 32-element MXFP4 blocks (OCP MX v1.0). The
elements are E2M1 and each block has one E8M0 scale. The result is rounded once to FP32 (round to nearest even).
Its handshake is valid/ready with backpressure (`contracts/mx_dot.md`).

There are two micro-architectures, selected with the `ARCH` parameter:

- `ARCH=1`: 32 lanes, one block per cycle.
- `ARCH=0`: 8 lanes, one block per 4 cycles.

Both are verified bit-exact against an exact offline reference model and synthesized to ASAP7.

## The numbers

| | ARCH=1 | ARCH=0 |
|---|---:|---:|
| latency / cycles per block | 2 / 1 | 6 / 4 |
| ASAP7 post-route area at 1100 ps | 1094.9 µm² | 510.5 µm² |
| worst setup slack at 1100 ps | +4.2 ps | +16.4 ps |
| power (OpenROAD, default activity) | 3.25 mW | 1.90 mW |
| throughput per area | **8.30·10⁵ blocks/s/µm²** | 4.45·10⁵ blocks/s/µm² |
| fastest period met (50 ps sweep) | 1100 ps (fails 1050) | 1000 ps |

The fastest period is the one where post-route slack is non-negative.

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
- **Seeded bugs:** all 8 are caught (ARCH=1). The 3 protocol bugs are caught even with the assertions removed.

Details: `docs/results/` (`coverage.md`, `formal.md`, `mutation.md`, `ppa.md`). Each number there states the
command, the tool versions and the commit it came from. The design discussion is in `docs/review/phase2.md`.

## Running it

```sh
scripts/setup-tools.sh && uv sync        # pinned OSS CAD Suite + UVM into .tools/, Python env into .venv/
make test                                # reference-model unit tests
make cocotb ARCH=1                       # cocotb tests (ARCH=0 or 1)
make uvm-all ARCH=1 && make coverage ARCH=1
make formal ARCH=1                       # prove_a1, bmc_a1, cover_a1
scripts/synth.sh 1 1100                  # ORFS/ASAP7 in Docker -> build/synth/arch1_p1100/metrics.json
scripts/regress.sh                       # everything above (except synthesis) from a clean clone of HEAD, both ARCH
tools/mutation.sh 1                      # seeded-bug run
```

The pinned tool versions are listed in `docs/versions.md`.

## What was designed here, and what is reused

Designed and written in this repository:

- the RTL (`rtl/mx_dot.sv`, both micro-architectures) and the protocol properties (`rtl/mx_dot_props.sv`);
- the exact reference model and vector generator (`model/`);
- the cocotb tests;
- the whole UVM environment (`uvm/`): sequences, drivers, monitors, scoreboard, coverage and the four tests;
- the coverage plan, the formal setup (`formal/mx_dot.sby`), the seeded bugs and mutation scripts, and the ORFS
  design config and metrics extraction.

Reused, unmodified:

- **UVM library:** IEEE 1800.2-2017 1.0 via Antmicro's `uvm-verilator`.
- **Verilator** 5.055, Yosys, yosys-slang, SymbiYosys and Yices, all from YosysHQ OSS CAD Suite 2026-11-24.
- **cocotb** 2.1.0.
- **OpenROAD-flow-scripts** and the ASAP7 platform, in the `openroad/orfs` Docker image.
- **`ml_dtypes`**, used only as an independent E2M1/E8M0 decoder to check the reference model.
