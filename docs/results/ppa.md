# PPA: ARCH=1 vs ARCH=0

## Micro-architecture (cycles)

Source: the commit `h1: ARCH=0 micro-architecture` (parent 2c92d21). The latencies are BMC-checked by `p_bounded_latency`
(`make formal ARCH=N`, BMC depth latency + capacity + 4, SymbiYosys + yosys-slang + Yices 2.8.0, OSS CAD Suite 2026-11-24) and by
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

## Synthesis and place-and-route (ASAP7)

Produced by `scripts/synth.sh <ARCH> <PERIOD_PS>` (log and `metrics.json` in `build/synth/arch<N>_p<PERIOD>/`), using:

- OpenROAD-flow-scripts in Docker image `openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124`
  (created 2026-11-24). The image bundles Yosys 0.68+post with the slang frontend (`SYNTH_HDL_FRONTEND=slang`);
  OpenROAD reports its version as `unknown`.
- Platform ASAP7, with the configuration in `synth/config.mk` (core utilization 40%, place density 0.60) and
  `synth/constraint.sdc` (one clock; input and output delays at 20% of the period).
- `tools/synth_metrics.py` to extract the numbers.

RTL: `rtl/mx_dot.sv` as of e7c3e24 (`h1: ARCH=0 micro-architecture`). The doc was written in the commit
`h1: synthesis comparison`. The full flow ran through routing and finish; the numbers below are post-route
(`6_finish`).

### Period sweep (worst setup slack after routing)

| period | ARCH=1 WNS | ARCH=0 WNS |
|---|---:|---:|
| 1000 ps (1.0 GHz) | −83.8 ps (TNS −361 ps), **fails** | +1.2 ps, meets |
| 1050 ps | −39.4 ps (TNS −100 ps), **fails** | +14.4 ps, meets |
| 1100 ps (909 MHz) | **+4.2 ps, meets** | **+16.4 ps, meets** |

The plan's target was 1.0 GHz. ARCH=1 misses it by 8%, so the comparison uses **1100 ps**, the fastest period
in the sweep (50 ps steps) that both meet.

### Comparison at 1100 ps

| | ARCH=1 | ARCH=0 | ARCH=1 / ARCH=0 |
|---|---:|---:|---:|
| cell area after synthesis (µm²) | 952.0 | 474.4 | 2.01× |
| cell area after routing (µm², incl. buffers/clock tree) | 1094.9 | 510.5 | 2.14× |
| standard cells | 11130 | 4810 | 2.31× |
| worst setup slack (ps) | +4.2 | +16.4 | |
| worst hold slack (ps) | +36.0 | +35.2 | |
| total power, ORFS default activity (mW) | 3.25 | 1.90 | 1.71× |
| latency (cycles) | 2 | 6 | |
| latency (ns) | 2.2 | 6.6 | |
| cycles per block | 1 | 4 | |
| throughput (Mblocks/s) | 909 | 227 | 4.0× |
| **blocks/s per µm²** | **8.30·10⁵** | **4.45·10⁵** | **1.86×** |
| energy per block (power × cycles per block × period, pJ) | 3.6 | 8.4 | 0.43× |

The power numbers are OpenROAD estimates with the flow's default switching activity, not a simulation trace, so
only the ratio means much. For reference, ARCH=0 at 1000 ps: 533.1 µm², 2.18 mW, 4.69·10⁵ blocks/s/µm².

Worst setup paths:

- ARCH=1: skid-buffer valid → input select → 32-product adder tree → stage-1 sum `s1_s`.
- ARCH=0: quarter counter `k` → 4:1 quarter select → 8-product sum plus accumulator add → `acc_s`.

### What the 4× parallelism costs, and what an array should replicate

ARCH=1 multiplies 4× as many elements per cycle for 2.1× the routed area and about 1.7× the power. ARCH=0 does not
shrink by 4×, for two reasons:

- It still needs the full shared back end: the E8M0 scale add, the rounding stage and the output register.
- It adds state ARCH=1 does not have: a 272-bit input block register, the accumulator, the finished-sum holding
  register and the control.

Narrowing the multiplier array also barely shortens the critical path. The adder tree loses two levels, but the
quarter mux and the accumulator add put about that much back. So both designs close timing at almost the same clock
(ARCH=1 needs about 1.09 ns, ARCH=0 just under 1.0 ns).

The result:

- ARCH=1 delivers 1.86× the throughput per µm² and uses less than half the energy per block.
- Its latency is 3× lower (2 vs 6 cycles).

**An array should replicate ARCH=1.** ARCH=0 is only the better choice if:

- one instance must fit below roughly 1100 µm²;
- the operand bandwidth feeding each unit is only about 8 elements per cycle, in which case ARCH=1 would sit idle
  3/4 of the time and its extra area would buy nothing.
