"""Phase-3 vector sets (contracts/mx_tile.md section 6): MXFP8 block dots, fp32_add and 4x4 tile jobs.
Expected values come only from model.mx8ref / model.tileref. Driven by `python -m model.gen_vectors --set ...`;
the file formats are in model/vecio.py."""
import bisect
import random
from fractions import Fraction
from pathlib import Path

from model import mx8ref as m8
from model import tileref
from model.mxref import BOUNDARY_SCALES
from model.vecio import NAME, P3_DIR, Job, Row, write_add, write_tvec, write_vec8

ONE = {0: 2, 1: 0x38, 2: 0x3C}            # code of 1.0
MAXC = {0: 7, 1: 0x7E, 2: 0x7B}           # largest finite positive code
NEG = {0: 8, 1: 0x80, 2: 0x80}            # sign bit
MINSUB = {0: 1, 1: 0x01, 2: 0x01}         # I = 1
NANS = {1: (0x7F, 0xFF), 2: (0x7D, 0x7E, 0x7F, 0xFD, 0xFE, 0xFF)}
FP32_MAX = 0x7F7FFFFF


def row8(fmt, kind, a, sa, b, sb) -> Row:
    return Row(kind, tuple(a), sa, tuple(b), sb, m8.mx_dot8_bits(fmt, list(a), sa, list(b), sb))


def finite_codes(fmt):
    if fmt == 0:
        return list(range(16))
    return [c for c in range(256) if not m8.is_nan(fmt, c) and not m8.is_inf(fmt, c)]


# ---- exact sum construction ------------------------------------------------------------------------------------

def _products(fmt):
    pos = [c for c in finite_codes(fmt) if c < 0x80 and m8.int_form(fmt, c) > 0]
    d = {}
    for x in pos:
        for y in pos:
            d.setdefault(m8.int_form(fmt, x) * m8.int_form(fmt, y), (x, y))
    keys = sorted(d)
    return keys, d


_PROD = {f: _products(f) for f in (1, 2)}


def block_for_sum8(fmt, s):
    """Blocks a, b with sum I(a_i)*I(b_i) == s exactly (greedy over all products; <= 32 lanes or ValueError)."""
    keys, d = _PROD[fmt]
    sgn, r = (0x80 if s < 0 else 0), abs(s)
    a, b = [0] * 32, [0] * 32
    lane = 0
    while r:
        if lane == 32:
            raise ValueError(f"sum {s} needs more than 32 lanes")
        p = keys[bisect.bisect_right(keys, r) - 1]
        x, y = d[p]
        a[lane], b[lane] = x | sgn, y
        r -= p
        lane += 1
    return a, b


def scales_for(fmt, e):
    """(sa, sb) with sa + sb - 254 - 2u == e."""
    t = e + 254 + 2 * m8.UNIT[fmt]
    if not 0 <= t <= 508:
        raise ValueError(e)
    sa = min(254, t)
    return sa, t - sa


def lane(*pairs, fill=0):
    v = [fill] * 32
    for i, c in pairs:
        v[i] = c
    return v


# ---- MXFP8 directed --------------------------------------------------------------------------------------------

def directed8(fmt):
    one, mx, neg, ms = ONE[fmt], MAXC[fmt], NEG[fmt], MINSUB[fmt]
    rows = []
    add = lambda kind, a, sa, b, sb: rows.append(row8(fmt, kind, a, sa, b, sb))  # noqa: E731
    for c in range(256):
        add(f"code_vs_one:{c:02x}", lane((0, c)), 127, lane((0, one)), 127)
        add(f"code_vs_one_l31:{c:02x}", lane((31, one)), 127, lane((31, c)), 127)
    for n in NANS[fmt]:
        for i in (0, 31):
            add(f"nan_elem:a{i}", lane((i, n)), 127, lane((i, one)), 127)
            add(f"nan_elem:b{i}", lane((i, one)), 127, lane((i, n)), 127)
            add(f"nan_elem:zero{i}", lane((i, n)), 127, lane(), 127)
    for sa, sb in ((0xFF, 127), (127, 0xFF), (0xFF, 0xFF)):
        add("nan_scale", lane((0, one)), sa, lane((0, one)), sb)
    if fmt == 1:
        add("e4m3_448", lane((0, 0x7E)), 127, lane((0, one)), 127)
        add("e4m3_448", lane((0, 0x7E)), 127, lane((0, 0x7E)), 127)
        add("e4m3_448", lane((0, 0xFE)), 127, lane((0, 0x7E)), 140)
    if fmt == 2:
        inf, ninf = 0x7C, 0xFC
        for z in (0, 0x80):
            add("inf_zero", lane((3, inf)), 127, lane((3, z)), 127)
            add("inf_zero", lane((3, z)), 127, lane((3, ninf)), 127)
        add("inf_opposite", lane((0, inf), (1, ninf)), 127, lane((0, one), (1, one)), 127)
        add("inf_opposite", lane((0, inf), (1, inf)), 127, lane((0, one), (1, one | 0x80)), 127)
        add("inf_opposite", lane((0, inf)), 127, lane((0, ninf)), 127)  # -Inf product alone
        add("inf_same", lane((0, inf), (1, ninf)), 127, lane((0, one), (1, one | 0x80)), 127)
        add("inf_same", lane((0, inf)), 127, lane((0, inf)), 127)
        add("inf_same", lane((0, ninf)), 127, lane((0, ninf)), 127)
        add("inf_same", lane((31, ninf)), 0, lane((31, 0x01)), 0)
        big = [(i, 0xFB) for i in range(1, 32)]
        for sa in (0, 127, 254):
            add("inf_beats_finite", lane((0, inf), *big), sa, lane(*[(i, 0x7B) for i in range(32)]), sa)
        add("inf_nan_scale", lane((0, inf)), 0xFF, lane((0, one)), 127)
        add("inf_nan_elem", lane((0, inf), (1, 0x7D)), 127, lane((0, one), (1, one)), 127)
        add("inf_nan_elem", lane((0, inf)), 127, lane((0, 0x80), (5, 0xFF)), 127)
    rng = random.Random(100 + fmt)
    fc = finite_codes(fmt)
    for t in range(8):
        a, b = [0] * 32, [0] * 32
        for i in range(0, 32, 2):
            x, y = rng.choice(fc), rng.choice(fc)
            a[i], b[i], a[i + 1], b[i + 1] = x, y, x ^ 0x80, y
        add("cancel_zero", a, rng.randint(100, 154), b, rng.randint(100, 154))
    for sc in ((127, 127), (100, 100), (200, 180)):
        add("max_s", [mx] * 32, sc[0], [mx] * 32, sc[1])
        add("max_s", [mx | neg] * 32, sc[0], [mx] * 32, sc[1])
    # normal-range ties: S wider than 24 bits; k = bit position of the leading one
    for kk, k in enumerate({1: (34, 38), 2: (62, 66)}[fmt]):
        sa, sb = 127, 127
        base = (1 << k) + (1 << (k - 24))
        cases = {"tie_even_down": base, "tie_odd_up": base + (1 << (k - 23)), "tie_sticky_up": base + 1,
                 "tie_below": base - 1, "tie_carry": ((1 << 24) - 1 << (k - 23)) + (1 << (k - 24))}
        for name, s in cases.items():
            for sgn in (1, -1):
                a, b = block_for_sum8(fmt, sgn * s)
                add(f"{name}:{kk}" + ("" if sgn > 0 else "n"), a, sa, b, sb)
    # subnormal results: V = S * 2^-150 (ties at odd S)
    sa, sb = scales_for(fmt, -150)
    for n in (1, 2, 3, 5, 7, 31):
        add(f"sub_tie:{n}", [ms] * n + [0] * (32 - n), sa, [ms] * 32, sb)
        add(f"sub_tie:-{n}", [ms | 0x80] * n + [0] * (32 - n), sa, [ms] * 32, sb)
    for s in ((1 << 24) - 1, (1 << 24) - 2, (1 << 24) - 3):
        a, b = block_for_sum8(fmt, s)
        add(f"sub_to_normal:{s & 3}", a, sa, b, sb)
    sa0, sb0 = scales_for(fmt, -160)
    add("neg_zero_underflow", [ms | 0x80] + [0] * 31, sa0, [ms] * 32, sb0)
    add("neg_zero_underflow", [ms] + [0] * 31, sa0, [ms | 0x80] * 32, sb0)
    # top of the binary32 range
    for s, e, kind in (((1 << 24) - 1, 104, "max_fp32"), ((1 << 25) - 1, 103, "ovf_ulp"),
                       ((1 << 26) - 3, 102, "max_fp32"), ((1 << 25) - 1, 104, "ovf_ulp")):
        for sgn in (1, -1):
            a, b = block_for_sum8(fmt, sgn * s)
            sa, sb = scales_for(fmt, e)
            add(kind, a, sa, b, sb)
    blocks = [(lane((0, one), (7, mx | neg), (20, 0x11)), lane((0, one), (7, one), (20, 0x22))),
              ([rng.choice(fc) for _ in range(32)], [rng.choice(fc) for _ in range(32)])]
    for a, b in blocks:
        for sa in BOUNDARY_SCALES:
            for sb in BOUNDARY_SCALES:
                add("boundary_scales", a, sa, b, sb)
    return rows


def top_bit_rows(fmt):
    """Inexact normal-range roundings whose leading one is the top magnitude bit of the signed sum
    (bit 40 of the 42-bit E4M3 sum, bit 68 of the 70-bit E5M2 sum). Appended after directed8(); the
    corner jobs are built from directed8() alone. tie_carry does not fit in 32 lanes. The same-sign
    greedy block_for_sum8 cannot reach base-1 for E5M2, so that row uses one opposite-sign
    min-subnormal product."""
    k = {1: 40, 2: 68}[fmt]
    base = (1 << k) + (1 << (k - 24))
    cases = {"tie_even_down": base, "tie_odd_up": base + (1 << (k - 23)), "tie_sticky_up": base + 1}
    if fmt == 1:
        cases["tie_below"] = base - 1
    rows = []
    for name, s in cases.items():
        for sgn in (1, -1):
            a, b = block_for_sum8(fmt, sgn * s)
            rows.append(row8(fmt, f"{name}:top" + ("" if sgn > 0 else "n"), a, 127, b, 127))
    if fmt == 2:
        # base-1 is one unit under the tie. One lane of the opposite-sign min subnormal supplies it.
        for sgn in (1, -1):
            a, b = block_for_sum8(2, sgn * base)
            n = next((i for i, (x, y) in enumerate(zip(a, b)) if x == 0 and y == 0), None)
            assert n is not None, "no empty lane for the E5M2 tie_below product"
            b[n] = 0x01
            a[n] = 0x81 if sgn > 0 else 0x01
            got = sum(m8.int_form(2, x) * m8.int_form(2, y) for x, y in zip(a, b))
            assert got == sgn * (base - 1), (sgn, got)
            rows.append(row8(2, "tie_below:top" + ("" if sgn > 0 else "n"), a, 127, b, 127))
    return rows


# ---- random blocks ---------------------------------------------------------------------------------------------

def _scale(rng):
    return rng.randint(100, 154) if rng.random() < 0.7 else rng.choice(BOUNDARY_SCALES)


def rand_pair(fmt, rng, scale=_scale):
    """(kind, a, sa, b, sb) for one random block pair of format fmt (0, 1, 2)."""
    fc = finite_codes(fmt)
    sbit = NEG[fmt]
    u = rng.random()
    if u < 0.10 and fmt:
        xs = [Fraction(rng.gauss(0, 1)) for _ in range(32)]
        xs[rng.randrange(32)] *= rng.choice((8, 30, 100))
        ys = [Fraction(rng.gauss(0, 1)) for _ in range(32)]
        a, sa = m8.quantize_block(fmt, xs)
        b, sb = m8.quantize_block(fmt, ys)
        return "quant", a, sa, b, sb
    if u < 0.50:
        kind = "uniform"
        a, b = [rng.choice(fc) for _ in range(32)], [rng.choice(fc) for _ in range(32)]
    elif u < 0.72:
        kind = "sparse"
        a = [rng.choice((0, sbit)) for _ in range(32)]
        for i in rng.sample(range(32), rng.randint(0, 4)):
            a[i] = rng.choice(fc)
        b = [rng.choice(fc) for _ in range(32)]
        if rng.random() < 0.5:
            a, b = b, a
    elif u < 0.97:
        kind = "cancel"
        a, b = [0] * 32, [0] * 32
        lanes = list(range(32))
        rng.shuffle(lanes)
        npairs = rng.randint(10, 16)
        for k in range(npairs):
            i, j = lanes[2 * k], lanes[2 * k + 1]
            x, y = rng.choice(fc), rng.choice(fc)
            a[i], b[i] = x, y
            a[j], b[j] = (x ^ sbit, y) if rng.random() < 0.5 else (x, y ^ sbit)
        for i in lanes[2 * npairs:]:
            if rng.random() < 0.3:
                a[i], b[i] = rng.choice(fc), rng.choice(fc)
    else:
        kind = "special"
        a, b = [rng.choice(fc) for _ in range(32)], [rng.choice(fc) for _ in range(32)]
        if fmt:
            sp = list(NANS[fmt]) + ([0x7C, 0xFC] * 3 if fmt == 2 else [])
            (a if rng.random() < 0.5 else b)[rng.randrange(32)] = rng.choice(sp)
    return kind, a, scale(rng), b, scale(rng)


def random8(fmt, seed, n):
    rng = random.Random(seed * 1000 + fmt)
    return [row8(fmt, *rand_pair(fmt, rng)) for _ in range(n)]


# ---- fp32_add --------------------------------------------------------------------------------------------------

def _f32(sign, exp, man):
    return sign << 31 | exp << 23 | man


def directed_add():
    one = 0x3F800000
    zs = (0, 1 << 31)
    smalls = (1, 0x80000001, 0x007FFFFF, 0x807FFFFF, 0x00400000, 0x00800000, one, 0xBF800000)
    pairs = [(x, y) for x in zs for y in zs] + [(x, y) for x in zs for y in smalls] + [(y, x) for x in zs
                                                                                     for y in smalls]
    pairs += [(0x00400000, 0x00400000), (0x007FFFFF, 1), (0x007FFFFF, 0x007FFFFF), (0x00800000, 0x80000001),
              (0x80400000, 0x80400000), (0x00000003, 0x80000001)]
    for x in (one, 0x40490FDB, 0x00012345, 0x7F7FFFFF, 0x00800000, 0x4B000001):
        pairs += [(x, x ^ 1 << 31), (x ^ 1 << 31, x), (x, (x + 1) ^ 1 << 31), (x, (x - 1) ^ 1 << 31)]
    for g in range(0, 41):
        for man in (0, 1, 0x400000, 0x7FFFFF):
            e = 127 - g
            if e >= 1:
                pairs += [(one, _f32(0, e, man)), (one, _f32(1, e, man)), (_f32(0, 150, 0x2AAAAA), _f32(1, e + 23, man))]
    pairs += [(one, _f32(0, 103, 0)), (_f32(0, 127, 1), _f32(0, 103, 0)), (one, _f32(1, 103, 0)),
              (_f32(0, 127, 1), _f32(0, 103, 1)), (_f32(0, 127, 0x7FFFFF), _f32(0, 103, 0))]
    mx = FP32_MAX
    pairs += [(mx, mx), (mx, _f32(0, 103, 0)), (mx, _f32(0, 102, 0)), (mx, _f32(0, 103, 1)),
              (mx ^ 1 << 31, _f32(1, 103, 0)), (mx, mx ^ 1 << 31)]
    inf, ninf = 0x7F800000, 0xFF800000
    for x in (0, 1 << 31, one, mx, 1, inf, ninf):
        pairs += [(inf, x), (x, ninf)]
    for n in (0x7F800001, 0x7FC00000, 0xFFFFFFFF, 0x7FBFFFFF, 0xFFC00001):
        for x in (0, one, inf, ninf, n):
            pairs += [(n, x), (x, n)]
    seen, out = set(), []
    for p in pairs:
        if p not in seen:
            seen.add(p)
            out.append((p[0], p[1], tileref.fp32_add_rne(*p)))
    return out


def _rand32(rng):
    r = rng.random()
    if r < 0.08:
        return rng.choice([0, 1 << 31, 0x7F800000, 0xFF800000, 0x7FC00000, 0xFF812345, 1, 0x807FFFFF, 0x00800000,
                           FP32_MAX, FP32_MAX | 1 << 31])
    if r < 0.25:
        return rng.randrange(1 << 23) | rng.randrange(2) << 31
    if r < 0.6:
        return _f32(rng.randrange(2), rng.randint(100, 154), rng.randrange(1 << 23))
    return rng.randrange(1 << 32)


def random_add(seed, n):
    rng = random.Random(seed * 1000 + 7)
    out = []
    for _ in range(n):
        x = _rand32(rng)
        u = rng.random()
        if u < 0.25:
            y = ((x ^ 1 << 31) + rng.randint(-4, 4)) & 0xFFFFFFFF
        elif u < 0.45:
            e = (x >> 23) & 0xFF
            y = _f32(rng.randrange(2), max(0, min(254, e - rng.randint(0, 30))), rng.randrange(1 << 23))
        else:
            y = _rand32(rng)
        out.append((x, y, tileref.fp32_add_rne(x, y)))
    return out


# ---- tile jobs -------------------------------------------------------------------------------------------------

def make_job(fmt, kind, a, b) -> Job:
    a = tuple(tuple((tuple(c), s) for c, s in row) for row in a)
    b = tuple(tuple((tuple(c), s) for c, s in col) for col in b)
    return Job(kind, a, b, tuple(tileref.tile_ref(fmt, a, b)))


def _tile_scale(rng):
    return rng.randint(118, 136) if rng.random() < 0.99 else rng.choice(BOUNDARY_SCALES[:5])


def rand_blk(fmt, rng, special=False):
    """One random (codes, scale) block. NaN/Inf elements only when special (they would swamp long K)."""
    while True:
        kind, a, sa, b, sb = rand_pair(fmt, rng, _tile_scale)
        if special or kind != "special":
            return (a, sa) if rng.random() < 0.5 else (b, sb)


def rand_job(fmt, rng, kind, kb, special=False):
    return make_job(fmt, kind, [[rand_blk(fmt, rng, special) for _ in range(kb)] for _ in range(4)],
                    [[rand_blk(fmt, rng, special) for _ in range(kb)] for _ in range(4)])


def directed_tile(fmt):
    rng = random.Random(200 + fmt)
    one, mx, neg, ms = ONE[fmt], MAXC[fmt], NEG[fmt], MINSUB[fmt]
    z = [0] * 32
    blk = lambda c, s, i=0: (lane((i, c)), s)  # noqa: E731
    jobs = [rand_job(fmt, rng, f"kb{kb}", kb) for kb in (1, 2, 3, 7, 32)]
    # K order: d0 = 2^40, d1 = 1, d2 = -2^40  -> 0; order (d0, d2, d1) -> 1
    seq = [blk(one, 147), blk(one, 127), blk(one | neg, 147)]
    bseq = [blk(one, 147), blk(one, 127), blk(one, 147)]
    jobs.append(make_job(fmt, "k_order", [seq] * 4, [bseq] * 4))
    jobs.append(make_job(fmt, "k_order_swapped", [[seq[0], seq[2], seq[1]]] * 4, [[bseq[0], bseq[2], bseq[1]]] * 4))
    # -0 block results: all -0 elements (S = 0 -> +0) and a negative result that underflows to -0
    tiny = blk(ms | neg, 1)
    jobs.append(make_job(fmt, "neg_zero", [[([neg] * 32, 127), tiny, tiny]] * 4, [[([neg] * 32, 127), blk(ms, 1),
                                                                                  blk(ms, 1)]] * 4))
    # NaN scale on A row 1 at k = 2 of 5
    a = [[rand_blk(fmt, rng) for _ in range(5)] for _ in range(4)]
    a[1][2] = (a[1][2][0], 0xFF)
    jobs.append(make_job(fmt, "nan_mid_k", a, [[rand_blk(fmt, rng) for _ in range(5)] for _ in range(4)]))
    # +Inf at k = 0 then -Inf at k = 1 (overflowing block results) -> NaN; row 2 sees only +Inf
    big = ([mx] * 32, 254)
    nbig = ([mx | neg] * 32, 254)
    rows = [[big, nbig], [big, nbig], [big, (z, 127)], [nbig, big]]
    jobs.append(make_job(fmt, "inf_then_ninf", rows, [[big, big]] * 4))
    # finite block results whose sum overflows binary32: 2^127 + 2^127
    hb, hb2 = (lane((0, one)), 254), (lane((0, one)), 127)   # 1.0 * 1.0 * 2^127 per k-step
    jobs.append(make_job(fmt, "acc_overflow", [[hb, hb, hb]] * 4, [[hb2, hb2, hb2]] * 4))
    # the same A for 4 jobs, different B
    a = [[rand_blk(fmt, rng) for _ in range(3)] for _ in range(4)]
    for _ in range(4):
        jobs.append(make_job(fmt, "reuse_a", a, [[rand_blk(fmt, rng) for _ in range(3)] for _ in range(4)]))
    # every PE different: A row i selects lane i, B column j holds a different value in each lane
    ids = [[blk(one, 127, i)] for i in range(4)]
    cols = [[(lane(*[(i, 1 + i if fmt == 0 else one + i) for i in range(4)]), 120 + 4 * j)] for j in range(4)]
    jobs.append(make_job(fmt, "pe_distinct", ids, cols))
    # subnormal partial sums: d = 2^-135, -2^-136, 2^-126 (1.0 * 1.0 * 2^(sa+sb-254))
    sub_a = [blk(one, 60), blk(one | neg, 59), blk(one, 64)]
    sub_b = [blk(one, 59), blk(one, 59), blk(one, 64)]
    jobs.append(make_job(fmt, "subnormal_acc", [sub_a] * 4, [sub_b] * 4))
    # k = 0 is a -0 block result: a fold from -0, or one that starts at the first block result, gives -0;
    # the contract fold from +0 gives +0 (I14).
    a0, b0 = (lane((0, ms | neg)), 1), (lane((0, ms)), 1)
    jobs.append(make_job(fmt, "neg_zero_first", [[a0] for _ in range(4)], [[b0] for _ in range(4)]))
    return jobs


def corner_tile(fmt, rows):
    """The directed block-pair rows of the format (gen_vectors.directed_set() for FMT 0, directed8(fmt) otherwise)
    packed four pairs per KB=1 job on the diagonal: PE(i,i) computes pair 4n+i exactly; the off-diagonal PEs compute
    the cross pairs. Lets the tile bench (and its coverage) see every directed block case."""
    pairs = [((tuple(r.a), r.sa), (tuple(r.b), r.sb)) for r in rows]
    pairs += [pairs[-1]] * (-len(pairs) % 4)
    return [make_job(fmt, "corner", [[pairs[n + i][0]] for i in range(4)], [[pairs[n + i][1]] for i in range(4)])
            for n in range(0, len(pairs), 4)]


def random_tile(fmt, seed, n):
    rng = random.Random(seed * 1000 + 50 + fmt)
    jobs = []
    for _ in range(n):
        kb = 32 if rng.random() < 0.1 else rng.randint(1, 64)
        special = rng.random() < 0.1
        jobs.append(rand_job(fmt, rng, "random_special" if special else "random", kb, special))
    return jobs


# ---- CLI glue --------------------------------------------------------------------------------------------------

def long_kb_jobs(fmt):
    """KB = 100 and KB = 1024 (I15). 1.0 x 1.0 at scale 127, so each C word equals KB. Appended after
    random_tile(), which keeps the random file's existing bytes as a prefix and leaves its RNG alone."""
    blk = (lane((0, ONE[fmt])), 127)
    return [make_job(fmt, f"kb{kb}", [[blk] * kb for _ in range(4)], [[blk] * kb for _ in range(4)])
            for kb in (100, 1024)]


def generate(out: Path, which: str, seed: int, n_random: int, n_jobs: int, mx4_directed=()) -> None:
    """Write the files of one set into <out>/p3/ (vectors/*.vec are MXFP4 files only: ../contracts/mx_dot.md).
    mx4_directed: the MXFP4 directed rows (gen_vectors.directed_set()), needed for the FMT 0 corner jobs of the tile
    set."""
    src = "model/gen_vectors8.py"
    out = Path(out) / P3_DIR
    out.mkdir(parents=True, exist_ok=True)
    if which == "mx8":
        for fmt in (1, 2):
            d = list(directed8(fmt)) + top_bit_rows(fmt)
            write_vec8(out / f"{NAME[fmt]}_directed.vec", d, header=f"mx_dot8 FMT={fmt} directed vectors ({src})",
                       comments=True)
            r = random8(fmt, seed, n_random)
            write_vec8(out / f"{NAME[fmt]}_random_s{seed}.vec", r,
                       header=f"mx_dot8 FMT={fmt} random: --set mx8 --seed {seed} --random {n_random} ({src})")
            print(f"{NAME[fmt]}: directed {len(d)}, random {len(r)} lines")
    elif which == "fp32add":
        d = directed_add()
        write_add(out / "fp32_add_directed.vec", d, header=f"fp32_add directed ({src})")
        r = random_add(seed, n_random)
        write_add(out / f"fp32_add_random_s{seed}.vec", r,
                  header=f"fp32_add random: --set fp32add --seed {seed} --random {n_random} ({src})")
        print(f"fp32_add: directed {len(d)}, random {len(r)} lines")
    elif which == "tile":
        if not mx4_directed:
            raise ValueError("the tile set needs mx4_directed (gen_vectors.directed_set())")
        for fmt in (0, 1, 2):
            d = directed_tile(fmt)
            write_tvec(out / f"tile_f{fmt}_directed.tvec", fmt, d, header=f"mx_tile FMT={fmt} directed jobs ({src})")
            cr = corner_tile(fmt, list(mx4_directed) if fmt == 0 else directed8(fmt))
            write_tvec(out / f"tile_f{fmt}_corner.tvec", fmt, cr,
                       header=f"mx_tile FMT={fmt} corner jobs: directed block pairs, 4 per KB=1 job ({src})")
            r = list(random_tile(fmt, seed, n_jobs)) + long_kb_jobs(fmt)
            write_tvec(out / f"tile_f{fmt}_random_s{seed}.tvec", fmt, r,
                       header=f"mx_tile FMT={fmt} random: --set tile --seed {seed} --jobs {n_jobs} ({src})")
            print(f"tile_f{fmt}: directed {len(d)} jobs, random {len(r)} jobs")
    else:
        raise ValueError(which)
