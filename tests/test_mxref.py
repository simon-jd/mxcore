"""Tests for model/mxref.py against contracts/mx_dot.md and ml_dtypes (independent decoder)."""
import ast
from fractions import Fraction
from pathlib import Path

import ml_dtypes
import numpy as np
import pytest

from model import mxref
from model.mxref import (
    block_sum,
    decode_e2m1,
    decode_e8m0,
    e2m1_sign,
    mx_dot_bits,
    pack_elems,
    round_to_fp32_bits,
    unpack_elems,
)

NAN = 0x7FC00000
F = Fraction


def blk(*codes):
    """32-element block: given leading codes, rest +0."""
    return list(codes) + [0] * (32 - len(codes))


def ml_e2m1(code):
    return float(np.array([code], dtype=np.uint8).view(ml_dtypes.float4_e2m1fn)[0])


def ml_e8m0(code):
    return float(np.array([code], dtype=np.uint8).view(ml_dtypes.float8_e8m0fnu)[0])


# ---- decoding -------------------------------------------------------------------------------------------------

CONTRACT_MAG = [F(0), F(1, 2), F(1), F(3, 2), F(2), F(3), F(4), F(6)]


def test_decode_table():
    for code in range(16):
        mag = CONTRACT_MAG[code & 7]
        exp = -mag if code & 8 else mag
        assert decode_e2m1(code) == exp, code
        assert e2m1_sign(code) == (code >> 3)
    # code 8 is -0: zero value, sign bit set
    assert decode_e2m1(8) == 0 and e2m1_sign(8) == 1
    with pytest.raises(ValueError):
        decode_e2m1(16)


def test_decode_matches_ml_dtypes():
    for code in range(16):
        ref = ml_e2m1(code)
        assert F(ref) == decode_e2m1(code), code
        assert (np.signbit(ref) == 1) == (e2m1_sign(code) == 1), code
    for e in range(255):
        assert F(ml_e8m0(e)) == decode_e8m0(e), e
    assert decode_e8m0(0xFF) is None
    assert np.isnan(ml_e8m0(0xFF))


def test_products_match_ml_dtypes():
    for a in range(16):
        for b in range(16):
            ref = F(ml_e2m1(a) * ml_e2m1(b))  # exact: products of E2M1 values fit in binary64
            assert decode_e2m1(a) * decode_e2m1(b) == ref, (a, b)
            # and via the contract's q form
            assert F(mxref.q(a) * mxref.q(b), 4) == ref, (a, b)


# ---- special cases --------------------------------------------------------------------------------------------

def test_nan_scale_any_side():
    a = blk(2, 3, 7)
    b = blk(5, 1, 9)
    assert mx_dot_bits(a, 0xFF, b, 127) == NAN
    assert mx_dot_bits(a, 127, b, 0xFF) == NAN
    assert mx_dot_bits(a, 0xFF, b, 0xFF) == NAN
    # NaN wins even over a zero block
    assert mx_dot_bits([0] * 32, 0xFF, [0] * 32, 0) == NAN


def test_zero_sum_is_plus_zero():
    neg0 = [8] * 32
    assert mx_dot_bits(neg0, 127, neg0, 127) == 0x00000000
    assert mx_dot_bits(neg0, 127, [2] * 32, 127) == 0x00000000
    # +3*+1 + (-3)*(+1) = 0
    a = blk(5, 13)
    b = blk(2, 2)
    assert block_sum(a, b) == 0
    assert mx_dot_bits(a, 127, b, 127) == 0x00000000


def test_overflow_sign():
    a = [7] * 32
    assert block_sum(a, a) == 4608
    assert mx_dot_bits(a, 0xFE, a, 0xFE) == 0x7F800000
    assert mx_dot_bits([15] * 32, 0xFE, a, 0xFE) == 0xFF800000
    assert mx_dot_bits(a, 0xFE, [15] * 32, 0xFE) == 0xFF800000


def test_overflow_boundary():
    # Largest finite: (2-2^-23)*2^127. S=1 values: V=2^E. E=127 finite, E=128 -> Inf.
    half = blk(1)  # q=1; S=1 for half*half, E = sa+sb-256
    assert mx_dot_bits(half, 254, half, 129) == 0x7F000000  # 2^127
    assert mx_dot_bits(half, 254, half, 130) == 0x7F800000  # 2^128 -> Inf
    # S=3 at 2^126 -> 1.5*2^127 finite ; S=3 at 2^127 -> Inf
    assert mx_dot_bits(blk(3), 254, half, 128) == 0x7F400000
    assert mx_dot_bits(blk(3), 254, half, 129) == 0x7F800000


def test_subnormal_ties_even():
    # E = sa+sb-256 = -150: V = S * 2^-150 = (S/2) ulp of the smallest subnormal 2^-149.
    sa = sb = 53
    # S=3 -> 1.5 ulp, tie between 1 and 2 -> 2 (rounds up to even)
    a, b = blk(3), blk(1)
    assert block_sum(a, b) == 3
    assert mx_dot_bits(a, sa, b, sb) == 0x00000002
    # S=5 -> 2.5 ulp, tie between 2 and 3 -> 2 (rounds down to even)
    a, b = blk(3, 2), blk(1, 1)
    assert block_sum(a, b) == 5
    assert mx_dot_bits(a, sa, b, sb) == 0x00000002
    # negative versions
    assert mx_dot_bits(blk(11), sa, blk(1), sb) == 0x80000002
    assert mx_dot_bits(blk(11, 10), sa, blk(1, 1), sb) == 0x80000002
    # S=7 -> 3.5 ulp -> 4
    assert mx_dot_bits(blk(3, 4), sa, blk(1, 1), sb) == 0x00000004
    # (ties next to the normal boundary are unreachable with |S| < 2^13; see test_round_to_fp32_bits_direct)


def test_round_to_signed_zero():
    # S=-1, E=-151: |V| = 2^-151 = 0.25 ulp < half the smallest subnormal -> -0
    a, b = blk(9), blk(1)  # -0.5 * 0.5 -> q = -1 * 1
    assert block_sum(a, b) == -1
    assert mx_dot_bits(a, 52, b, 53) == 0x80000000
    # exact half ulp tie also goes to (signed) zero, the even neighbour
    assert mx_dot_bits(a, 53, b, 53) == 0x80000000
    assert mx_dot_bits(blk(1), 53, b, 53) == 0x00000000
    # very small scales
    assert mx_dot_bits(a, 0, b, 0) == 0x80000000


def test_normal_exact():
    a, b = blk(4, 1), blk(1, 1)  # q: 4*1 + 1*1 = 5
    assert block_sum(a, b) == 5
    assert mx_dot_bits(a, 127, b, 127) == 0x3FA00000  # 1.25


def test_round_to_fp32_bits_direct():
    sub = F(1, 2**149)
    assert round_to_fp32_bits(0, F(0)) == 0
    assert round_to_fp32_bits(1, F(0)) == 0x80000000
    assert round_to_fp32_bits(0, sub) == 1
    assert round_to_fp32_bits(0, F(1)) == 0x3F800000
    assert round_to_fp32_bits(1, F(1)) == 0xBF800000
    # largest subnormal + half ulp, tie -> even = smallest normal 0x00800000
    assert round_to_fp32_bits(0, (2**23 - 1) * sub + sub / 2) == 0x00800000
    # largest finite and the tie above it -> Inf
    maxf = (2 - F(1, 2**23)) * 2**127
    assert round_to_fp32_bits(0, maxf) == 0x7F7FFFFF
    assert round_to_fp32_bits(0, maxf + F(2**103)) == 0x7F800000
    assert round_to_fp32_bits(0, maxf + F(2**103) - F(1)) == 0x7F7FFFFF
    # normal tie to even: 1 + 2^-24 -> 1.0 ; 1 + 3*2^-24 -> 1 + 2^-22
    assert round_to_fp32_bits(0, 1 + F(1, 2**24)) == 0x3F800000
    assert round_to_fp32_bits(0, 1 + F(3, 2**24)) == 0x3F800002
    # agrees with numpy for a few exact values
    for v in [F(3, 7), F(10**40), F(1, 10**40), F(5, 2**150)]:
        with np.errstate(over="ignore"):
            ref = int(np.array([float(v)], dtype=np.float64).astype(np.float32).view(np.uint32)[0])
        assert round_to_fp32_bits(0, v) == ref, v


# ---- packing --------------------------------------------------------------------------------------------------

def test_pack_roundtrip():
    codes = [(i * 7 + 3) & 15 for i in range(32)]
    v = pack_elems(codes)
    assert unpack_elems(v) == codes
    assert pack_elems([1] + [0] * 31) == 1
    assert pack_elems([0] * 31 + [0xF]) == 0xF << 124
    assert v < 1 << 128
    with pytest.raises(ValueError):
        pack_elems([0] * 31)


def test_model_has_no_floats():
    src = Path(mxref.__file__).read_text()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        assert not (isinstance(node, ast.Constant) and isinstance(node.value, float)), node.lineno
        assert not (isinstance(node, ast.Name) and node.id == "float"), node.lineno
        assert not (isinstance(node, ast.Attribute) and node.attr in ("ldexp", "frexp")), node.lineno
