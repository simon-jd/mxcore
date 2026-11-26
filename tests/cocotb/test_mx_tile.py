"""cocotb tests for rtl/mx_tile.sv (contracts/mx_tile.md section 5), FMT from the environment (0, 1, 2).
Expected C values come only from vectors/p3/tile_f<FMT>_*.tvec.

test_mx_tile_axi.py imports bus, jobs and contract_latency from this module.
"""
import os
import random
import sys
from pathlib import Path

import cocotb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench import HandshakeBench  # noqa: E402
from common import ROOT, read_tvec, timing  # noqa: E402
from model import mx8ref as m8  # noqa: E402
from model.mxref import pack_elems  # noqa: E402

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


def contract_latency(unit):
    return timing(unit, FMT)["latency"]


class TileBench(HandshakeBench):
    """One C result per accepted last k-step, compared word by word."""

    tail_cycles = 5
    pending_left = "{n} results never came out"

    def __init__(self, dut):
        spec = timing("mx_tile", FMT)
        super().__init__(dut, spec["latency"], spec["blocks_per_cycle"])

    def idle(self):
        d = self.dut
        d.in_valid.value = 0
        d.in_last.value = 0
        d.out_ready.value = 1
        d.a_blks.value = 0
        d.b_blks.value = 0

    def drive(self, txn):
        d = self.dut
        if txn is None:
            d.in_valid.value = 0
            return
        a, b, last, _ = txn
        d.in_valid.value = 1
        d.a_blks.value = a
        d.b_blks.value = b
        d.in_last.value = last

    def sample_out(self):
        return words(int(self.dut.out_c.value))

    def on_accept(self, txn):
        if txn[2]:
            self.pending.append(txn[3])

    def format_stall(self, out):
        return "out_c/out_valid changed under backpressure"

    def format_spurious(self, out):
        return "spurious result"

    def format_mismatch(self, exp, out):
        bad = [n for n in range(16) if exp[n] != out[n]]
        return (f"result #{len(self.got) - 1}: C[{bad[0] // 4}][{bad[0] % 4}] expected "
                f"{exp[bad[0]]:08x} got {out[bad[0]]:08x} ({len(bad)} words differ)")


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
            assert n <= tb.handshake_limit(), "no result"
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
    """The fold starts from +0: a -0 block result at k = 0 gives +0 in C, never -0.

    neg_zero_first is the directed job whose k = 0 block result is -0, so an accumulator
    that starts from -0 or from that first result cannot hide behind +0 + (-0) (review I14).
    """
    js = [j for j in jobs("directed") if j.kind == "neg_zero_first"]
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
    for s in st:
        await tb.accept(s, 0)
    for _ in range(6):
        await tb.cycle(None, 0)
    assert int(dut.out_valid.value) == 1 and not tb.got
    await tb.reset(2)
    await tb.send_all(steps(after))
    tb.check(1)
    assert tb.got[0][1] == after.c
