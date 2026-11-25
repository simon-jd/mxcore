#!/usr/bin/env python3
"""Phase-3 functional coverage report.

Adds up the "[P3COV] <bin> <count>" lines that every mx_tile_axi UVM test prints (uvm/tile/p3cov_*.sv, tile_cov)
over the tests of each FMT and checks them against the bins of docs/coverage_plan.md ("Phase 3").

    python3 tools/coverage_report_tile.py [--seed 1] [--out docs/results/coverage_p3.md]

Exit status 1 if a required bin has no hit for a format it applies to.
"""
import argparse
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TESTS = ["csr_hw_reset_test", "csr_access_test", "tile_directed_test", "tile_random_test", "tile_backpressure_test",
         "tile_reset_test", "tile_err_test", "tile_corner_test"]
FMTS = (0, 1, 2)
DOT8 = (1, 2)  # mx_dot8 exists only in the FP8 tiles; FMT 0 PEs use the phase-1/2 mx_dot (covered by docs/results/coverage.md)

# (bin, formats it applies to, what it means)
BINS = [
    ("dot8.normal", DOT8, "block result is a normal FP32"),
    ("dot8.subnormal", DOT8, "block result is FP32 subnormal"),
    ("dot8.pos_zero", DOT8, "block result +0"),
    ("dot8.neg_zero", DOT8, "block result -0 (all products -0)"),
    ("dot8.inf_overflow", DOT8, "finite inputs, result rounds to Inf"),
    ("dot8.nan_scale", DOT8, "scale 0xFF -> NaN"),
    ("dot8.nan_element", DOT8, "NaN element -> NaN"),
    ("dot8.nan_inf_times_0", (2,), "Inf x 0 -> NaN (E5M2 only)"),
    ("dot8.nan_opposite_inf", (2,), "+Inf and -Inf products -> NaN (E5M2 only)"),
    ("dot8.inf_element", (2,), "Inf element -> signed Inf (E5M2 only)"),
    ("dot8.tie_normal_up", DOT8, "exact tie, rounds up to even"),
    ("dot8.tie_normal_down", DOT8, "exact tie, stays even"),
    ("dot8.guard_and_sticky", DOT8, "guard and sticky set: rounds up"),
    ("dot8.sticky_only", DOT8, "only sticky bits: rounds down"),
    ("dot8.max_abs_S_pos", DOT8, "S = +32*IMAX^2 (largest sum)"),
    ("dot8.max_abs_S_neg", DOT8, "S = -32*IMAX^2"),
    ("dot8.e4m3_0x7E_element", (1,), "E4M3 max finite 448 used"),
    ("dot8.subnormal_element", DOT8, "FP8 subnormal element used"),
    ("acc.neg_zero_block", FMTS, "a -0 block result enters the accumulator"),
    ("acc.cancel_to_pos_zero", FMTS, "accumulation cancels to +0"),
    ("acc.subnormal_partial_sum", FMTS, "partial sum is FP32 subnormal"),
    ("acc.overflow_to_inf", FMTS, "finite acc + finite block overflows to Inf"),
    ("acc.nan_mid_k", FMTS, "NaN block result after the first k-step"),
    ("tile.kb_1", FMTS, "job with KB = 1"),
    ("tile.kb_ge_32", FMTS, "job with KB >= 32"),
    ("tile.back_to_back_jobs", FMTS, "next job's first step right after the last step"),
    ("tile.drain_overlaps_accumulation", FMTS, "k-step taken while C is still draining"),
    ("axi.a_first", FMTS, "A beat waits for B"),
    ("axi.b_first", FMTS, "B beat waits for A"),
    ("axi.a_b_same_cycle", FMTS, "A and B valid together"),
    ("axi.c_stall_ge_3", FMTS, "C TREADY low >= 3 cycles with TVALID"),
    ("axi.c_stall_ge_50", FMTS, "C TREADY low >= 50 cycles with TVALID"),
    ("axi.a_tlast_early", FMTS, "A TLAST before the last k-step"),
    ("axi.a_tlast_late", FMTS, "A TLAST missing on the last k-step"),
    ("axi.b_tlast_early", FMTS, "B TLAST before the last k-step"),
    ("axi.b_tlast_late", FMTS, "B TLAST missing on the last k-step"),
    ("axi.enable_off_mid_job", FMTS, "ENABLE cleared during a job"),
    ("axi.enable_on_mid_job", FMTS, "ENABLE set again during a job"),
    ("axi.kminus1_written_while_busy", FMTS, "KMINUS1 written while BUSY"),
] + [(f"reset.{k}.inflight_{n}", FMTS, f"{k} with {n} job(s) in flight")
     for k in ("aresetn", "soft") for n in ("0", "1", "ge2")] \
  + [(f"csr.{d}.{r}", FMTS, f"{'read' if d == 'rd' else 'write'} {r}, OKAY")
     for d in ("rd", "wr") for r in ("ID", "CONFIG", "CTRL", "KMINUS1", "STATUS", "JOBS", "ERR")] \
  + [("csr.slverr_rd", FMTS, "read of an unmapped address -> SLVERR"),
     ("csr.slverr_wr", FMTS, "write of an unmapped address -> SLVERR")]

LINE = re.compile(r"^\[P3COV\] (\S+) (\d+)\s*$")


def collect(fmt, seed):
    hits, missing = {}, []
    for t in TESTS:
        log = ROOT / f"build/uvm/tile_f{fmt}/{t}_s{seed}.log"
        if not log.exists():
            missing.append(t)
            continue
        for line in log.read_text(errors="replace").splitlines():
            m = LINE.match(line)
            if m:
                hits[m[1]] = hits.get(m[1], 0) + int(m[2])
    return hits, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default=str(ROOT / "docs/results/coverage_p3.md"))
    a = ap.parse_args()
    data = {f: collect(f, a.seed) for f in FMTS}
    holes, total, hit = [], 0, 0
    rows = []
    for name, fmts, desc in BINS:
        cells = []
        for f in FMTS:
            if f not in fmts:
                cells.append("n/a")
                continue
            n = data[f][0].get(name, 0)
            total += 1
            hit += n > 0
            if n == 0:
                holes.append(f"{name} (FMT {f})")
            cells.append(str(n) if n else "**0**")
        rows.append(f"| `{name}` | {desc} | " + " | ".join(cells) + " |")
    known = {b for b, _, _ in BINS}
    extra = sorted({b for f in FMTS for b in data[f][0]} - known)
    out = ["# Phase-3 functional coverage (mx_dot8, mx_pe, mx_tile_axi)", "",
           f"Generated by `tools/coverage_report_tile.py` from the `[P3COV]` lines of the {len(TESTS)} "
           f"`uvm/tile` tests, seed {a.seed}, one column per FMT. Bin definitions and exclusions: "
           "`docs/coverage_plan.md`, \"Phase 3\".", "",
           f"**{hit}/{total} applicable bins hit.**", ""]
    for f in FMTS:
        if data[f][1]:
            out.append(f"FMT {f}: missing logs for {', '.join(data[f][1])}.")
    out += ["| bin | meaning | FMT 0 | FMT 1 | FMT 2 |", "|---|---|---:|---:|---:|", *rows, ""]
    if holes:
        out += ["Holes: " + ", ".join(holes) + ".", ""]
    if extra:
        out += ["Bins seen but not in the plan: " + ", ".join(f"`{b}`" for b in extra) + ".", ""]
    pathlib.Path(a.out).write_text("\n".join(out))
    print(f"{hit}/{total} bins hit; holes: {', '.join(holes) if holes else 'none'}")
    return 1 if holes else 0


if __name__ == "__main__":
    sys.exit(main())
