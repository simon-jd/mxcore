"""The headline numbers in README.md and STATUS.md are the numbers of their sources.

- Phase-3 PPA: the JSON records in docs/results/ppa_p3/ (the records docs/results/ppa_p3.md is rendered from) and
  the timing table of contracts/mx_tile.md section 7 (model/timing.py).
- Phase-2 PPA: the period sweep and the 1100 ps comparison table of docs/results/ppa.md.
- Verification counts: the tables of docs/results/, the vector files and the test lists.

A number edited in README.md or STATUS.md without its source, or a source changed without README.md, fails here.
"""
import re
from pathlib import Path

import pytest

from model.timing import timing
from tools.ppa_report import is_result, load_records

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text()
STATUS = (ROOT / "STATUS.md").read_text()
RESULTS = ROOT / "docs/results"
MINUS = "−"  # README writes negative numbers with U+2212

P3_COLUMNS = [("mx_dot8", 1), ("mx_dot8", 2), ("mx_tile_axi", 0), ("mx_tile_axi", 1), ("mx_tile_axi", 2)]


def table(text: str, header: str) -> dict:
    """Rows of the first Markdown table whose header line starts with `header`: {label: [cells]}."""
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith(header))
    rows = {}
    for ln in lines[start + 2:]:
        if not ln.startswith("|"):
            break
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        rows[cells[0]] = cells[1:]
    return rows


def signed(value: float, digits: int) -> str:
    return f"+{value:.{digits}f}" if value >= 0 else f"{MINUS}{-value:.{digits}f}"


def p3_column(design: str, param: int) -> dict:
    """What the README phase-3 column for (design, param) must say, from the result records."""
    recs = [r for r in load_records() if is_result(r) and r["design"] == design and int(r["param"]) == param]
    assert recs, f"no result record for {design} {param}"
    by_period = {float(r["period_ps"]): r for r in recs}
    met = sorted(p for p, r in by_period.items() if r["met"])
    for p, r in by_period.items():
        assert r["met"] == (float(r["wns_ps"]) >= 0), r["_file"]
    if met:
        period = met[0]
        below = by_period.get(period - 50)
        assert below is not None and not below["met"], (
            f"{design} {param}: a fastest-met claim needs the failing run 50 ps below {period:.0f} ps")
        fastest = f"{period:.0f} ps (fails {period - 50:.0f})"
    else:
        assert len(by_period) == 1, f"{design} {param}: no met run, and more than one period"
        period = next(iter(by_period))
        fastest = f"misses {period:.0f} by {-float(by_period[period]['wns_ps']):.2f} ps"
    rec = by_period[period]
    t = timing(design, param)
    macs = t["blocks_per_cycle"] * 32
    assert float(rec["area_per_mac_um2"]) == pytest.approx(float(rec["final_area_um2"]) / macs)
    return {
        "period": period,
        "fastest": fastest,
        "slack": f"{signed(float(rec['wns_ps']), 2)} ps",
        "area": f"{float(rec['final_area_um2']):.2f} µm²",
        "mac": f"{float(rec['final_area_um2']) / macs:.3f} µm²",
        "power": f"{float(rec['power_w']) * 1000:.3f} mW",
        "lat": f"{t['latency']} / {t['blocks_per_cycle']:g}",
    }


def test_readme_phase3_ppa_table_is_the_records():
    rows = table(README, "| | `mx_dot8` E4M3 |")
    want = [p3_column(d, p) for d, p in P3_COLUMNS]
    keys = {
        "fastest period met (50 ps sweep)": "fastest",
        "worst setup slack at that period": "slack",
        "cell area": "area",
        "area per MAC": "mac",
        "power (OpenROAD, default activity)": "power",
        "latency / block dots per cycle": "lat",
    }
    assert set(keys) <= set(rows), sorted(rows)
    for label, key in keys.items():
        assert rows[label] == [w[key] for w in want], label
    tile_periods = {w["period"] for (d, _), w in zip(P3_COLUMNS, want) if d == "mx_tile_axi"}
    assert len(tile_periods) == 1
    assert f"The tile columns are all at {tile_periods.pop():.0f} ps." in README


def test_readme_phase2_table_is_ppa_md():
    readme = table(README.split("## Phase 3 numbers", 1)[0], "| | ARCH=1 | ARCH=0 |")
    ppa = (RESULTS / "ppa.md").read_text()
    comp = table(ppa.split("### Comparison at 1100 ps", 1)[1], "| | ARCH=1 | ARCH=0 |")
    sweep = table(ppa.split("### Period sweep", 1)[1], "| period |")

    lat = [timing("mx_dot", a) for a in (1, 0)]
    assert readme["latency / cycles per block"] == [
        f"{t['latency']} / {1 / t['blocks_per_cycle']:g}" for t in lat]
    assert comp["latency (cycles)"] == [str(t["latency"]) for t in lat] + [""]
    assert comp["cycles per block"] == [f"{1 / t['blocks_per_cycle']:g}" for t in lat] + [""]

    routed = [float(x) for x in comp["cell area after routing (µm², incl. buffers/clock tree)"][:2]]
    assert readme["ASAP7 post-route area at 1100 ps"] == [f"{a} µm²" for a in comp[
        "cell area after routing (µm², incl. buffers/clock tree)"][:2]]
    assert readme["worst setup slack at 1100 ps"] == [f"{s} ps" for s in comp["worst setup slack (ps)"][:2]]
    assert readme["power (OpenROAD, default activity)"] == [
        f"{p} mW" for p in comp["total power, ORFS default activity (mW)"][:2]]

    # throughput per area = 1 / (cycles per block * 1100 ps) / routed area
    for cell, t, area in zip(readme["throughput per area"], lat, routed):
        m = re.fullmatch(r"(?:\*\*)?([0-9.]+)·10⁵ blocks/s/µm²(?:\*\*)?", cell)
        assert m, cell
        assert float(m.group(1)) == pytest.approx(t["blocks_per_cycle"] / 1100e-12 / area / 1e5, abs=0.006)
    assert [c.strip("*") for c in comp["**blocks/s per µm²**"][:2]] == [
        c.strip("*").replace(" blocks/s/µm²", "") for c in readme["throughput per area"]]

    # fastest period met, from the sweep: met where the WNS cell says "meets"
    periods = {int(re.match(r"(\d+) ps", k).group(1)): v for k, v in sweep.items()}
    for col, cell in enumerate(readme["fastest period met (50 ps sweep)"]):
        met = sorted(p for p, v in periods.items() if "meets" in v[col])
        fails = sorted(p for p, v in periods.items() if "fails" in v[col])
        best = met[0]
        assert cell.startswith(f"{best} ps"), cell
        if best - 50 in fails:
            assert cell == f"{best} ps (fails {best - 50})", cell
        else:
            assert best == min(periods), "a period below the fastest met was run and not reported"
            assert cell == f"{best} ps (lowest period run)", "an unbracketed fastest period must say so"


def count_data_lines(path: Path) -> int:
    return sum(1 for ln in path.read_text().splitlines() if ln.strip() and not ln.lstrip().startswith("#"))


def mutation_section(title: str) -> list:
    """Rows (mutant, result) of the mutation.md table under the heading `title`, baseline left out."""
    text = (RESULTS / "mutation.md").read_text()
    body = text.split(title + "\n", 1)[1]
    rows = []
    for ln in body.splitlines()[1:]:
        if ln.startswith("#"):
            break
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if ln.startswith("| ") and cells[0] not in ("mutant", "baseline") and not set(cells[0]) <= set("-: "):
            rows.append(cells)
    return rows


@pytest.mark.parametrize("title, caught, total, result_col", [
    ("## Result: 8/8 caught (ARCH=1)", 8, 8, 1),
    ("## Result: 10/10 caught (ARCH=0)", 10, 10, 1),
    ("### FMT=0: 12/12 caught", 12, 12, 2),
    ("### FMT=1: 14/14 caught", 14, 14, 2),
    ("### FMT=2: 16/16 caught", 16, 16, 2),
])
def test_mutation_headings_count_their_rows(title, caught, total, result_col):
    rows = mutation_section(title)
    assert len(rows) == total, [r[0] for r in rows]
    assert sum(1 for r in rows if r[result_col] == "caught") == caught


def test_readme_and_status_verification_counts():
    assert count_data_lines(ROOT / "vectors/directed.vec") == 1276
    assert count_data_lines(ROOT / "vectors/random_s1.vec") == 100000
    assert "1276 directed and 100000 random" in README

    uvm = [t for t in (ROOT / "uvm/tests.list").read_text().split() if t]
    tile = [t for t in (ROOT / "uvm/tile/tests.list").read_text().split() if t]
    assert len(uvm) == 4 and "4/4 tests pass with 0 UVM_ERROR" in README
    assert len(tile) == 8 and f"the {len(tile)} tile tests pass for FMT 0, 1 and 2 ({3 * len(tile)} runs" in README
    cocotb_dot = (ROOT / "tests/cocotb/test_mx_dot.py").read_text().count("@cocotb.test")
    assert cocotb_dot == 4 and "**cocotb:** 4/4 tests pass." in README

    cov = (RESULTS / "coverage.md").read_text()
    assert "Required bins hit: 25/25." in cov and "Required bins hit: 24/24." in cov
    assert "25/25 for ARCH=1, and 24/24 for ARCH=0" in README
    cov3 = re.search(r"\*\*(\d+)/(\d+) applicable bins hit\.\*\*", (RESULTS / "coverage_p3.md").read_text())
    assert cov3 and cov3.group(1) == cov3.group(2)
    assert f"**{cov3.group(1)}/{cov3.group(2)}** applicable phase-3 coverage bins are hit" in README
    assert f"{cov3.group(1)}/{cov3.group(2)} applicable phase-3 bins" in STATUS

    formal3 = (RESULTS / "formal_p3.md").read_text()
    tasks = re.findall(r"^\| (\w+) \| \w+\.sby \| .*\| PASS", formal3, re.M)
    assert len(tasks) == len(set(tasks)) == 13, tasks
    assert "all 13 phase-3 SymbiYosys tasks pass" in README and "13/13 phase-3 tasks pass" in STATUS

    assert "8/8 caught for ARCH=1 and 10/10 for ARCH=0" in README
    assert "12/12 caught for FMT 0, 14/14 for FMT 1 and 16/16 for FMT 2" in README
    assert "phase 2 8/8 (ARCH=1) and 10/10 (ARCH=0)" in STATUS
    assert "phase 3 12/12, 14/14, 16/16" in STATUS


def test_status_ppa_line_is_the_records():
    cols = {(d, p): p3_column(d, p) for d, p in P3_COLUMNS}
    for p in (1, 2):
        assert cols[("mx_dot8", p)]["fastest"] == "1050 ps (fails 1000)"
    assert "mx_dot8 E4M3 and E5M2 meet 1050 ps and fail 1000 ps" in STATUS
    assert cols[("mx_tile_axi", 0)]["fastest"] == "1950 ps (fails 1900)"
    assert "mx_tile_axi FMT 0 meets 1950 ps and\n  fails 1900 ps" in STATUS
    f1 = cols[("mx_tile_axi", 1)]["fastest"].split(" by ")[1].replace(" ps", "")
    f2 = cols[("mx_tile_axi", 2)]["fastest"].split(" by ")[1].replace(" ps", "")
    assert f"FMT 1 and 2 miss 1950 ps by {f1} and {f2} ps" in STATUS
