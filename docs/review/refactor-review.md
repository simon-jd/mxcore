# mxcore (H1): refactor review

Reviewed commit: `4f292da` (status: running), the whole repository, 2026-11-25.

## How the review was run

- **Areas.** Each area was read from the code, not from another area's conclusions:
  - (a) arithmetic, split three ways: the reference model and vectors against the contracts and OCP MX v1.0 / OFP8;
    the RTL against the contracts; the assertions, formal setup and coverage model;
  - (b) structure; (c) tests; (d) reproducibility; (e) docs against code.
- **Probes.** Scratch probes were written under `build/review/<area>/` (git-ignored, not part of the repository) and
  run:
  - independent oracles over every directed vector file and samples of every random file;
  - cocotb probes, scratch mutants, formal probes and a clean-clone test.
- **Dedup.** Duplicates across areas were merged: 55 raw findings became 36.
- **Verification.** Every finding was then checked again from the code before it was kept:
  - a Minor finding once;
  - a Critical or Important one twice, once re-deriving the facts and once checking scope, novelty and severity.
- **Gap pass.** A second pass (RTL/verification; flow/docs) looked for gaps and found 7 more findings, which were
  verified the same way.
- **Result.** All 43 findings survived. Where verification changed a finding's severity, the severity below is the
  verified one.
- **Plan critique.** A critique of the refactor plan found one more issue (M25), verified the same way. The total
  is 44 findings: 1 Critical, 18 Important, 25 Minor.
- **Earlier reviews.** `docs/review/independent-review.md` and `phase2.md` were input. Their status is listed at
  the end; closed items are not re-reported.
- **Model vs OCP.** The OCP PDFs were not consulted (no network access). The model was checked against the
  contracts, which restate OCP MX v1.0 section 6 and OFP8, and against `ml_dtypes`:
  - `encode` against `ml_dtypes` on 122 342 values, with 0 mismatches;
  - `quantize_block` against an independent implementation on 18 000 blocks, with 0 mismatches;
  - an independent integer oracle agrees with every committed vector it was compared with: all directed files, all
    tile directed and corner jobs, and samples of every random file.
  - **No arithmetic error was found in the model or in the RTL.** The findings are about verification strength,
    protocol corners, provenance and documentation.

Reproduce lines below that mention `build/review/...` use scratch probes. Those files are not tracked; every such
line also says what the probe does, so it can be rebuilt.

## Findings

### Critical

**C1. The phase-3 FP8 coverage probe broke when mx_dot8 was pipelined; coverage_p3.md's "161/161" is false at HEAD
(155/161).**

- **Where:**
  - `uvm/tile/p3cov_bind.sv:10` and `:35-62`; the bind at `:141-143`;
  - `docs/results/coverage_p3.md:5`; `STATUS.md:5`.
- **What:** `b13bc30` added a stage 0 to mx_dot8 and turned `s1_s` into an `sm_t` {sign, mag, p}, which is SW+8
  bits wide. The probe was not updated, so it fails in two ways:
  1. It still takes `s1_s` as `logic signed [SW-1:0]`. Its copy of the guard/sticky logic and its max-|S| compare
     therefore run on truncated bits.
  2. It captures the input class at `adv && src_v` and pairs it with the block in `s1`. That block is now one
     stage later, so every result is scored with the next block's class.
- **Effect:**
  - `dot8.tie_normal_up`, `dot8.max_abs_S_pos` and `dot8.max_abs_S_neg` read 0 for FMT 1 and FMT 2.
  - `dot8.inf_overflow` jumps from 172 to 624 (FMT 1) and from 172 to 451 (FMT 2).
  - `-Wno-lint` in `scripts/run-uvm-tile.sh` hides the WIDTHTRUNC warning (I7).
  - coverage_p3.md has no commit and no staleness test (I8), so nothing failed.
- **Reproduce:**
  - `make uvm-tile-all FMT=1`;
  - then `python3 tools/coverage_report_tile.py --out build/cov.md`: exit 1, with these 3 bins empty for FMT 1 and
    FMT 2 (6 holes);
  - or reuse the `b13bc30` baseline logs: `build/review/b-structure/p3cov_holes.py`.

### Important

**I1. mx_tile_axi drives TVALID/BVALID/RVALID during reset, and a C beat can transfer during SOFT_RESET.**
- **Where:** `rtl/mx_tile_axi.sv:96`; `rtl/mx_csr.sv:25,31,90,113`.
- **What:**
  - `m_axis_c_tvalid = c_v`, `bvalid` and `rvalid` are raw registers, so they are still high in the first cycle of
    aresetn.
  - The datapath reset lasts the one-cycle SOFT_RESET pulse. During that cycle a stalled C beat is still offered,
    and it is taken if TREADY is high, but nobody counts it.
  - AXI4-Stream and AXI4-Lite require VALID low during reset. mx_dot, mx_dot8 and mx_tile all gate their valid
    outputs with `rst_n`; the AXI top does not.
- **Reproduce:** `build/review/a-rtl/axi` probes `probe_soft_reset_c_handshake` and `probe_aresetn_first_cycle` fail
  on HEAD. They hold a C beat stalled, then pulse SOFT_RESET (or aresetn) with TREADY high, and check that no beat
  transfers and that TVALID, BVALID and RVALID are low.

**I2. SOFT_RESET in the middle of a C packet withdraws TVALID without a handshake and cuts the packet (no TLAST).**
- **Where:**
  - `rtl/mx_tile_axi.sv:66,101-107`;
  - `contracts/mx_tile.md:119`;
  - the checkers that allow it: `tests/cocotb/axi.py:62,81`, `uvm/tile/axis_pkg.sv:132,147` and
    `rtl/mx_tile_axi_props.sv:144`.
- **What:**
  - SOFT_RESET also resets the serializer (`c_v`, `beat`). The rest of a started packet is dropped, and so is its
    TLAST.
  - The next job's 16 beats are then appended downstream, which gives one packet of N+16 beats.
  - A stalled TVALID falls with no transfer. AXI4-Stream allows that only under ARESETn, and the downstream slave
    never sees SOFT_RESET.
  - The contract contradicts itself here. It makes m_axis_c an AXI4-Stream master with "16 beats per job, TLAST on
    the 16th". It also says "SOFT_RESET acts like aresetn on the datapath", which forces this violation.
- **Reproduce:** `build/review/gap-hw/mut` (module `test_probe_softreset`). It writes SOFT_RESET after 5 of 16
  beats and prints the packet lengths seen by the sink (5, then 16 with no TLAST between).

**I3. `tile_bmc_f0` (depth 12) can never reach a 16th C beat, so `p_results_le_jobs` is checked by no formal task.**
- **Where:** `formal/mx_tile.sby:5,17`; `rtl/mx_tile_axi_props.sv:138`; `docs/results/formal_p3.md:57-59`.
- **What:**
  - The earliest `job_sent` after reset is at step 24: CSR write, take, latency, then 16 beats.
  - The prove tasks compile the property out (`MXT_INDUCTIVE_ONLY`).
  - formal_p3.md and the sby comment nevertheless say it is checked in `tile_bmc_f0`. Only simulation checks it.
- **Reproduce:** add a `cover(job_sent)` under the property's condition and run it at depth 12: unreached. At depth
  26 with stubbed PEs it is reached in 14 s (`build/review/a-formal/run_probes.sh tile bmc12 bmc26`).

**I4. Cover `c_two_jobs` is reached for the wrong reason.**
- **Where:** `rtl/mx_tile_axi_props.sv:107,119,150`.
- **What:** `done_once` is never cleared by reset, and nothing gates its set on `seen_reset`. The solver sets it
  from the arbitrary pre-reset state (beat=15, c_v=1), then finishes a single job. So "two jobs" is reported after
  one. A tile that hangs after its first job would still reach the cover.
- **Reproduce:** `tools/vcd_table.py build/formal/mx_tile_tile_cover_f0/engine_0/trace*.vcd aresetn seen_reset
  job_sent done_once`. `done_once` rises before `seen_reset`.

**I5. `p_bounded_latency` is BMC-checked for one acceptance only, yet `contracts/mx_tile.md` section 7 and
`tests/test_synth_metrics.py` call it "formally proved".**
- **Where:** `formal/mx_dot.sby`, `formal/mx_dot8.sby` (bmc depth LAT+4); `contracts/mx_tile.md:135`;
  `tests/test_synth_metrics.py:2-3,24,33`.
- **What:**
  - `c_latency` (same trigger as the assertion) is first reached at the last BMC step (a1 5/6, f1 6/7, a0 9/10).
    So only the first acceptance after reset, with an empty pipeline, is checked.
  - Steady-state acceptances (back-to-back, ARCH=0 accepting at k=3) start at steps 6, 7 and 13, beyond the depth.
  - Task 21's throughput numbers come from that table.
  - This is independent-review M6, still open. The "formally proved" wording is new since then.
- **Reproduce:** `grep -n c_latency build/formal/*bmc*.log` and compare the step with the task depth.

**I6. mx_dot8's pipeline depth is copied by hand into the formal stub, mx_pe's tag FIFO and the coverage probe, and
nothing checks the copies.**
- **Where:**
  - `formal/mx_dot_stub.sv:47`;
  - `rtl/mx_pe.sv:6-8,54-58,91`;
  - `formal/mx_tile.sby:24-41`.
- **What:**
  - The stub re-implements skid/s0/s1/o. No property is bound to it, so its latency and capacity are taken on
    trust.
  - mx_pe sizes its FIFO at 4 entries "because mx_dot8 holds at most 4". Its `cnt` is commented "for assertions
    only", but no assertion reads it.
  - The probe copy has already drifted (C1). Task 21 may change pipeline depths again.
- **Reproduce:** `git grep -n '\bcnt\b' -- rtl formal uvm` returns only the declaration and the update.

**I7. There is no lint gate. The UVM builds use `-Wno-lint -Wno-style -Wno-fatal`, which hid the width mismatch
behind C1.**
- **Where:** `scripts/run-uvm-tile.sh:24`, `scripts/run-uvm.sh:21`, `tests/cocotb/Makefile:49` (warnings never
  fail).
- **Reproduce:** run `verilator --lint-only -Wall` on the RTL plus `uvm/tile/p3cov_*.sv` for FMT 1. It reports
  `%Warning-WIDTHTRUNC ... 's1_s' expects 42 bits ... generates 50 bits`.

**I8. The phase-3 results docs record no commit or tool versions, and no staleness test covers them. The plan
requires both, and their absence let C1 pass unnoticed.**
- **Where:** `docs/results/coverage_p3.md:1-5`, `docs/results/formal_p3.md:3-4`, `docs/plan-phase3.md:40-42`.
- **Reproduce:** `grep -n 'commit\|Produced' docs/results/coverage_p3.md docs/results/formal_p3.md` finds no commit
  line.

**I9. The mutation staleness tests leave out the checkers.**
- **Where:** `tests/test_mutants.py:62,74`; `tools/mutation.sh:26`; `tools/mutation_p3.sh:30` (four different path
  lists).
- **What:**
  - Phase 2 diffs only `rtl/mx_dot*.sv`, `mutants/m*.patch` and `tools/mutation.sh`.
  - Phase 3 adds the phase-3 RTL and props, the runner, the classifier and `uvm/tile/`.
  - Neither list includes the cocotb benches and Makefile, `scripts/run-uvm*.sh`, `scripts/formal.sh`,
    `formal/*.sby`, the stub, `tools/mut_classify.py`, `uvm/` (phase 2) or the vectors. All of these decide the
    caught/missed verdicts.
- **Reproduce:** `git diff --stat 13ae81011a23 HEAD -- tests/cocotb/Makefile scripts/formal.sh` is non-empty,
  while `pytest tests/test_mutants.py -k match_head` passes.

**I10. "SOFT_RESET clears ERR" (contract section 5) has no test, mutant or property, and the cocotb JOBS-cleared
check is vacuous.**
- **Where:** `tests/cocotb/test_mx_tile_axi.py:286-309`; `uvm/tile/mx_tile_pkg.sv:385`.
- **What:**
  - No test injects a TLAST error before a SOFT_RESET.
  - The `JOBS == 0` assert after the reset cannot fail, because the done job's beats were held, so JOBS was
    already 0.
- **Reproduce:** delete `err <= '0;` from the soft-reset branch of `rtl/mx_csr.sv` in a scratch copy. All 11
  `cocotb-axi` tests pass.

**I11. STATUS.OUT_PENDING has no check that can fail.**
- **Where:** `rtl/mx_tile_axi.sv:99`.
- **What:**
  - Redefining it as "serializer busy" (`c_v`) passes all 11 cocotb AXI tests.
  - The UVM bench never reads STATUS, and no property covers it.
  - The two definitions differ only in the 4-5 cycles between a job's last k-step and its C reaching the
    serializer, and no test reads STATUS in that window.
- **Reproduce:** in a scratch copy, change `out_pending = (pend != 0)` to `out_pending = c_v`; cocotb-axi passes
  11/11.

**I12. CSR reset values are checked only on Verilator's zero-initialised state.**
- **Where:** `tests/cocotb/test_mx_tile_axi.py:86`; `uvm/tile/mx_tile_pkg.sv:455-459`.
- **What:**
  - Deleting the aresetn reset of KMINUS1 and ERR in `rtl/mx_csr.sv:71-72` passes every bench.
  - No test reads a register after an aresetn that follows a non-zero write, and no flow uses
    `+verilator+rand+reset`.
- **Reproduce:** scratch mutant as described. It gives 11/11 PASS, and `test_csr_reset_values` fails only with
  `+verilator+rand+reset+2`.

**I13. The cocotb AXI-Stream source sends at most one beat every 2 cycles, so the contract section 7 rate for
mx_tile_axi (16 blocks/cycle) is never checked.**
- **Where:** `tests/cocotb/axi.py:28-45`.
- **What:**
  - TVALID drops after every handshake, even with gap 0.
  - A half-rate mutant of the join passes all 11 tests.
  - `tools/synth_metrics.py` uses that rate for the Task 21 PPA numbers.
- **Reproduce:** `build/review/a-rtl/mut2`: the half-rate mutant passes `test_mx_tile_axi`. The full-rate probe
  fails on the mutant and passes on HEAD.

**I14. `test_tile_signed_zero` cannot detect the bug it was written for: an accumulator that starts from −0 or from
the first block result.**
- **Where:** `tests/cocotb/test_mx_tile.py:222`; `model/gen_vectors8.py:399-401`; `tests/test_tileref.py:120`.
- **What:**
  - The directed `neg_zero` job's k=0 block has S = 0, so its result is +0, and +0 + (−0) = +0 hides the start
    value.
  - Only UVM `tile_corner_test` catches `p3_pe_acc_neg0`.
  - The model test with the same name has no −0 block result at all.
- **Reproduce:** apply `mutants/p3_pe_acc_neg0.patch` in a scratch copy and run `make cocotb-tile FMT=0`.
  `test_tile_signed_zero` passes.

**I15. KB > 64 never reaches the framing logic, so KMINUS1[9:6] can be dropped from the latched KB.**
- **Where:** `model/gen_vectors8.py:446` (random KB ≤ 64; directed jobs 1, 2, 3, 7, 32; corner jobs 1).
- **What:** No bench runs a job longer than 64 k-steps. The contract allows KB = 1…1024.
- **Reproduce:** a scratch mutant that latches `{4'b0, kminus1[5:0]}` passes every cocotb and UVM tile/AXI test
  (`build/review/c-tests/mut/kb6`).

**I16. No bench has a hang guard.**
- **Where:**
  - `tests/cocotb/test_mx_dot.py:104`, `test_mx_tile.py:134`, `axi.py:38-43,129-135`;
  - `uvm/mx_pkg.sv:166-170`, `uvm/tile/axis_pkg.sv:72-82`;
  - `tools/mutation*.sh`.
- **What:**
  - Every driver waits for a handshake without a bound.
  - No cocotb test sets a timeout, and no UVM test sets one; the UVM default is 9200 s of simulated time, which is
    effectively forever.
  - No runner wraps its checkers in `timeout`.
  - A deadlocking DUT or mutant therefore hangs regress and the mutation flows instead of failing.
- **Reproduce:** tie `in_ready` low in a scratch copy and run `make cocotb`. It never ends; `timeout 300` returns
  124 with no `results.xml`.

**I17. `tools/check_mutation.py` checks only one direction, so a mutant that drops out of the fresh run still gives
PASS.**
- **Where:** `tools/check_mutation.py:181`; `tools/mutation.sh:49-51`, `tools/mutation_p3.sh:135-137`.
- **What:**
  - It never checks that every recorded mutant has a fresh row.
  - If `mut_classify.py` crashes (for example on a non-UTF-8 byte in a log), the runner appends an empty row and
    still exits 0.
- **Reproduce:** drop two rows from `build/mut_a1/summary.md` and run `check_mutation.py`. It reports "7/7 rows
  match" and exits 0.

**I18. `scripts/synth.sh` synthesises the working tree, and `metrics.json` records no commit, dirty state or image.
Task 21's PPA numbers cannot be tied to a commit.**
- **Where:** `scripts/synth.sh:33,41`; `tools/synth_metrics.py:58-81`.
- **Reproduce:** `cat build/synth/mx_dot8_f1_p1100/metrics.json` has no provenance field.

### Minor

| id | where | finding | reproduce |
|---|---|---|---|
| M1 | `tests/test_frozen.py:10,21`; `scripts/regress.sh:13-17` | The mx_dot port-vs-contract check is silently **skipped** in every clean clone, including regress.sh's, because `../contracts/mx_dot.md` is not next to the clone. | clone into `build/x/c` with the .tools/.venv symlinks, then `uv run pytest -rs tests/test_frozen.py` → `s` |
| M2 | `tests/cocotb/Makefile:6` | The suite is *appended* to PATH, so any earlier `verilator` builds the cocotb runs (independent-review M3, still open). Prepending would swap in the suite's dev cocotb and python; `VERILATOR_BIN_DIR` is the right knob. | put a fake `verilator` first on PATH, then `make -n -B -C tests/cocotb` |
| M3 | `scripts/setup-tools.sh:23,26` | The OSS CAD Suite sha256 is recorded but never compared, and any existing `.tools` is kept whatever its release; `check-tools.sh` compares no versions. | `grep -n sha256 scripts/setup-tools.sh` |
| M4 | `README.md:46`; `docs/versions.md` | Host prerequisites (perl, make, g++ ≥ C++20 for `--timing`, git, curl, uv; Docker only for synthesis, `SKIP_ORFS=1`) are not documented. | `head -1 .tools/oss-cad-suite/bin/verilator` (perl) |
| M5 | `tools/coverage_report_tile.py:77,125` | Passes with missing test logs and counts logs of failing tests; by default it overwrites the tracked doc. | delete a log, run it: exit 0 |
| M6 | `uvm/tile/tests/tile_job_tests.sv:79` | The reset in-flight bins count the testbench queue, not the DUT. A job is pushed before its first k-step is taken, so `inflight_ge2` is credited with jobs that have not entered the DUT. | `build/review/a-formal/uvmprobe` |
| M7 | `tools/coverage_report_tile.py:27` | `dot8.neg_zero` is described as "all products −0", but that case gives +0 (contract rule 5). A −0 result comes from a negative S that underflows. mutation.md:214 repeats the error. | `mx_dot8_bits(1,[0x80]*32,127,[0x38]*32,127)` = 0 |
| M8 | `docs/results/formal_p3.md:34` | `p_one_wr_resp`/`p_one_rd_resp` are described as "exactly one response per accepted request". They prove at most one, with no liveness. | read `rtl/mx_tile_axi_props.sv:64-65` |
| M9 | `docs/results/mutation.md:136,140` | The phase-3 formal column is misdescribed: which tasks run, and "n/a" means "no task applies", not "file replaced". The baseline rows are dropped. | compare with `tools/mutation_p3.sh` |
| M10 | `tools/check_mutation.py:37` | It cannot check phase-3 summaries (`FMT=` heading, extra FMT column). `mut_classify_p3.py` has no unit test. | `check_mutation.py build/mut_p3_f1/summary.md …` reports every row as a mismatch |
| M11 | `tools/mutation.sh:16,36`, `tools/mutation_p3.sh:20,46` | Patches, tags and classifiers come from the working tree, while the run is labelled with HEAD's commit; the dirty note ignores untracked files. | `grep -n 'PATCHES=(\|git apply' tools/mutation*.sh` |
| M12 | `model/gen_vectors8.py:142` | No FP8 rounding vector has the leading one of S in the top bits of the 42/70-bit sum (review focus 2: "sticky over a 69-bit S"). | bit-length histogram of inexact normal-range S over all FP8 vectors |
| M13 | `contracts/mx_tile.md:45-47` | Section 3 says "Element = x_i / 2^E" with the unclamped E, while the scale is clamped (the model divides by the clamped scale). Inf inputs are unspecified (the model gives scale 0xFF). | `quantize_block(1,[F(1,2**140)]*32)` |
| M14 | `docs/plan-phase3.md:37-39` | The plan says the contract labels which choices are the project's own beyond OCP; it labels only the exact sum. | read contract §2-3 |
| M15 | `model/mx8ref.py:147-149` | `encode(-0.0)` gives +0 (`Fraction(-0.0)` loses the sign), while a tiny negative value gives −0. ml_dtypes gives 0x80. No vector is affected. | `encode(1,-0.0)` = 0x0 |
| M16 | `tests/test_mx8ref.py:168` | `test_quantize` never runs E2M1, the scale clamp, the max-normal rounding boundary, or Inf inputs. Its inner encode check is tautological. | `grep -n FMTS tests/test_mx8ref.py` |
| M17 | `model/gen_vectors8.py:491` | `read_tvec` fails on blank or comment lines inside a job (contract §6: `#` starts a comment; the SV reader accepts them). | feed a .tvec with a comment between k lines |
| M18 | `tests/test_gen_vectors8.py:93` | No byte-identity regeneration check for the 15 phase-3 vector files; only 1000 sampled lines are rechecked. | — |
| M19 | `rtl/mx_tile.sv:17` | The header says in_ready is low on the cycle after reset; it is high (functionally fine). | read lines 44-47 |
| M20 | `model/gen_vectors8.py:20,85,489`; `model/gen_vectors.py:11`; `model/mx8ref.py:132`; `tools/coverage_report.py` | Dead code: `EW_HEX`, the unused `fmt` in `lane()`/`read_tvec`, the unused import, `max_normal`, the unused `git()` helper. `read_tvec` does not check field widths. | — |
| M21 | `scripts/setup-tools.sh:6`; `pyproject.toml:4`; `rtl/mx_csr.sv:5`; `Makefile:6`; `tools/mutation.sh:16` | Drift: a nonexistent `scripts/versions.sh`; "MXFP4 mx_dot unit" description; "word address > 0x18" (byte address); `.PHONY` lacks the p3 targets; `mutation.sh` globs `*.patch` and prints 13 skip lines. | `git log --all -- scripts/versions.sh` (empty) |
| M22 | `docs/plan-phase3.md:157`; `rtl/mx_dot8.sv:18` | Cite `docs/results/ppa_p3.md`, which Task 21 has not written yet. The 1100 ps claim itself holds (`metrics.json` WNS +28.6 / +15.9 ps). | `git ls-files \| grep ppa_p3` (empty) |
| M23 | `vectors/README.md:20,46,63` | The MXFP8 random mix is really 40/22/25/10/3; MXFP4 ties exist only at E = −150…−154; the corner files are missing from the table. | count kinds in the files |
| M24 | `docs/review/phase2.md:88,92` | Open questions 3 and 4 (seeds, ARCH=0 mutants) were resolved by later commits but still read as open. | — |
| M25 | `contracts/mx_tile.md:123-125`; `model/gen_vectors8.py:523-536` | The phase-3 files `vectors/e4m3_*.vec`, `e5m2_*.vec` and `fp32_add_*.vec` use other line formats. The binding `../contracts/mx_dot.md:60-65` defines every `mxcore/vectors/*.vec` as an MXFP4 file. H3's `scripts/h1-vectors.sh` feeds every `vectors/*.vec` at its pinned commit to its MXFP4 checker. H3 is pinned at `3e73790` (before `f3ac651`), so nothing breaks today; any re-pin would fail loudly with parse errors. Found by the plan critique, verified (Minor). | `git ls-tree --name-only HEAD vectors/` lists the FP8/fp32_add `.vec` files next to `directed.vec` |

### Earlier findings

| item | status at 4f292da |
|---|---|
| I1, I2, I3 (independent review) | fixed (mutation regenerated at HEAD with ARCH=0 mutants; ORFS pinned by digest; regress.md) |
| M1 (Yices in versions.md) | fixed |
| M2 (hardcoded latency) | fixed: synth_metrics reads contract section 7 (but see I5 on what backs the table) |
| M3 (PATH appended) | open → M2 above |
| M4 (Verilator dev build "(mod)") | open: still undocumented why; record it in versions.md (plan step 7) |
| M5 (mutation classification) | fixed (invalid class, git archive), partly reopened by M11 and I17 |
| M6 (bounded latency weak, BMC only) | open → I5. `rtl/mx_dot_props.sv` is frozen, so for mx_dot only the BMC depth can change. |
| M7 (coverage classified on expected) | open, accepted: the scoreboard checks DUT == expected on every output |
| M8 (one seed) | fixed (seeds 2 and 3 in regress) |
| M9 (home-relative paths in plan.md) | open; harmless; plan step 7 makes them repository-relative |
| phase2.md open question 1 (power from SAIF) and 2 (ARCH=1 at 1 GHz) | open, out of scope here |

## Refactor plan

A first draft of this plan was critiqued, and the corrections are folded in. The critique also found M25.

### Rules for the whole refactor

- **Order:** 1 ∥ 2 → 3 ∥ 4 → 5 → 6 → 7 → 8. Steps marked ∥ are independent, run on separate branches, and own
  disjoint files. Each step merges into `main` before the next starts.
- **Contract editors:** one at a time.
  - Step 1 edits sections 3 and 6.
  - Step 4 edits section 7.
  - Step 5 edits section 5.
- **Integration edits:** when a step needs a one-line change in a file another step owns (e.g. adding
  `rtl/mx_pe_props.sv` to a source list), the integrator makes it at merge time.
- **Bugs:** every bug gets its failing test (or failing check) in the commit before the fix.
- **Mutant patches:**
  - When an RTL change moves lines that a mutant patch touches, the patch is regenerated in the same commit (its
  `sed` fixed if needed). The "applies without fuzz" and "regenerates identically" tests therefore stay green.
  - Only the result-staleness tests (mutation, coverage, formal) are allowed to fail between step 5 and step 8. They
    are listed in one explicit strict-xfail set in `tests/conftest.py`, with the reason "rerun in refactor step 8",
    and step 8 removes that set.
- **Phase-2 inputs:** `rtl/mx_dot.sv` and `rtl/mx_dot_props.sv` are frozen. A Verilator warning in them is waived
  with a `.vlt` file, never by editing them.

### What moves where (before → after)

| before | after | why |
|---|---|---|
| Phase-3 vector files at `vectors/e4m3_*.vec`, `e5m2_*.vec`, `fp32_add_*.vec`, `tile_f*_*.tvec` | `vectors/p3/` (same names). `vectors/directed.vec` and `vectors/random_s1.vec` stay. | M25: `mx_dot.md` defines `vectors/*.vec` as MXFP4 files, and H3 reads every one of them |
| two vector-I/O stacks: `gen_vectors.py` (Row, parse_line, write/read_vec) and `gen_vectors8.py` (Row, _parse, write/read_vec8, read/write_add, read/write_tvec), with an import cycle | `model/vecio.py`: one Row, one width-checked line parser, one comment-aware iterator, all readers and writers. The generators keep their bodies (output byte-identical). | one reader per format (fixes M17 and the width check in M20); benches import readers from a module that is not a generator |
| `timing()` in `tools/synth_metrics.py`, imported by benches through `sys.path` | `model/timing.py` (parser of contract section 7), used by synth_metrics, tests and benches | benches no longer depend on a synthesis tool |
| `Bench` in `test_mx_dot.py` and `TileBench` in `test_mx_tile.py` repeat about 60 lines of reset/stall/in-order checks; `bus`/`jobs` are imported from a test module | `tests/cocotb/bench.py`: a handshake bench base with bounded waits (I16), subclassed per DUT. `tests/cocotb/common.py`: ROOT, vector loaders, contract timing. Test names and checks stay the same. | the hang guard and the rate check (I13) then live in one place instead of two copies |
| `scripts/run-uvm.sh` / `run-uvm-tile.sh`: 30-line near-copies; the noprops mutation run uses `sed -i` on them and on the cocotb Makefile | `scripts/uvm-lib.sh` (build-if-stale, run, verdict, `+UVM_TIMEOUT`, `+verilator+rand+reset+2`, a `PROPS=0` switch). The two scripts keep their names and declare only sources, top and marker. The cocotb Makefile gets the same `PROPS=0` switch. | one place for run options (I12, I16); the black-box run no longer depends on a `sed` that a refactor can silently break |
| UVM test lists copied in the Makefile, `tools/mutation.sh`, `tools/mutation_p3.sh` and `tools/coverage_report_tile.py` | `uvm/tests.list` and `uvm/tile/tests.list`, read by all four | the lists cannot diverge |
| The FP8 data bins come from a bound probe that copies mx_dot8's stage registers and rounding code (C1). | The `dot8.*` and `acc.*` data bins are classified offline in `tools/coverage_report_tile.py` with `model/mx8ref.py` and `model/tileref.py`, over the jobs the scoreboard checked (it logs their file and index). This is how phase 2 classifies (independent-review M7, accepted). The bound probes keep only the protocol bins, and the reset bins read DUT state (M6). | no copy of the arithmetic in the bench; re-pipelining cannot break the data bins |
| `tools/mutation.sh` / `mutation_p3.sh` share their extract/patch/summary code; `gen_mutants.sh` / `gen_mutants_p3.sh` share `mut()` | `tools/mut_lib.sh` resolves patches inside the archive (M11), runs each checker under `timeout` (I16), writes a CLASSIFY-FAILED row (I17) and uses `PROPS=0`. One `mut()` is shared by both generators; the patches stay byte-identical. | the runners cannot drift apart again |
| four hand-written staleness path lists, two of them in `tests/test_mutants.py`; no staleness check for coverage, formal or PPA docs | `tools/provenance.py`: the header that result tools write (commit, dirty flag including untracked files, tool versions), plus one table mapping each results doc to its exact input paths. `tests/test_results_fresh.py` checks every docs/results file against it. | I8, I9; one definition used by the runners and the test |
| toolchain pins split between `setup-tools.sh` and `versions.md` | `scripts/env.sh` holds all pins (OCS date + sha256, UVM commits, ORFS digest); the setup and check scripts verify against it; a test ties env.sh to versions.md | M3 |

The exact inputs in the freshness table:
- **Phase-2 mutation:** `rtl/mx_dot*.sv`, `mutants/m*.patch`, the mutation tools, `tests/cocotb/test_mx_dot.py`,
  `bench.py`, `common.py` and the cocotb Makefile, `uvm/` without `uvm/tile/`, `scripts/run-uvm.sh` and
  `uvm-lib.sh`, `scripts/formal.sh`, `formal/mx_dot.sby`, and the two MXFP4 vector files.
- **Phase-3 mutation:** the same kind of list for the phase-3 RTL, benches, `uvm/tile/`, `formal/` and `vectors/p3/`.
- **Coverage:** RTL + benches + vectors + the report tool.
- **Formal:** RTL + props + `formal/` + `formal.sh`.
- **`ppa.md`:** `rtl/mx_dot.sv`, `synth/config.mk` and `synth/constraint.sdc`, plus a check that the ORFS digest
  it quotes equals `scripts/env.sh`. `synth.sh` and `synth_metrics.py` are not inputs, so step 2 does not force
  phase-2 synthesis reruns.
- **`regress.md`:** a dated record of one run, rewritten by the final regression.

### Steps (each a series of small commits, `h1: refactor <what>` or `h1: fix <what>`)

0. **Withdraw the false claims now,** right after this review is committed:
   - "161/161" in `coverage_p3.md` and `STATUS.md` (C1);
   - "checked in tile_bmc_f0" in `formal_p3.md` (I3).

   Both are marked stale until step 8.
1. **Model and vectors.** Owner of `model/`, the model tests, `vectors/`, contract sections 3 and 6, and the
   vector paths in the benches.
   - Move the phase-3 vectors to `vectors/p3/` (M25). Update the generator, the cocotb and UVM path strings,
     contract section 6 (verified error: it conflicts with the binding `mx_dot.md`), and vectors/README.
   - Add `model/vecio.py`.
   - Fix M15 (test first), M16, M17, M18, and the model part of M20.
   - Add vectors in the existing files only, never in new `*.vec` files at the top level:
     - M12: top-bit rounding;
     - I14: `neg_zero_first` jobs, with a −0 block result at k = 0;
     - I15: KB = 100 and KB = 1024 jobs.
   - Add a model test proving that each new job tells the right start value from the wrong one (I14).
   - Contract section 3: correct only the clamp wording (M13). Document the Inf-input behaviour in the model
     docstring and pin it with a test.
   - Plan wording for M14.
   - The MXFP4 vectors stay byte-identical; the phase-3 files are regenerated.
2. **Scripts and reproducibility** (∥ 1). Owner of `scripts/` except the UVM scripts, `tests/test_frozen.py`,
   `tests/test_scripts.py`, `tests/test_synth_metrics.py`, `tools/synth_metrics.py`, `model/timing.py`,
   `docs/versions.md`, `pyproject.toml`, and the Makefile `.PHONY`/`coverage` lines.
   - Pins in env.sh, with sha256 and VERSION-stamp verification and a version check in `check-tools.sh` (M3).
   - Host prerequisites and the Verilator dev-build note in versions.md (M4, independent-review M4).
   - Provenance and a dirty check in `synth.sh` and `metrics.json` (I18).
   - `model/timing.py`.
   - The frozen check is required under regress, which points it at `../contracts` (M1).
   - `.PHONY`, `uv run` for coverage, and the pyproject description (M21).
3. **cocotb benches** (after 1 and 2). Owner of `tests/cocotb/` except `test_mx_tile_axi.py` and `axi.py`, and of
   the cocotb Makefile.
   - `bench.py`/`common.py` and bounded waits (I16).
   - `VERILATOR_BIN_DIR` (M2), `+verilator+rand+reset+2`, and `PROPS=0`.
   - `test_tile_signed_zero` on the new jobs (I14).
4. **Props and formal for the dot units and PEs** (∥ 3, after 2). Owner of `rtl/mx_dot8_props.sv`, the new
   `rtl/mx_pe_props.sv` (bound, so `mx_pe.sv` is not edited), `formal/`, `scripts/formal.sh` and contract
   section 7.
   - I6:
     - mx_dot8_props gets LAT and capacity parameters.
     - The formal stub is proved on its own, in two formal-only tasks (LAT 2 / capacity 3 and LAT 3 / capacity 4),
       with the bind in a formal-only file.
     - A tag-FIFO occupancy assertion goes in mx_pe_props.
   - I5:
     - Raise the BMC depths so that steady-state acceptances are checked.
     - Add a cover showing a later acceptance is reached within the depth. For mx_dot it goes in a formal-only
       module, since its props are frozen.
     - Write "BMC-checked" in contract section 7, in the `test_synth_metrics.py` docstrings and in `ppa.md`.
   - I3: a stubbed-PE BMC task (about depth 26, measured first) that checks `p_results_le_jobs`. `tile_bmc_f0` is
     not deepened.
5. **AXI top behaviour, end to end** (after 3 and 4). Owner of `rtl/mx_tile_axi.sv`, `rtl/mx_csr.sv`,
   `rtl/mx_tile.sv` (comment), `rtl/mx_tile_axi_props.sv`, `tests/cocotb/test_mx_tile_axi.py`, `axi.py`, the UVM
   soft-reset handling, the affected mutant patches, and contract section 5.
   - **I2 first.** Contract section 5 is corrected because it contradicts the AXI4-Stream master rule it also
     states. The new rule:
     - SOFT_RESET drops jobs in progress and results not yet presented on m_axis_c.
     - A C packet whose TVALID is already high completes with its 16 beats and TLAST.
     - `pend` is reseeded with `c_v && !job_sent`.
     - BUSY = 0; OUT_PENDING = 1 until the surviving packet's TLAST.
     - JOBS is cleared, then counts the surviving packet when its 16th beat goes. A 16th beat in the pulse cycle is
       not counted.
     - Only aresetn recovers a sink stuck with TREADY low.
     - The upstream must abandon a cut job.
     - The props follow:
       - `n16` is reset by aresetn only;
       - `open_jobs` is seeded with `c_v`;
       - `p_reset_clears_next` is split into the aresetn and soft-reset cases.
     - The UVM bench keeps the presented packet's expected beats at a SOFT_RESET, using the documented pulse cycle,
       and loses its soft-reset exemption from the hold check.
   - **I1:** VALID outputs gated with **aresetn** (not the datapath reset).
   - **I10, I11:** an OUT_PENDING/BUSY property with its own ghost counter, plus a STATUS read in the latency
     window.
   - **I12:** non-zero register values, then aresetn, then read all registers.
   - **I13:** a full-rate AXI source, the I16 bounded waits in `axi.py`, and a rate test against contract section 7.
   - **I15:** KB 100 and 1024 jobs through the AXI bench.
   - **I4:** `done_once` cleared at reset.
   - **M19, M21:** the `mx_tile.sv` and `mx_csr.sv` comments.
   - `cocotb-axi` and `uvm-tile-all` run for FMT 0, 1 and 2 before the step is merged.
6. **UVM, coverage and provenance** (after 5). Owner of `uvm/`, `scripts/run-uvm*.sh`, `tools/coverage_report*.py`,
   `tools/provenance.py` and `tests/test_results_fresh.py`.
   - C1: the data bins become offline (failing check before the fix: `coverage_report_tile.py` exits 1 with
     155/161).
   - New bins for KB > 64 and for SOFT_RESET during a C packet.
   - M5, M6, M7, and the tools part of M20.
   - I7: `make lint` (`verilator --lint-only -Wall` over the RTL, props and probes, failing on WIDTH and PIN
     warnings; `.vlt` waivers for the frozen files).
   - Test lists, `uvm-lib.sh`, and the UVM timeouts and random reset (I12, I16).
   - Provenance and freshness (I8, I9).
7. **Mutation tooling** (after 6). Owner of `tools/mut*`, `tools/gen_mutants*.sh`, `tools/check_mutation.py` and
   `mutants/`.
   - `mut_lib.sh`, M11, I16, I17, and M10 (FMT summaries, check_mutation for phase 3, a test for mut_classify_p3).
   - New mutants:
     - "SOFT_RESET leaves ERR" (I10);
     - "OUT_PENDING = serializer busy" (I11);
     - "KB loses KMINUS1[9:6]" (I15);
     - "TVALID not gated in reset" (I1).
8. **Docs and reruns.**
   - Doc fixes: M8, M9, M23, M24, independent-review M9, and the README "designed here" list for the new files.
   - Update `docs/plan-phase3.md` where Tasks 21, 22 and the Task 20 reruns depend on the refactor:
     - the vector paths, provenance in `metrics.json`, and the freshness test;
     - re-pipelining repeats these reruns.
   - Rerun from the committed HEAD:
     - phase-2 and phase-3 mutation (`git archive` of HEAD, so effectively a clean checkout);
     - UVM coverage for both phases;
     - formal for both phases.
   - Rewrite `mutation.md`, `coverage*.md` and `formal*.md` with their commit and versions, and remove the
     strict-xfail set.
   - **Final regression:** from a clean checkout, run `make test`, `scripts/regress.sh` (with
     `--mutation` if time allows) and the phase-3 targets (`cocotb8`, `cocotb-add`, `cocotb-tile`, `cocotb-axi`,
     `uvm-tile-all`, `formal.sh p3`, the coverage report, `lint`). `regress.md` is
     rewritten from that run.

### What deliberately stays

- `rtl/mx_dot.sv` and `rtl/mx_dot_props.sv` are frozen, because H3 builds mx_dot. `p_bounded_latency` for mx_dot
  therefore keeps its frozen form; only its BMC depth and a formal-only cover change.
- `vectors/directed.vec` and `vectors/random_s1.vec` keep their path and line format. The M25 move takes the other
  files away from them, so H3 sees only MXFP4 files at any later pin. See "For mxcore-accel" in `refactor.md`.
- Names: `_p3`, `tile`, `cocotb8`, and the `arch<N>`/`f<FMT>` build directories. docs/results and the plan cite
  them, and renaming buys nothing. New files follow the existing names.
- `uvm/mx_pkg.sv` stays one package (15 classes, 578 lines). Splitting it is pure churn for a stable, passing
  phase-2 bench.
- One rounding back end per unit (fp32_add, mx_dot8). A shared SV function would need a parameterised class or
  macro that yosys-slang and ORFS may not take, and it would invalidate the mx_dot8 PPA runs. Both units are
  checked bit-exact by the vectors and by the review's fuzzing.
- `rtl/mx_dot8.sv` is not edited (M22). Its `ppa_p3.md` citation becomes true when Task 21 writes the file, and an
  edit would only change a synthesis input.
- `scripts/probe-verilator.sh` and `scripts/probe/probe.sv` stay, because `docs/coverage_plan.md` cites them as
  evidence. `tools/vcd_table.py` stays as a formal-trace debug aid; this review used it, and the README documents it
  instead of deleting it.
- `scripts/regress.sh` still covers phases 1-2 only. Adding the phase-3 steps is Task 22, which this run does not
  start. The final regression runs the phase-3 targets explicitly.
