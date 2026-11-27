"""tools/check_mutation.py (independent review I3): a fresh mutation summary must match docs/results/mutation.md
row for row, so regress.sh --mutation can tell whether the recorded results still hold."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = """commit 0123456789ab, ARCH=1, noprops=0
| mutant | result | cocotb failures | UVM failures | formal failures |
|---|---|---|---|---|
| baseline | clean (expected) | none | none | none |
| m1_tie_away | caught | test_directed | directed_test | none |
"""


def run(tmp_path, summary, md):
    (tmp_path / "s.md").write_text(summary)
    (tmp_path / "m.md").write_text(md)
    return subprocess.run([sys.executable, str(ROOT / "tools/check_mutation.py"), str(tmp_path / "s.md"),
                           str(tmp_path / "m.md")], capture_output=True, text=True)


def test_match(tmp_path):
    md = "# x\n\n## Result: 1/1 caught (ARCH=1)\n\n" + "\n".join(SUMMARY.splitlines()[1:]) + "\n"
    r = run(tmp_path, SUMMARY, md)
    assert r.returncode == 0, r.stdout + r.stderr


def test_mismatch_row(tmp_path):
    md = "## Result: 1/1 caught (ARCH=1)\n\n" + SUMMARY.replace("test_directed", "test_other")
    r = run(tmp_path, SUMMARY, md)
    assert r.returncode == 1
    assert "m1_tie_away" in r.stdout


def test_missing_row(tmp_path):
    md = "## Result: 1/1 caught (ARCH=1)\n\n" + SUMMARY.replace("| m1_tie_away", "| m9_other")
    assert run(tmp_path, SUMMARY, md).returncode == 1


def test_compares_only_own_arch_section(tmp_path):
    """mutation.md records ARCH=1 and ARCH=0 tables with the same mutant names; each summary is checked against
    the section for its own ARCH and noprops setting."""
    rows = "\n".join(SUMMARY.splitlines()[1:]) + "\n"
    other = rows.replace("test_directed", "test_elsewhere")
    md = f"## Result: 1/1 caught (ARCH=1)\n\n{rows}\n## Result: 1/1 caught (ARCH=0)\n\n{other}"
    assert run(tmp_path, SUMMARY, md).returncode == 0
    assert run(tmp_path, SUMMARY.replace("ARCH=1", "ARCH=0"), md).returncode == 1
    md2 = f"## Result: 1/1 caught (ARCH=0)\n\n{rows}\n## Result: 1/1 caught (ARCH=1)\n\n{other}"
    assert run(tmp_path, SUMMARY, md2).returncode == 1
    md3 = md + "\n## Black-box check (ARCH=1, noprops)\n\n" + other
    assert run(tmp_path, SUMMARY, md3).returncode == 0
    assert run(tmp_path, SUMMARY.replace("noprops=0", "noprops=1"), md3).returncode == 1  # rows differ there
    assert run(tmp_path, SUMMARY.replace("noprops=0", "noprops=1").replace("test_directed", "test_elsewhere"),
               md3).returncode == 0


def test_baseline_must_be_clean(tmp_path):
    bad = SUMMARY.replace("clean (expected)", "BASELINE FAILS")
    assert run(tmp_path, bad, bad).returncode == 1


def test_invalid_rejected(tmp_path):
    bad = SUMMARY.replace("| caught |", "| invalid |")
    assert run(tmp_path, bad, bad).returncode == 1


def test_regress_has_mutation_mode():
    text = (ROOT / "scripts/regress.sh").read_text()
    assert "--mutation" in text and "check_mutation.py" in text
    assert "regress" in (ROOT / "Makefile").read_text()


def test_recorded_row_missing_from_fresh_run(tmp_path):
    """I17: a mutant that is in the recorded section but absent from the fresh summary is a mismatch."""
    rows = "\n".join(SUMMARY.splitlines()[1:]) + "\n"
    extra = "| m9_extra | caught | test_directed | none | none |\n"
    md = "## Result: 2/2 caught (ARCH=1)\n\n" + rows + extra
    r = run(tmp_path, SUMMARY, md)
    assert r.returncode == 1, r.stdout
    assert "m9_extra" in r.stdout


def test_classify_failed_rejected(tmp_path):
    """A CLASSIFY-FAILED row is not a result, even when the recorded table copies it."""
    bad = SUMMARY.replace("| caught |", "| CLASSIFY-FAILED |")
    md = "## Result: 1/1 caught (ARCH=1)\n\n" + "\n".join(bad.splitlines()[1:]) + "\n"
    r = run(tmp_path, bad, md)
    assert r.returncode == 1, r.stdout
    assert "CLASSIFY-FAILED" in r.stdout


P3_SUMMARY = """commit 0123456789ab, FMT=1
| mutant | result | cocotb failures | UVM failures | formal failures |
|---|---|---|---|---|
| baseline | clean (expected) | none | none | none |
| p3_add_ftz | caught | fp32_add:test_directed | tile_directed_test | n/a |
"""

def _p3_md(fmt1_body, fmt0_body="| baseline | 0 | clean (expected) | none | none | none |\n"
           "| p3_other | 0 | missed | none | none | none |\n"):
    return (
        "# Phase 3\n\n"
        "### FMT=0: 1/1 caught\n\n"
        "| mutant | FMT | result | cocotb failures | UVM failures | formal failures |\n"
        "|---|---|---|---|---|---|\n"
        f"{fmt0_body}\n"
        "### FMT=1: 1/1 caught\n\n"
        "| mutant | FMT | result | cocotb failures | UVM failures | formal failures |\n"
        "|---|---|---|---|---|---|\n"
        f"{fmt1_body}"
    )


def test_phase3_summary_matches_its_fmt_section(tmp_path):
    """M10: a FMT= heading and the extra FMT column in the recorded table."""
    body = (
        "| baseline | 1 | clean (expected) | none | none | none |\n"
        "| p3_add_ftz | 1 | caught | fp32_add:test_directed | tile_directed_test | n/a |\n"
    )
    r = run(tmp_path, P3_SUMMARY, _p3_md(body))
    assert r.returncode == 0, r.stdout + r.stderr


def test_phase3_wrong_fmt_column(tmp_path):
    body = (
        "| baseline | 2 | clean (expected) | none | none | none |\n"
        "| p3_add_ftz | 2 | caught | fp32_add:test_directed | tile_directed_test | n/a |\n"
    )
    assert run(tmp_path, P3_SUMMARY, _p3_md(body)).returncode == 1


def test_phase3_recorded_mutant_missing_from_fresh_run(tmp_path):
    body = (
        "| baseline | 1 | clean (expected) | none | none | none |\n"
        "| p3_add_ftz | 1 | caught | fp32_add:test_directed | tile_directed_test | n/a |\n"
        "| p3_dropped | 1 | caught | axi_f1:test_long_kb | none | none |\n"
    )
    r = run(tmp_path, P3_SUMMARY, _p3_md(body))
    assert r.returncode == 1, r.stdout
    assert "p3_dropped" in r.stdout


def test_phase3_does_not_read_another_fmt(tmp_path):
    """FMT=0's different rows must not be compared with a FMT=1 summary."""
    body = (
        "| baseline | 1 | clean (expected) | none | none | none |\n"
        "| p3_add_ftz | 1 | caught | fp32_add:test_directed | tile_directed_test | n/a |\n"
    )
    assert run(tmp_path, P3_SUMMARY, _p3_md(body)).returncode == 0
    swapped = P3_SUMMARY.replace("FMT=1", "FMT=0")
    assert run(tmp_path, swapped, _p3_md(body)).returncode == 1
