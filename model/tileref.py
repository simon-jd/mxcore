"""Exact reference for FP32 accumulation and the 4x4 mx_tile (contracts/mx_tile.md sections 4-5).
Integers and fractions.Fraction only."""
from fractions import Fraction

from model import mx8ref
from model.mxref import NAN_BITS, POS_INF, mx_dot_bits, round_to_fp32_bits

SIGN = 1 << 31


def _decode32(x: int):
    """(sign, Fraction magnitude), or "nan" / ("inf", sign)."""
    if not 0 <= x < 1 << 32:
        raise ValueError("not a 32-bit word")
    s, e, m = x >> 31, (x >> 23) & 0xFF, x & 0x7FFFFF
    if e == 0xFF:
        return "nan" if m else ("inf", s)
    mag = Fraction(m, 1 << 149) if e == 0 else Fraction((1 << 23) | m, 1 << 23) * Fraction(2) ** (e - 127)
    return s, mag


def fp32_add_rne(x: int, y: int) -> int:
    """IEEE 754 binary32 x + y, RNE, subnormals kept, every NaN -> 0x7FC00000."""
    dx, dy = _decode32(x), _decode32(y)
    if dx == "nan" or dy == "nan":
        return NAN_BITS
    if dx[0] == "inf" or dy[0] == "inf":
        if dx[0] == "inf" and dy[0] == "inf" and dx[1] != dy[1]:
            return NAN_BITS
        s = dx[1] if dx[0] == "inf" else dy[1]
        return POS_INF | s << 31
    v = (-dx[1] if dx[0] else dx[1]) + (-dy[1] if dy[0] else dy[1])
    if v == 0:
        return SIGN if dx[0] and dy[0] else 0  # (-0) + (-0) = -0; every other exact zero is +0 under RNE
    return round_to_fp32_bits(1 if v < 0 else 0, abs(v))


def block_dot(fmt: int, a: list[int], sa: int, b: list[int], sb: int) -> int:
    """d = block result for one PE and one k-step (FMT 0: mx_dot, FMT 1/2: mx_dot8)."""
    if fmt == mx8ref.FMT_E2M1:
        return mx_dot_bits(a, sa, b, sb)
    return mx8ref.mx_dot8_bits(fmt, a, sa, b, sb)


def tile_ref(fmt: int, A, B) -> list[int]:
    """A[i][k], B[j][k] = (codes, scale). Returns the 16 C words, C[i][j] at index 4i+j."""
    if len(A) != 4 or len(B) != 4:
        raise ValueError("need 4 rows of A and 4 columns of B")
    kb = len(A[0])
    if kb < 1 or any(len(r) != kb for r in (*A, *B)):
        raise ValueError("all rows/columns need the same KB >= 1")
    out = []
    for i in range(4):
        for j in range(4):
            acc = 0
            for k in range(kb):
                acc = fp32_add_rne(acc, block_dot(fmt, *A[i][k], *B[j][k]))
            out.append(acc)
    return out
