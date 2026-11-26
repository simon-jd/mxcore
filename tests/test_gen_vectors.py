"""Tests for model/gen_vectors.py and the MXFP4 line format of model/vecio.py (contracts/mx_dot.md)."""
import random
from pathlib import Path

import pytest

from model import gen_vectors as gv
from model import vecio
from model.mxref import block_sum, mx_dot_bits, pack_elems, unpack_elems

ROOT = Path(__file__).resolve().parents[1]


def test_line_format():
    a = pack_elems([1] + [0] * 30 + [0xF])
    line = vecio.format_fields((a, 0x7F, 0, 0xFF, 0x7FC00000), vecio.VEC4)
    assert line == "f0000000000000000000000000000001 7f 00000000000000000000000000000000 ff 7fc00000"
    assert vecio.parse_line(line) == (a, 0x7F, 0, 0xFF, 0x7FC00000)
    assert vecio.parse_line("  # comment only") is None
    assert vecio.parse_line("") is None
    assert vecio.parse_line(line + "   # trailing comment") == (a, 0x7F, 0, 0xFF, 0x7FC00000)
    with pytest.raises(ValueError):
        vecio.parse_line("00 7f 00 7f 00000000")
    with pytest.raises(ValueError):  # one space between fields (contracts/mx_dot.md)
        vecio.parse_line(line.replace(" ", "  ", 1))
    with pytest.raises(ValueError):
        vecio.parse_line(line.replace("7f", "7g", 1))
    with pytest.raises(ValueError):  # a value wider than its field is not written
        vecio.format_fields((a, 0x100, 0, 0, 0), vecio.VEC4)


def test_roundtrip_format(tmp_path):
    rows = gv.random_set(seed=3, n=500)
    p = tmp_path / "x.vec"
    vecio.write_vec(p, rows, header="test")
    back = vecio.read_vec(p)
    assert back == [vecio.row_fields(0, r) for r in rows]
    assert all(isinstance(x, int) for t in back for x in t)


def test_deterministic_seed():
    assert gv.random_set(seed=7, n=300) == gv.random_set(seed=7, n=300)
    assert gv.random_set(seed=7, n=300) != gv.random_set(seed=8, n=300)


def test_random_mix():
    rows = gv.random_set(seed=1, n=4000)
    kinds = [r.kind for r in rows]
    assert abs(kinds.count("uniform") - 2000) < 200
    assert abs(kinds.count("sparse") - 1000) < 150
    assert abs(kinds.count("cancel") - 1000) < 150
    for r in rows:
        if r.kind == "sparse":
            assert sum(1 for c in r.a if c & 7) <= 4 or sum(1 for c in r.b if c & 7) <= 4
    scales = [s for r in rows for s in (r.sa, r.sb)]
    mid = sum(1 for s in scales if 100 <= s <= 154)
    # 70% from 100..154, 30% from the 8-entry boundary list, 3 of which (126..128) also lie in 100..154
    assert 0.78 < mid / len(scales) < 0.85
    assert sum(1 for s in scales if s == 0xFF) > 0
    # cancellation-heavy rows produce many exact zeros
    assert sum(1 for r in rows if r.kind == "cancel" and block_sum(r.a, r.b) == 0) > 100


def test_directed_covers_focus():
    rows = gv.directed_set()
    tags = {r.kind for r in rows}
    for t in ["nan_a", "nan_b", "nan_both", "zero_sum", "all_neg_zero", "overflow_pos", "overflow_neg",
              "tie_sub_up", "tie_sub_down", "signed_zero", "normal_exact", "code_pair", "lane", "max_s_pos",
              "max_s_neg", "scale_pair", "sub_boundary", "overflow_ulp"]:
        assert t in tags, t
    exp = {r.kind: [] for r in rows}
    for r in rows:
        exp[r.kind].append(r.expected)
    assert set(exp["nan_both"]) == {0x7FC00000}
    assert 0xFF800000 in exp["overflow_neg"] and 0x7F800000 in exp["overflow_pos"]
    assert 0x80000000 in exp["signed_zero"]
    assert 0x3FA00000 in exp["normal_exact"]
    assert len(exp["code_pair"]) == 256
    # boundary sweep reaches both sides of the smallest normal and both sides of overflow
    sb = exp["sub_boundary"]
    assert any(0 < (e & 0x7FFFFFFF) < 0x00800000 for e in sb) and any((e & 0x7F800000) == 0x00800000 for e in sb)
    ou = exp["overflow_ulp"]
    assert any((e & 0x7FFFFFFF) == 0x7F800000 for e in ou) and any((e & 0x7F800000) == 0x7F000000 for e in ou)
    for r in rows:
        assert r.expected == mx_dot_bits(r.a, r.sa, r.b, r.sb)


def test_expected_matches_model():
    """Re-compute 1,000 random lines of the committed vector files with the model."""
    rng = random.Random(1234)
    for name in ["directed.vec", "random_s1.vec"]:
        path = ROOT / "vectors" / name
        assert path.exists(), path
        rows = vecio.read_vec(path)
        assert len(rows) > 0
        pick = rows if len(rows) <= 1000 else rng.sample(rows, 1000)
        for a, sa, b, sb, e in pick:
            assert mx_dot_bits(unpack_elems(a), sa, unpack_elems(b), sb) == e


def test_top_level_vec_files_are_mxfp4():
    """../contracts/mx_dot.md ('Vector files (mxcore/vectors/*.vec)') makes every vectors/*.vec an MXFP4 file, and the
    H3 project feeds each of them to its MXFP4 checker; files in other formats live in subdirectories."""
    names = sorted(p.name for p in (ROOT / "vectors").glob("*.vec"))
    assert {"directed.vec", "random_s1.vec"} <= set(names)
    bad = []
    for name in names:
        try:
            vecio.read_vec(ROOT / "vectors" / name)
        except ValueError:
            bad.append(name)
    assert not bad, f"not MXFP4 .vec files: {bad}"


def test_committed_size():
    """All .vec files, including the phase-3 ones in vectors/p3/ (test_vector_budget adds the .tvec files)."""
    total = sum(p.stat().st_size for p in (ROOT / "vectors").rglob("*.vec"))
    assert total <= 20 * 1024 * 1024
