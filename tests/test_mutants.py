"""Seeded-bug hygiene (independent review I1, M5): every mutant patch applies to the current RTL without fuzz,
declares which ARCH it targets, ARCH=0 has its own mutants, and docs/results/mutation.md was produced at a commit
whose mx_dot RTL and patches equal HEAD's."""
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


def test_mutation_results_match_head():
    """mutation.md names the commit it was produced at; mx_dot RTL and patches must be unchanged since then."""
    text = (ROOT / "docs/results/mutation.md").read_text()
    m = re.search(r"Produced at commit `([0-9a-f]{7,40})`", text)
    assert m, "mutation.md must say 'Produced at commit `<sha>`'"
    paths = ["rtl/mx_dot.sv", "rtl/mx_dot_props.sv", "mutants/", "tools/mutation.sh"]
    r = git("diff", "--quiet", m.group(1), "HEAD", "--", *paths, check=False)
    assert r.returncode == 0, f"mutation.md is stale: {paths} changed since {m.group(1)}"
    for arch in ("0", "1"):
        assert re.search(rf"## Result: (\d+)/\1 caught \(ARCH={arch}\)", text), f"no full result for ARCH={arch}"
    for p in PATCHES:
        assert f"| {p.stem} |" in text, f"{p.stem} missing from mutation.md"
