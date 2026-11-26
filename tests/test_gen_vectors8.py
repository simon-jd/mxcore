"""Tests for the phase-3 vector sets (model/gen_vectors8.py), their file formats (model/vecio.py) and the unchanged
MXFP4 vectors."""
import ast
import filecmp
import random
from pathlib import Path

import pytest

from model import gen_vectors, gen_vectors8 as g8, mxref, tileref, vecio
from model import mx8ref as m8

ROOT = Path(__file__).resolve().parents[1]
VEC = ROOT / "vectors"
P3 = VEC / vecio.P3_DIR   # the phase-3 files (contracts/mx_tile.md section 6)
NEW_VEC8 = ["e4m3_directed.vec", "e4m3_random_s1.vec", "e5m2_directed.vec", "e5m2_random_s1.vec"]
NEW_ADD = ["fp32_add_directed.vec", "fp32_add_random_s1.vec"]
NEW_TILE = [f"tile_f{f}_{k}.tvec" for f in (0, 1, 2) for k in ("directed", "random_s1", "corner")]


def test_mx4_vectors_unchanged(tmp_path):
    gen_vectors.main(["--out", str(tmp_path), "--seed", "1", "--random", "100000"])
    for n in ("directed.vec", "random_s1.vec"):
        assert filecmp.cmp(tmp_path / n, VEC / n, shallow=False), n


def test_sum_builder_exact():
    rng = random.Random(9)
    for fmt, bits in ((1, 40), (2, 64)):
        for _ in range(300):
            s = rng.randrange(-(1 << bits), 1 << bits)
            a, b = g8.block_for_sum8(fmt, s)
            assert len(a) == len(b) == 32
            assert sum(m8.int_form(fmt, x) * m8.int_form(fmt, y) for x, y in zip(a, b)) == s


@pytest.mark.parametrize("fmt", [1, 2])
def test_directed8_kinds_and_expected(fmt):
    rows = g8.directed8(fmt)
    kinds = {r.kind.split(":")[0] for r in rows}
    need = {"code_vs_one", "nan_elem", "nan_scale", "cancel_zero", "max_s", "tie_even_down", "tie_odd_up",
            "tie_sticky_up", "tie_below", "tie_carry", "sub_tie", "sub_to_normal", "ovf_ulp", "max_fp32",
            "boundary_scales", "neg_zero_underflow"}
    if fmt == 2:
        need |= {"inf_zero", "inf_opposite", "inf_same", "inf_beats_finite", "inf_nan_scale", "inf_nan_elem"}
    else:
        need |= {"e4m3_448"}
    assert need <= kinds, need - kinds
    for r in rows:
        assert r.expected == m8.mx_dot8_bits(fmt, list(r.a), r.sa, list(r.b), r.sb)
    exp = {r.expected for r in rows}
    assert {0, mxref.NAN_BITS, mxref.POS_INF, mxref.POS_INF | 1 << 31, 1 << 31} <= exp
    tie = {r.kind: r.expected for r in rows if r.kind.startswith("tie_")}
    assert tie["tie_odd_up:0"] == tie["tie_even_down:0"] + 2
    assert tie["tie_sticky_up:0"] == tie["tie_even_down:0"] + 1 == tie["tie_below:0"] + 1


def test_vec8_roundtrip(tmp_path):
    rows = g8.random8(1, 3, 50)
    vecio.write_vec8(tmp_path / "x.vec", rows)
    back = vecio.read_vec8(tmp_path / "x.vec")
    assert back == [(m8.pack8(list(r.a)), r.sa, m8.pack8(list(r.b)), r.sb, r.expected) for r in rows]
    assert back == [vecio.row_fields(1, r) for r in rows]


def test_add_and_tile_roundtrip(tmp_path):
    pairs = g8.random_add(3, 100)
    vecio.write_add(tmp_path / "a.vec", pairs)
    assert vecio.read_add(tmp_path / "a.vec") == pairs
    for fmt in (0, 1, 2):
        jobs = g8.random_tile(fmt, 3, 5)
        vecio.write_tvec(tmp_path / "t.tvec", fmt, jobs)
        assert vecio.read_tvec(tmp_path / "t.tvec") == jobs


@pytest.mark.parametrize("fmt", [0, 1])
def test_tvec_comments_anywhere(tmp_path, fmt):
    """Contract section 6: '#' starts a comment. Blank and comment-only lines may sit between the j, k and c lines of
    a job, as the SV reader (uvm/tile/mx_tile_pkg.sv) allows."""
    jobs = g8.random_tile(fmt, 3, 3)
    p = tmp_path / "t.tvec"
    vecio.write_tvec(p, fmt, jobs)
    lines = p.read_text().splitlines()
    spaced = []
    for n, line in enumerate(lines):
        spaced.append(line)
        spaced.append("" if n % 2 else "   # a comment line")
    p.write_text("\n".join(spaced) + "\n")
    assert vecio.read_tvec(p) == jobs


@pytest.mark.parametrize("fmt", [0, 1])
def test_tvec_field_widths(tmp_path, fmt):
    """read_tvec checks every field of every line against its width, not only the first element field."""
    p = tmp_path / "t.tvec"
    vecio.write_tvec(p, fmt, g8.random_tile(fmt, 3, 2))
    good = p.read_text().splitlines()
    k = [n for n, line in enumerate(good) if line.startswith("k ")]
    c = [n for n, line in enumerate(good) if line.startswith("c ")]
    bad_lines = [
        (k[-1], lambda f: f[:3] + [f[3][1:]] + f[4:]),          # an element field of the second slot one digit short
        (k[-1], lambda f: f[:16] + [f[16] + "0"]),              # the last scale three digits
        (k[0], lambda f: f[:1] + [f[1][:-1] + "g"] + f[2:]),    # not hex
        (c[-1], lambda f: f[:5] + [f[5][1:]] + f[6:]),          # a C word of 7 digits
        (c[0], lambda f: f[:16]),                               # 15 C words
    ]
    for n, edit in bad_lines:
        lines = list(good)
        lines[n] = " ".join(edit(lines[n].split(" ")))
        p.write_text("\n".join(lines) + "\n")
        with pytest.raises(ValueError):
            vecio.read_tvec(p)
    for bad_j in ("j 0", "j 1025", "j x"):
        lines = [bad_j if line.startswith("j ") else line for line in good]
        p.write_text("\n".join(lines) + "\n")
        with pytest.raises(ValueError):
            vecio.read_tvec(p)
    p.write_text("\n".join(good[:-1]) + "\n")                   # the file ends before the last c line
    with pytest.raises(ValueError):
        vecio.read_tvec(p)


def _imports(path):
    tree = ast.parse(path.read_text())
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            out |= {node.module} | {f"{node.module}.{a.name}" for a in node.names}
        elif isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
    return out


def test_import_layers():
    """gen_vectors (CLI, MXFP4) imports gen_vectors8, never the reverse; benches read vectors through model.vecio,
    not through a generator."""
    assert "model.gen_vectors" not in _imports(ROOT / "model/gen_vectors8.py")
    assert not any(m.startswith("model.gen_vectors") for m in _imports(ROOT / "model/vecio.py"))
    for p in sorted((ROOT / "tests/cocotb").glob("*.py")):
        assert not any(m.startswith("model.gen_vectors") for m in _imports(p)), p.name


def test_determinism():
    assert g8.random8(2, 1, 30) == g8.random8(2, 1, 30) != g8.random8(2, 2, 30)
    assert g8.random_add(1, 50) == g8.random_add(1, 50)
    assert g8.random_tile(1, 1, 3) == g8.random_tile(1, 1, 3)


@pytest.mark.parametrize("fmt", [0, 1, 2])
def test_tile_directed_kinds(fmt):
    jobs = g8.directed_tile(fmt)
    kinds = {j.kind for j in jobs}
    need = {"kb1", "kb2", "kb3", "kb7", "kb32", "k_order", "k_order_swapped", "neg_zero", "nan_mid_k",
            "inf_then_ninf", "acc_overflow", "reuse_a", "pe_distinct", "subnormal_acc"}
    assert need <= kinds, need - kinds
    assert sum(j.kind == "reuse_a" for j in jobs) >= 4
    ko = {j.kind: j.c for j in jobs}
    assert ko["k_order"] != ko["k_order_swapped"]
    assert mxref.NAN_BITS in ko["nan_mid_k"] and mxref.NAN_BITS in ko["inf_then_ninf"]
    assert len(set(ko["pe_distinct"])) == 16
    assert ko["subnormal_acc"][0] == 0x00800000 | 1 << 13  # 2^-126 + 2^-136 = min normal + 2^10 subnormal ulps


@pytest.mark.parametrize("name", NEW_VEC8 + NEW_ADD + NEW_TILE)
def test_committed_files_recheck(name):
    path = P3 / name
    assert path.exists(), f"{name} missing: run make vectors"
    rng = random.Random(name)
    if name in NEW_VEC8:
        fmt = 1 if name.startswith("e4m3") else 2
        lines = vecio.read_vec8(path)
        assert len(lines) >= 300
        for a, sa, b, sb, e in rng.sample(lines, min(1000, len(lines))):
            assert m8.mx_dot8_bits(fmt, m8.unpack8(a), sa, m8.unpack8(b), sb) == e
    elif name in NEW_ADD:
        lines = vecio.read_add(path)
        assert len(lines) >= 300
        for x, y, z in rng.sample(lines, min(1000, len(lines))):
            assert tileref.fp32_add_rne(x, y) == z
    else:
        fmt = int(name[6])
        jobs = vecio.read_tvec(path)
        assert len(jobs) >= 12
        for j in rng.sample(jobs, min(25, len(jobs))):
            assert tuple(tileref.tile_ref(fmt, j.a, j.b)) == j.c


@pytest.mark.parametrize("fmt", [0, 1, 2])
def test_corner_diagonal_is_block_vectors(fmt):
    """PE(i,i) of corner job n computes block pair 4n+i of the committed block-vector file; KB=1 folds from +0, so
    the expected word is the block result with -0 turned into +0."""
    blocks = vecio.read_vec(VEC / "directed.vec") if fmt == 0 else vecio.read_vec8(P3 / f"{vecio.NAME[fmt]}_directed.vec")
    jobs = vecio.read_tvec(P3 / f"tile_f{fmt}_corner.tvec")
    assert len(jobs) == (len(blocks) + 3) // 4
    for n, j in enumerate(jobs):
        assert j.kb == 1
        for i in range(4):
            e = blocks[min(4 * n + i, len(blocks) - 1)][4]
            assert j.c[5 * i] == (0 if e == 0x80000000 else e), (fmt, n, i)


def test_vector_budget():
    total = sum(p.stat().st_size for p in VEC.rglob("*") if p.is_file())
    assert total <= 40 * 1024 * 1024
