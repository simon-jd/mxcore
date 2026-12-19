"""Exact reference model for MXFP8 (E4M3, E5M2) block dot products and MX conversion, per contracts/mx_tile.md
sections 1-3. Integers and fractions.Fraction only; no floating point (floats are accepted as conversion input and
converted exactly)."""
import math
from fractions import Fraction

from model.mxref import NAN_BITS, POS_INF, decode_e2m1, round_to_fp32_bits

FMT_E2M1, FMT_E4M3, FMT_E5M2 = 0, 1, 2
UNIT = {FMT_E2M1: 1, FMT_E4M3: 9, FMT_E5M2: 16}   # I(x) = x * 2^UNIT
EMAX = {FMT_E2M1: 2, FMT_E4M3: 8, FMT_E5M2: 15}   # exponent of the largest normal
N_ELEMS = 32
NEG_INF = POS_INF | 1 << 31


def _fields(fmt: int, code: int):
    if fmt == FMT_E4M3:
        return code >> 7, (code >> 3) & 15, code & 7
    if fmt == FMT_E5M2:
        return code >> 7, (code >> 2) & 31, code & 3
    raise ValueError(f"not an FP8 format: {fmt}")


def _check(fmt: int, code: int) -> None:
    bits = 4 if fmt == FMT_E2M1 else 8
    if fmt not in UNIT or not isinstance(code, int) or not 0 <= code < 1 << bits:
        raise ValueError(f"bad code {code!r} for format {fmt}")


def sign(fmt: int, code: int) -> int:
    _check(fmt, code)
    return code >> (3 if fmt == FMT_E2M1 else 7)


def is_nan(fmt: int, code: int) -> bool:
    _check(fmt, code)
    if fmt == FMT_E4M3:
        return code & 0x7F == 0x7F
    if fmt == FMT_E5M2:
        return (code >> 2) & 31 == 31 and code & 3 != 0
    return False


def is_inf(fmt: int, code: int) -> bool:
    _check(fmt, code)
    return fmt == FMT_E5M2 and code & 0x7F == 0x7C


def int_form(fmt: int, code: int) -> int:
    """Signed integer I(x) = x * 2^UNIT[fmt] of a finite element."""
    _check(fmt, code)
    if fmt == FMT_E2M1:
        return int(decode_e2m1(code) * 2)
    if is_nan(fmt, code) or is_inf(fmt, code):
        raise ValueError(f"code {code:#x} is not finite")
    s, e, m = _fields(fmt, code)
    lead = 8 if fmt == FMT_E4M3 else 4
    mag = m if e == 0 else (lead + m) << (e - 1)
    return -mag if s else mag


def decode(fmt: int, code: int):
    """Fraction for finite codes (−0 decodes to 0; see sign()), else "nan", "+inf" or "-inf"."""
    if is_nan(fmt, code):
        return "nan"
    if is_inf(fmt, code):
        return "-inf" if sign(fmt, code) else "+inf"
    return Fraction(int_form(fmt, code), 2 ** UNIT[fmt])


# Each FP8 format has 256 encodings. Build the finite integer forms once from
# the public decoder. A missing value marks a NaN or infinity, never a zero.
_FP8_INTEGER = {
    fmt: tuple(None if is_nan(fmt, c) or is_inf(fmt, c) else int_form(fmt, c)
               for c in range(256))
    for fmt in (FMT_E4M3, FMT_E5M2)
}


def mx_dot8_bits(fmt: int, a: list[int], sa: int, b: list[int], sb: int) -> int:
    """Block dot product per contracts/mx_tile.md section 2 (FMT 1 or 2)."""
    if fmt not in (FMT_E4M3, FMT_E5M2):
        raise ValueError("mx_dot8 formats are E4M3 (1) and E5M2 (2)")
    if len(a) != N_ELEMS or len(b) != N_ELEMS:
        raise ValueError("blocks must have 32 elements")
    for c in (*a, *b):
        _check(fmt, c)
    for s in (sa, sb):
        if not 0 <= s <= 0xFF:
            raise ValueError("scale out of range")
    if sa == 0xFF or sb == 0xFF:                                     # 1
        return NAN_BITS
    # All 64 codes have been validated, including those after a NaN.
    values = _FP8_INTEGER[fmt]
    inf_sign = None
    S = 0
    for x, y in zip(a, b):
        left, right = values[x], values[y]
        if left is not None and right is not None:
            S += left * right
            continue
        if is_nan(fmt, x) or is_nan(fmt, y) or left == 0 or right == 0:
            return NAN_BITS
        # At least one infinity. Keep scanning in case a later product
        # introduces NaN, zero times infinity, or the opposite infinity.
        product_sign = (x ^ y) >> 7
        if inf_sign is not None and inf_sign != product_sign:
            return NAN_BITS
        inf_sign = product_sign
    if inf_sign is not None:
        return NEG_INF if inf_sign else POS_INF
    if S == 0:                                                       # 5
        return 0
    v = abs(S) * Fraction(2) ** (sa + sb - 254 - 2 * UNIT[fmt])      # 6
    return round_to_fp32_bits(1 if S < 0 else 0, v)


def pack8(codes: list[int]) -> int:
    """32 byte codes -> 256-bit integer, element i in bits [8i+7:8i]."""
    if len(codes) != N_ELEMS:
        raise ValueError("need 32 codes")
    v = 0
    for i, c in enumerate(codes):
        if not 0 <= c <= 0xFF:
            raise ValueError("code out of range")
        v |= c << (8 * i)
    return v


def unpack8(v: int) -> list[int]:
    if not 0 <= v < 1 << 256:
        raise ValueError("value out of 256-bit range")
    return [(v >> (8 * i)) & 0xFF for i in range(N_ELEMS)]


# ---- conversion to MX (contract section 3) ----

def _grid(fmt: int) -> list[tuple[Fraction, int]]:
    """Finite non-negative (value, code) pairs in increasing order."""
    top = {FMT_E2M1: 0x8, FMT_E4M3: 0x7F, FMT_E5M2: 0x7C}[fmt]
    return [(decode(fmt, c), c) for c in range(top)]


_GRIDS = {f: _grid(f) for f in UNIT}


def ulp(fmt: int, mag: Fraction) -> Fraction:
    """Spacing of the element grid at magnitude mag (the gap above the largest grid value <= mag)."""
    g = _GRIDS[fmt]
    mag = min(Fraction(mag), g[-1][0])
    i = max(k for k, (v, _) in enumerate(g) if v <= mag)
    return g[i + 1][0] - g[i][0] if i + 1 < len(g) else g[i][0] - g[i - 1][0]


def encode(fmt: int, x, saturate: bool = True) -> int:
    """Round x (Fraction or float) to the nearest element code, ties to even. Overflow: saturate to ±max normal, or
    (saturate=False) E4M3 -> NaN, E5M2 -> ±Inf; E2M1 always saturates. The sign is kept, also for -0.0 and for
    negative values that round to zero."""
    neg = math.copysign(1, x) < 0 if isinstance(x, float) else x < 0   # Fraction(-0.0) == 0 would lose the sign
    x = Fraction(x)
    sbit = 1 << (3 if fmt == FMT_E2M1 else 7)
    s = sbit if neg else 0
    mag = abs(x)
    g = _GRIDS[fmt]
    top_v, top_c = g[-1]
    half_top = (top_v - g[-2][0]) / 2
    if mag > top_v + half_top or (mag == top_v + half_top and top_c & 1):
        if saturate or fmt == FMT_E2M1:
            return s | top_c
        return (0x7F if fmt == FMT_E4M3 else 0x7C) | s
    best = min(g, key=lambda vc: (abs(vc[0] - mag), vc[1] & 1))
    return s | best[1]


def _floor_log2(v: Fraction) -> int:
    e = v.numerator.bit_length() - v.denominator.bit_length()
    if Fraction(2) ** e > v:
        e -= 1
    return e


def quantize_block(fmt: int, xs, saturate: bool = True) -> tuple[list[int], int]:
    """Convert 32 reals to (codes, scale) per contract section 3.

    The scale code is clamp(E + 127, 0, 254), and each element is x / 2^(scale − 127) with that clamped
    scale. A float NaN or ±Inf in the block returns scale 0xFF and 32 zero codes. ±Inf is model behaviour;
    the contract names NaN only."""
    if len(xs) != N_ELEMS:
        raise ValueError("need 32 values")
    for x in xs:
        if isinstance(x, float) and (x != x or x in (float("inf"), float("-inf"))):
            return [0] * N_ELEMS, 0xFF
    fx = [Fraction(x) for x in xs]
    amax = max(abs(x) for x in fx)
    scale = 127 if amax == 0 else min(max(_floor_log2(amax) - EMAX[fmt] + 127, 0), 254)
    step = Fraction(2) ** (scale - 127)
    # a zero element goes to encode as given, so a -0.0 keeps its sign
    return [encode(fmt, x if f == 0 else f / step, saturate) for x, f in zip(xs, fx)], scale
