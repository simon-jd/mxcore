"""Tests for model/mx8ref.py (MXFP8 E4M3/E5M2 per contracts/mx_tile.md sections 1-3)."""
import math
import random
from fractions import Fraction

import ml_dtypes
import numpy as np
import pytest

from model import mx8ref as m8
from model.mxref import NAN_BITS, POS_INF

E4, E5 = m8.FMT_E4M3, m8.FMT_E5M2
DT = {E4: ml_dtypes.float8_e4m3fn, E5: ml_dtypes.float8_e5m2}
ONE = {E4: 0x38, E5: 0x3C}
FMTS = [E4, E5]


def ml_value(fmt, code):
    return float(np.array([code], dtype=np.uint8).view(DT[fmt]).astype(np.float64)[0])


def blk(*pairs, fill=0):
    """32-element block from (index, code) pairs."""
    v = [fill] * 32
    for i, c in pairs:
        v[i] = c
    return v


@pytest.mark.parametrize("fmt", FMTS)
def test_decode_matches_ml_dtypes(fmt):
    for c in range(256):
        ref = ml_value(fmt, c)
        got = m8.decode(fmt, c)
        if math.isnan(ref):
            assert got == "nan", hex(c)
        elif math.isinf(ref):
            assert got == ("+inf" if ref > 0 else "-inf"), hex(c)
        else:
            assert isinstance(got, Fraction) and got == Fraction(ref), hex(c)
            assert m8.sign(fmt, c) == (c >> 7)


@pytest.mark.parametrize("fmt", FMTS)
def test_int_form_exact(fmt):
    u = m8.UNIT[fmt]
    mx = 0
    for c in range(256):
        if isinstance(m8.decode(fmt, c), Fraction):
            i = m8.int_form(fmt, c)
            assert Fraction(i, 2 ** u) == m8.decode(fmt, c)
            mx = max(mx, abs(i))
    assert mx == {E4: 229376, E5: 3758096384}[fmt]


@pytest.mark.parametrize("fmt", FMTS)
def test_products_match_ml_dtypes(fmt):
    vals = [ml_value(fmt, c) for c in range(256)]
    for x in range(256):
        if not math.isfinite(vals[x]):
            continue
        for y in range(256):
            if math.isfinite(vals[y]):
                assert Fraction(m8.int_form(fmt, x) * m8.int_form(fmt, y), 2 ** (2 * m8.UNIT[fmt])) == \
                    Fraction(vals[x] * vals[y])


def test_e4m3_specials():
    assert m8.decode(E4, 0x7E) == 448 and m8.decode(E4, 0xFE) == -448
    assert m8.decode(E4, 0x7F) == "nan" and m8.decode(E4, 0xFF) == "nan"
    assert m8.decode(E4, 0x80) == 0 and m8.sign(E4, 0x80) == 1
    # 448 * 1.0 with unit scales -> 448.0
    assert m8.mx_dot8_bits(E4, blk((0, 0x7E)), 127, blk((0, ONE[E4])), 127) == 0x43E00000
    assert m8.mx_dot8_bits(E4, blk((5, 0x7F)), 127, blk(), 127) == NAN_BITS
    assert m8.mx_dot8_bits(E4, blk(), 127, blk((31, 0xFF)), 127) == NAN_BITS


def test_e5m2_inf_rules():
    inf, ninf, one = 0x7C, 0xFC, ONE[E5]
    # Inf * 0 -> NaN
    assert m8.mx_dot8_bits(E5, blk((0, inf)), 127, blk(), 127) == NAN_BITS
    # +Inf and -Inf products -> NaN
    assert m8.mx_dot8_bits(E5, blk((0, inf), (1, ninf)), 127, blk((0, one), (1, one)), 127) == NAN_BITS
    # (+Inf)*(-1) and (-Inf)*(+1) are both -Inf -> -Inf
    assert m8.mx_dot8_bits(E5, blk((0, inf), (1, ninf)), 127, blk((0, one | 0x80), (1, one)), 127) == POS_INF | 1 << 31
    # a single Inf beats a large finite sum of the opposite sign, whatever the scales
    a = blk((0, inf), *[(i, 0xFB) for i in range(1, 32)])  # -57344 elsewhere
    b = blk(*[(i, 0x7B) for i in range(32)])
    assert m8.mx_dot8_bits(E5, a, 0, b, 0) == POS_INF
    # NaN scale wins over Inf
    assert m8.mx_dot8_bits(E5, blk((0, inf)), 0xFF, blk((0, one)), 127) == NAN_BITS
    # NaN element wins over Inf
    assert m8.mx_dot8_bits(E5, blk((0, inf), (1, 0x7D)), 127, blk((0, one), (1, one)), 127) == NAN_BITS


def fp32_bits(x: float) -> int:
    return int(np.array([x], dtype=np.float32).view(np.uint32)[0])


def pow2_code(fmt, n):
    """Positive code whose integer form is 2^n."""
    for c in range(0x80):
        if isinstance(m8.decode(fmt, c), Fraction) and m8.int_form(fmt, c) == 1 << n:
            return c
    raise ValueError(n)


@pytest.mark.parametrize("fmt", FMTS)
def test_fp8_normal_range_ties(fmt):
    """S wider than 24 bits: S = 2^k + 2^(k-24) is a tie between 2^k and 2^k + ulp; kept LSB even -> down.
    One more unit (a product of two minimum subnormals, I = 1) -> above the tie -> up."""
    u = m8.UNIT[fmt]
    n = {E4: 17, E5: 31}[fmt]  # largest power-of-two integer form
    k = 2 * n
    big, half = pow2_code(fmt, n), pow2_code(fmt, (k - 24) // 2)
    assert (k - 24) % 2 == 0
    a = blk((0, big), (1, half))
    sc = 127
    down = m8.mx_dot8_bits(fmt, a, sc, a, sc)
    assert down == fp32_bits(float(Fraction(2) ** (k + 2 * sc - 254 - 2 * u)))
    up = m8.mx_dot8_bits(fmt, blk((0, big), (1, half), (2, 0x01)), sc, blk((0, big), (1, half), (2, 0x01)), sc)
    assert up == down + 1
    # odd kept LSB: 2^k + 2^(k-23) + 2^(k-24) is a tie whose lower neighbour is odd -> up by 2 ulps total
    odd = pow2_code(fmt, (k - 23 + 1) // 2) if (k - 23) % 2 == 0 else None
    if odd is None:  # k-23 odd: build 2^(k-23) as 2^((k-24)/2) * 2^((k-24)/2 + 1)
        a3 = blk((0, big), (1, half), (2, half))
        b3 = blk((0, big), (1, half), (2, pow2_code(fmt, (k - 24) // 2 + 1)))
    else:
        a3 = b3 = blk((0, big), (1, half), (2, odd))
    assert m8.mx_dot8_bits(fmt, a3, sc, b3, sc) == down + 2


@pytest.mark.parametrize("fmt", FMTS)
def test_overflow_and_subnormal(fmt):
    mx = {E4: 0x7E, E5: 0x7B}[fmt]
    a = [mx] * 32
    assert m8.mx_dot8_bits(fmt, a, 254, a, 254) == POS_INF
    assert m8.mx_dot8_bits(fmt, [mx | 0x80] * 32, 254, a, 254) == POS_INF | 1 << 31
    # min subnormal * 1.0 with scales giving V = 2^-140 -> FP32 subnormal, exact
    tot = 254 - 140 + m8.UNIT[fmt]
    sa, sb = tot // 2, tot - tot // 2
    r = m8.mx_dot8_bits(fmt, blk((0, 0x01)), sa, blk((0, ONE[fmt])), sb)
    v = Fraction(m8.int_form(fmt, 1), 2 ** m8.UNIT[fmt]) * Fraction(2) ** (sa + sb - 254)
    assert v == Fraction(1, 2 ** 140)
    assert r == fp32_bits(float(v)) and r < 0x00800000 and r != 0
    # far below the subnormal range -> +0 (sign of S)
    assert m8.mx_dot8_bits(fmt, blk((0, 0x01)), 1, blk((0, ONE[fmt])), 1) == 0
    assert m8.mx_dot8_bits(fmt, blk((0, 0x81)), 1, blk((0, ONE[fmt])), 1) == 1 << 31


@pytest.mark.parametrize("fmt", FMTS)
def test_zero_is_plus_zero(fmt):
    one = ONE[fmt]
    assert m8.mx_dot8_bits(fmt, blk((0, one), (1, one | 0x80)), 127, blk((0, one), (1, one)), 127) == 0
    assert m8.mx_dot8_bits(fmt, [0x80] * 32, 127, [0x80] * 32, 127) == 0


def test_pack8_roundtrip():
    rng = random.Random(3)
    for _ in range(100):
        c = [rng.randrange(256) for _ in range(32)]
        v = m8.pack8(c)
        assert 0 <= v < 1 << 256 and m8.unpack8(v) == c
    assert m8.pack8([1] + [0] * 31) == 1 and m8.pack8([0] * 31 + [0xAB]) == 0xAB << 248


@pytest.mark.parametrize("fmt", [m8.FMT_E2M1, E4, E5])
def test_encode_keeps_negative_zero(fmt):
    """-0.0 rounds to -0 (IEEE / OFP8 conversion), like a tiny negative value that underflows; ml_dtypes agrees."""
    neg0 = 0x8 if fmt == m8.FMT_E2M1 else 0x80
    assert m8.encode(fmt, -0.0) == m8.encode(fmt, -0.0, saturate=False) == neg0
    assert m8.encode(fmt, 0.0) == m8.encode(fmt, Fraction(0)) == 0
    assert m8.encode(fmt, Fraction(-1, 2 ** 40)) == neg0
    if fmt in DT:
        assert int(np.array([-0.0]).astype(DT[fmt]).view(np.uint8)[0]) == neg0
    codes, sc = m8.quantize_block(fmt, [-0.0] + [1.0] * 31)
    assert codes[0] == neg0 and codes[1:] == [m8.encode(fmt, Fraction(2) ** (127 - sc))] * 31
    assert m8.quantize_block(fmt, [-0.0] * 32) == ([neg0] * 32, 127)


# Max finite code per format. A power-of-two amax has unclamped element 2^emax, which is not this code:
# E2M1 encodes 4 as 0x6, E4M3 encodes 256 below 448, E5M2 encodes 32768 below 57344.
_MAXC = {m8.FMT_E2M1: 0x7, E4: 0x7E, E5: 0x7B}
# (element, saturate, code) at scale 127: the tie at the top of the grid, the overflow boundary, and past it.
_BOUNDARY = {
    m8.FMT_E2M1: [(5, True, 0x6), (7, True, 0x7), (7, False, 0x7), (7.5, False, 0x7)],
    E4: [(460, True, 0x7E), (464, False, 0x7E), (464, True, 0x7E), (468, False, 0x7F), (468, True, 0x7E)],
    E5: [(60416, False, 0x7B), (61440, False, 0x7C), (61440, True, 0x7B), (61540, False, 0x7C),
         (61540, True, 0x7B)],
}


@pytest.mark.parametrize("fmt", [m8.FMT_E2M1, E4, E5])
def test_quantize(fmt):
    """E2M1, the scale clamp, the max-normal rounding boundary and Inf inputs. The element check compares the
    decoded value with the input; it does not call encode on that same element."""
    mxv = m8.decode(fmt, _MAXC[fmt])
    xs = [Fraction(1)] * 31 + [Fraction(10 ** 9)]
    codes, sc = m8.quantize_block(fmt, xs)
    assert sc == 127 + math.floor(math.log2(10 ** 9)) - m8.EMAX[fmt]
    assert all(isinstance(m8.decode(fmt, c), Fraction) for c in codes)
    assert m8.quantize_block(fmt, [Fraction(0)] * 32) == ([0] * 32, 127)
    # NaN or ±Inf -> scale 0xFF and zero codes (M13: Inf is specified on the model, not in the contract)
    for bad in (float("nan"), float("inf"), float("-inf")):
        assert m8.quantize_block(fmt, [bad] + [1.0] * 31) == ([0] * 32, 0xFF)
    # clamp: a tiny block cannot use a negative scale, a huge block cannot use a scale above 254
    assert m8.quantize_block(fmt, [Fraction(1, 2 ** 200)] * 32) == ([0] * 32, 0)
    assert m8.quantize_block(fmt, [Fraction(2) ** 300] * 32) == ([_MAXC[fmt]] * 32, 254)
    assert m8.encode(fmt, Fraction(2) ** m8.EMAX[fmt]) != _MAXC[fmt]
    for value, saturate, code in _BOUNDARY[fmt]:
        got, gsc = m8.quantize_block(fmt, [Fraction(value)] * 32, saturate)
        assert gsc == 127 and got == [code] * 32, (fmt, value, saturate, gsc, got[0])
    assert m8.encode(fmt, mxv * 2, saturate=True) == _MAXC[fmt]
    if fmt == m8.FMT_E2M1:
        assert m8.encode(fmt, mxv * 2, saturate=False) == _MAXC[fmt]
    else:
        ns = m8.encode(fmt, mxv * 2, saturate=False)
        assert m8.decode(fmt, ns) == ("nan" if fmt == E4 else "+inf")
    rng = random.Random(5)
    for _ in range(200):
        xs = [Fraction(rng.gauss(0, 1)).limit_denominator(1 << 30) for _ in range(32)]
        codes, sc = m8.quantize_block(fmt, xs)
        step = Fraction(2) ** (sc - 127)
        for x, c in zip(xs, codes):
            xe = x / step
            if abs(xe) > mxv:
                assert abs(m8.decode(fmt, c)) == mxv
                continue
            y = m8.decode(fmt, c) * step
            assert abs(x - y) <= m8.ulp(fmt, abs(xe)) * step / 2


@pytest.mark.parametrize("fmt", FMTS)
def test_seeded_blocks_against_fraction_oracle(fmt):
    """Build the result independently via public decode, including all special values."""
    from model.mxref import round_to_fp32_bits

    values = [m8.decode(fmt, c) for c in range(256)]
    rng = random.Random(7727 + fmt)
    scales = [0, 1, 53, 126, 127, 128, 150, 254, 255]

    def oracle(a, sa, b, sb):
        products = []
        infinity = set()
        if sa == 255 or sb == 255:
            return NAN_BITS
        for x, y in zip(a, b):
            left, right = values[x], values[y]
            if left == "nan" or right == "nan":
                return NAN_BITS
            if isinstance(left, str) or isinstance(right, str):
                if left == 0 or right == 0:
                    return NAN_BITS
                infinity.add((x ^ y) >> 7)
            else:
                products.append(left * right)
        if len(infinity) > 1:
            return NAN_BITS
        if infinity:
            return POS_INF | infinity.pop() << 31
        value = sum(products) * Fraction(2) ** (sa + sb - 254)
        if value == 0:
            return 0
        return round_to_fp32_bits(int(value < 0), abs(value))

    for i in range(1536):
        a, b = ([rng.randrange(256) for _ in range(32)] for _ in range(2))
        sa, sb = (rng.choice(scales) if i % 2 else rng.randrange(256) for _ in range(2))
        assert m8.mx_dot8_bits(fmt, a, sa, b, sb) == oracle(a, sa, b, sb)


@pytest.mark.parametrize("fmt", FMTS)
@pytest.mark.parametrize("bad", [-1, 256, 1.25, None])
def test_late_invalid_code_precedes_nan(fmt, bad):
    with pytest.raises(ValueError, match="bad code"):
        m8.mx_dot8_bits(fmt, [0x7f] * 32, 255, [0] * 31 + [bad], 127)
