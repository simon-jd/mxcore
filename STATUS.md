STATE: DONE
PHASE1: DONE (Tasks 1-10, docs/plan.md).
PHASE3: DONE (Tasks 11-22, docs/plan-phase3.md, every box ticked).
REFACTOR: DONE (docs/review/refactor-review.md, steps 0-8).

Results, each with its command, tools and commit in docs/results/:
- PPA (ASAP7, post-route): mx_dot8 E4M3 and E5M2 meet 1050 ps and fail 1000 ps; mx_tile_axi FMT 0 meets 1950 ps and
  fails 1900 ps; FMT 1 and 2 miss 1950 ps by 14.26 and 42.16 ps. The tile clock is the per-PE single-cycle fp32_add
  accumulator (docs/results/ppa_p3.md, records in docs/results/ppa_p3/). Phase 2: docs/results/ppa.md.
- Coverage: 167/167 applicable phase-3 bins (coverage_p3.md); phase 2 in coverage.md.
- Formal: 13/13 phase-3 tasks pass (formal_p3.md); phase 2 in formal.md.
- Seeded bugs: phase 2 8/8 (ARCH=1) and 10/10 (ARCH=0) plus the black-box runs; phase 3 12/12, 14/14, 16/16
  (FMT 0, 1, 2) (mutation.md).
- Clean-clone make regress MUTATION=1: PASS, 7613 s, 42 steps at c405294, every mutation table re-derived
  (regress.md).
- make test passes with the contract required, the freshness checks and the frozen mx_dot interface checks; no xfail.

Summary: README.md. Review notes: docs/review/phase2.md and docs/review/phase3.md (decisions, what was tried, open
questions: accumulator pipelining for a ~1.1 ns tile, a faster single-cycle fp32_add, power from SAIF, H3 re-pin).
