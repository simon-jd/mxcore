REVIEW: DONE
VERDICT: READY

# Final review round 1: mxcore (H1), main 5ab4828fa208

This acceptance was done independently on branch accept/round1 (reading the code, writing and running new tests, fixing what was found); the project's completion checks were then re-run on that branch (passed; merged). Date 2026-11-28T00:12:50Z.

# mxcore (H1): final acceptance, round 1

Branch `accept/round1`, made from main `b4d4d1e`. Commits added this round: `2bf0aeb`, `5d7668d`, `3b5fca8` and `d6442bc`. They change docs and tests, plus one wording line in the PPA renderer. No RTL, synthesis, mutation, coverage or formal input changed.

## Verdict: READY

The project meets the completion standard of its plan, and the key claims were re-derived independently:

- **Clean-clone regression.** `scripts/regress.sh --mutation` passed all 42 steps on a clean clone of `b4d4d1e`.
- **Unit tests.** `make test` passes on the branch head `d6442bc` with the shared contracts required: 349 tests, 340 existing plus 9 added this round.
- **PPA.** Every PPA record that had lost its run outputs and backs a README number was re-synthesised, and each reproduced exactly.
- **RTL.** An independent cycle-by-cycle read of the RTL against the contracts found no violation.
- **Numbers.** An audit of every number in README, STATUS, `docs/review/phase3.md` and `docs/results/` found no number that disagrees with its source.

Only Minor findings remain.

## What was checked, and how

- **Contracts and frozen interface.**
  - Read `contracts/mx_dot.md`, `contracts/mx_tile.md` and the H1 design section.
  - `rtl/mx_dot.sv`, `rtl/mx_dot_props.sv`, `vectors/directed.vec` and `vectors/random_s1.vec` are byte-identical to `9a2f18f` and `7ba0561`.
  - The only `.vec` files at the top of `vectors/` are those two, so the H3 re-pin constraint holds.
- **RTL against the contract, cycle by cycle** (`mx_tile_axi`, `mx_csr`, `mx_tile`, `mx_pe`, `mx_dot8`, `fp32_add`). Areas covered:
  - the CSR map, access types, WSTRB handling and SLVERR;
  - one outstanding transaction per channel;
  - KMINUS1 latched at job start, BUSY, OUT_PENDING and JOBS;
  - ENABLE gating and TLAST framing by KB;
  - SOFT_RESET: the surviving C packet, the `pend` reseed, a 16th beat in the pulse cycle, ENABLE/ERR cleared and KMINUS1 kept;
  - aresetn gating of TVALID, BVALID and RVALID;
  - TDATA/TLAST stability under backpressure;
  - the tag-FIFO bound against the dot-unit capacity, and the `pend` width;
  - the absence of a combinational `out_ready`→`in_ready` path;
  - the section 7 latency table.

  No violation was found.
- **Clean-clone regression, `regress.sh --mutation` at `b4d4d1e`.**
  - All 42 steps passed: model tests, lint, cocotb, UVM (seeds 1 to 3), coverage and formal for both ARCH; phase-3 cocotb for `mx_dot8`, `fp32_add`, the tile and AXI; the UVM tile tests for FMT 0, 1 and 2; `coverage-p3`; `formal-p3`.
  - Every mutation run matched `mutation.md` row for row:

    | run | rows matched (including baseline) |
    |---|---|
    | ARCH=1 | 9/9 |
    | ARCH=0 | 11/11 |
    | ARCH=1 without properties | 4/4 |
    | ARCH=0 without properties | 7/7 |
    | phase 3, FMT 0 | 13/13 |
    | phase 3, FMT 1 | 15/15 |
    | phase 3, FMT 2 | 17/17 |

  - The script was stopped after two hours, during the phase-3 FMT 1 mutation. The remaining steps were then completed in the same clone, with the same commands and environment. The phase-3 FMT 2 mutation was interrupted once more and run again; it passed.
  - The branch head differs from `b4d4d1e` only in docs, tests and one renderer wording line, and `make test` passes there.
- **PPA re-derivation.** Each run used `scripts/synth.sh` with the pinned ORFS image, on RTL and constraints identical to the records' commit, and was checked with `tools/ppa_report.py --compare`:

  | run | result | figures |
  |---|---|---|
  | `mx_tile_axi` FMT 1, 1950 ps | identical | 42502.2 µm², WNS −14.2559 ps, 35.0684 mW, 381129 cells |
  | `mx_tile_axi` FMT 2, 1950 ps | identical | 54256.6 µm², WNS −42.1552 ps, 45.9738 mW, 482669 cells |
  | `mx_tile_axi` FMT 0, 1900 ps | identical | WNS −14.9682 ps, confirms "fails 1900" |
  | `mx_dot8` FMT 2, 1000 ps | identical | WNS −21.8731 ps, confirms "fails 1000" |

  - The FMT 2 tile run was interrupted in its final report step, after routing had completed. Only the finish step was re-run, from the same work directory.
  - Together with the earlier exact reruns of the FMT 0 tile at 1950 ps and `mx_dot8` E5M2 at 1050 ps, every headline PPA number in the README is reproduced.
  - The rest of the timing-closure claim:
    - `mx_dot8` meets 1050 ps.
    - The FMT 0 tile meets 1950 ps; FMT 1/2 miss 1950 ps by 14.26 and 42.16 ps.
    - Every tile run's critical path is the per-PE single-cycle `fp32_add` accumulator, which the RTL confirms.
    - This is a documented design limit, with an estimate and future work in `docs/review/phase3.md`; the plan's Task 21 goal was to report the PPA.
    - The constraints are sane: one clock, 20% I/O delay.
- **Numbers audit.**
  - `ppa_p3.md` is byte-identical to the renderer output.
  - Every derived value, ratio, path split and headroom figure recomputed from the records.
  - Phase-2 PPA against the build metrics.
  - Mutation, coverage, formal, vector and test counts recounted.
  - Each result file's produced-at commit is still current for its inputs.
- **Formal:** there are no `assume` statements, so the inputs are unconstrained. The 13 phase-3 tasks match `formal_p3.md` and `scripts/formal.sh`.
- **Plan:**
  - Tasks 11–22 of `docs/plan-phase3.md` are ticked.
  - Task 20 has the 13 required mutants plus 4 added ones.
  - The Task 21 runs match the plan.
  - `STATUS.md` says `STATE: DONE`.

## Tests added

- **`tests/test_readme_numbers.py`** (`5d7668d`, tightened in `d6442bc`; 9 tests, in `make test`). It checks:
  - every cell of the README phase-3 PPA table against the JSON records and contract section 7, including that each "fastest met" claim has a failing run 50 ps below it;
  - the README phase-2 table against `docs/results/ppa.md` (throughput per area recomputed from the area), including that an unbracketed fastest period says so;
  - the vector counts, test lists, coverage totals, formal task count, and the mutation headings against their table rows;
  - the PPA and verification lines in `STATUS.md`.

  To confirm it can fail, four README numbers were changed one at a time. Three tests failed, and they passed again after restoring the numbers.

## Fixes made

- **`2bf0aeb` (publication).** Process wording was removed from:
  - `docs/plan.md` and `docs/plan-phase3.md`;
  - the method section of `docs/review/refactor-review.md` and the limits section of `docs/review/independent-review.md` (findings unchanged);
  - `docs/results/regress.md` and a docstring in `tests/test_scripts.py`.

  The work-package label in the earlier-RTL PPA experiment record was replaced (`mx_tile_axi_f0_p1100_bd8baba.json`, name `earlier-RTL`), with the renderer, the test and `ppa_p3.md` updated. No number changed.
- **`3b5fca8`.**
  - `docs/coverage_plan.md` now lists the `tile.kb_gt_64` and `reset.soft_during_c` bins the report has, with the corrected KB exclusion and the `vectors/p3/` path.
  - The `ppa_p3.md` cell-mix sentence now says it lists the six largest of the 15 growing prefixes; the renderer was changed and the report re-rendered.
- **`d6442bc`.** README: ARCH=0's 1000 ps is now labelled the lowest period run, because 950 ps was not run.

## Open findings (Minor)

- The `rtl/mx_csr.sv:5` header says SLVERR is for "byte address above 0x18". The decode is by word, `addr[7:2] <= 6`, so 0x19–0x1B answer OKAY and alias ERR. The contract allows this; only the comment is inexact. It was not edited, because `rtl/` feeds every phase-3 result.
- Test gaps where the behaviour is correct by the cycle-level review, but no test or property would fail if it broke:
  - ERR set winning over a same-cycle W1C clear;
  - a CTRL write with WSTRB[0]=0 and WDATA[1]=1 (no SOFT_RESET pulse);
  - unmapped writes having no side effect;
  - back-to-back C packets across consecutive KB=16 jobs;
  - an AXI-Lite read in the same cycle as a write;
  - a KMINUS1 write committed on a job's first k-step;
  - TLAST judged only on taken beats.

  These would be worth a new cocotb module. Putting it in a new file keeps the pinned mutation inputs unchanged.
- The `mx_tile_axi` FMT 0 2000 ps record is not behind any headline number and was not re-run. Its sibling records all reproduced exactly.
- Some figures rest on git-ignored build outputs (phase-2 metrics, regress step times). This is by design; the committed records and reproduction tables cover them.
- Merge subjects in the history carry work-package ids (`H1-WPnn`), and one reads "work in progress".

## Publication

- No secrets, keys or tokens in the tree or history.
- No home-directory paths and no user name in tracked files.
- No binaries; the largest object is the 8.1 MB text vector file.
- The host name appears in `docs/versions.md` and `docs/results/regress.md`. It is not personal data.
- There is no LICENSE file. That is optional, but usual for a public repository.
- The README says what the project is, what was measured and how to reproduce it.

