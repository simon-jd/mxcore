"""Offline vector generator for mx_dot. Expected values come only from model.mxref.

Usage: uv run python -m model.gen_vectors --out vectors/ --seed 1 --random 100000
Writes <out>/directed.vec and <out>/random_s<seed>.vec in the format of contracts/mx_dot.md.
"""
import argparse
import random
from dataclasses import dataclass
from pathlib import Path

from model.mxref import block_sum, mx_dot_bits, pack_elems, unpack_elems

BOUNDARY_SCALES = (0, 1, 126, 127, 128, 253, 254, 0xFF)
# code with a given positive q value
_CODE_OF_Q = {1: 1, 2: 2, 3: 3, 4: 4, 6: 5, 8: 6, 12: 7}
# positive products q_a*q_b -> (code_a, code_b), largest first
_PRODUCTS = sorted({qa * qb: (ca, cb) for qa, ca in _CODE_OF_Q.items() for qb, cb in _CODE_OF_Q.items()}.items(),
                   reverse=True)


@dataclass(frozen=True)
class Row:
    kind: str
    a: tuple
    sa: int
    b: tuple
    sb: int
    expected: int


def make_row(kind: str, a, sa: int, b, sb: int) -> Row:
    a, b = tuple(a), tuple(b)
    return Row(kind, a, sa, b, sb, mx_dot_bits(list(a), sa, list(b), sb))


def row_tuple(r: Row) -> tuple[int, int, int, int, int]:
    return (pack_elems(list(r.a)), r.sa, pack_elems(list(r.b)), r.sb, r.expected)


# ---- file format ----------------------------------------------------------------------------------------------

def format_line(a: int, sa: int, b: int, sb: int, expected: int) -> str:
    return f"{a:032x} {sa:02x} {b:032x} {sb:02x} {expected:08x}"


def parse_line(line: str):
    """Parse one line; None for blank/comment-only lines."""
    body = line.split("#", 1)[0].strip()
    if not body:
        return None
    f = body.split(" ")
    widths = (32, 2, 32, 2, 8)
    if len(f) != 5 or any(len(x) != w for x, w in zip(f, widths)):
        raise ValueError(f"bad vector line: {line!r}")
    return tuple(int(x, 16) for x in f)


def write_vec(path, rows, header: str = "", comments: bool = False) -> None:
    with open(path, "w", newline="\n") as fh:
        for h in header.splitlines():
            fh.write(f"# {h}\n".replace("#  \n", "#\n"))
        fh.write("# <a_elems> <a_scale> <b_elems> <b_scale> <expected>  (contracts/mx_dot.md)\n")
        for r in rows:
            line = format_line(*row_tuple(r))
            fh.write(f"{line}  # {r.kind}\n" if comments else line + "\n")


def read_vec(path) -> list[tuple[int, int, int, int, int]]:
    out = []
    with open(path) as fh:
        for line in fh:
            t = parse_line(line)
            if t is not None:
                out.append(t)
    return out


# ---- helpers --------------------------------------------------------------------------------------------------

def block_for_sum(s: int):
    """Deterministic (a, b) code blocks with block_sum == s (greedy over the 18 positive products)."""
    rem = abs(s)
    a, b = [0] * 32, [0] * 32
    for lane in range(32):
        if rem == 0:
            break
        for p, (ca, cb) in _PRODUCTS:
            if p <= rem:
                a[lane], b[lane] = (ca | 8) if s < 0 else ca, cb
                rem -= p
                break
    if rem:
        raise ValueError(f"cannot build S={s} greedily")
    assert block_sum(a, b) == s
    return a, b


def split_exp(e: int) -> tuple[int, int]:
    """Scales (sa, sb), both <= 254, with sa + sb - 256 == e."""
    t = e + 256
    if not 0 <= t <= 508:
        raise ValueError(f"exponent {e} unreachable")
    sa = t // 2
    return sa, t - sa


# ---- directed set ---------------------------------------------------------------------------------------------

def directed_set() -> list[Row]:
    rows: list[Row] = []
    add = rows.append
    z = [0] * 32
    max_blk = [7] * 32
    neg_max = [15] * 32
    mixed = [(i * 5 + 3) & 15 for i in range(32)]
    mixed_b = [(i * 11 + 6) & 15 for i in range(32)]

    # 1. NaN scales on either side, including both
    for a, b in [(mixed, mixed_b), (z, z), (max_blk, max_blk), (max_blk, neg_max), ([8] * 32, [8] * 32)]:
        for s in (0, 1, 127, 254):
            add(make_row("nan_a", a, 0xFF, b, s))
            add(make_row("nan_b", a, s, b, 0xFF))
        add(make_row("nan_both", a, 0xFF, b, 0xFF))

    # 2. zero sums -> +0
    add(make_row("all_neg_zero", [8] * 32, 127, [8] * 32, 127))
    add(make_row("all_neg_zero", [8] * 32, 0, mixed_b, 254))
    add(make_row("all_neg_zero", mixed, 254, [8] * 32, 0))
    add(make_row("zero_sum", [5, 13] + [0] * 30, 127, [2, 2] + [0] * 30, 127))  # +3*1 + -3*1
    add(make_row("zero_sum", z, 127, z, 127))
    add(make_row("zero_sum", z, 0xFE, max_blk, 0xFE))
    add(make_row("zero_sum", [7] * 16 + [15] * 16, 0xFE, max_blk, 0xFE))  # +-4608/2 cancel
    add(make_row("zero_sum", [7, 15] * 16, 1, [7] * 32, 1))
    add(make_row("zero_sum", [7, 6, 15, 14] * 8, 200, [6, 7, 6, 7] * 8, 50))  # 12*8 + 8*12 - 12*8 - 8*12
    add(make_row("zero_sum", [3, 9, 9, 9] + [8] * 28, 127, [1, 1, 1, 1] + [0] * 28, 127))  # 3 - 1 - 1 - 1

    # 3. overflow with the right sign
    add(make_row("overflow_pos", max_blk, 0xFE, max_blk, 0xFE))
    add(make_row("overflow_pos", neg_max, 0xFE, neg_max, 0xFE))
    add(make_row("overflow_neg", neg_max, 0xFE, max_blk, 0xFE))
    add(make_row("overflow_neg", max_blk, 0xFE, neg_max, 0xFE))
    add(make_row("overflow_neg", [15] + [0] * 31, 0xFE, [7] + [0] * 31, 0xFE))

    # 4. ties and signed zero at the subnormal end
    # |V| / 2^-149 = s / den with den = 2^-(e+149); a tie is s/den == k + 1/2 exactly
    for e in range(-163, -149):
        den = 2 ** -(e + 149)
        for s in list(range(1, 64)) + [255, 257, 1023, 1025, 4095, 4097, 4321]:
            if (2 * s) % den or (2 * s // den) % 2 == 0:
                continue
            k = s // den
            sa, sb = split_exp(e)
            for sg in (1, -1):
                a, b = block_for_sum(sg * s)
                r = make_row("tie", a, sa, b, sb)
                m = r.expected & 0x7FFFFFFF
                kind = "signed_zero" if m == 0 else ("tie_sub_up" if m == k + 1 else "tie_sub_down")
                add(Row(kind, r.a, r.sa, r.b, r.sb, r.expected))
    for s, e in [(-1, -151), (-1, -200), (-4608, -163), (-3, -152), (1, -151), (4608, -163), (-1, -256),
                 (-4608, -256)]:
        a, b = block_for_sum(s)
        sa, sb = split_exp(e)
        add(make_row("signed_zero", a, sa, b, sb))

    # 5. exact normals
    add(make_row("normal_exact", [4, 1] + [0] * 30, 127, [1, 1] + [0] * 30, 127))  # S=5 -> 1.25
    for s in (1, -1, 5, -5, 4095, 4608, -4608):
        a, b = block_for_sum(s) if abs(s) != 4608 else ((max_blk if s > 0 else neg_max), max_blk)
        add(make_row("normal_exact", a, 127, b, 127))

    # 6. each code against each code, all lanes, unit scales
    for ca in range(16):
        for cb in range(16):
            add(make_row("code_pair", [ca] * 32, 127, [cb] * 32, 127))

    # 7. lane walk: one non-zero lane at each position (catches swapped/mis-wired lanes)
    for i in range(32):
        a, b = [0] * 32, [0] * 32
        a[i], b[i] = 7, 15
        add(make_row("lane", a, 127, b, 127))
        a, b = list(mixed), [0] * 32
        b[i] = (i % 7) + 1
        add(make_row("lane", a, 127 + (i % 3), b, 127))

    # 8. max |S| both signs
    add(make_row("max_s_pos", max_blk, 127, max_blk, 127))
    add(make_row("max_s_pos", neg_max, 127, neg_max, 127))
    add(make_row("max_s_neg", neg_max, 127, max_blk, 127))
    add(make_row("max_s_neg", max_blk, 120, neg_max, 140))

    # 9. boundary scale pairs
    one_a, one_b = block_for_sum(1)
    m3_a, m3_b = block_for_sum(-3)
    for sa in BOUNDARY_SCALES:
        for sb in BOUNDARY_SCALES:
            for a, b in [(max_blk, max_blk), (one_a, one_b), (m3_a, m3_b), (mixed, mixed_b)]:
                add(make_row("scale_pair", a, sa, b, sb))

    # 10. normal/subnormal boundary sweep: msb(S) + E from -152 to -124
    svals = [1, -1, 3, -3, 5, 7, 9, 255, -255, 1000, 4095, -4095, 4096, 4608, -4608]
    for s in svals:
        a, b = block_for_sum(s) if abs(s) != 4608 else ((max_blk if s > 0 else neg_max), max_blk)
        msb = abs(s).bit_length() - 1
        for t in range(-152, -123):
            sa, sb = split_exp(t - msb)
            add(make_row("sub_boundary", a, sa, b, sb))

    # 11. overflow boundary: msb(S) + E in {126, 127, 128}; 4095*2^116 is the largest reachable finite below 2^128
    for s in svals:
        a, b = block_for_sum(s) if abs(s) != 4608 else ((max_blk if s > 0 else neg_max), max_blk)
        msb = abs(s).bit_length() - 1
        for t in (126, 127, 128):
            e = t - msb
            if e + 256 <= 508:
                sa, sb = split_exp(e)
                add(make_row("overflow_ulp", a, sa, b, sb))
    return rows


# ---- random set -----------------------------------------------------------------------------------------------

def _scale(rng: random.Random) -> int:
    return rng.randint(100, 154) if rng.random() < 0.7 else rng.choice(BOUNDARY_SCALES)


def random_set(seed: int, n: int) -> list[Row]:
    rng = random.Random(seed)
    rows = []
    for _ in range(n):
        u = rng.random()
        if u < 0.5:
            kind = "uniform"
            a = [rng.randrange(16) for _ in range(32)]
            b = [rng.randrange(16) for _ in range(32)]
        elif u < 0.75:
            kind = "sparse"  # <= 4 non-zero elements in a; zeros are +0 or -0
            a = [rng.choice((0, 8)) for _ in range(32)]
            for i in rng.sample(range(32), rng.randint(0, 4)):
                a[i] = rng.choice([c for c in range(16) if c & 7])
            b = [rng.randrange(16) for _ in range(32)]
            if rng.random() < 0.5:
                a, b = b, a
        else:
            kind = "cancel"  # pairs of equal and opposite products, leftover lanes sparse
            a, b = [0] * 32, [0] * 32
            lanes = list(range(32))
            rng.shuffle(lanes)
            npairs = rng.randint(10, 16)
            for k in range(npairs):
                i, j = lanes[2 * k], lanes[2 * k + 1]
                ca, cb = rng.randrange(16), rng.randrange(16)
                a[i], b[i] = ca, cb
                if rng.random() < 0.5:
                    a[j], b[j] = ca ^ 8, cb
                else:
                    a[j], b[j] = ca, cb ^ 8
            for i in lanes[2 * npairs:]:
                if rng.random() < 0.3:
                    a[i], b[i] = rng.randrange(16), rng.randrange(16)
        rows.append(make_row(kind, a, _scale(rng), b, _scale(rng)))
    return rows


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="vectors/")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--random", type=int, default=100000)
    ap.add_argument("--set", default="mx4", choices=("mx4", "mx8", "fp32add", "tile"),
                    help="mx4 (default): mx_dot files; others: phase-3 sets (model/gen_vectors8.py)")
    ap.add_argument("--jobs", type=int, default=300, help="random tile jobs per format (--set tile)")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.set != "mx4":
        from model import gen_vectors8
        gen_vectors8.generate(out, args.set, args.seed, args.random, args.jobs)
        return
    d = directed_set()
    write_vec(out / "directed.vec", d, header="mx_dot directed vectors (model/gen_vectors.py directed_set)",
              comments=True)
    r = random_set(args.seed, args.random)
    write_vec(out / f"random_s{args.seed}.vec", r,
              header=f"mx_dot random vectors: --seed {args.seed} --random {args.random} (model/gen_vectors.py)")
    print(f"directed: {len(d)} lines; random_s{args.seed}: {len(r)} lines")


if __name__ == "__main__":
    main()
