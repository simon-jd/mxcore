# Phase 2 review: mxcore (`mx_dot`)

This page covers the decisions, what was tried, the numbers and the open questions. The evidence is in
`docs/results/`.

## Design decisions

- **Exact integer core, one rounding.** Each E2M1 value times 2 is an integer in {0, 1, 2, 3, 4, 6, 8, 12}.
  - So S = Σ qa·qb is an exact signed integer with |S| ≤ 32·144 = 4608 (14 bits).
  - The only floating-point step is S·2^(sa+sb−256), rounded once to FP32 (RNE).
  - That step is a leading-zero count, an exponent add and a rounding shifter, with explicit subnormal, ±Inf and
    NaN paths.
  - There is no intermediate rounding, so "bit-exact" is well defined.
- **The reference is offline and exact.** Python with `Fraction`, checked against `ml_dtypes` as an independent
  decoder, writes vector files.
  - The testbenches (cocotb and UVM) only read vectors and compare bits.
  - No testbench re-implements the arithmetic, so a shared misunderstanding cannot hide a bug.
- **ARCH=1:**
  - The datapath is 32 lanes, an adder tree into stage 1, then a rounding and output register: latency 2.
  - A one-entry skid buffer registers `in_ready`, so it does not depend combinationally on `out_ready`. Full
    throughput is kept under any `out_ready` pattern.
- **ARCH=0:**
  - The datapath is 8 lanes over 4 cycles into an accumulator, sharing ARCH=1's rounding stage and output register.
  - A one-entry holding register lets a finished sum wait while stage 1 is blocked, so the accumulator never stalls
    mid-block.
  - `in_ready` rises in the cycle of the last quarter, which overlaps the next acceptance with the end of the
    current block. Steady state is exactly 4 cycles per block; latency is 6.
- **Properties as immediate assertions over history registers.** The pinned yosys-slang rejects concurrent SVA
  (`|->`, `|=>`, `[*n]`).
  - The same `mx_dot_props.sv` is bound into the design for formal and for both simulators.
  - Two helper invariants make the safety properties k-inductive at depth 6 for both ARCH:
    - `h_count`: outstanding transactions equal the transactions held in the design.
    - `h_front`: the front-end state is consistent.

## What was tried

- **Concurrent SVA first.** It was rejected by yosys-slang, so the properties were rewritten. Verilator accepted
  both forms.
- **ARCH=0 latency.** It was first written as 5 in the header. `bmc_a0` produced a counterexample at step 8: the
  acceptance edge, 4 accumulate edges and the output edge make 6. The documentation and `LAT` were fixed and the RTL
  was not changed. The bounded-latency property paid for itself here.
- **Seeded bugs.** 8 hand-written mutants were all caught.
  - The first run caught `m8_skid_overrun` only through a white-box helper assertion.
  - It was rerun with the assertions removed, and the black-box scoreboard still caught it.
  - Formal is deliberately blind to data-path mutants (m1–m4, m7); the vectors cover those.
- **Clock target.** 1.0 GHz was the target. ARCH=1 misses it by 84 ps post-route.
  - The sweep (1000, 1050, 1100 ps) gives 1100 ps as the fastest common period.
  - ARCH=0 meets 1.0 GHz with 1 ps to spare, so narrowing the datapath buys almost no frequency.

## The numbers (ASAP7, 1100 ps, post-route)

| | ARCH=1 | ARCH=0 |
|---|---:|---:|
| area | 1094.9 µm² | 510.5 µm² |
| power (default activity) | 3.25 mW | 1.90 mW |
| latency / cycles per block | 2 / 1 | 6 / 4 |
| blocks/s/µm² | 8.30·10⁵ | 4.45·10⁵ |
| energy per block | 3.6 pJ | 8.4 pJ |

Four times the lanes cost 2.1× the area, because:

- ARCH=0 pays for a 272-bit input register, an accumulator, a holding register and control;
- both designs pay for the same rounding back end.

ARCH=1 therefore wins on throughput per area (1.86×), energy per block and latency. An array should replicate ARCH=1
unless per-unit operand bandwidth is only about 8 elements per cycle.

## Coverage and verification status

- **Simulation:** cocotb 4/4 and UVM 4/4 pass for both ARCH, seed 1.
- **Required coverage bins:** 25/25 for ARCH=1 and 24/24 for ARCH=0. Back-to-back acceptance is unreachable for
  ARCH=0 and is excluded, with the reason recorded in `docs/coverage_plan.md`.
- **Formal:** all tasks pass for both ARCH.
- **Clean checkout:** `scripts/regress.sh` reruns everything except synthesis from a clean clone. On a clone of 8f3504f (`h1: synthesis comparison`; this commit adds only docs and the script), every step passed for both ARCH: model tests, cocotb, all 4 UVM tests, coverage and formal prove/bmc/cover (summary in `build/regress.log`).

## Open questions

1. **Power.** The figures use OpenROAD's default switching activity. A SAIF/VCD from the UVM random test would give
   real numbers, and the energy-per-block ratio may move.
2. **ARCH=1 at 1 GHz.** The critical path is skid valid → input mux → 32-product adder tree → stage-1 sum. Possible
   fixes:
   - split the tree across the skid register (pre-add pairs at input);
   - use a carry-save tree;
   - retime one level.

   Any of these would likely close 84 ps, at the cost of area or a third cycle of latency.
3. **Seeds and depth.** Resolved after this page was written, except for the unbounded latency proof.
   - Seeds: `scripts/regress.sh` runs `random_test` with seeds 2 and 3 for both ARCH next to the seed-1 suite
     (`docs/results/regress.md`). The coverage bins are recorded for seed 1 (`docs/results/coverage.md`).
   - Depth: bounded latency is still BMC only (`p_bounded_latency` in `docs/results/formal.md`); the safety
     properties are proved by k-induction. An unbounded latency proof would need a helper invariant tying
     `lat_track` to the pipeline state.
4. **Mutation for ARCH=0.** Resolved: ARCH=0 got its own mutants for `k`, the holding register and the `in_ready`
   rule. `docs/results/mutation.md` records 10/10 caught for ARCH=0, plus the black-box run without the
   properties.
5. **Contract scope.** Output is FP32 only. An FP32-accumulating array would want either a wider internal format
   between units or accumulation of S before scaling, which is a design choice for H3.
