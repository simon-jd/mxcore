"""Vector file I/O: the line formats of contracts/mx_dot.md ("Vector files") and contracts/mx_tile.md section 6.

One formatter and one width-checked parser for the hex fields of a line, one comment-aware line iterator, and a
reader and a writer per format:

- MXFP4 block pairs (`vectors/directed.vec`, `vectors/random_s*.vec`):
  `<a: 32 hex> <sa: 2> <b: 32> <sb: 2> <expected: 8>`
- MXFP8 block pairs (`vectors/p3/e4m3_*.vec`, `vectors/p3/e5m2_*.vec`): the same with 64-hex element fields
- fp32_add (`vectors/p3/fp32_add_*.vec`): `<x: 8> <y: 8> <z: 8>`
- tile jobs (`vectors/p3/tile_f<FMT>_*.tvec`): `j <KB>`, KB lines `k <a0> <sa0> .. <b3> <sb3>`, then
  `c <C00> .. <C33>`

Only MXFP4 files sit directly in vectors/: ../contracts/mx_dot.md defines every vectors/*.vec as one.

Fields are lowercase hex separated by one space. `#` starts a comment; blank and comment-only lines are skipped
wherever they appear, also between the lines of a tile job (as the SV reader in uvm/tile/mx_tile_pkg.sv does).
Benches and tests import their readers from here, not from the generators."""
from dataclasses import dataclass
from string import hexdigits

from model.mx8ref import pack8, unpack8
from model.mxref import pack_elems, unpack_elems

P3_DIR = "p3"                             # the phase-3 files live in vectors/p3/ (contracts/mx_tile.md section 6)
NAME = {1: "e4m3", 2: "e5m2"}             # MXFP8 block-pair file prefix per FMT
ELEM_HEX = {0: 32, 1: 64, 2: 64}          # hex digits of one 32-element block per FMT
VEC4 = (32, 2, 32, 2, 8)
VEC8 = (64, 2, 64, 2, 8)
ADD = (8, 8, 8)
KB_MAX = 1024                             # contracts/mx_tile.md section 5, KMINUS1
_HEX = frozenset(hexdigits)


@dataclass(frozen=True)
class Row:
    """One block pair: element codes a, b (32 each), scales sa, sb and the expected 32-bit result."""
    kind: str
    a: tuple
    sa: int
    b: tuple
    sb: int
    expected: int


@dataclass(frozen=True)
class Job:
    """One tile job."""
    kind: str
    a: tuple   # a[i][k] = (codes tuple, scale), row i of A
    b: tuple   # b[j][k] = (codes tuple, scale), column j of B
    c: tuple   # 16 words, C[i][j] at 4i+j

    @property
    def kb(self):
        return len(self.a[0])


# ---- fields and lines ------------------------------------------------------------------------------------------

def format_fields(values, widths) -> str:
    """Fixed-width lowercase hex fields separated by one space; ValueError if a value does not fit its width."""
    values, widths = tuple(values), tuple(widths)
    if len(values) != len(widths):
        raise ValueError(f"{len(values)} values for {len(widths)} fields")
    for v, w in zip(values, widths):
        if not 0 <= v < 1 << (4 * w):
            raise ValueError(f"value {v:#x} does not fit {w} hex digits")
    return " ".join(f"{v:0{w}x}" for v, w in zip(values, widths))


def parse_fields(fields, widths, where="") -> tuple:
    """Integers of hex fields (a list of strings); ValueError unless every field has exactly its width."""
    if len(fields) != len(widths) or any(len(x) != w or not _HEX.issuperset(x) for x, w in zip(fields, widths)):
        raise ValueError(f"bad fields{' in ' + where if where else ''}: {' '.join(fields)!r}, expected hex widths "
                         f"{widths}")
    return tuple(int(x, 16) for x in fields)


def split_line(line: str):
    """(fields, comment) of one line; fields is None for a blank or comment-only line."""
    body, _, comment = line.partition("#")
    body = body.strip()
    return (body.split(" ") if body else None), comment.strip()


def records(path):
    """(line number, fields, comment) for every line of path that has fields."""
    with open(path) as fh:
        for n, line in enumerate(fh, 1):
            fields, comment = split_line(line)
            if fields is not None:
                yield n, fields, comment


def parse_line(line: str, widths=VEC4):
    """Integers of one line; None for a blank or comment-only line."""
    fields, _ = split_line(line)
    return None if fields is None else parse_fields(fields, widths, repr(line))


def _read(path, widths) -> list:
    return [parse_fields(f, widths, f"{path}:{n}") for n, f, _ in records(path)]


def _write(path, header, legend, lines) -> None:
    with open(path, "w", newline="\n") as fh:
        for h in header.splitlines():
            fh.write(f"# {h}".rstrip() + "\n")
        fh.write(f"# {legend}\n")
        for line in lines:
            fh.write(line + "\n")


def _pack(fmt, codes) -> int:
    return pack_elems(list(codes)) if fmt == 0 else pack8(list(codes))


def _unpack(fmt, v) -> tuple:
    return tuple(unpack_elems(v) if fmt == 0 else unpack8(v))


# ---- block-pair files ------------------------------------------------------------------------------------------

def row_fields(fmt: int, r: Row) -> tuple:
    """The line of a Row as integers, as read_vec (fmt 0) or read_vec8 (fmt 1, 2) return it."""
    return (_pack(fmt, r.a), r.sa, _pack(fmt, r.b), r.sb, r.expected)


def _row_lines(fmt, rows, comments):
    widths = VEC4 if fmt == 0 else VEC8
    for r in rows:
        line = format_fields(row_fields(fmt, r), widths)
        yield f"{line}  # {r.kind}" if comments else line


def write_vec(path, rows, header: str = "", comments: bool = False) -> None:
    """MXFP4 block pairs (contracts/mx_dot.md)."""
    _write(path, header, "<a_elems> <a_scale> <b_elems> <b_scale> <expected>  (contracts/mx_dot.md)",
           _row_lines(0, rows, comments))


def read_vec(path) -> list[tuple[int, int, int, int, int]]:
    """MXFP4 block pairs: (a, sa, b, sb, expected) per line, a and b packed (mxref.unpack_elems)."""
    return _read(path, VEC4)


def write_vec8(path, rows, header: str = "", comments: bool = False) -> None:
    """MXFP8 block pairs (contracts/mx_tile.md section 6)."""
    _write(path, header, "<a_elems> <a_scale> <b_elems> <b_scale> <expected>  (contracts/mx_tile.md section 6)",
           _row_lines(1, rows, comments))


def read_vec8(path) -> list[tuple[int, int, int, int, int]]:
    """MXFP8 block pairs: (a, sa, b, sb, expected) per line, a and b packed (mx8ref.unpack8)."""
    return _read(path, VEC8)


# ---- fp32_add --------------------------------------------------------------------------------------------------

def write_add(path, triples, header: str = "") -> None:
    _write(path, header, "<x> <y> <z = fp32_add_rne(x, y)>  (contracts/mx_tile.md section 6)",
           (format_fields(t, ADD) for t in triples))


def read_add(path) -> list[tuple[int, int, int]]:
    return _read(path, ADD)


# ---- tile jobs -------------------------------------------------------------------------------------------------

def _job_lines(fmt, jobs):
    blk = (ELEM_HEX[fmt], 2) * 8
    for j in jobs:
        yield f"j {j.kb}  # {j.kind}"
        for k in range(j.kb):
            vals = []
            for codes, scale in [j.a[i][k] for i in range(4)] + [j.b[i][k] for i in range(4)]:
                vals += [_pack(fmt, codes), scale]
            yield "k " + format_fields(vals, blk)
        yield "c " + format_fields(j.c, (8,) * 16)


def write_tvec(path, fmt: int, jobs, header: str = "") -> None:
    _write(path, header, f"FMT {fmt}: j <KB>; k <a0> <sa0> .. <a3> <sa3> <b0> <sb0> .. <b3> <sb3>; c <C00> .. <C33>"
           "  (contracts/mx_tile.md section 6)", _job_lines(fmt, jobs))


def read_tvec(path) -> list[Job]:
    """Tile jobs. The element width (32 hex: FMT 0, 64 hex: FMT 1 or 2) is taken from the first k line, and every
    field of every line is checked against its width. A job's kind is the comment of its j line."""
    jobs = []
    it = records(path)
    ew = None

    def take(tag, nfields):
        n, f, _ = next(it, (None, None, None))
        if f is None:
            raise ValueError(f"{path}: file ends inside a job, expected a '{tag}' line")
        if f[0] != tag or len(f) != nfields:
            raise ValueError(f"{path}:{n}: expected a '{tag}' line with {nfields - 1} fields")
        return n, f[1:]

    for n, f, comment in it:
        if f[0] != "j" or len(f) != 2 or not f[1].isdigit() or not 1 <= int(f[1]) <= KB_MAX:
            raise ValueError(f"{path}:{n}: expected 'j <KB>' with KB in 1..{KB_MAX}")
        kb = int(f[1])
        a = [[] for _ in range(4)]
        b = [[] for _ in range(4)]
        for _ in range(kb):
            n, g = take("k", 17)
            if ew is None:
                ew = len(g[0])
                if ew not in (ELEM_HEX[0], ELEM_HEX[1]):
                    raise ValueError(f"{path}:{n}: element field of {ew} hex digits")
            v = parse_fields(g, (ew, 2) * 8, f"{path}:{n}")
            for s in range(8):
                (a if s < 4 else b)[s % 4].append((_unpack(0 if ew == ELEM_HEX[0] else 1, v[2 * s]), v[2 * s + 1]))
        n, g = take("c", 17)
        jobs.append(Job(comment, tuple(map(tuple, a)), tuple(map(tuple, b)), parse_fields(g, (8,) * 16,
                                                                                          f"{path}:{n}")))
    return jobs
