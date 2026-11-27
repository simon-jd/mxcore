# H1 MXCore phase 3 (MXFP8, 4×4 `mx_tile`, AXI) Implementation Plan

> Steps use checkbox syntax; tick them in this file as you go and commit the ticks with the work. Tests come
> before the code they check.

**Goal:** Extend mxcore with MXFP8 elements (E4M3 and E5M2, OCP MX v1.0), a 4×4 output-stationary `mx_tile` that
accumulates block results in FP32 in K order, and an AXI4-Stream/AXI4-Lite top `mx_tile_axi`. Verify it bit-exact
against the extended reference model. Extend the UVM environment (with a UVM register model), the coverage plan,
SVA/formal and the seeded bugs to the new parts. Report ASAP7 PPA for the tile.

**Architecture:** As in phase 1–2, Python computes every expected value offline with exact rationals and writes
vector files. RTL testbenches only read vectors and compare bits. New arithmetic lives in new modules: `mx_dot8`
(MXFP8 block dot product, `FMT` parameter), `fp32_add` (binary32 RNE adder), `mx_tile` (16 PEs; each PE is
`mx_dot` ARCH=1 for FMT 0 or `mx_dot8`, plus an `fp32_add` accumulator) and `mx_tile_axi` (stream join, KB
framing, result drain, CSR). `mx_dot` is instantiated unchanged.

**Tech Stack:** unchanged from `docs/plan.md` (Verilator 5.055 + UVM 2017-1.0, cocotb 2.1, Python 3.12 via `uv`,
`ml_dtypes`, OSS CAD Suite yosys/yosys-slang/sby, ORFS ASAP7 image pinned in `scripts/env.sh`). There are no new
tools. The AXI drivers for cocotb are written here; `cocotbext-axi` is not used.

**Spec:** `contracts/mx_tile.md` (new; binding for everything added in phase 3), `../contracts/mx_dot.md` (binding,
unchanged), `../docs/design.md` H1 section (milestone 3). Read both contracts before Task 11.

## Global Constraints

- Everything in `docs/plan.md` "Global Constraints" still holds, except the scope line, which this plan replaces.
  Commit messages are `h1p3: <task>`, with no trailer or co-author lines.
- **`mx_dot` is frozen.** Its ports and its MXFP4 behaviour stay exactly as in `../contracts/mx_dot.md`, because
  the H3 project drives it. Do not edit `rtl/mx_dot.sv` or `rtl/mx_dot_props.sv` in this phase. New formats go in
  new modules. Every existing MXFP4 vector keeps passing, for both ARCH (`make regress`).
  `tests/test_frozen.py` checks this (Task 11).
- Never edit `../contracts/` or `../mxcore-accel/` (next to this repository). New shared definitions go in
  `contracts/mx_tile.md`, in this repository.
- Expected results come only from `model/` (`mxref.py`, `mx8ref.py`, `tileref.py`). Testbenches never compute
  expected values.
- The FP8 encoding and conversion rules in `contracts/mx_tile.md` were written without network access to the OCP
  PDF. The model's decoders are therefore checked bit for bit against `ml_dtypes` `float8_e4m3fn` / `float8_e5m2`
  (all 256 codes each), and the contract says which choice is this project's own (the exact sum, section 2).
- Every number in `docs/results/` states the command, tool versions and git commit. Results that depend on the RTL
  name the commit they were produced at, and a test checks they are not stale. After the refactor that is one table:
  `tools/provenance.py` maps each results file to its inputs and `tests/test_results_fresh.py` checks every file in
  `docs/results/`; `ppa_p3.md` and `ppa_p3/` are delegated to `tests/test_ppa_p3.py`.
- Keep `STATUS.md` current (first line `STATE: RUNNING|DONE|BLOCKED`).

## Review Focus

1. E4M3 code 0x7E (448) is a normal number while 0x7F/0xFF are NaN; E5M2 Inf·0 → NaN, opposite Infs → NaN, a single
   Inf beats any finite sum (Task 11 `test_e4m3_specials`, `test_e5m2_inf_rules`; Task 13 directed vectors).
2. FP8 rounding inside the normal range: ties to even decided by bits far below the 24-bit significand (sticky
   over a 69-bit S) (Task 11 `test_fp8_normal_range_ties`; coverage bin `fp8_tie_normal`).
3. K-order FP32 accumulation from +0.0: −0 block results, cancellation to +0, subnormal partial sums, Inf + (−Inf)
   across k-steps (Task 11 `test_tile_order_matters`, `test_fp32_add_vs_numpy`; Task 15 `test_tile_signed_zero`).
4. AXI4-Stream: A and B beats arriving in different cycles join correctly; `m_axis_c` TDATA/TLAST stable while
   TREADY is low (Task 16 `test_stream_skew`, Task 19 `p_axis_c_stable`).
5. Reset and SOFT_RESET in the middle of a job, and a KMINUS1 write during a job (it takes effect at the next job)
   (Task 16 `test_soft_reset_midjob`, `test_kminus1_latched`; Task 17 `tile_reset_test`).
6. TLAST in the wrong place: ERR bit set, job still framed by KB (Task 16 `test_tlast_error`).
7. `mx_dot` unchanged and MXFP4 still bit-exact (Task 11 `test_frozen.py`, `make regress`).

---

### Task 11: Contract, frozen-interface guard and reference model (MXFP8, FP32 add, tile)

**Files:** `contracts/mx_tile.md` (written with this plan), create `model/mx8ref.py`, `model/tileref.py`,
`tests/test_mx8ref.py`, `tests/test_tileref.py`, `tests/test_frozen.py`.

**Interfaces (Produces):**
- `mx8ref.FMT_E4M3 = 1`, `FMT_E5M2 = 2`; `decode(fmt, code) -> Fraction | str` (`"nan"`, `"+inf"`, `"-inf"`)
- `int_form(fmt, code) -> int` (I(x) per contract §1); `UNIT = {0: 1, 1: 9, 2: 16}`
- `mx_dot8_bits(fmt, a: list[int], sa, b: list[int], sb) -> int` (contract §2)
- `quantize_block(fmt, xs: list[Fraction|float], saturate=True) -> (codes, scale)` (contract §3)
- `pack8(codes) -> int` / `unpack8(v) -> list[int]` (256-bit layout)
- `tileref.fp32_add_rne(x: int, y: int) -> int` (exact via `Fraction`, then `mxref.round_to_fp32_bits`)
- `tileref.block_dot(fmt, a, sa, b, sb) -> int` (FMT 0 → `mxref.mx_dot_bits`, else `mx_dot8_bits`)
- `tileref.tile_ref(fmt, A, B) -> list[int]`, where A[i][k] and B[j][k] are `(codes, scale)` → 16 words (row-major)

- [x] Tests first. `test_frozen.py`: `rtl/mx_dot.sv`'s module header has exactly the parameter and ports of
  `../contracts/mx_dot.md` (parsed from both); `git diff --quiet <phase-2 tag commit 9a2f18f> -- rtl/mx_dot.sv
  rtl/mx_dot_props.sv`.
  `test_mx8ref.py`:
  - `test_decode_matches_ml_dtypes`: all 256 codes of each format vs `ml_dtypes`, including NaN/Inf classes and −0.
  - `test_int_form_exact`: I(x)·2^−u == decode for every finite code; max |I| per contract.
  - `test_products_match_ml_dtypes`: all 65 536 code pairs per format, exact `Fraction` product vs float64 product
    of the `ml_dtypes` values (exact in float64).
  - `test_e4m3_specials`: 0x7E = 448, 0x7F/0xFF → NaN result, 0x80 is −0.
  - `test_e5m2_inf_rules`: Inf·0, +Inf with −Inf, a single Inf with a finite sum of the opposite sign, NaN scale
    together with an Inf.
  - `test_fp8_normal_range_ties`: S chosen with bit pattern `1 x…x 1 000…0` (exact tie), `…1 000…01` (above the
    tie) and an even/odd kept LSB, for E5M2 and E4M3.
  - `test_overflow_and_subnormal`: max·max with sa = sb = 254 → +Inf, plus a subnormal result, for each format.
  - `test_zero_is_plus_zero`, `test_pack8_roundtrip`.
  - `test_quantize`: saturating vs non-saturating overflow, all-zero block, NaN input → scale 0xFF, and
    quantize→decode error within half an ulp.
  `test_tileref.py`:
  - `test_fp32_add_vs_numpy`: 200 000 random pairs, biased to subnormals, cancellation, Inf, NaN and huge exponent
    gaps. Bits equal `np.float32(x) + np.float32(y)` with NaN canonicalised.
  - `test_fp32_add_signed_zero`: (+0)+(−0), (−0)+(−0), x+(−x).
  - `test_tile_order_matters`: three block results where (d0+d1)+d2 ≠ d0+(d1+d2) in binary32; tile_ref uses the K
    order.
  - `test_tile_fmt0_matches_mx_dot`: KB = 1 tile with FMT 0 equals `mx_dot_bits` per PE.
- [x] Implement with `fractions.Fraction`, no floats in the model (`ml_dtypes`/numpy only in tests).
- [x] Verify: `make test` passes; commit `h1p3: reference model for MXFP8, fp32 add and tile`.

### Task 12: Vectors for MXFP8, fp32_add and the tile

**Files:** Modify `model/gen_vectors.py` (new subcommands; the MXFP4 output stays byte-identical); create
`tests/test_gen_vectors8.py`; generate `e4m3_directed.vec`, `e4m3_random_s1.vec`, `e5m2_directed.vec`,
`e5m2_random_s1.vec`, `fp32_add_directed.vec`, `fp32_add_random_s1.vec`, `tile_f{0,1,2}_directed.tvec`,
`tile_f{0,1,2}_random_s1.tvec`. Committed vectors total ≤ 40 MB; random sizes are picked to fit.
The refactor moved every phase-3 vector file into `vectors/p3/` (refactor review M25): H3 reads the top level of
`vectors/` at a pinned commit and expects only `directed.vec` and `random_s1.vec` there. The phase-3 benches,
coverage and mutation runs read `vectors/p3/`.

**Interfaces:** CLI `uv run python -m model.gen_vectors --out vectors/ --seed 1 --random 100000` (unchanged; MXFP4)
and `--set mx8 --random 20000`, `--set fp32add --random 50000`, `--set tile --jobs 300`. Readers
`read_vec8(path)`, `read_add(path)`, `read_tvec(path) -> list[Job]`.

- [x] Directed MXFP8 set, per format: every Review Focus case; every code against code 0x38/0x3C (= 1.0); NaN
  element at index 0 and index 31; for E5M2 every Inf combination; S = 0 by cancellation; max |S| both signs;
  normal-range ties (both directions, and sticky-only); subnormal ties; overflow by one ulp; scales from the
  phase-1 boundary list.
- [x] Random MXFP8: as for MXFP4 (uniform, sparse, cancellation-heavy, scale mix), plus 10% blocks made by
  `quantize_block` from Gaussian data with an outlier (realistic MX data).
- [x] fp32_add directed set: ±0 combinations, subnormal + subnormal → normal, cancellation, exponent gaps 0–30 and
  > 25, ties, overflow to Inf, Inf − Inf, NaN payloads.
- [x] Tile jobs: KB ∈ {1, 2, 3, 7, 32, random 1–64}. They include jobs whose C needs the K order, −0 blocks, a NaN
  block mid-K, Inf then −Inf across k, and a reused operand (the same A for 4 jobs).
- [x] Tests: `test_mx4_vectors_unchanged` (regenerating gives byte-identical `vectors/directed.vec` and
  `random_s1.vec`); format round-trips; determinism; 1 000 random lines of each new file re-checked against the
  model.
- [x] Verify: `make test`; `make vectors` leaves `git status` clean; commit `h1p3: MXFP8, fp32 add and tile vectors`.

### Task 13: `mx_dot8` RTL (E4M3 and E5M2)

**Files:** Create `rtl/mx_dot8.sv`, `tests/cocotb/test_mx_dot8.py`, `tests/cocotb/Makefile.mx_dot8` (or a TOPLEVEL
switch in the existing Makefile, which keeps the mx_dot defaults), `Makefile` target `make cocotb8 FMT=<1|2>`.

**Interfaces:** ports per `contracts/mx_tile.md` §5. Header comment documents latency per FMT. The handshake (skid
buffer, reset dropping in-flight results) copies the ARCH=1 front end of `mx_dot` into the new file; `mx_dot.sv`
itself is not edited.

- [x] Tests first (vectors only): `test_directed`, `test_random_backpressure` (10 000 lines, p = 0.7),
  `test_backpressure_long`, `test_reset_inflight`, the same four as mx_dot, run for FMT = 1 and 2. Expect failures
  before the RTL exists.
- [x] Implement:
  - decode each element to (sign, aligned integer mantissa, exponent) and NaN/Inf/zero flags;
  - 32 products as a 4-bit × 4-bit (E4M3) or 3 × 3 (E5M2) mantissa product, shifted by the exponent sum into a signed
    fixed-point word (42 bits for E4M3, 70 bits for E5M2);
  - an exact adder tree;
  - special-value logic in parallel;
  - a normaliser/rounder with guard and sticky over the full width.

  Pipeline it as needed to meet the tile clock (Task 21). Record the depth.

  Depth recorded (Task 21): 3 stages, latency 3. Unsplit it missed 1100 ps by about 350 ps.
  - Stage 0: decode, 32 one's-complement products, two tree levels and the flags.
  - Stage 1: three tree levels, the deferred +nneg correction, |S| and the leading one.
  - Stage 2: rounding.

  Both formats then meet 1100 ps (see `docs/results/ppa_p3.md`).
- [x] Verify: `make cocotb8 FMT=1` and `FMT=2` pass 4/4 bit-exact; commit `h1p3: mx_dot8 RTL`.

### Task 14: `fp32_add` RTL

**Files:** Create `rtl/fp32_add.sv`, `tests/cocotb/test_fp32_add.py`, `Makefile` target `make cocotb-add`.

- [x] Tests first: all `fp32_add_*.vec` lines through a combinational wrapper, comparing z bits.
- [x] Implement: swap by magnitude, align with guard/round/sticky, add/subtract, leading-zero count, normalise,
  RNE, subnormal/overflow handling, canonical NaN. Combinational. The PE registers its output.
- [x] Verify: `make cocotb-add` passes; commit `h1p3: fp32_add RTL`.

### Task 15: `mx_tile` core (4×4 output-stationary)

**Files:** Create `rtl/mx_pe.sv` (block dot + accumulator), `rtl/mx_tile.sv`, `tests/cocotb/test_mx_tile.py`,
`Makefile` target `make cocotb-tile FMT=<0|1|2>`.

**Interfaces:** `mx_tile` per contract §5.
- `mx_pe #(FMT)` instantiates `mx_dot #(.ARCH(1))` for FMT 0, or `mx_dot8 #(.FMT(FMT))`.
- Each PE holds acc (FP32, cleared to +0 at the first k-step of a job) and a tag FIFO for `in_last`.
- All 16 PEs take each k-step in the same cycle. A row operand is broadcast to 4 PEs and a column operand to 4
  PEs, with one register stage.
- `in_ready` is the AND of the PEs' readiness, which is equal by construction.
- A 1-entry result buffer holds the finished C, so the next job's accumulation overlaps the drain.

- [x] Tests first (`read_tvec`): `test_tile_directed`, `test_tile_random_backpressure` (in_valid and out_ready p =
  0.7), `test_tile_back_to_back` (no idle cycle between jobs; next job's accumulation overlaps the drain),
  `test_tile_signed_zero`, `test_tile_reset_midjob`. Run for FMT 0, 1, 2.
- [x] Implement. Document latency (k-step → acc update) and the job-to-result latency for KB = 1 in the header.
- [x] Verify: `make cocotb-tile FMT=0|1|2` all pass; commit `h1p3: mx_tile core`.

### Task 16: `mx_tile_axi` (AXI4-Stream + AXI4-Lite CSR)

**Files:** Create `rtl/mx_tile_axi.sv`, `rtl/mx_csr.sv` (AXI4-Lite slave + registers), `tests/cocotb/axi.py`
(small AXI-S source/sink and AXI-Lite master written here), `tests/cocotb/test_mx_tile_axi.py`, `Makefile` target
`make cocotb-axi FMT=<0|1|2>`.

**Interfaces:** contract §5 (ports, register map, framing, SOFT_RESET).

- [x] Tests first:
  - `test_csr_reset_values`: every register after reset.
  - `test_csr_rw_and_strobes`: KMINUS1 byte strobes; RO writes ignored; W1C on ERR.
  - `test_csr_unmapped_slverr`.
  - `test_jobs_directed`: tile vectors through the streams, C beats with TLAST on the 16th, JOBS count.
  - `test_stream_skew`: B beats delayed 0–5 cycles relative to A.
  - `test_backpressure`: random TREADY on `m_axis_c`, random TVALID on the inputs.
  - `test_enable_gating`: no input accepted with ENABLE = 0; results still drain.
  - `test_kminus1_latched`: a KMINUS1 write during a job takes effect at the next job.
  - `test_tlast_error`: early and late TLAST on A, then on B; ERR bits; framing by KB.
  - `test_soft_reset_midjob`: no C beats for the dropped job; KMINUS1 kept; ENABLE cleared.
- [x] Implement: stream join (both TREADY = `en && tile.in_ready && a.tvalid && b.tvalid`), k-step counter with
  KB latched at job start, TLAST checks, result serializer (512 → 16 × 32), CSR on AXI4-Lite with independent
  AW/W acceptance, one outstanding transaction per channel.
- [x] Verify: `make cocotb-axi FMT=0|1|2` pass; commit `h1p3: mx_tile_axi with AXI4-Stream and AXI4-Lite CSR`.

### Task 17: UVM environment for the tile, with a UVM register model

**Files:** Create `uvm/tile/axis_if.sv`, `uvm/tile/axil_if.sv`, `uvm/tile/axis_pkg.sv` (seq_item, driver, monitor,
agent; master and slave roles), `uvm/tile/axil_pkg.sv` (agent, `reg2axil_adapter`), `uvm/tile/mx_tile_regs.sv`
(`uvm_reg_block` with the 7 registers and their fields, access policies RO/RW/W1C), `uvm/tile/mx_tile_pkg.sv`
(job sequence from `.tvec`, scoreboard, coverage, env, `uvm_reg_predictor`), `uvm/tile/tests/*.sv`,
`uvm/tile/tb_tile.sv`, `scripts/run-uvm-tile.sh`, `Makefile` target `make uvm-tile TEST=<name> FMT=<0|1|2>` and
`uvm-tile-all`.

- [x] Register model:
  - frontdoor through the AXI-Lite agent; explicit prediction via the monitor and `uvm_reg_predictor`;
  - `csr_hw_reset_test` runs `uvm_reg_hw_reset_seq`;
  - `csr_access_test` runs `uvm_reg_access_seq` (or `uvm_reg_bit_bash_seq`) with SOFT_RESET excluded through
    `NO_REG_TESTS` / `NO_REG_BIT_BASH_TEST` resource attributes.

  If a built-in sequence does not run under Verilator, write an equivalent sequence on `reg.write/read/mirror` and
  record why in `docs/coverage_plan.md`.
- [x] Tests:
  - `tile_directed_test`, `tile_random_test`: jobs from vectors; timing randomised on all three streams, CSR
    programmed through the register model.
  - `tile_backpressure_test`: long TREADY stalls on C.
  - `tile_reset_test`: aresetn and SOFT_RESET at random points mid-job; the scoreboard drops the affected job.
  - `tile_err_test`: TLAST errors; ERR mirrored, then cleared with W1C through the model.
  - `csr_hw_reset_test`, `csr_access_test`.
- [x] The scoreboard compares C beats in order against the `.tvec` expected words and checks TLAST position and the
  JOBS register (read through the model at the end of the test).
- [x] Verify: `make uvm-tile-all FMT=0|1|2` pass with 0 UVM_ERROR; the existing `make uvm-all ARCH=0|1` still
  passes; commit `h1p3: UVM environment and register model for mx_tile_axi`.

### Task 18: Coverage plan and coverage results for phase 3

**Files:** Modify `docs/coverage_plan.md` (new section "Phase 3"); create `tools/coverage_report_tile.py` (or extend
`tools/coverage_report.py`); create `docs/results/coverage_p3.md`.

- [x] Bins, each with a reason:
  - **FP8 data** (per format):
    - result class {NaN from scale, NaN from element, NaN from Inf·0, NaN from ±Inf, ±Inf from an Inf element,
      ±Inf from overflow, normal, subnormal, +0};
    - tie in the normal range, rounding up and down;
    - sticky-only rounding;
    - E4M3 element 0x7E present; subnormal elements present;
    - max |S| both signs.
  - **Accumulation:** −0 block result; cancellation of acc to +0; subnormal acc; acc overflow to Inf; NaN entering
    mid-K.
  - **Tile:** KB = 1, KB ≥ 32, back-to-back jobs, drain overlapping accumulation.
  - **AXI:** A before B, B before A, simultaneous; C stall ≥ 3 and ≥ 50 cycles; TLAST early/late on A/B; ENABLE
    toggled mid-job; SOFT_RESET with 0, 1 and ≥ 2 jobs in flight; KMINUS1 written while BUSY; every CSR read and
    written; SLVERR.
- [x] Exclusions with reasons: Inf in E4M3 (no encoding); Inf element in FMT 0 (none); mixed formats (out of scope
  by the contract); KB > 1024 (field width); AXI-Lite with multiple outstanding transactions (the slave accepts one).
- [x] Report from the UVM runs: every bin hit per FMT, or the gap explained. Commit `h1p3: coverage plan and
  results`.

### Task 19: SVA and formal for the new parts

**Files:** Create `rtl/mx_tile_axi_props.sv` (bound), `rtl/mx_dot8_props.sv` (the mx_dot properties restated for
mx_dot8), `formal/mx_tile.sby`, `docs/results/formal_p3.md`.

- [x] Properties:
  - AXI4-Stream master `m_axis_c`: `p_axis_c_stable` (TVALID && !TREADY ⇒ TVALID, TDATA, TLAST held next cycle);
    TLAST exactly every 16th beat.
  - Input streams: no TREADY without ENABLE; both TREADY equal (join).
  - AXI4-Lite: `p_bvalid_stable`, `p_rvalid_stable` (with data held), exactly one response per accepted
    request, RO registers unaffected by writes.
  - Tile: results ≤ jobs started since reset; no `out_valid` in or just after reset; JOBS increments only on a
    16th C beat.
  - mx_dot8: `p_out_stable`, `p_no_spurious_out`, `p_reset_clears`.
- [x] Formal on `mx_tile_axi` with a define `MX_FORMAL_STUB_PE`, which replaces each PE's arithmetic by a small
  stub with the same handshake and a counter tag, because 16 multiplier trees are out of reach for k-induction.
  Prove the protocol properties by k-induction. BMC with the real PEs at small depth for FMT 0. Cover each
  register access and a full job. Simulation binds the same properties with the real PEs (Tasks 15–17).
- [x] Verify: `scripts/formal.sh` runs the new tasks; all PASS; commit `h1p3: SVA and formal for mx_tile_axi and
  mx_dot8`.

### Task 20: Seeded bugs for the new parts

**Files:** Extend `tools/gen_mutants.sh` (or add `tools/gen_mutants_p3.sh` for the new files), `mutants/p3_*.patch`
(≥ 10), `tools/mutation.sh` (target-aware: which make targets run for a mutant of each file),
`docs/results/mutation.md` (new section, produced-at commit; `tests/test_mutants.py` extended).
After the refactor the runners are `tools/mutation.sh` and `tools/mutation_p3.sh` on the shared `tools/mut_lib.sh`
(git archive of HEAD, patch select, timeouts), and the phase-3 benches read `vectors/p3/`. mutation.md's freshness
is the `mutation-phase3` entry of `tools/provenance.py`. Re-pipelining `mx_dot8` to three stages changed an input
of every phase-3 run, so all phase-3 mutants (with four added for soft reset, out pending, KB and TVALID) were rerun
on the 3-stage `mx_dot8` and the table rewritten at that commit; any later change to those inputs repeats the reruns.

- [x] Mutants:
  - E4M3 0x7E treated as NaN;
  - E5M2 Inf·0 gives Inf;
  - opposite Infs give +Inf;
  - E5M2 accumulator 64 bits instead of 70;
  - sticky dropped in normal-range rounding;
  - fp32_add ties away from zero;
  - fp32_add flushes subnormals;
  - accumulator starts from the first block result instead of +0 (−0 survives);
  - PE (i, j) reads B slot i (transpose);
  - KMINUS1 not latched (a write mid-job reframes the job);
  - `m_axis_c` TDATA advances while TREADY is low;
  - ERR is W1S instead of W1C;
  - stream join takes A without B.
- [x] Run each with the cocotb tests, the UVM tile tests and formal, for the FMT values whose code it touches.
  For each missed mutant, write why, and whether a bin or test was added.
- [x] Verify: `make test` (staleness check) passes; commit `h1p3: seeded bugs for MXFP8, tile and AXI`.

### Task 21: ASAP7 PPA for the tile

**Files:** The parameterised `synth/config_p3.mk` and `synth/constraint_p3.sdc` superseded
`synth/config_tile.mk` and `synth/constraint_tile.sdc` (neither was added; the optional tile-only ORFS
fragment was not run). The flow already uses `abc_speed.script`. `scripts/synth.sh` already takes the design.
Latency is the contract section 7 table via `model/timing.py`, not `// LATENCY:` lines in the RTL.
`docs/results/ppa_p3.md` is rendered from `docs/results/ppa_p3/*.json` by `tools/ppa_report.py`.
After the refactor `scripts/synth.sh` synthesises the committed `rtl/` and `synth/` (git archive) and writes the
provenance (commit, dirty flag, ORFS image) into `metrics.json`; each record carries it, and `tests/test_ppa_p3.py`
checks that every record's synthesis inputs are unchanged since its commit. The tile runs are on the RTL after the
AXI-top refactor; the 1100 ps tile run on the earlier RTL is kept as a labelled experiment. The hierarchical area
breakdown is `scripts/synth_area.sh` (`docs/results/ppa_p3/area_hier.json`), and `scripts/sta_paths.sh` splits the
P* path. An RTL change to the tile, `mx_dot8` or `fp32_add` repeats the affected runs.

- [x] Runs:
  - `mx_dot8` FMT 1 and 2 at 1100 ps, with a 50 ps sweep down to the fastest met;
  - `mx_tile_axi` FMT 0, 1, 2 at the fastest period FMT 0 meets (start at 1100 ps).

  Report per run: cell and core area, WNS/TNS, power, cells, latency, k-steps per cycle, block dot products per
  second per µm², and FP8 vs FP4 area per MAC.
- [x] Paragraph: what MXFP8 costs over MXFP4 (where the area goes: the wide E5M2 adder tree vs the multipliers),
  what the AXI wrapper costs, and whether a larger array should use E4M3 only.
- [x] Verify: numbers reproducible from `scripts/synth.sh` with the pinned image; commit `h1p3: ASAP7 PPA for
  mx_tile`.

### Task 22: Wrap-up

**Files:**
- `scripts/regress.sh` (adds all phase-3 targets: cocotb for `mx_dot8`, `fp32_add`, the tile and AXI; every UVM tile
  test for FMT 0, 1, 2; `make coverage-p3`; `scripts/formal.sh p3`; `make lint`; with `MUTATION=1` the phase-2 and
  phase-3 mutation runs, each summary checked by `tools/check_mutation.py`);
- the freshness checks of the refactor (`tools/provenance.py`, `tests/test_results_fresh.py`) cover every file in
  `docs/results/`, so a result whose inputs changed fails `make test`. The temporary xfail list
  (`tests/conftest.py`) is gone;
- `README.md` (phase-3 numbers and the new parts in "designed here");
- `docs/review/phase3.md` (one page: decisions, what was tried, numbers, open questions);
- `STATUS.md` → `STATE: DONE`.

- [x] `make regress` (and `MUTATION=1` once) from a clean clone passes. `make test` passes, including the staleness
  and frozen-interface checks. Commit `h1p3: wrap-up`. (`docs/results/regress.md`: PASS, 7613 s, at c405294.)
