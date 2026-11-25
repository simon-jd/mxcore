# Full regression from a clean checkout (review finding I3)

Command: `make regress MUTATION=1` (= `bash scripts/regress.sh --mutation`), run on 2026-11-25,
14:01:42 to 14:46:34 on home-ubuntu.
Clean checkout tested: `635c296 h1: fix I1 (part 4): black-box mutation rerun without mx_dot_props`, which is the
phase-2 design plus the I1/I2 fixes. regress.sh clones HEAD into `build/clean/` and runs every step there.

Result: **`regress: PASS, 2692 s`**. Every step and its time, as printed by regress.sh:

| step | result | time |
|---|---|---:|
| model-tests (pytest) | PASS | 18 s |
| cocotb_a1 | PASS | 7 s |
| uvm-all_a1 (4 tests, seed 1) | PASS | 141 s |
| coverage_a1 | PASS | 0 s |
| uvm-random_a1_s2 / _s3 | PASS | 78 s / 68 s |
| formal_a1 (prove, bmc, cover) | PASS | 2 s |
| cocotb_a0 | PASS | 10 s |
| uvm-all_a0 | PASS | 133 s |
| coverage_a0 | PASS | 1 s |
| uvm-random_a0_s2 / _s3 | PASS | 48 s / 40 s |
| formal_a0 | PASS | 1 s |
| mutation_a1 (tools/mutation.sh, all columns incl. UVM and formal) | PASS | 955 s |
| mutation-check_a1 (fresh summary equals docs/results/mutation.md) | PASS | 0 s |
| mutation_a0 | PASS | 1190 s |
| mutation-check_a0 | PASS | 0 s |

So the claims I3 listed as not reproduced are now reproduced by one script run:
- "regress.sh passes", with its own pass/fail aggregation;
- the UVM and formal columns of mutation.md, re-derived for both ARCH and compared with the committed table.

Not in this run: the `--noprops` (black-box) mutation run. It was rerun separately and recorded under I1 part 4.

The phase-3 parts (mx_dot8, the tile, AXI) were added after this commit. They have their own targets:
`make cocotb8`, `cocotb-tile`, `cocotb-axi`, `uvm-tile-all` and `scripts/formal.sh p3`. The phase-3 wrap-up
(Task 22) adds them to regress.sh.
