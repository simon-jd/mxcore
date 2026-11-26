STATE: RUNNING
PHASE1: DONE
PHASE3: RUNNING (started 2026-11-25). Review fixes: I2 done; I1 done (mutation.md at 13ae810, 8/8 + 10/10 caught,
black-box noprops rerun recorded); I3 done (clean-checkout make regress MUTATION=1 PASS, 2692 s: docs/results/regress.md).
Plan docs/plan-phase3.md: Tasks 11-19 done (vectors, mx_dot8, fp32_add, mx_tile, AXI + CSR, UVM + reg model, coverage: docs/results/coverage_p3.md, stale since b13bc30 (155/161 at that commit, refactor
review C1), SVA/formal 10/10 PASS: docs/results/formal_p3.md).
REFACTOR: RUNNING (started 2026-11-25): review in docs/review/refactor-review.md; plan steps 0-8 there. Task 20 done: phase-3 mutants 8/8, 10/10, 12/12 caught (docs/results/mutation.md, at b13bc30).
Task 21 in progress: mx_dot8 pipelined to 3 stages to meet 1100 ps on ASAP7 (FMT1 +28.6 ps, FMT2 +15.9 ps);
synth.sh is design-aware; latency comes from contracts/mx_tile.md section 7.
mx_tile_axi FMT0 misses 1100 ps by 832 ps (critical path: per-PE single-cycle fp32_add accumulator loop); sweeping up (1950, 2000).
All plan tasks (1-10) done. Last: h1: wrap-up for review.
Clean-checkout regression (scripts/regress.sh) passes for ARCH=1 and ARCH=0.
Summary: README.md; review notes: docs/review/phase2.md.
