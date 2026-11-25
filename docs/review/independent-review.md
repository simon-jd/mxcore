REVIEW: DONE

# mxcore (H1): independent review

Reviewed commit: `3e73790` (h1: wrap-up for review), checked out as a clean detached worktree in `build/review-wt`.
Date: 2026-11-25. Everything below was run in that worktree unless noted. README, STATUS and the results files were
treated as claims to check, not as evidence.

**Verdict.** Every number in README.md and docs/results/ that I re-ran came out the same, including all ten PPA rows
and the full coverage table. The reference model agrees with a separate oracle I wrote, across all 101 276 vectors.
Formal is a real k-induction proof with no assumes. I found no Critical issues. The main weakness is the mutation
evidence: it was produced against the RTL from before ARCH=0 existed and was never re-run at HEAD.

## How this review was run (limits)

Three scripts were not run as scripts in this review. These substitutes were used:

- `scripts/regress.sh` (it starts with `rm -rf build/clean`): the same steps were run one by one with
  `make -C build/review-wt …` (the worktree is already a clean HEAD checkout): unit tests, cocotb, UVM, coverage
  report, formal, for both ARCH values. The script itself was **not** run as a script.
- `scripts/synth.sh`: the same `make` was run inside the container directly with `docker run`, using the
  **pinned digest** from docs/versions.md instead of `:latest` (see I2).
- `tools/mutation.sh` and formal runs on mutants: 3 mutants (m1, m3, m6) were rebuilt at HEAD with `sed` and run
  under cocotb only.
- My independent oracle ran through a small helper Makefile in `build/rv/`, which is git-ignored scratch space.

## Findings

### Critical

None.

### Important

**I1. The mutation results are stale: produced against pre-ARCH=0 RTL, never re-run at HEAD, and ARCH=0 was never mutated.**

- Where:
  - `docs/results/mutation.md:8` ("RTL as of b2aa5b8");
  - `mutants/m3_neg_zero.patch`;
  - `tools/gen_mutants.sh`;
  - `rtl/mx_dot.sv:177-252` (the ARCH=0 front end, which has no mutants).
- What:
  - `git diff --stat b2aa5b8 HEAD -- rtl/` shows +86/−4 lines in `rtl/mx_dot.sv` and `rtl/mx_dot_props.sv`.
  - The "8/8 caught" table therefore describes an older design.
  - At HEAD, `m3_neg_zero.patch` no longer applies cleanly. A `lint_off` comment now sits before the context line
    `logic [23:0] m;`. The other 7 patches apply with a 5-line offset.
  - GNU `patch` in `mutation.sh:30` may still apply m3 with fuzz. This review did not check it
    (`patch --dry-run` was not run).
  - The ARCH=0 datapath (8 lanes, the holding register `f`, the 4-cycle sequencer) has no seeded-bug evidence at
    all. Neither does `p_bounded_latency` for ARCH=0.
  - The README presents mutation as a verification result for the design as it is now.
- Reproduce:
  ```
  git -C mxcore apply --check mutants/m3_neg_zero.patch   # error: patch failed: rtl/mx_dot.sv:73
  git -C mxcore diff --stat b2aa5b8 HEAD -- rtl/
  ```
- Partial re-check at HEAD (mine): my sed-built m1, m3 and m6 (m6 without props) fail the same cocotb tests that
  mutation.md lists. The ARCH=1 data-path checks still catch these bugs.
- Fix:
  - Regenerate the patches at HEAD (`tools/gen_mutants.sh`) and use `git apply` (no fuzz) so stale patches fail
    loudly.
  - Re-run `tools/mutation.sh 1` and `tools/mutation.sh 0`.
  - Add at least 2–3 ARCH=0-specific mutants: lane-counter off-by-one, `f` not held during stall, accept-every-3.
  - Record the commit each result was produced at.

**I2. `scripts/synth.sh` uses `openroad/orfs:latest`, not the pinned digest.**

- Where: `scripts/synth.sh:12`; `docs/versions.md` records the digest `sha256:232178156fe8…b124`.
- What:
  - Today `:latest` on this machine resolves to that digest, so the numbers match.
  - Once the tag moves, or on a fresh machine, `synth.sh` will silently use a different OpenROAD/Yosys/ASAP7 and
    produce different PPA. The ppa.md numbers would then stop being reproducible from the documented command.
- Reproduce: `grep -n orfs scripts/synth.sh`, then `docker image inspect openroad/orfs:latest --format '{{.Id}}'`.
- Fix: use `openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124` in
  `synth.sh`, with the digest in a single variable shared with versions.md.

**I3. "regress.sh passes" was reproduced only step by step, and the mutation and formal-on-mutant columns not at all.**

- Where: `scripts/regress.sh` (begins `rm -rf build/clean`); README "Running it".
- What:
  - Every step regress.sh runs passed when run individually.
  - The script as a whole, including its own pass/fail aggregation, was not executed in this review.
  - The UVM and formal columns of mutation.md, and the `--noprops` run, were not reproduced.
  - This is a limit of the review, not a known defect. The claims stay **not reproduced** until someone runs them.
- Fix (for the next review): run `scripts/regress.sh` and `tools/mutation.sh 1` as scripts and compare
  `build/mut/summary.md` with mutation.md.

### Minor

**M1. `docs/versions.md:11` lists Z3 4.15.5 and Boolector but not Yices 2.8.0, the solver actually used.**

`formal/mx_dot.sby` and `docs/results/formal.md` both use Yices 2.8.0, and the sby logs confirm it. Fix: add Yices
2.8.0 (and the yosys-slang commit) to versions.md. Drop solvers that are not used, or mark them as unused.

**M2. Latency and cycles per block in the PPA table are hardcoded, not measured.**

- Where: `tools/synth_metrics.py:12-13` (`LAT = {"1": 2, "0": 6}`, `CPB = {"1": 1, "0": 4}`).
- These feed `blocks_per_s_per_um2`. The values are correct: ARCH=0 latency 6 is checked by `bmc_a0`, and both are
  checked by the simulation scoreboards.
- If the RTL changes, the PPA throughput column would not follow.
- Fix: read them from the RTL parameters, or from a simulation log, or assert them against `c_latency` cover traces.

**M3. `tests/cocotb/Makefile:4` appends the OSS CAD Suite to `PATH` instead of putting it first.**

`export PATH := $(PATH):$(ROOT)/.tools/oss-cad-suite/bin`: any system `verilator` would take precedence over the
pinned 5.055 build. There is none installed here, so the results are unaffected. Fix: prepend it.

**M4. Verilator is a development build ("5.055 devel, rev v5.054-374-gb3a6da96b (mod)").**

It matches versions.md. However, "(mod)" means a locally modified tree, which nobody else can rebuild from the
recorded revision. Fix: record why the dev build is needed and where the patch is, or move to a release.

**M5. `tools/mutation.sh` classification has blind spots.**

- `mutation.sh:41-46,60`: a mutant that fails to build gives `no-results` and counts as **caught**. A syntax-breaking
  patch would therefore inflate the score.
- `mutation.sh:58`: if `formal.sh` crashes before printing task lines, `frm_fail` is empty and the formal column
  reads "none".
- `mutation.sh:24`: it copies the *working tree*, not HEAD, so uncommitted edits leak into the results.
- Fix:
  - Report build failures as a separate "invalid" category.
  - Require one PASS/FAIL line per formal task.
  - Copy from `git archive HEAD`.

**M6. `p_bounded_latency` is weak and only bounded.**

- Where: `rtl/mx_dot_props.sv:75`; `formal/mx_dot.sby` bmc depth 6 / 10.
- The property only says `out_valid` is high at t+LAT. It does not say that this output belongs to the transaction
  accepted at t.
- BMC at depth LAT+4 only covers transactions accepted in the first few cycles after reset.
- formal.md:19,32,36 and README:36 describe this accurately ("checked by BMC"), so nothing is overstated.
- Fix (optional): use a tagged-transaction ghost counter so the property can go into the k-induction `prove` task.

**M7. Functional coverage classifies on `expected`, not on what the DUT produced** (`uvm/mx_pkg.sv:384-492`).

The scoreboard checks DUT == expected for every output, so on a passing run this is equivalent. Still, coverage
sampled from the DUT side would make that independence explicit. No action needed beyond a comment.

**M8. One random seed only.**

The vectors (seed 1, 100 000) and the UVM runs (seed 1) all use a single seed. The directed set (1276 vectors) and
the coverage bins are thorough, so this is low risk. Fix: run 2–3 extra seeds in regress, without committing their
vectors.

**M9. Home-relative paths in `docs/plan.md:19,24,25` (`~/Desktop/hw-portfolio/...`).**

They are harmless and contain no user name. No `/home/<user>` absolute paths appear anywhere in the tracked tree.
Fix: make them repository-relative.

### Checks that found nothing

- **Expected values come from the reference model.**
  - cocotb takes expected values only from `vectors/*.vec` (`read_vec`), and the UVM scoreboard only from
    `mx_expect_db`, which the file sequence fills.
  - Neither recomputes results from DUT signals.
  - Regenerating the vectors (`model.gen_vectors --seed 1 --random 100000`) gives byte-identical files.
  - My independent oracle agrees on all 101 276 lines with 0 mismatches. It computes exact float64 sums, then
    casts to `np.float32`, and does not use `ml_dtypes` or the model code.
- **The formal proofs are real.**
  - The `prove` log says "successful proof by k-induction" (depth 6).
  - The props file contains no `assume`.
  - The model has 6 safety asserts plus `p_bounded_latency` in bmc, and 4 covers, all reached.
  - The sed-built m6 mutant also fails simulation through the bound props.
- **The coverage bins are hit.** `tools/coverage_report.py` reads the Verilator `.dat` counts and exits 1 on any
  zero bin. I got 25/25 bins (ARCH=1) and 24/24 (ARCH=0, where b2b is excluded by design). Every count equals
  coverage.md, and the per-class counts add up to the accepted totals.
- **The tests can fail.** Seeded bugs make the expected tests fail (m1/m3 → directed + random; m6 → reset_inflight).
  UVM passes need both `MXDOT TEST PASSED` and `UVM_ERROR : 0`.
- **The recorded versions match the ones used.** These match exactly: Verilator rev, Yosys 0.71+101, the UVM and
  example commits, the OSS CAD Suite sha256, cocotb 2.1.0, ml_dtypes 0.7.0, numpy 2.5.5, pytest 9.2.0,
  Python 3.12.15, and the ORFS digest (used directly). The one exception is the solver list (M1).
- **Hygiene.**
  - All 11 commits are by one author, with a noreply address and no trailer lines.
  - There are no secrets, keys or tokens in the tree or history.
  - The largest object is `vectors/random_s1.vec` (8.1 MB text, regenerable); there are no binaries.

## Reproduction table

Times are wall-clock on this machine.

| claim (source) | command | result | status | wall |
|---|---|---|---|---|
| model unit tests pass (README) | `make -C build/review-wt test` | 20 passed | reproduced | 0.45 s |
| vectors = model output, seed 1 (README, plan) | `uv run python -m model.gen_vectors --seed 1 --random 100000` | byte-identical; 1276 + 100 000 lines; 7.9 MB | reproduced | not recorded |
| model correct (README) | independent oracle (`build/rv/oracle.py`) | 0 / 101 276 mismatches | reproduced | not recorded |
| cocotb 4/4 pass, ARCH=1 | `make -C … cocotb ARCH=1` | 4/4 pass | reproduced | 8.5 s |
| cocotb 4/4 pass, ARCH=0 | `make -C … cocotb ARCH=0` | 4/4 pass | reproduced | 9.2 s |
| UVM 4 tests pass, ARCH=1 (counts in coverage.md) | `make -C … uvm ARCH=1` | 4/4 PASS, 0 UVM_ERROR; directed 1276, random 20 000, backpressure 6276, reset 3000 acc / 2936 out / 64 dropped / 41 resets | reproduced | 1 m 29 s |
| UVM 4 tests pass, ARCH=0 | `make -C … uvm ARCH=0` | 4/4 PASS; reset 2940 out / 60 dropped | reproduced | 2 m 10 s |
| coverage 25/25 (ARCH=1), 24/24 (ARCH=0), per-bin counts (coverage.md) | `tools/coverage_report.py` on the UVM `.dat` | all bins and counts identical | reproduced | < 1 s |
| prove / bmc / cover PASS, ARCH=1 (formal.md) | `make -C … formal ARCH=1` | PASS / PASS / 4 covers reached | reproduced | ~2 s |
| prove / bmc / cover PASS, ARCH=0 (formal.md) | `make -C … formal ARCH=0` | PASS / PASS / 4 covers reached | reproduced | ~2 s |
| ARCH=1 @1100 ps: 952.0 / 1094.9 µm², WNS +4.2 ps, 3.25 mW, 11130 cells, 8.30·10⁵ blk/s/µm² (README, ppa.md) | `docker run openroad/orfs@sha256:2321…` + `tools/synth_metrics.py` | identical (hold +36.05 ps) | reproduced | 1 m 48 s |
| ARCH=0 @1100 ps: 474.4 / 510.5 µm², WNS +16.4 ps, 1.90 mW, 4810 cells, 4.45·10⁵ (README, ppa.md) | same | identical (hold +35.15 ps) | reproduced | 1 m 07 s |
| ARCH=1 @1000 ps: WNS −83.8, TNS −361 (ppa.md) | same, `MX_CLK_PS=1000` | −83.79 / −361.3 | reproduced | 4 runs in parallel, not timed |
| ARCH=1 @1050 ps: WNS −39.4, TNS −100 (ppa.md) | same, `MX_CLK_PS=1050` | −39.38 / −100.4 | reproduced | same |
| ARCH=0 @1000 ps: +1.2 ps, 533.1 µm², 2.18 mW, 4.69·10⁵ (ppa.md) | same | +1.22, 533.13, 2.185 mW, 4.69·10⁵ | reproduced | same |
| ARCH=0 @1050 ps: +14.4 ps (ppa.md) | same | +14.37 | reproduced | same |
| 1100 ps = fastest period in the sweep that both meet (ppa.md) | from the six rows above | follows | reproduced | — |
| latency / cycles per block 2/1 and 6/4 (README) | bmc `p_bounded_latency` + simulation scoreboards | consistent; PPA script hardcodes them (M2) | reproduced (indirectly) | — |
| `scripts/regress.sh` passes (README) | each step run separately (rows above) | all steps pass | **not reproduced as a script** (I3) | — |
| mutation 8/8 caught, ARCH=1, cocotb columns (mutation.md) | sed-built m1, m3, m6 at HEAD under cocotb | same failing tests as listed | partially reproduced (3/8, cocotb only) | not recorded |
| mutation UVM and formal columns; `--noprops` run (mutation.md) | `tools/mutation.sh` | not run | not reproduced | — |
| mutation results describe current RTL | `git apply --check`, `git diff b2aa5b8 HEAD -- rtl/` | made at b2aa5b8; m3 patch no longer applies cleanly | **not reproduced / stale** (I1) | — |
| tool versions (versions.md) | `--version` of each tool; `docker image inspect` | all match except the solver list | reproduced except M1 | — |
| no trailer lines, secrets, large binaries (plan) | `git log --format=%B`, grep, `git rev-list --objects` + size | clean | reproduced | — |
