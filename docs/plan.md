# H1 MXCore (`mx_dot`, MXFP4) Implementation Plan

> Steps use checkbox (`- [ ]`) syntax; tick them in this file as you go and commit the ticks with the work. Tests come
> before the code they check.

**Goal:** A single MXFP4 32-element dot-product unit in SystemVerilog, verified bit-exact against an independent offline
reference, with a UVM environment on Verilator, a written coverage plan, seeded-bug results, SVA with SymbiYosys proofs,
and an ASAP7 synthesis comparison of two micro-architectures.

**Architecture:** Python computes every expected result offline with exact rationals and writes vector files; RTL
testbenches (cocotb for unit tests, SystemVerilog UVM for the main environment) only read vectors and compare bits.
Formal checks the handshake. OpenROAD-flow-scripts (ASAP7) gives area/timing for `ARCH=0` and `ARCH=1`.

**Tech Stack:** SystemVerilog; Verilator ≥ 5.040 with upstream UVM 2017-1.0 (Antmicro's flow); cocotb 2.x; Python 3.12
via `uv`; `ml_dtypes` as the independent decoder; YosysHQ OSS CAD Suite (yosys, yosys-slang, sby, verilator);
OpenROAD-flow-scripts Docker image with the ASAP7 platform.

**Spec:** `~/Desktop/hw-portfolio/docs/design.md` (H1 section) and `~/Desktop/hw-portfolio/contracts/mx_dot.md`
(the arithmetic, ports and vector format — binding). Read both before Task 1.

## Global Constraints

- Repository: `~/Desktop/hw-portfolio/mxcore` (new git repo, branch `main`, author from `git config`). Never write
  outside it. `~/Desktop/hw-portfolio/mxcore-accel` belongs to the H3 project, developed at the same time: don't touch it.
- No sudo. Tools live in `mxcore/.tools/` (git-ignored) or Docker images; record every version, URL, commit and image
  digest in `docs/versions.md`.
- First version scope: MXFP4 only, 32 elements, one `mx_dot`, valid/ready. No array, no MXFP8, no AXI.
- Expected results come only from `model/mxref.py`; RTL tests never compute expected values themselves.
- Every number in `docs/results/` states the command, tool versions and git commit that produced it.
- Commit after each task with a message `h1: <task>`; no trailer lines in commits.
- Keep `STATUS.md` current: first line `STATE: RUNNING|DONE|BLOCKED`, then the current task and a one-line note.
  `BLOCKED` only when no path forward exists without an outside decision (write what is needed).

## Review Focus

1. Reset asserted while transactions are in flight → no result for them, no spurious `out_valid` (Task 4 test
   `test_reset_inflight`, Task 5 UVM test `reset_inflight_test`).
2. `out_ready` held low for many cycles → output stable, nothing lost or duplicated (Task 4 `test_backpressure_long`,
   Task 6 SVA `p_out_stable`).
3. NaN scale on either side, including both → `0x7FC00000` (Task 2 `test_nan_scale_any_side`).
4. Results at the FP32 subnormal/zero boundary, incl. ties and rounding to signed zero (Task 2
   `test_subnormal_ties_even`, `test_round_to_signed_zero`).
5. Largest magnitudes with largest scales → ±Inf with the right sign (Task 2 `test_overflow_sign`).

---

### Task 1: Repository and toolchain (phase 0)

**Files:** Create `README.md` (placeholder), `.gitignore` (`.tools/`, `build/`, `.venv/`, `*.vcd`, `*.fst`),
`docs/versions.md`, `scripts/setup-tools.sh`, `pyproject.toml`, `STATUS.md`.

- [x] `git init` the repo; add the files above.
- [x] `scripts/setup-tools.sh`: download a dated OSS CAD Suite release for linux-x64 from
  `https://github.com/YosysHQ/oss-cad-suite-build/releases` into `.tools/oss-cad-suite`; fetch Antmicro's
  Verilator-UVM example (the repository linked from antmicro.com/blog/2025/10/support-for-upstream-uvm-2017-in-verilator)
  at a pinned commit into `.tools/uvm-example`; `docker pull` the OpenROAD-flow-scripts image and record its digest.
- [x] `uv` project with `cocotb>=2.0,<3`, `pytest`, `ml_dtypes`, `numpy`.
- [x] Verify: `verilator --version` ≥ 5.040; the Antmicro UVM example passes with our Verilator (log under
  `build/`); `sby --help` works; ORFS runs the ASAP7 `gcd` example to completion inside Docker. If the bundled
  Verilator is older than the UVM flow needs, build Verilator from its git tag into `.tools/verilator` and record it.
- [x] Write versions to `docs/versions.md`; commit.

### Task 2: Reference model (phase 1)

**Files:** Create `model/mxref.py`, `tests/test_mxref.py`.

**Interfaces (Produces):**
- `decode_e2m1(code: int) -> Fraction` (code 0–15)
- `decode_e8m0(code: int) -> Fraction | None` (None for 0xFF)
- `block_sum(a: list[int], b: list[int]) -> int` — S from the contract
- `mx_dot_bits(a: list[int], sa: int, b: list[int], sb: int) -> int` — 32-bit result per contract steps 1–4
- `round_to_fp32_bits(sign: int, value: Fraction) -> int` — RNE, subnormals, ±Inf
- `pack_elems(codes: list[int]) -> int` / `unpack_elems(v: int) -> list[int]` — 128-bit layout from the contract

- [x] Tests first: `test_decode_table` (all 16 codes vs the contract table, −0 for code 8);
  `test_decode_matches_ml_dtypes` (all 16 E2M1 codes and E8M0 codes 0–254 vs `ml_dtypes` `float4_e2m1fn` /
  `float8_e8m0fnu`); `test_products_match_ml_dtypes` (all 256 element pairs, exact); `test_nan_scale_any_side`
  (sa=0xFF, sb=0xFF, both → `0x7FC00000`); `test_zero_sum_is_plus_zero` (all −0 elements; and +3·+1 with −3·+1 →
  `0x00000000`); `test_overflow_sign` (all elements code 7 both sides, sa=sb=0xFE → `0x7F800000`; one side negated →
  `0xFF800000`); `test_subnormal_ties_even` (choose S and scales so the exact value is a tie halfway between two
  subnormals; expect the even one, both directions); `test_round_to_signed_zero` (S=−1 with scales making |V| < half the
  smallest subnormal → `0x80000000`); `test_normal_exact` (S=5, sa=sb=127 → bits of 1.25); `test_pack_roundtrip`.
- [x] Implement with `fractions.Fraction`; no floats anywhere in the model.
- [x] `uv run pytest tests/test_mxref.py` passes; commit.

### Task 3: Vector generator (phase 1)

**Files:** Create `model/gen_vectors.py`, `vectors/README.md`, `tests/test_gen_vectors.py`; generated
`vectors/directed.vec`, `vectors/random_s1.vec` (committed; ≤ 20 MB total).

**Interfaces:** CLI `uv run python -m model.gen_vectors --out vectors/ --seed 1 --random 100000`; reader
`model.gen_vectors.read_vec(path) -> list[tuple[int,int,int,int,int]]` (a, sa, b, sb, expected).

- [ ] Directed set covers: every Review Focus case; each E2M1 code against each code (with sa=sb=127); S=0 by
  cancellation; max |S| both signs; scales at 0, 1, 126, 127, 128, 253, 254, 0xFF and pairs that land at the
  normal/subnormal boundary, at a tie, and at overflow by one ulp.
- [ ] Random set: half uniform codes; quarter sparse blocks (≤4 non-zero); quarter cancellation-heavy (pairs of equal
  and opposite products); scales: 70% in 100–154, 30% from the boundary list. Seeded and deterministic.
- [ ] Tests: `test_roundtrip_format` (write → read equal); `test_deterministic_seed`; `test_expected_matches_model`
  (re-computes 1,000 random lines).
- [ ] Commit vectors and code.

### Task 4: `mx_dot` RTL, `ARCH=1` (phase 1)

**Files:** Create `rtl/mx_dot.sv`, `tests/cocotb/test_mx_dot.py`, `tests/cocotb/Makefile` (Verilator), `Makefile`
target `make cocotb`.

**Interfaces:** ports exactly as in the contract. Document latency for `ARCH=1` in a header comment.

- [ ] Tests first (cocotb, reading vectors via `read_vec`): `test_directed` (all directed lines, `out_ready` always 1);
  `test_random_backpressure` (10,000 random lines; `in_valid` and `out_ready` each random with p=0.7; compare in
  order); `test_backpressure_long` (hold `out_ready` low 50 cycles with ≥3 results pending; output stable; all results
  arrive after release); `test_reset_inflight` (accept 3, reset for 2 cycles, then 2 more: exactly 2 results, the last
  two). Run: `make cocotb` → expect failures before the RTL exists.
- [ ] Implement: decode to q values, 32 signed 5-bit×5-bit products, adder tree to a signed 14-bit S, then the
  normalisation/rounding stage for the exponent `sa+sb−256`, pipelined with a skid buffer so `in_ready` follows the
  contract under backpressure.
- [ ] `make cocotb` passes all four tests, bit-exact; commit. **Phase 1 done**: add the line `PHASE1: DONE` to
  `STATUS.md` (the H3 project waits for it before using this RTL) and commit.

### Task 5: UVM environment on Verilator (phase 2)

**Files:** Create `uvm/mx_dot_if.sv`, `uvm/mx_pkg.sv` (seq_item, file sequence, driver, in/out monitors, scoreboard,
coverage collector, env), `uvm/tests/*.sv` (`directed_test`, `random_test`, `backpressure_test`,
`reset_inflight_test`), `uvm/tb_top.sv`, `Makefile` target `make uvm TEST=<name> ARCH=<0|1>`.

- [ ] Sequences read vector files (plusarg `+VEC=<path>`); randomisation is in timing only: inter-transaction gaps,
  `out_ready` patterns (always/50%/bursty/long stalls) and reset points, constrained by knobs on the test.
- [ ] Scoreboard: in-order compare of `out_fp32` against the item's expected; prints the first 10 mismatches with
  decoded fields and fails the test on any.
- [ ] Coverage: try SystemVerilog covergroups under Verilator; if not supported, the output monitor writes a
  transaction log and `tools/coverage.py` computes the bins, and protocol bins use `cover property`. Record which in
  `docs/coverage_plan.md`.
- [ ] Run all four tests for `ARCH=1`; commit.

### Task 6: Coverage plan, SVA and formal (phase 2)

**Files:** Create `docs/coverage_plan.md`, `rtl/mx_dot_props.sv` (bound to `mx_dot`), `formal/mx_dot.sby`,
`docs/results/coverage.md`, `docs/results/formal.md`.

- [ ] `docs/coverage_plan.md`: each bin with its reason, and an **exclusions** table with reasons. Required bins:
  result class {NaN, +0 from cancellation, +0 from all-zero, normal, subnormal, ±Inf}; subnormal tie rounding up and
  down; round to signed zero; scale NaN on A / B / both; max |S| both signs; out-stall ≥ 3 and ≥ 50 cycles with data
  stable; reset with 1 and with ≥ 2 in flight; back-to-back acceptance. Exclusions include E2M1 NaN/Inf (no encoding)
  and ties outside the subnormal range (impossible: |S| < 2^13).
- [ ] SVA: `p_out_stable` (stall keeps valid and data), `p_no_spurious_out` (outputs never exceed accepted inputs
  since reset), `p_reset_clears` (no `out_valid` in and right after reset), `p_bounded_latency` (with `out_ready`
  high, a result within LAT cycles of acceptance).
- [ ] SymbiYosys (read SV with the yosys-slang plugin): prove the first three by k-induction, the last by BMC to depth
  LAT+4; for both `ARCH` values.
- [ ] Coverage report from the UVM runs: every required bin hit, or the gap explained. Commit.

### Task 7: Seeded bugs (phase 2)

**Files:** Create `mutants/*.patch` (≥ 7), `tools/mutation.sh`, `docs/results/mutation.md`.

- [ ] Mutants: ties round away from zero; subnormals flushed to zero; −0 instead of +0 on cancellation; NaN scale
  ignored on B only; `out_fp32` updates during a stall; one in-flight result survives reset; exponent offset −255
  instead of −256.
- [ ] `tools/mutation.sh` applies each patch to a scratch copy, runs `make cocotb` and the UVM regression, and records
  caught/missed and by which test. For each missed one, write why and whether a bin or test was added.
- [ ] Commit.

### Task 8: `ARCH=0` micro-architecture (phase 2)

**Files:** Modify `rtl/mx_dot.sv` (generate branch for `ARCH=0`: 8 elements per cycle, 4 cycles per block, `in_ready`
low while a block is in progress).

- [ ] Run the full cocotb and UVM regressions and the formal checks with `ARCH=0`; all pass bit-exact.
- [ ] Record latency and cycles per block for both in `docs/results/ppa.md`; commit.

### Task 9: Synthesis comparison (phase 2)

**Files:** Create `synth/config.mk` (ORFS design config, ASAP7), `synth/constraint.sdc`, `scripts/synth.sh`,
complete `docs/results/ppa.md`.

- [ ] Same clock target for both (start at 1.0 GHz; if both fail timing badly, pick the fastest period both meet and
  report the sweep). Report per `ARCH`: cell area, worst slack, power estimate, latency (cycles), cycles per block,
  blocks per second per µm².
- [ ] A short paragraph: what the 4× parallelism costs and whether an array should replicate `ARCH=1` or `ARCH=0`.
- [ ] Commit.

### Task 10: Wrap-up for review (end of this run)

**Files:** `README.md` (first screen: what it is, the numbers, what was designed here vs reused — UVM library,
Verilator, ORFS, ml_dtypes), `docs/review/phase2.md` (one page: design decisions, what was tried, the numbers, open
questions), `STATUS.md` → `STATE: DONE`.

- [ ] Full regression from a clean checkout passes (`make cocotb`, `make uvm` all tests both ARCH, formal); commit.
