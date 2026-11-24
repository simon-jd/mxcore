# Formal results

Produced by `make formal ARCH=N` (`scripts/formal.sh`, which runs `formal/mx_dot.sby`), using:

- SymbiYosys and Yosys 0.71+101 (git c20ecc62a) with the yosys-slang plugin (`read_slang --formal`);
- the Yices 2.8.0 solver (engine `smtbmc yices`);
- all from OSS CAD Suite 2026-11-24.

Source: ARCH=1 rows from the commit `h1: coverage plan, SVA and formal` (parent b04bfbc), rerun unchanged with
the ARCH=0 RTL; ARCH=0 rows from the commit `h1: ARCH=0 micro-architecture` (parent 2c92d21). Logs are in `build/formal/<task>.log`.

## Properties (`rtl/mx_dot_props.sv`, bound into every `mx_dot`)

| property | meaning |
|---|---|
| `p_out_stable` | if `out_valid && !out_ready` at an edge, then at the next edge `out_valid` is still high and `out_fp32` is unchanged (unless reset is asserted) |
| `p_no_spurious_out` | an output handshake happens only when (accepted − delivered since reset) > 0 |
| `p_reset_clears_now` / `_next` | `out_valid` and `in_ready` are low while `rst_n` is low; `out_valid` is low on the edge after reset |
| `p_bounded_latency` | a transaction accepted at edge t with `out_ready` high from t to t+LAT−1 and no reset gives `out_valid` at t+LAT (LAT = 2 for ARCH=1, 6 for ARCH=0) |
| `h_count`, `h_front` | helper invariants: the outstanding count equals the transactions held in the design (front end — skid buffer for ARCH=1, input block register and finished-sum holding register for ARCH=0 — plus stage 1 and the output register), and the front-end state is consistent. They make the safety properties inductive. |

All properties are gated by `seen_reset`, because the contract requires a reset before use. Properties are
written as clocked immediate assertions over explicit history registers, not as concurrent SVA sequences: the
pinned yosys-slang rejects `|->`, `|=>` and `[*n]` ("unsupported SVA feature"). The same file runs in the Verilator
simulations (cocotb and UVM, `--assert`).

## Results

| ARCH | task | mode | depth | result | time |
|---|---|---|---|---|---|
| 1 | `prove_a1` | k-induction: p_out_stable, p_no_spurious_out, p_reset_clears_*, h_* | 6 | **PASS** (basecase + induction) | < 1 s |
| 1 | `bmc_a1` | BMC: all properties including p_bounded_latency | 6 (= LAT + 4) | **PASS** | < 1 s |
| 1 | `cover_a1` | cover: c_stall3, c_full (3 held), c_reset_busy, c_latency | 16 | **PASS**: all 4 reached (steps 8, 6, 6, 5) | < 1 s |

| 0 | `prove_a0` | k-induction: p_out_stable, p_no_spurious_out, p_reset_clears_*, h_* | 6 | **PASS** (basecase + induction) | < 1 s |
| 0 | `bmc_a0` | BMC: all properties including p_bounded_latency | 10 (= LAT + 4) | **PASS** | < 1 s |
| 0 | `cover_a0` | cover: c_stall3, c_full (4 held), c_reset_busy, c_latency | 24 | **PASS**: all 4 reached (steps 12, 16, 9, 9) | < 1 s |

The ARCH=0 cover depth is 24 because filling all four holding places (input block, finished sum, stage 1, stalled
output) needs four accepted blocks at one per 4 cycles; it is first reached at step 16.

During bring-up `bmc_a0` found that the ARCH=0 latency is 6 cycles, not the 5 first written in the RTL header
(acceptance edge, 4 accumulate edges, the last of which loads stage 1, then the output register). The header,
`LAT` in the properties and `tools/synth_metrics.py` were corrected to 6; the RTL was not changed.
