"""Tests for model/tileref.py: fp32_add_rne and the 4x4 tile (contracts/mx_tile.md sections 4-5)."""
import random

import numpy as np
import pytest

from model import mxref, tileref
from model import mx8ref as m8
from model.mxref import NAN_BITS


def f32(bits):
    return np.array([bits], dtype=np.uint32).view(np.float32)[0]


def bits(x):
    return int(np.array([x], dtype=np.float32).view(np.uint32)[0])


def special_heavy(rng):
    r = rng.random()
    if r < 0.15:
        return rng.choice([0, 1 << 31, 0x7F800000, 0xFF800000, 0x7FC00000, 0xFF812345, 1, 0x807FFFFF, 0x00800000,
                           0x7F7FFFFF, 0xFF7FFFFF])
    if r < 0.3:
        return rng.randrange(1 << 23) | (rng.randrange(2) << 31)  # subnormal
    return rng.randrange(1 << 32)


def test_fp32_add_vs_numpy():
    rng = random.Random(11)
    n = 200_000
    xs = [special_heavy(rng) for _ in range(n)]
    ys = []
    for x in xs:  # make close-magnitude cancellation common
        if rng.random() < 0.3:
            ys.append((x ^ (1 << 31)) + rng.randrange(-4, 5) & 0xFFFFFFFF)
        else:
            ys.append(special_heavy(rng))
    with np.errstate(all="ignore"):
        ref = (np.array(xs, dtype=np.uint32).view(np.float32) + np.array(ys, dtype=np.uint32).view(np.float32))
    refb = ref.view(np.uint32)
    for x, y, r in zip(xs, ys, refb):
        r = int(r)
        want = NAN_BITS if (r & 0x7F800000) == 0x7F800000 and r & 0x7FFFFF else r
        assert tileref.fp32_add_rne(x, y) == want, (hex(x), hex(y))


def test_fp32_add_signed_zero():
    assert tileref.fp32_add_rne(0, 1 << 31) == 0
    assert tileref.fp32_add_rne(1 << 31, 0) == 0
    assert tileref.fp32_add_rne(1 << 31, 1 << 31) == 1 << 31
    assert tileref.fp32_add_rne(bits(1.5), bits(-1.5)) == 0
    assert tileref.fp32_add_rne(0x7F800000, 0xFF800000) == NAN_BITS
    assert tileref.fp32_add_rne(0x7F7FFFFF, 0x7F7FFFFF) == 0x7F800000


def rand_blk(fmt, rng):
    if fmt == 0:
        return [rng.randrange(16) for _ in range(32)], rng.randrange(120, 135)
    return [rng.choice([c for c in range(256) if not m8.is_nan(fmt, c) and not m8.is_inf(fmt, c)])
            for _ in range(32)], rng.randrange(110, 140)


def test_block_dot_dispatch():
    rng = random.Random(1)
    for _ in range(50):
        a, sa = rand_blk(0, rng)
        b, sb = rand_blk(0, rng)
        assert tileref.block_dot(0, a, sa, b, sb) == mxref.mx_dot_bits(a, sa, b, sb)
        for fmt in (1, 2):
            a, sa = rand_blk(fmt, rng)
            b, sb = rand_blk(fmt, rng)
            assert tileref.block_dot(fmt, a, sa, b, sb) == m8.mx_dot8_bits(fmt, a, sa, b, sb)


@pytest.mark.parametrize("fmt", [0, 1, 2])
def test_tile_is_k_ordered_fold(fmt):
    rng = random.Random(7 + fmt)
    kb = 5
    A = [[rand_blk(fmt, rng) for _ in range(kb)] for _ in range(4)]
    B = [[rand_blk(fmt, rng) for _ in range(kb)] for _ in range(4)]
    C = tileref.tile_ref(fmt, A, B)
    assert len(C) == 16
    for i in range(4):
        for j in range(4):
            acc = 0
            for k in range(kb):
                acc = tileref.fp32_add_rne(acc, tileref.block_dot(fmt, *A[i][k], *B[j][k]))
            assert C[4 * i + j] == acc


def test_tile_order_matters():
    """1e8 + 1 - 1e8 style: K order is observable, so the RTL must follow it."""
    one, big = [0x38] + [0] * 31, [0x7E] + [0] * 31  # E4M3 1.0 and 448
    s = 127
    # k0: 448*448*2^(2*20) ; k1: 1 ; k2: -(k0)
    A = [[(big, s + 20), (one, s), ([0xFE] + [0] * 31, s + 20)]] * 4
    B = [[(big, s + 20), (one, s), (big, s + 20)]] * 4
    C = tileref.tile_ref(1, A, B)
    assert C[0] == 0  # 1 is absorbed by the large partial sum, then cancelled
    # order (big, -big, 1) keeps the 1
    Ar = [[r[0], r[2], r[1]] for r in A]
    Br = [[r[0], r[2], r[1]] for r in B]
    assert tileref.tile_ref(1, Ar, Br)[0] == 0x3F800000


def test_tile_fmt0_matches_mx_dot():
    rng = random.Random(4)
    for _ in range(20):
        A = [[rand_blk(0, rng)] for _ in range(4)]
        B = [[rand_blk(0, rng)] for _ in range(4)]
        C = tileref.tile_ref(0, A, B)
        for i in range(4):
            for j in range(4):
                d = mxref.mx_dot_bits(*A[i][0], *B[j][0])
                assert C[4 * i + j] == (0 if d == 1 << 31 else d)  # +0 + d: only -0 changes


def test_tile_kb1_is_block_dot_and_minus_zero():
    rng = random.Random(2)
    a, sa = rand_blk(2, rng)
    A = [[(a, sa)]] * 4
    B = [[([0x80] * 32, 127)]] * 4
    assert tileref.tile_ref(2, A, B) == [0] * 16
