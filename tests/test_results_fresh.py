"""Every docs/results file is checked against tools/provenance.py, or explicitly delegated.

ppa_p3.md and ppa_p3/ belong to tests/test_ppa_p3.py. This module does not import that test, and it passes
whether or not those files exist. An empty input list (regress.md, a dated record) checks that the
recorded commit exists and does not run `git diff` with no paths.
"""
import re
from pathlib import Path

import pytest

from tools import provenance

ROOT = provenance.ROOT


def test_every_results_file_is_checked_or_delegated():
    checked = {e["doc"] for e in provenance.FRESHNESS}
    for rel in provenance.results_files():
        if provenance.is_delegated(rel):
            continue
        assert rel in checked, rel
    for entry in provenance.FRESHNESS:
        assert (ROOT / entry["doc"]).is_file(), entry["doc"]


def test_ppa_p3_is_delegated_whether_or_not_it_exists():
    docs = {e["doc"] for e in provenance.FRESHNESS}
    assert "docs/results/ppa_p3.md" not in docs
    assert provenance.is_delegated("docs/results/ppa_p3.md")
    assert provenance.is_delegated("docs/results/ppa_p3/arch.md")
    # The delegation must not depend on the PPA test: this file does not import it. pytest imports every test
    # module of a full run, so sys.modules says nothing; the source does.
    src = Path(__file__).read_text()
    assert not re.search(r"^\s*(from|import)\s+\S*test_ppa_p3", src, re.M)
    # The files may be absent or present. Either way they are not checked here.


@pytest.mark.parametrize("entry", provenance.FRESHNESS, ids=lambda e: e["case"])
def test_results_match_head(entry):
    text = (ROOT / entry["doc"]).read_text()
    sha = provenance.resolve_commit(text, entry["pattern"])
    if entry.get("require_clean"):
        assert "(dirty: false)" in text
    if entry.get("orfs"):
        assert provenance.orfs_matches(text), "ORFS digest in the doc differs from scripts/env.sh"
    assert provenance.unchanged(sha, entry["paths"]), f"{entry['doc']} ({entry['case']}) is stale since {sha}"


def test_phase2_paths_include_uvm_tests_list():
    """make uvm-all and make coverage read uvm/tests.list. The directory uvm/tests does not match that file."""
    for case in ("coverage", "mutation-phase2"):
        paths = next(e["paths"] for e in provenance.FRESHNESS if e["case"] == case)
        assert "uvm/tests.list" in paths, case


def test_mutation_paths_include_mut_lib():
    """Both runners source tools/mut_lib.sh. A later edit of that file must make mutation.md stale."""
    for case in ("mutation-phase2", "mutation-phase3"):
        paths = next(e["paths"] for e in provenance.FRESHNESS if e["case"] == case)
        assert "tools/mut_lib.sh" in paths, case
    # 53f1f05 is the runner-contract test, before mut_lib.sh existed. That path is not HEAD.
    assert provenance.unchanged("53f1f05", ["tools/mut_lib.sh"]) is False


def test_uvm_tests_directory_does_not_match_the_list_file():
    """31a56f6..93a717b adds uvm/tests.list and does not change uvm/tests/*.sv."""
    listed = provenance._git("diff", "--quiet", "31a56f6", "93a717b", "--", "uvm/tests.list")
    directory = provenance._git("diff", "--quiet", "31a56f6", "93a717b", "--", "uvm/tests")
    assert listed.returncode == 1
    assert directory.returncode == 0


def test_touching_an_input_fails_the_diff():
    """635c296 is older than the current mx_tile_axi.sv, so that one path is stale; HEAD against itself is not."""
    old = "635c296421b513c75a1bf580a00af78328c280a4"
    assert provenance.unchanged(old, []) is True
    assert provenance.unchanged(old, ["rtl/mx_tile_axi.sv"]) is False
    assert provenance.unchanged("HEAD", ["rtl/mx_tile_axi.sv"]) is True


def test_empty_path_list_does_not_diff_the_tree(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("git was called")
    monkeypatch.setattr(provenance.subprocess, "run", boom)
    assert provenance.unchanged("HEAD", []) is True


def test_dirty_includes_untracked(monkeypatch):
    calls = []

    def fake_run(cmd, **_kwargs):
        calls.append(list(cmd))

        class R:
            stdout = "?? untracked.txt\n"
            returncode = 0
            stderr = ""
        return R()

    monkeypatch.setattr(provenance.subprocess, "run", fake_run)
    assert provenance.dirty() is True
    assert calls and calls[0][-2:] == ["status", "--porcelain"]
