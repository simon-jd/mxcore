"""cocotb tests for rtl/mx_tile.sv (contracts/mx_tile.md section 5), FMT from the environment (0, 1, 2).
Expected C values come only from vectors/p3/tile_f<FMT>_*.tvec."""
import os
import random
import sys
from collections import deque
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from model import mx8ref as m8  # noqa: E402
from model.mxref import pack_elems  # noqa: E402
from model.vecio import read_tvec  # noqa: E402

FMT = int(os.environ.get("FMT", "0"))
EW = 128 if FMT == 0 else 256
BW = EW + 8


def jobs(kind):
    return read_tvec(ROOT / "vectors" / "p3" / f"tile_f{FMT}_{kind}.tvec")


def bus(blocks):
    v = 0
    for s, (codes, scale) in enumerate(blocks):
        e = pack_elems(list(codes)) if FMT == 0 else m8.pack8(list(codes))
        v |= ((scale << EW) | e) << (s * BW)
    return v


def steps(job):
    """k-steps of one job: (a_blks, b_blks, last, C or None)."""
    out = []
    for k in range(job.kb):
        a = bus([job.a[i][k] for i in range(4)])
        b = bus([job.b[j][k] for j in range(4)])
        last = k == job.kb - 1
        out.append((a, b, int(last), job.c if last else None))
    return out


def all_steps(js):
    return [s for j in js for s in steps(j)]


def words(v):
    return tuple((v >> (32 * n)) & 0xFFFFFFFF for n in range(16))


class TileBench:
    """Driver + monitor + in-order scoreboard of whole C results. Drives after each rising edge, samples in ReadOnly."""

    def __init__(self, dut):
        self.dut = dut
        self.pending = deque()
        self.got = []
        self.errors = []
        self.prev_stall = None
        self.in_reset = False
        self.cycles_since_reset = None

    async def start(self):
        d = self.dut
        d.in_valid.value = 0
        d.in_last.value = 0
        d.out_ready.value = 1
        d.a_blks.value = 0
        d.b_blks.value = 0
        cocotb.start_soon(Clock(d.clk, 10, unit="ns").start())
        await self.reset(3)

    async def reset(self, cycles):
        self.in_reset = True
        for _ in range(cycles):
            await self.cycle(None, 1)
        self.in_reset = False
        self.pending.clear()
        self.prev_stall = None
        self.cycles_since_reset = 0

    async def cycle(self, drive, out_ready):
        await RisingEdge(self.dut.clk)
        d = self.dut
        d.rst_n.value = 0 if self.in_reset else 1
        if drive is None:
            d.in_valid.value = 0
        else:
            a, b, last, _ = drive
            d.in_valid.value = 1
            d.a_blks.value = a
            d.b_blks.value = b
            d.in_last.value = last
        d.out_ready.value = out_ready
        await ReadOnly()
        in_ready = int(d.in_ready.value)
        out_valid = int(d.out_valid.value)
        out = words(int(d.out_c.value)) if out_valid else None

        if self.in_reset or self.cycles_since_reset == 0:
            if out_valid:
                self.errors.append("out_valid high during/just after reset")
        if self.in_reset:
            if in_ready:
                self.errors.append("in_ready high during reset")
            return False
        if self.cycles_since_reset is not None:
            self.cycles_since_reset += 1

        if self.prev_stall is not None and (not out_valid or out != self.prev_stall):
            self.errors.append("out_c/out_valid changed under backpressure")
        self.prev_stall = out if (out_valid and not out_ready) else None

        if out_valid and out_ready:
            if not self.pending:
                self.errors.append("spurious result")
            else:
                exp = self.pending.popleft()
                self.got.append((exp, out))
                if exp != out and len(self.errors) < 10:
                    bad = [n for n in range(16) if exp[n] != out[n]]
                    self.errors.append(f"result #{len(self.got) - 1}: C[{bad[0] // 4}][{bad[0] % 4}] expected "
                                       f"{exp[bad[0]]:08x} got {out[bad[0]]:08x} ({len(bad)} words differ)")
        accepted = drive is not None and in_ready == 1
        if accepted and drive[2]:
            self.pending.append(drive[3])
        return accepted

    async def send_all(self, st, p_valid=1.0, p_ready=1.0, rng=None):
        rng = rng or random.Random(0)
        i = 0
        while i < len(st):
            drive = st[i] if rng.random() < p_valid else None
            if await self.cycle(drive, int(rng.random() < p_ready)):
                i += 1
        await self.drain()

    async def drain(self, limit=2000):
        for _ in range(limit):
            if not self.pending:
                break
            await self.cycle(None, 1)
        for _ in range(5):
            await self.cycle(None, 1)

    def check(self, n):
        assert not self.errors, "\n".join(self.errors[:10])
        assert not self.pending, f"{len(self.pending)} results never came out"
        assert len(self.got) == n, f"got {len(self.got)} results, expected {n}"


def contract_latency(unit):
    sys.path.insert(0, str(ROOT / "tools"))
    from synth_metrics import timing
    return timing(unit, FMT)["latency"]


@cocotb.test()
async def test_latency(dut):
    """Contract section 7: the last k-step of a job accepted in cycle c gives out_valid with its C in cycle c+latency
    (no backpressure), and not earlier; checked for a KB = 1 job and a KB = 3 job."""
    lat = contract_latency("mx_tile")
    tb = TileBench(dut)
    await tb.start()
    for kb in (1, 3):
        job = next(j for j in jobs("directed") if j.kb == kb)
        st = steps(job)
        for s in st[:-1]:
            assert await tb.cycle(s, 1)
        assert await tb.cycle(st[-1], 1), "in_ready low with the tile idle"
        n = 0
        while not int(dut.out_valid.value):
            n += 1
            assert n <= 3 * lat, "no result"
            await tb.cycle(None, 1)
        assert n == lat, f"KB={kb}: out_valid {n} cycles after the last k-step, contract says {lat}"
        await tb.drain()
    tb.check(2)


@cocotb.test()
async def test_tile_directed(dut):
    js = jobs("directed")
    tb = TileBench(dut)
    await tb.start()
    await tb.send_all(all_steps(js))
    tb.check(len(js))
    dut._log.info("FMT=%d directed: %d jobs bit-exact", FMT, len(js))


@cocotb.test()
async def test_tile_random_backpressure(dut):
    js = jobs("random_s1")
    tb = TileBench(dut)
    await tb.start()
    await tb.send_all(all_steps(js), p_valid=0.7, p_ready=0.7, rng=random.Random(7))
    tb.check(len(js))
    dut._log.info("FMT=%d random+backpressure: %d jobs bit-exact", FMT, len(js))


@cocotb.test()
async def test_tile_back_to_back(dut):
    """in_valid and out_ready always high: every k-step is accepted on consecutive cycles, including the first step of
    each job right after the previous job's last (accumulation of the next job overlaps the drain), and KB = 1 jobs."""
    d = [j for j in jobs("directed") if j.kind.startswith("kb1")]
    js = jobs("random_s1")[:20] + d * 6 + jobs("random_s1")[20:30]
    st = all_steps(js)
    tb = TileBench(dut)
    await tb.start()
    for n, s in enumerate(st):
        ok = await tb.cycle(s, 1)
        assert ok, f"k-step {n} not accepted on its cycle (in_ready low with out_ready high)"
    await tb.drain()
    tb.check(len(js))


@cocotb.test()
async def test_tile_signed_zero(dut):
    """The fold starts from +0: -0 block results give +0 in C, never -0."""
    js = [j for j in jobs("directed") if j.kind.startswith("neg_zero")]
    assert js and any(w == 0 for j in js for w in j.c)
    assert not any(w == 0x80000000 for j in js for w in j.c)
    tb = TileBench(dut)
    await tb.start()
    await tb.send_all(all_steps(js) * 2, p_valid=0.6, p_ready=0.6, rng=random.Random(3))
    tb.check(2 * len(js))


@cocotb.test()
async def test_tile_reset_midjob(dut):
    """Reset with one job half accumulated and a finished result waiting: both are dropped; the next job starts from
    +0."""
    rs = jobs("random_s1")
    done = next(j for j in jobs("directed") if j.kb == 1)
    half = next(j for j in rs if j.kb >= 6)
    after = next(j for j in rs if j.kb >= 3 and j is not half)
    tb = TileBench(dut)
    await tb.start()
    st = steps(done) + steps(half)[:4]
    i = 0
    while i < len(st):
        if await tb.cycle(st[i], 0):
            i += 1
    for _ in range(6):
        await tb.cycle(None, 0)
    assert int(dut.out_valid.value) == 1 and not tb.got
    await tb.reset(2)
    await tb.send_all(steps(after))
    tb.check(1)
    assert tb.got[0][1] == after.c
