#!/usr/bin/env python3
"""Phase-3 functional coverage report.

Protocol bins come from the "[P3COV] <bin> <count>" lines of the mx_tile_axi UVM tests.
dot8.* and acc.* are classified offline with model/mx8ref.py and model/tileref.py, over the jobs the
scoreboard checked ("[SB] checked <file> <index>"). No DUT arithmetic is copied into the bench.

    python3 tools/coverage_report_tile.py [--seed 1] [--log-dir build/uvm] [--out FILE] [--check DOC]

Exit status 1 if a required bin has no hit, an expected log is missing or failed, --check disagrees with
DOC on hit/unhit/n/a, or the model disagrees with a checked vector job. The default is to print the
summary and not write docs/results/coverage_p3.md.
"""
import argparse
import pathlib
import re
import sys
from collections import Counter
from fractions import Fraction

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from model.mx8ref import UNIT, _floor_log2, int_form, is_inf, is_nan, mx_dot8_bits, sign  # noqa: E402
from model.tileref import block_dot, fp32_add_rne  # noqa: E402
from model.vecio import read_tvec  # noqa: E402

FMTS = (0, 1, 2)
DOT8 = (1, 2)  # mx_dot8 exists only in the FP8 tiles; FMT 0 uses mx_dot (docs/results/coverage.md)
LIST = ROOT / "uvm/tile/tests.list"

# (bin, formats it applies to, what it means)
BINS = [
    ("dot8.normal", DOT8, "block result is a normal FP32"),
    ("dot8.subnormal", DOT8, "block result is FP32 subnormal"),
    ("dot8.pos_zero", DOT8, "block result +0"),
    ("dot8.neg_zero", DOT8, "block result -0 (a negative S underflows to zero; S==0 is +0)"),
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
    ("tile.kb_gt_64", FMTS, "job with KB > 64"),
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
  + [("reset.soft_during_c", FMTS, "SOFT_RESET while a C packet is presented")] \
  + [(f"csr.{d}.{r}", FMTS, f"{'read' if d == 'rd' else 'write'} {r}, OKAY")
     for d in ("rd", "wr") for r in ("ID", "CONFIG", "CTRL", "KMINUS1", "STATUS", "JOBS", "ERR")] \
  + [("csr.slverr_rd", FMTS, "read of an unmapped address -> SLVERR"),
     ("csr.slverr_wr", FMTS, "write of an unmapped address -> SLVERR")]

DATA_BINS = {name for name, _, _ in BINS if name.startswith(("dot8.", "acc."))}
P3 = re.compile(r"^\[P3COV\] (\S+) (\d+)\s*$")
SB = re.compile(r"^\[SB\] checked (\S+) (\d+)\s*$")
_MAXC = {1: 0x7E, 2: 0x7B}
_SMAX = {fmt: 32 * int_form(fmt, code) ** 2 for fmt, code in _MAXC.items()}
_JOBS = {}
_CLASSIFIED = {}


class ModelMismatch(Exception):
    """The reference model and a scoreboard-checked vector job disagree. Do not paper over it."""


def tests():
    return [ln.strip() for ln in LIST.read_text().splitlines() if ln.strip() and not ln.strip().startswith("#")]


def _subnormal(fmt, code):
    if fmt == 1:
        return (code & 0x78) == 0 and (code & 0x7) != 0
    return (code & 0x7C) == 0 and (code & 0x3) != 0


def _rounding_bin(v):
    """Normal-range RNE residue of a positive magnitude. None when there is nothing to round or it is subnormal."""
    e = _floor_log2(v)
    if e > 127 or e < -126:
        return None
    exact = v / (Fraction(2) ** (e - 23))
    fl = exact.numerator // exact.denominator
    rem = exact - fl
    half = Fraction(1, 2)
    if rem == 0:
        return None
    if rem < half:
        return "dot8.sticky_only"
    if rem == half:
        return "dot8.tie_normal_up" if fl & 1 else "dot8.tie_normal_down"
    return "dot8.guard_and_sticky"


def classify_block(fmt, a, sa, b, sb):
    """Bin names for one FP8 block. FMT 0 has no dot8 bins. S == 0 is +0 (contract rule 5)."""
    if fmt not in DOT8:
        return []
    a, b = list(a), list(b)
    bins = []
    if fmt == 1 and any((c & 0x7F) == 0x7E for c in (*a, *b)):
        bins.append("dot8.e4m3_0x7E_element")
    if any(_subnormal(fmt, c) for c in (*a, *b)):
        bins.append("dot8.subnormal_element")
    if sa == 0xFF or sb == 0xFF:
        bins.append("dot8.nan_scale")
        return bins
    if any(is_nan(fmt, c) for c in (*a, *b)):
        bins.append("dot8.nan_element")
        return bins
    inf_signs = set()
    for x, y in zip(a, b):
        if is_inf(fmt, x) or is_inf(fmt, y):
            other = y if is_inf(fmt, x) else x
            if not is_inf(fmt, other) and int_form(fmt, other) == 0:
                bins.append("dot8.nan_inf_times_0")
                return bins
            inf_signs.add(sign(fmt, x) ^ sign(fmt, y))
    if len(inf_signs) == 2:
        bins.append("dot8.nan_opposite_inf")
        return bins
    if inf_signs:
        bins.append("dot8.inf_element")
        return bins
    total = sum(int_form(fmt, x) * int_form(fmt, y) for x, y in zip(a, b))
    if total != 0 and abs(total) == _SMAX[fmt]:
        bins.append("dot8.max_abs_S_neg" if total < 0 else "dot8.max_abs_S_pos")
    if total == 0:
        bins.append("dot8.pos_zero")
        return bins
    mag = abs(total) * Fraction(2) ** (sa + sb - 254 - 2 * UNIT[fmt])
    rnd = _rounding_bin(mag)
    if rnd:
        bins.append(rnd)
    bits = mx_dot8_bits(fmt, a, sa, b, sb)
    exp, frac = (bits >> 23) & 0xFF, bits & 0x7FFFFF
    if exp == 0xFF and frac == 0:
        bins.append("dot8.inf_overflow")
    elif exp == 0 and frac != 0:
        bins.append("dot8.subnormal")
    elif bits == 0:
        bins.append("dot8.pos_zero")
    elif bits == 0x80000000:
        bins.append("dot8.neg_zero")
    else:
        bins.append("dot8.normal")
    return bins


def classify_job(fmt, job, expect=None):
    """Counter of data bins for one tile job. If expect is the vector's C words, they must match the model."""
    counts = Counter()
    kb = len(job.a[0])
    out = []
    for i in range(4):
        for j in range(4):
            acc = 0
            for k in range(kb):
                a_codes, sa = job.a[i][k]
                b_codes, sb = job.b[j][k]
                d = block_dot(fmt, list(a_codes), sa, list(b_codes), sb)
                if fmt in DOT8:
                    for name in classify_block(fmt, a_codes, sa, b_codes, sb):
                        counts[name] += 1
                first, last = k == 0, k == kb - 1
                s = fp32_add_rne(0 if first else acc, d)
                if d == 0x80000000:
                    counts["acc.neg_zero_block"] += 1
                if not first and s == 0 and (acc & 0x7FFFFFFF) != 0:
                    counts["acc.cancel_to_pos_zero"] += 1
                if not last and (s & 0x7F800000) == 0 and (s & 0x007FFFFF) != 0:
                    counts["acc.subnormal_partial_sum"] += 1
                if (not first and (s & 0x7FFFFFFF) == 0x7F800000
                        and ((acc >> 23) & 0xFF) != 0xFF and ((d >> 23) & 0xFF) != 0xFF):
                    counts["acc.overflow_to_inf"] += 1
                if not first and ((d >> 23) & 0xFF) == 0xFF and (d & 0x007FFFFF) != 0:
                    counts["acc.nan_mid_k"] += 1
                acc = s
            out.append(acc)
    if expect is not None and list(expect) != out:
        raise ModelMismatch(f"FMT {fmt} job {job.kind!r}: model C disagrees with the vector")
    return counts


def _load_jobs(path):
    p = pathlib.Path(path)
    if not p.is_file():
        p = ROOT / path
    key = str(p)
    if key not in _JOBS:
        _JOBS[key] = read_tvec(p)
    return _JOBS[key]


def checked_bins(fmt, path, idx):
    key = (fmt, path, idx)
    if key not in _CLASSIFIED:
        jobs = _load_jobs(path)
        if idx < 0 or idx >= len(jobs):
            raise ModelMismatch(f"{path} job {idx} is outside the file ({len(jobs)} jobs)")
        job = jobs[idx]
        try:
            _CLASSIFIED[key] = classify_job(fmt, job, expect=job.c)
        except ModelMismatch as exc:
            raise ModelMismatch(f"{path} job {idx}: {exc}") from exc
    return _CLASSIFIED[key]


def _passed(text):
    return ("MXTILE TEST PASSED" in text
            and re.search(r"UVM_ERROR :\s+0\b", text) is not None
            and re.search(r"UVM_FATAL :\s+0\b", text) is not None)


def collect(fmt, seed, log_root):
    """(hits, missing test names, failed test names). Hits come only from logs that passed."""
    hits, missing, failed = {}, [], []
    root = pathlib.Path(log_root)
    for t in tests():
        log = root / f"tile_f{fmt}" / f"{t}_s{seed}.log"
        if not log.is_file():
            missing.append(t)
            continue
        text = log.read_text(errors="replace")
        if not _passed(text):
            failed.append(t)
            continue
        for line in text.splitlines():
            m = P3.match(line)
            if m:
                if m[1] not in DATA_BINS:
                    hits[m[1]] = hits.get(m[1], 0) + int(m[2])
                continue
            m = SB.match(line)
            if m:
                for name, n in checked_bins(fmt, m[1], int(m[2])).items():
                    hits[name] = hits.get(name, 0) + n
    return hits, missing, failed


def _cell_status(cell):
    c = cell.strip()
    if c == "n/a":
        return "n/a"
    if c in ("0", "**0**"):
        return "unhit"
    return "hit"


def _parse_status(markdown):
    out = {}
    for line in markdown.splitlines():
        if not line.startswith("| `"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 5:
            continue
        name = cells[0].strip("`").strip()
        for fmt, cell in enumerate(cells[2:5]):
            out[(name, fmt)] = _cell_status(cell)
    return out


def bin_status(hits_by_fmt):
    out = {}
    for name, fmts, _ in BINS:
        for fmt in FMTS:
            if fmt not in fmts:
                out[(name, fmt)] = "n/a"
            else:
                out[(name, fmt)] = "hit" if hits_by_fmt[fmt].get(name, 0) else "unhit"
    return out


def status_mismatches(got, markdown):
    """Names whose hit/unhit/n/a differs. Counts are not compared. Keys absent from `got` are ignored."""
    doc = _parse_status(markdown)
    bad = []
    for key, status in got.items():
        if doc.get(key) != status:
            bad.append(f"{key[0]} FMT {key[1]}: report {status}, doc {doc.get(key)}")
    return bad


def _render(seed, data):
    holes, total, hit = [], 0, 0
    rows = []
    for name, fmts, desc in BINS:
        cells = []
        for fmt in FMTS:
            if fmt not in fmts:
                cells.append("n/a")
                continue
            n = data[fmt][0].get(name, 0)
            total += 1
            hit += n > 0
            if n == 0:
                holes.append(f"{name} (FMT {fmt})")
            cells.append(str(n) if n else "**0**")
        rows.append(f"| `{name}` | {desc} | " + " | ".join(cells) + " |")
    known = {b for b, _, _ in BINS}
    extra = sorted({b for fmt in FMTS for b in data[fmt][0]} - known)
    out = ["# Phase-3 functional coverage (mx_dot8, mx_pe, mx_tile_axi)", "",
           "Protocol bins are the `[P3COV]` lines of the bound probe and the UVM environment. "
           "`dot8.*` and `acc.*` are classified offline by `tools/coverage_report_tile.py` with "
           "`model/mx8ref.py` and `model/tileref.py`, over the jobs the scoreboard logged as "
           "`[SB] checked <file> <index>`.", "",
           f"Tests: `uvm/tile/tests.list` ({len(tests())} names), seed {seed}, one column per FMT.", "",
           f"**{hit}/{total} applicable bins hit.**", ""]
    for fmt in FMTS:
        if data[fmt][1]:
            out.append(f"FMT {fmt}: missing logs for {', '.join(data[fmt][1])}.")
        if data[fmt][2]:
            out.append(f"FMT {fmt}: failed logs for {', '.join(data[fmt][2])}.")
    out += ["", "| bin | meaning | FMT 0 | FMT 1 | FMT 2 |", "|---|---|---:|---:|---:|", *rows, ""]
    if holes:
        out += ["Holes: " + ", ".join(holes) + ".", ""]
    if extra:
        out += ["Bins seen but not in the plan: " + ", ".join(f"`{b}`" for b in extra) + ".", ""]
    return "\n".join(out), holes, hit, total


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default=None, help="write the markdown here; default is stdout only")
    ap.add_argument("--log-dir", default=str(ROOT / "build/uvm"))
    ap.add_argument("--check", default=None, help="compare hit/unhit/n/a against this markdown")
    a = ap.parse_args(argv)
    try:
        data = {fmt: collect(fmt, a.seed, a.log_dir) for fmt in FMTS}
    except ModelMismatch as exc:
        print(f"MODEL DISAGREES: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    body, holes, hit, total = _render(a.seed, data)
    missing = [f"FMT {fmt}: {', '.join(m)}" for fmt in FMTS for m in (data[fmt][1],) if m]
    failed = [f"FMT {fmt}: {', '.join(m)}" for fmt in FMTS for m in (data[fmt][2],) if m]
    mism = []
    if a.check:
        mism = status_mismatches(bin_status({fmt: data[fmt][0] for fmt in FMTS}),
                                  pathlib.Path(a.check).read_text())
    print(f"{hit}/{total} bins hit; holes: {', '.join(holes) if holes else 'none'}")
    if missing:
        print("missing logs: " + "; ".join(missing))
    if failed:
        print("failed logs: " + "; ".join(failed))
    if mism:
        print("status mismatch: " + "; ".join(mism))
    if a.out:
        from tools.provenance import header
        pathlib.Path(a.out).write_text(header(" ".join(sys.argv)) + "\n" + body)
    bad = bool(holes or missing or failed or mism)
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
