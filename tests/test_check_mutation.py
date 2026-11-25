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
