#!/usr/bin/env python3
"""Merge Verilator coverage files of the UVM runs and check the required bins of docs/coverage_plan.md.

usage: tools/coverage_report.py --arch N [--out docs/results/coverage.md] build/uvm/archN/*.dat
Exit status 1 if any required bin has zero hits.
"""
import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CG = "mx_pkg::mx_coverage::"
PROPS = "tb_top.dut.u_props."

# (plan item, coverage point name)
REQUIRED = [
    ("result NaN", CG + "cg_result.cp_class.auto[R_NAN]"),
    ("result +0 from cancellation", CG + "cg_result.cp_class.auto[R_ZERO_CANCEL]"),
    ("result +0 from all-zero products", CG + "cg_result.cp_class.auto[R_ZERO_ALLZERO]"),
    ("result normal", CG + "cg_result.cp_class.auto[R_NORMAL]"),
    ("result subnormal", CG + "cg_result.cp_class.auto[R_SUBNORMAL]"),
    ("result +Inf", CG + "cg_result.cp_sign_inf.pos"),
    ("result -Inf", CG + "cg_result.cp_sign_inf.neg"),
    ("subnormal tie rounds up", CG + "cg_result.cp_tie.up"),
    ("subnormal tie rounds down", CG + "cg_result.cp_tie.down"),
    ("rounds to +0 (underflow)", CG + "cg_result.cp_sign_zero.pos"),
    ("rounds to -0 (underflow)", CG + "cg_result.cp_sign_zero.neg"),
    ("scale NaN on A only", CG + "cg_result.cp_nan_side.a_only"),
    ("scale NaN on B only", CG + "cg_result.cp_nan_side.b_only"),
    ("scale NaN on both", CG + "cg_result.cp_nan_side.both"),
    ("S = +4608", CG + "cg_result.cp_smax.pos"),
    ("S = -4608", CG + "cg_result.cp_smax.neg"),
    ("output stall 3..49 cycles (data checked stable)", CG + "cg_stall.cp_len.s3_49"),
    ("output stall >= 50 cycles (data checked stable)", CG + "cg_stall.cp_len.s50_up"),
    ("reset with 1 in flight", CG + "cg_reset.cp_inflight.one"),
    ("reset with >= 2 in flight", CG + "cg_reset.cp_inflight.two_plus"),
    ("back-to-back acceptance", CG + "cg_accept.cp_b2b.back_to_back"),
    ("[cover] 3 consecutive stalled cycles", PROPS + "c_stall3"),
    ("[cover] pipeline full", PROPS + "c_full"),
    ("[cover] reset while >= 2 held", PROPS + "c_reset_busy"),
    ("[cover] bounded latency met", PROPS + "c_latency"),
]

LINE = re.compile(r"^C '(.*)' (\d+)$")


def parse(path):
    hits = {}
    for raw in Path(path).read_text(errors="replace").splitlines():
        m = LINE.match(raw)
        if not m:
            continue
        fields = dict(f.split("\x02", 1) for f in m.group(1).split("\x01") if "\x02" in f)
        name = fields.get("h")
        if name:
            hits[name] = hits.get(name, 0) + int(m.group(2))
    return hits


# Bins that cannot be hit for a given ARCH by construction (docs/coverage_plan.md, exclusions). They are still
# printed, but they do not count towards the required total.
EXCLUDED = {"0": {"back-to-back acceptance": "ARCH=0 accepts one block per 4 cycles; two acceptances are never on "
                                             "consecutive cycles (in_ready drops after an acceptance)"}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arch", required=True)
    ap.add_argument("--out")
    ap.add_argument("--append", action="store_true")
    ap.add_argument("dat", nargs="+")
    args = ap.parse_args()

    per_test = {}
    for d in sorted(args.dat):
        per_test[Path(d).stem] = parse(d)
    merged = defaultdict(int)
    for h in per_test.values():
        for k, v in h.items():
            merged[k] += v

    tests = list(per_test)
    lines = [f"## ARCH={args.arch}", ""]
    lines.append("| required bin | " + " | ".join(tests) + " | total |")
    lines.append("|---|" + "---:|" * (len(tests) + 1))
    missing = []
    excl = EXCLUDED.get(args.arch, {})
    for label, key in REQUIRED:
        row = [str(per_test[t].get(key, 0)) for t in tests]
        tot = merged.get(key, 0)
        if label in excl:
            lines.append(f"| {label} (excluded) | " + " | ".join(row) + f" | {tot} |")
            continue
        if tot == 0:
            missing.append(label)
        lines.append(f"| {label} | " + " | ".join(row) + f" | {'**0**' if tot == 0 else tot} |")
    lines.append("")
    n_req = len(REQUIRED) - len(excl)
    lines.append(f"Required bins hit: {n_req - len(missing)}/{n_req}"
                 + (f"; missing: {', '.join(missing)}" if missing else "") + ".")
    for label, why in excl.items():
        lines.append(f"Excluded for ARCH={args.arch}: {label} ({why}).")
    lines.append("")
    text = "\n".join(lines)
    print(text)
    if args.out:
        out = Path(args.out)
        if args.append and out.exists():
            out.write_text(out.read_text() + "\n" + text)
        else:
            from tools.provenance import header
            out.write_text(header(" ".join(sys.argv)) + "\n" + text)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
