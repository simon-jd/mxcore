"""Phase-3 coverage: offline data bins, log verdicts, and the single-sourced UVM runners.

The pre-fix check (refactor review C1) is `tools/coverage_report_tile.py` on the tile logs from before this
change: it exits 1 with 155/161, holes dot8.tie_normal_up, dot8.max_abs_S_pos and dot8.max_abs_S_neg for
FMT 1 and FMT 2. That run is recorded under build/orch/H1-WP06/c1-before.md. Those logs score the bound
probe, so this file does not replay them. It pins the offline classifier and the report rules the fix has
to meet.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_neg_zero_bin_is_underflow_not_all_products():
    text = (ROOT / "tools/coverage_report_tile.py").read_text()
    line = next(ln for ln in text.splitlines() if '"dot8.neg_zero"' in ln)
    assert "all products" not in line
    assert "underflow" in line.lower()


def test_new_protocol_bins_are_required():
    text = (ROOT / "tools/coverage_report_tile.py").read_text()
    assert "tile.kb_gt_64" in text
    assert "reset.soft_during_c" in text


def test_tracked_doc_is_not_the_default_output():
    text = (ROOT / "tools/coverage_report_tile.py").read_text()
    assert 'docs/results/coverage_p3.md"' not in text.split("add_argument(\"--out\"", 1)[1].split("add_argument", 1)[0]


def test_missing_logs_fail_without_writing_the_tracked_doc(tmp_path, monkeypatch):
    doc = ROOT / "docs/results/coverage_p3.md"
    before = doc.read_bytes()
    import tools.coverage_report_tile as rep
    monkeypatch.setattr(sys, "argv", ["coverage_report_tile.py", "--log-dir", str(tmp_path), "--seed", "1"])
    with pytest.raises(SystemExit) as ei:
        rep.main()
    assert ei.value.code == 1
    assert doc.read_bytes() == before
    assert not (tmp_path / "out.md").exists()


def test_failing_log_hits_are_ignored(tmp_path):
    import tools.coverage_report_tile as rep
    for fmt in (0, 1, 2):
        d = tmp_path / f"tile_f{fmt}"
        d.mkdir()
        for t in rep.tests():
            body = "UVM_ERROR :    0\nUVM_FATAL :    0\nMXTILE TEST PASSED\n"
            if t == "tile_reset_test":
                body = "[P3COV] tile.kb_1 9\nUVM_ERROR :    3\nUVM_FATAL :    0\nMXTILE TEST FAILED\n"
            (d / f"{t}_s1.log").write_text(body)
    hits, missing, failed = rep.collect(0, 1, tmp_path)
    assert missing == []
    assert failed == ["tile_reset_test"]
    assert hits.get("tile.kb_1", 0) == 0


def test_check_ignores_counts_and_compares_hit_status(tmp_path):
    import tools.coverage_report_tile as rep
    got = {("tile.kb_1", 0): "hit", ("tile.kb_1", 1): "unhit", ("dot8.normal", 0): "n/a"}
    same = "| `tile.kb_1` | x | 3 | **0** | 1 |\n| `dot8.normal` | x | n/a | 4 | 5 |\n"
    diff = "| `tile.kb_1` | x | **0** | 1 | 1 |\n| `dot8.normal` | x | n/a | 4 | 5 |\n"
    assert rep.status_mismatches(got, same) == []
    assert rep.status_mismatches(got, diff)


def test_all_minus_zero_products_are_pos_zero():
    """Contract rule 5: S == 0 is +0. -0 is a negative sum that underflows."""
    from tools.coverage_report_tile import classify_block
    bins = classify_block(1, [0x80] * 32, 127, [0x80] * 32, 127)
    assert "dot8.neg_zero" not in bins
    assert "dot8.pos_zero" in bins


def test_directed_and_corner_cover_the_data_bins():
    """Every dot8/acc bin is hit by the jobs the scoreboard checks, with no RTL probe."""
    from collections import Counter

    from model.vecio import read_tvec
    from tools.coverage_report_tile import BINS, classify_job

    hits = {0: Counter(), 1: Counter(), 2: Counter()}
    for fmt in (0, 1, 2):
        for kind in ("directed", "corner", "random_s1"):
            for job in read_tvec(ROOT / f"vectors/p3/tile_f{fmt}_{kind}.tvec"):
                hits[fmt].update(classify_job(fmt, job))
    missing = []
    for name, fmts, _ in BINS:
        if not (name.startswith("dot8.") or name.startswith("acc.")):
            continue
        for fmt in fmts:
            if hits[fmt][name] == 0:
                missing.append(f"{name} FMT {fmt}")
    assert missing == []


def test_tile_ref_matches_directed_and_corner_jobs():
    from model.tileref import tile_ref
    from model.vecio import read_tvec
    for fmt in (0, 1, 2):
        for kind in ("directed", "corner"):
            for n, job in enumerate(read_tvec(ROOT / f"vectors/p3/tile_f{fmt}_{kind}.tvec")):
                got = tile_ref(fmt, job.a, job.b)
                assert list(job.c) == got, f"FMT {fmt} {kind} job {n} ({job.kind})"


def test_random_tvec_has_kb_above_64():
    from model.vecio import read_tvec
    jobs = read_tvec(ROOT / "vectors/p3/tile_f0_random_s1.tvec")
    assert any(j.kb > 64 for j in jobs)


def test_dead_git_helper_is_gone():
    assert "def git(" not in (ROOT / "tools/coverage_report.py").read_text()


def test_test_lists_are_single_sourced():
    phase2 = ["directed_test", "random_test", "backpressure_test", "reset_inflight_test"]
    phase3 = ["csr_hw_reset_test", "csr_access_test", "tile_directed_test", "tile_random_test",
              "tile_backpressure_test", "tile_reset_test", "tile_err_test", "tile_corner_test"]
    assert (ROOT / "uvm/tests.list").read_text().split() == phase2
    assert (ROOT / "uvm/tile/tests.list").read_text().split() == phase3
    mk = (ROOT / "Makefile").read_text()
    assert "uvm/tests.list" in mk and "uvm/tile/tests.list" in mk
    assert "csr_hw_reset_test csr_access_test" not in mk
    assert "coverage-p3:" in mk


def test_runners_only_declare_sources():
    for name in ("run-uvm.sh", "run-uvm-tile.sh"):
        text = (ROOT / "scripts" / name).read_text()
        assert "uvm-lib.sh" in text
        assert "verilator --binary" not in text
    assert " rtl/mx_dot_props.sv" in (ROOT / "scripts/run-uvm.sh").read_text()
    lib = (ROOT / "scripts/uvm-lib.sh").read_text()
    assert "+UVM_TIMEOUT" in lib
    assert "+verilator+rand+reset+2" in lib
    assert "PROPS" in lib


def test_probes_are_in_make_lint():
    text = (ROOT / "lint/lint.sh").read_text()
    assert "uvm/tile/p3cov_pkg.sv" in text
    assert "uvm/tile/p3cov_bind.sv" in text


@pytest.mark.parametrize("fmt", (1, 2))
def test_corner_file_hits_tie_and_max_abs(fmt):
    from model.vecio import read_tvec
    from tools.coverage_report_tile import classify_job
    seen = set()
    for job in read_tvec(ROOT / f"vectors/p3/tile_f{fmt}_corner.tvec"):
        seen.update(classify_job(fmt, job))
    for name in ("dot8.tie_normal_up", "dot8.tie_normal_down", "dot8.max_abs_S_pos", "dot8.max_abs_S_neg",
                 "dot8.neg_zero", "dot8.guard_and_sticky", "dot8.sticky_only"):
        assert name in seen, name
