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
    # Phase-2 patches only (m*.patch); the phase-3 p3_*.patch files have their own staleness test below.
    paths = ["rtl/mx_dot.sv", "rtl/mx_dot_props.sv", ":(glob)mutants/m*.patch", "tools/mutation.sh"]
    r = git("diff", "--quiet", m.group(1), "HEAD", "--", *paths, check=False)
    assert r.returncode == 0, f"mutation.md is stale: {paths} changed since {m.group(1)}"
    for arch in ("0", "1"):
        assert re.search(rf"## Result: (\d+)/\1 caught \(ARCH={arch}\)", text), f"no full result for ARCH={arch}"
    for p in PATCHES:
        assert f"| {p.stem} |" in text, f"{p.stem} missing from mutation.md"


# ---- phase 3 (mutants/p3_*.patch: mx_dot8, fp32_add, mx_pe, mx_tile, mx_csr, mx_tile_axi) ----
P3_PATCHES = sorted((ROOT / "mutants").glob("p3_*.patch"))
FMT_TAG = re.compile(r"^Mutant (\S+) \[FMT ([0-2](?:,[0-2])*)\]: .+")
P3_PATHS = ["rtl/mx_dot8.sv", "rtl/fp32_add.sv", "rtl/mx_pe.sv", "rtl/mx_tile.sv", "rtl/mx_csr.sv",
            "rtl/mx_tile_axi.sv", "rtl/mx_dot8_props.sv", "rtl/mx_tile_axi_props.sv", "mutants/",
            "tools/mutation_p3.sh", "tools/mut_classify_p3.py", "uvm/tile/"]


def p3_fmts(p: Path) -> list:
    m = FMT_TAG.match(p.read_text().splitlines()[0])
    assert m, f"{p.name}: first line must be 'Mutant <name> [FMT <list>]: <description>'"
    assert m.group(1) == p.stem
    return m.group(2).split(",")


def test_p3_there_are_patches():
    assert len(P3_PATCHES) >= 10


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


def test_p3_mutation_results_match_head():
    """The phase-3 section names its commit; the phase-3 RTL, props and patches must be unchanged since then, and
    every mutant has a row and an explained result for each FMT it targets."""
    text = (ROOT / "docs/results/mutation.md").read_text()
    m = re.search(r"Phase-3 results produced at commit `([0-9a-f]{7,40})`", text)
    assert m, "mutation.md must say 'Phase-3 results produced at commit `<sha>`'"
    r = git("diff", "--quiet", m.group(1), "HEAD", "--", *P3_PATHS, check=False)
    assert r.returncode == 0, f"phase-3 mutation results are stale: {P3_PATHS} changed since {m.group(1)}"
    sec = text[m.start():]
    for f in "012":
        n = sum(f in p3_fmts(p) for p in P3_PATCHES)
        assert re.search(rf"### FMT={f}: (\d+)/{n} caught", sec), f"no FMT={f} result over {n} mutants"
        for p in P3_PATCHES:
            if f in p3_fmts(p):
                assert re.search(rf"\| {p.stem} \| {f} \| (caught|missed)", sec), f"{p.stem} FMT={f} missing"
