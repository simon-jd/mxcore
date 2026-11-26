"""Exact reference model for `mx_dot` (MXFP4, 32 elements) per contracts/mx_dot.md.

All arithmetic is on Python integers and fractions.Fraction; there are no floating-point values anywhere in this module.
"""
from fractions import Fraction

N_ELEMS = 32
NAN_BITS = 0x7FC00000
POS_INF = 0x7F800000
# E8M0 scale codes at the ends of the range, around 2^0, and NaN (the vector generators sweep these)
BOUNDARY_SCALES = (0, 1, 126, 127, 128, 253, 254, 0xFF)

_E2M1_MAG = (Fraction(0), Fraction(1, 2), Fraction(1), Fraction(3, 2),
             Fraction(2), Fraction(3), Fraction(4), Fraction(6))
_Q_MAG = (0, 1, 2, 3, 4, 6, 8, 12)  # 2*|value|


def _check_code(code: int, bits: int) -> None:
    if not isinstance(code, int) or not 0 <= code < (1 << bits):
        raise ValueError(f"code {code!r} out of range for {bits} bits")


def e2m1_sign(code: int) -> int:
    """Sign bit of an E2M1 code (1 for codes 8-15, including -0)."""
    _check_code(code, 4)
    return code >> 3


def decode_e2m1(code: int) -> Fraction:
    """Value of an E2M1 code. Code 8 (-0) decodes to 0; its sign is e2m1_sign(8) == 1."""
    _check_code(code, 4)
    mag = _E2M1_MAG[code & 7]
    return -mag if code & 8 else mag


def q(code: int) -> int:
    """Signed q(x) = 2*value, an integer in {0, ±1, ±2, ±3, ±4, ±6, ±8, ±12}."""
    _check_code(code, 4)
    mag = _Q_MAG[code & 7]
    return -mag if code & 8 else mag


def decode_e8m0(code: int) -> Fraction | None:
    """Value 2^(code-127) of an E8M0 scale; None for 0xFF (NaN)."""
    _check_code(code, 8)
    if code == 0xFF:
        return None
    return Fraction(2) ** (code - 127)


def block_sum(a: list[int], b: list[int]) -> int:
    """S = sum q(a_i) q(b_i) over the 32 elements (contract step 2)."""
    if len(a) != N_ELEMS or len(b) != N_ELEMS:
        raise ValueError("blocks must have 32 elements")
    return sum(q(x) * q(y) for x, y in zip(a, b))


def _round_half_even(v: Fraction) -> int:
    """Round a non-negative Fraction to the nearest integer, ties to even."""
    fl = v.numerator // v.denominator
    rem = v - fl
    half = Fraction(1, 2)
    if rem > half or (rem == half and fl & 1):
        return fl + 1
    return fl


def round_to_fp32_bits(sign: int, value: Fraction) -> int:
    """Round sign * value (value >= 0, exact) once to binary32 bits: RNE, subnormals, ±Inf, signed zero."""
    if value < 0:
        raise ValueError("value is a magnitude; pass the sign separately")
    s = (sign & 1) << 31
    if value == 0:
        return s
    n, d = value.numerator, value.denominator
    e = n.bit_length() - d.bit_length()  # 2^e <= value < 2^(e+1) after adjustment
    if Fraction(2) ** e > value:
        e -= 1
    if e > 127:
        return s | POS_INF
    if e < -126:
        # subnormal range: integer multiples of 2^-149; m == 2^23 is the smallest normal, encoded identically
        m = _round_half_even(value * (Fraction(2) ** 149))
        return s | m
    m = _round_half_even(value / (Fraction(2) ** (e - 23)))  # in [2^23, 2^24]
    if m == 1 << 24:
        m >>= 1
        e += 1
        if e > 127:
            return s | POS_INF
    return s | ((e + 127) << 23) | (m - (1 << 23))


def mx_dot_bits(a: list[int], sa: int, b: list[int], sb: int) -> int:
    """32-bit result of mx_dot per contract steps 1-4."""
    _check_code(sa, 8)
    _check_code(sb, 8)
    S = block_sum(a, b)  # validates the blocks even for NaN scales
    if sa == 0xFF or sb == 0xFF:
        return NAN_BITS
    if S == 0:
        return 0
    v = abs(S) * Fraction(2) ** (sa + sb - 256)
    return round_to_fp32_bits(1 if S < 0 else 0, v)


def pack_elems(codes: list[int]) -> int:
    """32 E2M1 codes -> 128-bit integer, element i in bits [4i+3:4i]."""
    if len(codes) != N_ELEMS:
        raise ValueError("need 32 codes")
    v = 0
    for i, c in enumerate(codes):
        _check_code(c, 4)
        v |= c << (4 * i)
    return v


def unpack_elems(v: int) -> list[int]:
    """128-bit integer -> 32 E2M1 codes (inverse of pack_elems)."""
    if not 0 <= v < (1 << 128):
        raise ValueError("value out of 128-bit range")
    return [(v >> (4 * i)) & 0xF for i in range(N_ELEMS)]
