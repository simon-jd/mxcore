"""Seeded-bug hygiene (independent review I1, M5): every mutant patch applies to the current RTL without fuzz,
declares which ARCH it targets, and ARCH=0 has its own mutants. Whether mutation.md still matches HEAD is
tests/test_results_fresh.py, not this file."""
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PATCHES = sorted((ROOT / "mutants").glob("m*.patch"))
ARCH_TAG = re.compile(r"^Mutant (\S+) \[ARCH (0|1|0,1)\]: .+")


def git(*args, check=True):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=check)


def patch_arch(p: Path) -> str:
    m = ARCH_TAG.match(p.read_text().splitlines()[0])
    assert m, f"{p.name}: first line must be 'Mutant <name> [ARCH 0|1|0,1]: <description>'"
    assert m.group(1) == p.stem
    return m.group(2)


def test_there_are_patches():
    assert len(PATCHES) >= 8


@pytest.mark.parametrize("p", PATCHES, ids=lambda p: p.stem)
def test_patch_applies_without_fuzz(p):
    r = git("apply", "--check", str(p), check=False)
    assert r.returncode == 0, r.stderr


@pytest.mark.parametrize("p", PATCHES, ids=lambda p: p.stem)
def test_patch_declares_arch(p):
    patch_arch(p)


def test_arch0_has_own_mutants():
    a0_only = [p.stem for p in PATCHES if patch_arch(p) == "0"]
    assert len(a0_only) >= 3, a0_only


def test_gen_mutants_reproduces_patches(tmp_path):
    """tools/gen_mutants.sh regenerates exactly the committed patches (they cannot drift from the RTL)."""
    out = tmp_path / "mutants"
    subprocess.run(["bash", str(ROOT / "tools/gen_mutants.sh"), str(out)], check=True, capture_output=True)
    gen = sorted(out.glob("m*.patch"))
    assert [p.name for p in gen] == [p.name for p in PATCHES]
    for g, p in zip(gen, PATCHES):
        assert g.read_text() == p.read_text(), p.name


def test_mutation_doc_lists_every_patch():
    """The phase-2 table still names every patch. Staleness of the recorded commit lives in test_results_fresh."""
    text = (ROOT / "docs/results/mutation.md").read_text()
    for arch in ("0", "1"):
        assert re.search(rf"## Result: (\d+)/\1 caught \(ARCH={arch}\)", text), f"no full result for ARCH={arch}"
    for p in PATCHES:
        assert f"| {p.stem} |" in text, f"{p.stem} missing from mutation.md"


# ---- phase 3 (mutants/p3_*.patch: mx_dot8, fp32_add, mx_pe, mx_tile, mx_csr, mx_tile_axi) ----
P3_PATCHES = sorted((ROOT / "mutants").glob("p3_*.patch"))
FMT_TAG = re.compile(r"^Mutant (\S+) \[FMT ([0-2](?:,[0-2])*)\]: .+")


def p3_fmts(p: Path) -> list:
    m = FMT_TAG.match(p.read_text().splitlines()[0])
    assert m, f"{p.name}: first line must be 'Mutant <name> [FMT <list>]: <description>'"
    assert m.group(1) == p.stem
    return m.group(2).split(",")


def test_p3_there_are_patches():
    assert len(P3_PATCHES) >= 10


NEW_MUTANT_DESCRIPTIONS = (
    "SOFT_RESET leaves ERR",
    "OUT_PENDING = serializer busy",
    "KB loses KMINUS1[9:6]",
    "TVALID not gated in reset",
)


def test_step7_mutants_declare_their_bugs():
    """The four checks added for reset, STATUS and KB each have a mutant, on every FMT."""
    headers = [p.read_text().splitlines()[0] for p in P3_PATCHES]
    for desc in NEW_MUTANT_DESCRIPTIONS:
        hits = [h for h in headers if desc in h and "[FMT 0,1,2]" in h]
        assert len(hits) == 1, desc


@pytest.mark.parametrize("p", P3_PATCHES, ids=lambda p: p.stem)
def test_p3_patch_applies_and_declares_fmt(p):
    p3_fmts(p)
    r = git("apply", "--check", str(p), check=False)
    assert r.returncode == 0, r.stderr


def test_p3_every_fmt_has_mutants():
    for f in "012":
        assert sum(f in p3_fmts(p) for p in P3_PATCHES) >= 8, f


def test_gen_mutants_p3_reproduces_patches(tmp_path):
    out = tmp_path / "mutants"
    subprocess.run(["bash", str(ROOT / "tools/gen_mutants_p3.sh"), str(out)], check=True, capture_output=True)
    gen = sorted(out.glob("p3_*.patch"))
    assert [p.name for p in gen] == [p.name for p in P3_PATCHES]
    for g, p in zip(gen, P3_PATCHES):
        assert g.read_text() == p.read_text(), p.name


def _bash(script, **kwargs):
    return subprocess.run(["bash", "-c", script], cwd=ROOT, capture_output=True, text=True, **kwargs)


def test_generators_share_mut():
    """gen_mutants.sh and gen_mutants_p3.sh call mut() in tools/mut_lib.sh; they do not each define one."""
    lib = (ROOT / "tools/mut_lib.sh").read_text()
    assert re.search(r"^mut\(\)", lib, re.M)
    for name in ("tools/gen_mutants.sh", "tools/gen_mutants_p3.sh"):
        text = (ROOT / name).read_text()
        assert "tools/mut_lib.sh" in text, name
        assert not re.search(r"^mut\(\)", text, re.M), name


def test_runners_do_not_glob_every_patch_or_print_skips():
    for name in ("tools/mutation.sh", "tools/mutation_p3.sh", "tools/mut_lib.sh"):
        text = (ROOT / name).read_text()
        assert "mutants/*.patch)" not in text, name
        assert 'echo "skip' not in text and "echo skip" not in text, name
        assert "sed -i" not in text, name


def test_runners_read_test_lists_and_time_out_checkers():
    lib = (ROOT / "tools/mut_lib.sh").read_text()
    phase2 = (ROOT / "tools/mutation.sh").read_text()
    phase3 = (ROOT / "tools/mutation_p3.sh").read_text()
    assert "uvm/tests.list" in phase2
    assert "uvm/tile/tests.list" in phase3
    assert "directed_test random_test" not in phase2
    assert "csr_hw_reset_test csr_access_test" not in phase3
    assert re.search(r"\btimeout\b", lib)
    assert "status --porcelain" in lib
    assert "CLASSIFY-FAILED" in lib
    blob = phase2 + phase3 + lib
    assert "$ROOT/tools/mut_classify" not in blob
    assert "$S/tools/mut_classify" in blob
    assert "PROPS=0" in blob


def test_select_patches_ignores_the_worktree(tmp_path):
    """Tags and the patch set come from HEAD. An untracked patch, and a edited header, do not change the set."""
    untracked = ROOT / "mutants/mzz_untracked.patch"
    tracked = ROOT / "mutants/m4_nan_b_ignored.patch"
    original = tracked.read_text()
    untracked.write_text("Mutant mzz_untracked [ARCH 1]: not in HEAD\n")
    tracked.write_text(original.replace("[ARCH 1]", "[ARCH 0]", 1))
    script = r"""
set -euo pipefail
source tools/mut_lib.sh
mut_init
mut_select_patches 'mutants/m*.patch' ARCH 1
"""
    try:
        r = _bash(script)
    finally:
        tracked.write_text(original)
        untracked.unlink()
    assert r.returncode == 0, r.stderr
    names = r.stdout.splitlines()
    assert "mutants/m4_nan_b_ignored.patch" in names
    assert "mutants/m9_a0_short_block.patch" not in names
    assert "mutants/mzz_untracked.patch" not in names
    assert all("p3_" not in n for n in names)


def test_mutation_doc_names_classify_failed_for_the_classifier():
    """CLASSIFY-FAILED is a classifier crash. A checker with no usable log is invalid."""
    text = (ROOT / "docs/results/mutation.md").read_text()
    assert "checker that crashes" not in text
    assert "classifier that exits non-zero or prints nothing" in text


def test_extract_archives_head_not_the_worktree(tmp_path):
    """mut_extract is git archive of HEAD. A worktree edit, and .git, stay out of the scratch."""
    tracked = ROOT / "tools/mut_classify.py"
    original = tracked.read_text()
    marker = "\n# worktree-only marker\n"
    tracked.write_text(original + marker)
    script = r"""
set -euo pipefail
source tools/mut_lib.sh
mut_init
OUT=$1
mut_extract probe
test ! -e "$S/.git"
test -L "$S/.tools"
test -L "$S/.venv"
git -C "$ROOT" show "$HEAD_SHA:tools/mut_classify.py" > "$1/from_head.py"
cmp -s "$S/tools/mut_classify.py" "$1/from_head.py"
"""
    try:
        r = subprocess.run(
            ["bash", "-c", script, "bash", str(tmp_path)],
            cwd=ROOT, capture_output=True, text=True,
        )
    finally:
        tracked.write_text(original)
    assert r.returncode == 0, r.stderr
    scratch = (tmp_path / "probe" / "tools" / "mut_classify.py").read_text()
    assert marker not in scratch
    assert scratch == original


def test_archive_lines_match_head_list():
    script = r"""
set -euo pipefail
source tools/mut_lib.sh
mut_init
mut_archive_lines uvm/tests.list
"""
    r = _bash(script)
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == (ROOT / "uvm/tests.list").read_text().split()


def test_classify_crash_writes_a_row(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("import sys\nsys.stderr.write('boom\\n')\nsys.exit(3)\n")
    empty = tmp_path / "empty.py"
    empty.write_text("raise SystemExit(0)\n")
    summary = tmp_path / "summary.md"
    script = r"""
set -euo pipefail
source tools/mut_lib.sh
mut_classify_row "$1" "$2" python3 "$3"
mut_classify_row "$4" "$2" python3 "$5"
"""
    r = subprocess.run(["bash", "-c", script, "bash", "m_bad", str(summary), str(bad), "m_empty", str(empty)],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    text = summary.read_text().splitlines()
    assert text == [
        "| m_bad | CLASSIFY-FAILED | | | |",
        "| m_empty | CLASSIFY-FAILED | | | |",
    ]


def test_mut_timeout_kills_a_hung_checker(tmp_path):
    log = tmp_path / "hang.log"
    script = r"""
set -euo pipefail
source tools/mut_lib.sh
mut_timeout 1 "$1" sleep 30
"""
    r = subprocess.run(["bash", "-c", script, "bash", str(log)], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 124, r.stderr


def test_p3_mutation_doc_lists_every_mutant():
    """Every phase-3 mutant has a row for each FMT it targets. Staleness lives in test_results_fresh."""
    text = (ROOT / "docs/results/mutation.md").read_text()
    m = re.search(r"Phase-3 results produced at commit `([0-9a-f]{7,40})`", text)
    assert m, "mutation.md must say 'Phase-3 results produced at commit `<sha>`'"
    sec = text[m.start():]
    for f in "012":
        n = sum(f in p3_fmts(p) for p in P3_PATCHES)
        assert re.search(rf"### FMT={f}: (\d+)/{n} caught", sec), f"no FMT={f} result over {n} mutants"
        for p in P3_PATCHES:
            if f in p3_fmts(p):
                assert re.search(rf"\| {p.stem} \| {f} \| (caught|missed)", sec), f"{p.stem} FMT={f} missing"
