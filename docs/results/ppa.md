# PPA: ARCH=1 vs ARCH=0

## Micro-architecture (cycles)

Source: the commit `h1: ARCH=0 micro-architecture` (parent 2c92d21). The latencies are checked by `p_bounded_latency`
(`make formal ARCH=N`, BMC depth LAT+4, SymbiYosys + yosys-slang + Yices 2.8.0, OSS CAD Suite 2026-11-24) and by
the `c_latency` cover in simulation (Verilator 5.055).

| | ARCH=1 | ARCH=0 |
|---|---|---|
| elements multiplied per cycle | 32 | 8 |
| latency (accepted at edge t → `out_valid` at edge t+L, `out_ready` high) | **2** | **6** |
| cycles per block (steady-state throughput) | **1** | **4** |
| maximum transactions held | 3 (skid buffer, stage 1, output) | 4 (input block, finished sum, stage 1, output) |
| `in_ready` | low only while the skid buffer is full | high when idle and in the cycle of the last quarter (if the holding register is free) |

ARCH=0 latency in detail: the acceptance edge loads the input block register; four edges each add one 8-element
quarter into the accumulator (the fourth also loads the rounding stage, or the holding register if stage 1 is blocked);
one more edge loads the output register. Both versions share the rounding stage, the output register and the
handshake. Both pass all cocotb and UVM tests and all formal tasks bit-exact (see `coverage.md` and `formal.md`).
