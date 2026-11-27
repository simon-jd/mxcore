# Phase 3 review: MXFP8, the 4×4 tile and AXI

One page for the decisions, what was tried, the numbers and the open questions. Every number is in
`docs/results/` with its command, tool versions and commit; this page names the file.

## Decisions

- **`mx_dot8` has three stages.** It was re-pipelined (b13bc30) to reach the 1100 ps target on ASAP7 with the
  wider MXFP8 adder tree. Stage 0 ends after the decode, the 32 products and the first two adder-tree levels
  (`s0_ps`), stage 1 finishes the sum, stage 2 normalises and rounds. Latency is 3 cycles for both formats, still
  one block per cycle (`contracts/mx_tile.md` section 7). Both formats meet 1050 ps and fail 1000 ps
  (`docs/results/ppa_p3.md`). The re-pipelining changed an input of every phase-3 result, so mutation, coverage,
  formal and PPA were all rerun on the three-stage design.
- **Phase-3 vectors live in `vectors/p3/`.** H3 reads `rtl/mx_dot.sv`, `vectors/directed.vec` and
  `vectors/random_s1.vec` through `git show` at a pinned commit, and its checker treats every `vectors/*.vec` as
  MXFP4 (`../contracts/mx_dot.md`). Phase-3 files at the top level would break that checker on a re-pin, so they
  moved (contract correction of 2026-11-25, refactor review M25). The three H3 inputs are byte-identical to
  7ba0561.
- **SOFT_RESET is a datapath pulse, not a second reset of `m_axis_c`.** A C packet whose TVALID is already high
  runs to its 16th beat with TLAST; jobs in progress and results not yet presented are dropped; only `aresetn`
  drops a stalled TVALID (`contracts/mx_tile.md` section 5, correction of 2026-11-26). Dropping a presented packet
  would have withdrawn TVALID without a handshake, against the AXI4-Stream master rule in the same section.
- **Coverage of the data bins is classified offline.** The bench logs each checked job; `tools/coverage_report_tile.py`
  classifies the `dot8.*` and `acc.*` bins from those jobs with the reference models (`model/mx8ref.py`,
  `model/tileref.py`). The SystemVerilog probe keeps only the protocol bins. The bins are therefore defined on the
  same arithmetic the expected values come from, not on a second RTL-side decoder.
- **The tile clock is the per-PE single-cycle `fp32_add` accumulator.** The contract keeps one k-step per cycle per
  PE with the add in the same cycle (section 5). Every tile run's worst path goes from the tag-FIFO read pointer
  (`rp`, which selects +0 or `acc` as the x operand) through `fp32_add` into the PE's `acc` or `res` register. The
  MXFP8 tiles use the same accumulator, so the element format does not change what sets the clock.

## What was tried

- **Period sweeps, 50 ps steps, every run a JSON record** (`docs/results/ppa_p3.md`, sweep history):
  `mx_dot8` E4M3 and E5M2 at 1100, 1050 and 1000 ps (both meet 1050 and fail 1000); `mx_tile_axi` FMT 0 at 2000,
  1950 and 1900 ps (meets 1950, fails 1900); FMT 1 and 2 at 1950 ps. Five `mx_dot8` runs were reused after showing
  that their synthesis inputs equal HEAD's; a fresh FMT 2 run at 1050 ps reproduced its record exactly. The 1950 ps
  FMT 0 point was rerun and matched its record on every compared metric.
- **The tile at 1100 ps on the earlier RTL** missed by 831.9 ps (achieved 1931.9 ps), on the same accumulator path.
  It is kept as a labelled experiment, not a result.
- **No flow-knob experiment was run.** The optional tile-only ORFS fragment was not added; the flow already maps
  with `abc_speed.script`. Whether a placement or clock-tree knob would move the next 50 ps step is not measured.
- **Path analysis of P*** (`scripts/sta_paths.sh` on the final database, plus the committed path excerpt): 88 cells,
  operand select 59.77 ps, the `fp32_add` cone 1808.63 ps. Four serial runs (three carry/ripple chains of 3, 11
  and 6 cells and one wide OR cascade) total 497.87 ps.
- **Hierarchical synthesis area** (`scripts/synth_area.sh`, `docs/results/ppa_p3/area_hier.json`) for the
  MXFP4/MXFP8 dot ratio, the AXI wrapper and the PE breakdown.

## Numbers

- `mx_dot8` at 1050 ps: E4M3 2462.12 µm², 76.941 µm²/MAC, 9.461 mW; E5M2 3270.99 µm², 102.218 µm²/MAC,
  13.272 mW (routed cell area, `ppa_p3.md`).
- `mx_tile_axi` at 1950 ps: FMT 0 meets (WNS +18.62 ps), 20845.70 µm², 40.714 µm²/MAC, 17.425 mW; FMT 1 misses
  by 14.26 ps (83.012 µm²/MAC); FMT 2 misses by 42.16 ps (105.970 µm²/MAC). Latency 5 cycles (FMT 0) and 6
  (FMT 1, 2), 16 block dots per cycle.
- Hierarchical synthesis area (`area_hier.json`, in `ppa_p3.md`): one MXFP4 `mx_dot` ARCH 1 is 1370.1 µm², an
  E4M3 `mx_dot8` 1.91× that and an E5M2 `mx_dot8` 2.54× (1.33× E4M3). The E5M2 multipliers are the smaller 3×3
  products, so the extra area is after them; the cell mix is consistent with the wider product shift, the 70-bit
  adder tree, the registers (257 more flip-flops, measured) and the rounding, which is a hypothesis. In the FMT 0
  tile the AXI wrapper (`mx_csr`, stream join, C serializer) is 439.0 µm², 1.5%; one PE is 1707.5 µm², of which
  the dot unit is 1371.1 µm² and `fp32_add` 289.0 µm².
- Verification: 24/24 UVM tile runs pass and 167/167 applicable phase-3 coverage bins are hit
  (`coverage_p3.md`); 13/13 phase-3 formal tasks pass (`formal_p3.md`); seeded bugs 12/12 (FMT 0), 14/14 (FMT 1),
  16/16 (FMT 2), and 8/8 and 10/10 for phase 2 (`mutation.md`); `make regress MUTATION=1` from a clean clone
  (`regress.md`).

## Open questions

1. **Accumulator pipelining for a ~1.1 ns tile.** The dot units meet 1050 ps; the tile stops at 1950 ps because
   the add sits in the accumulation loop. Pipelining `fp32_add` changes the cycle behaviour (one k-step per cycle
   per PE would need two interleaved accumulators or a different K schedule) and so the contract. It was not done.
2. **A faster single-cycle `fp32_add`, same cycle behaviour.** Estimated from the measured serial runs on the P*
   path to cut P* by 20% or more (prefix-form ripples about 212 ps, taking the magnitude compare off the path about
   112 ps, of the 390 ps needed; the rest from the mask decrement, the 32-bit `be`/`lsb` arithmetic and the separate
   rounding add, `ppa_p3.md`). It is future work: it is an RTL change, and it would make the phase-3 mutation,
   formal, coverage and tile PPA records stale, so all of them would be rerun.
3. **Power from SAIF.** All power figures use OpenROAD's default switching activity. Activity from the UVM random
   tile test would give real numbers, and the FMT 0/1/2 ratios may move.
4. **H3 re-pin notes.** At this commit `rtl/mx_dot.sv`, `vectors/directed.vec` and `vectors/random_s1.vec` are
   byte-identical to 7ba0561, the only `.vec` files at the top of `vectors/` are those two, and the phase-3 files
   are under `vectors/p3/`. A re-pin needs no change on the H3 side. `contracts/mx_tile.md` lists its corrections
   at the end, with the reason for each.
