"""cocotb tests for rtl/mx_tile_axi.sv (contracts/mx_tile.md section 5: streams, CSR map, framing, SOFT_RESET).
Expected C values come only from vectors/p3/tile_f<FMT>_*.tvec."""
import os
import random
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge

sys.path.insert(0, str(Path(__file__).resolve().parent))
from axi import OKAY, SLVERR, AxiLiteMaster, AxisSink, AxisSource  # noqa: E402
from test_mx_tile import bus, jobs  # noqa: E402  (helpers only)

FMT = int(os.environ.get("FMT", "0"))
ID, CONFIG, CTRL, KMINUS1, STATUS, JOBS, ERR = 0x00, 0x04, 0x08, 0x0C, 0x10, 0x14, 0x18
RESET = {ID: 0x4D585431, CONFIG: FMT | (4 << 4) | (4 << 8), CTRL: 0, KMINUS1: 0, STATUS: 0, JOBS: 0, ERR: 0}


def beats(job, side, tlast=None):
    """A or B beats of one job; tlast(k) overrides the TLAST of step k (default: only on step KB-1)."""
    src = job.a if side == "a" else job.b
    out = []
    for k in range(job.kb):
        last = tlast(k) if tlast else int(k == job.kb - 1)
        out.append((bus([src[s][k] for s in range(4)]), last))
    return out


def cbeats(job):
    return [(w, int(n == 15)) for n, w in enumerate(job.c)]


class Env:
    def __init__(self, dut, p_ready=1.0, seed=0):
        self.dut = dut
        self.clk = dut.aclk
        self.rng = random.Random(seed)
        self.a = AxisSource(dut, "s_axis_a", self.clk, random.Random(seed + 1))
        self.b = AxisSource(dut, "s_axis_b", self.clk, random.Random(seed + 2))
        self.c = AxisSink(dut, "m_axis_c", self.clk, p_ready, random.Random(seed + 3))
        self.lite = AxiLiteMaster(dut, "s_axil", self.clk)

    async def start(self, enable=True):
        cocotb.start_soon(Clock(self.clk, 10, unit="ns").start())
        self.dut.aresetn.value = 0
        for _ in range(3):
            await RisingEdge(self.clk)
        self.dut.aresetn.value = 1
        cocotb.start_soon(self.c.run())
        if enable:
            assert await self.lite.write(CTRL, 1) == OKAY

    async def rd(self, addr):
        d, r = await self.lite.read(addr)
        assert r == OKAY, f"read {addr:#x}: resp {r}"
        return d

    async def job(self, job, gap_a=None, gap_b=None, set_k=True, tl_a=None, tl_b=None):
        if set_k:
            assert await self.lite.write(KMINUS1, job.kb - 1) == OKAY
        ta = cocotb.start_soon(self.a.send(beats(job, "a", tl_a), gap_a))
        tb = cocotb.start_soon(self.b.send(beats(job, "b", tl_b), gap_b))
        await ta
        await tb

    async def wait_beats(self, n, limit=5000):
        for _ in range(limit):
            if len(self.c.beats) >= n:
                break
            await RisingEdge(self.clk)
        for _ in range(3):
            await RisingEdge(self.clk)

    def check(self, js):
        exp = [b for j in js for b in cbeats(j)]
        assert not self.c.errors, self.c.errors[:5]
        got = self.c.beats
        for n, (e, g) in enumerate(zip(exp, got)):
            assert e == g, f"beat {n} (job {n // 16}, C[{n % 16 // 4}][{n % 4}]): expected {e} got {g}"
        assert len(got) == len(exp), f"got {len(got)} C beats, expected {len(exp)}"


@cocotb.test()
async def test_csr_reset_values(dut):
    env = Env(dut)
    await env.start(enable=False)
    for addr, val in RESET.items():
        assert await env.rd(addr) == val, f"{addr:#x}"


@cocotb.test()
async def test_csr_rw_and_strobes(dut):
    env = Env(dut)
    await env.start(enable=False)
    w = env.lite.write
    assert await w(KMINUS1, 0x3FF) == OKAY
    assert await env.rd(KMINUS1) == 0x3FF
    assert await w(KMINUS1, 0x00, strb=0x1) == OKAY
    assert await env.rd(KMINUS1) == 0x300
    assert await w(KMINUS1, 0x12, strb=0x1, aw_delay=3) == OKAY      # W before AW
    assert await env.rd(KMINUS1) == 0x312
    assert await w(KMINUS1, 0xFFFFFFFF, strb=0xC, w_delay=4) == OKAY  # AW before W; upper bytes have no fields
    assert await env.rd(KMINUS1) == 0x312
    assert await w(KMINUS1, 0, strb=0x2) == OKAY
    assert await env.rd(KMINUS1) == 0x012
    assert await w(CTRL, 1, strb=0x0) == OKAY                         # no strobe: no effect
    assert await env.rd(CTRL) == 0
    assert await w(CTRL, 1) == OKAY
    assert await env.rd(CTRL) == 1
    for ro in (ID, CONFIG, STATUS, JOBS):
        assert await w(ro, 0xFFFFFFFF) == OKAY
        assert await env.rd(ro) == RESET[ro], f"RO {ro:#x} changed"
    assert await w(ERR, 3) == OKAY                                    # W1C on clear bits: stays 0
    assert await env.rd(ERR) == 0


@cocotb.test()
async def test_csr_unmapped_slverr(dut):
    env = Env(dut)
    await env.start(enable=False)
    for addr in (0x1C, 0x20, 0x40, 0xFC):
        assert await env.lite.write(addr, 0x5A5A5A5A) == SLVERR, f"write {addr:#x}"
        _, r = await env.lite.read(addr)
        assert r == SLVERR, f"read {addr:#x}"
    assert await env.rd(ID) == RESET[ID]
    assert await env.lite.write(KMINUS1, 5) == OKAY


@cocotb.test()
async def test_latency(dut):
    """Contract section 7: the last A/B beats of a job taken in cycle c give the first C beat valid in cycle
    c+latency (m_axis_c_tready high), and the 16 beats then leave back to back."""
    from test_mx_tile import contract_latency
    lat = contract_latency("mx_tile_axi")
    js = [next(j for j in jobs("directed") if j.kb == kb) for kb in (1, 3)]
    env = Env(dut)
    await env.start()
    log = []

    async def watch():
        cyc = 0
        while True:
            await RisingEdge(env.clk)
            await ReadOnly()
            cyc += 1
            if int(dut.s_axis_a_tvalid.value) and int(dut.s_axis_a_tready.value) and int(dut.s_axis_a_tlast.value):
                log.append(("last", cyc))
            if int(dut.m_axis_c_tvalid.value) and int(dut.m_axis_c_tready.value):
                log.append(("c", cyc))

    cocotb.start_soon(watch())
    for j in js:
        await env.job(j)
        await env.wait_beats(16 * (js.index(j) + 1))
    env.check(js)
    for n in range(len(js)):
        t_last = [c for k, c in log if k == "last"][n]
        cs = [c for k, c in log if k == "c"][16 * n:16 * n + 16]
        assert cs[0] - t_last == lat, f"job {n}: first C beat {cs[0] - t_last} cycles after the last beats, " \
                                      f"contract says {lat}"
        assert cs == list(range(cs[0], cs[0] + 16)), f"job {n}: C beats not back to back: {cs}"


@cocotb.test()
async def test_jobs_directed(dut):
    js = jobs("directed")
    env = Env(dut)
    await env.start()
    for j in js:
        await env.job(j)
    await env.wait_beats(16 * len(js))
    env.check(js)
    assert await env.rd(JOBS) == len(js)
    assert await env.rd(STATUS) == 0
    assert await env.rd(ERR) == 0


@cocotb.test()
async def test_stream_skew(dut):
    js = jobs("random_s1")[:25]
    env = Env(dut, seed=5)
    await env.start()
    for j in js:
        await env.job(j, gap_a=lambda r: 0, gap_b=lambda r: r.randint(0, 5))
    for j in js[:5]:
        await env.job(j, gap_a=lambda r: r.randint(0, 5), gap_b=lambda r: 0)
    await env.wait_beats(16 * 30)
    env.check(js + js[:5])


@cocotb.test()
async def test_backpressure(dut):
    js = jobs("random_s1")[25:60]
    env = Env(dut, p_ready=0.5, seed=9)
    await env.start()
    g = lambda r: 0 if r.random() < 0.7 else r.randint(1, 3)  # noqa: E731
    for j in js:
        await env.job(j, gap_a=g, gap_b=g)
    await env.wait_beats(16 * len(js), limit=20000)
    env.check(js)
    assert await env.rd(JOBS) == len(js)


@cocotb.test()
async def test_enable_gating(dut):
    j1, j2 = [j for j in jobs("random_s1") if 2 <= j.kb <= 8][:2]
    env = Env(dut)
    await env.start(enable=False)
    assert await env.lite.write(KMINUS1, j1.kb - 1) == OKAY
    ta = cocotb.start_soon(env.a.send(beats(j1, "a")))
    tb = cocotb.start_soon(env.b.send(beats(j1, "b")))
    for _ in range(30):
        await RisingEdge(env.clk)
        await ReadOnly()
        assert int(dut.s_axis_a_tready.value) == 0 and int(dut.s_axis_b_tready.value) == 0, "accepted with ENABLE=0"
    await RisingEdge(env.clk)
    assert env.a.sent == 0 and env.b.sent == 0
    env.c.p_ready = 0.0
    assert await env.lite.write(CTRL, 1) == OKAY
    await ta
    await tb
    assert await env.lite.write(CTRL, 0) == OKAY                    # results still drain with ENABLE=0
    assert await env.rd(STATUS) == 2
    env.c.p_ready = 1.0
    await env.wait_beats(16)
    env.check([j1])
    assert await env.rd(STATUS) == 0
    # with ENABLE=0 a new job's beats are not taken
    n_a, n_b = env.a.sent, env.b.sent
    ta = cocotb.start_soon(env.a.send(beats(j2, "a")))
    tb = cocotb.start_soon(env.b.send(beats(j2, "b")))
    for _ in range(10):
        await RisingEdge(env.clk)
    assert (env.a.sent, env.b.sent) == (n_a, n_b)
    ta.cancel()
    tb.cancel()


@cocotb.test()
async def test_kminus1_latched(dut):
    rs = jobs("random_s1")
    j1 = next(j for j in rs if j.kb >= 6)
    j2 = next(j for j in rs if 2 <= j.kb <= 5)
    env = Env(dut, seed=11)
    await env.start()
    assert await env.lite.write(KMINUS1, j1.kb - 1) == OKAY
    slow = lambda r: 3  # noqa: E731
    ta = cocotb.start_soon(env.a.send(beats(j1, "a"), slow))
    tb = cocotb.start_soon(env.b.send(beats(j1, "b"), slow))
    while env.a.sent < 2:
        await RisingEdge(env.clk)
    assert await env.lite.write(KMINUS1, j2.kb - 1) == OKAY          # mid-job: applies to the next job
    assert await env.rd(STATUS) & 1 == 1
    await ta
    await tb
    await env.job(j2, set_k=False)
    await env.wait_beats(32)
    env.check([j1, j2])
    assert await env.rd(ERR) == 0


@cocotb.test()
async def test_tlast_error(dut):
    rs = [j for j in jobs("random_s1") if j.kb >= 3]
    j1, j2, j3 = rs[:3]
    env = Env(dut, seed=13)
    await env.start()
    await env.job(j1, tl_a=lambda k: int(k == 0))                     # A: early (step 0), none on KB-1
    assert await env.rd(ERR) == 1
    assert await env.lite.write(ERR, 1) == OKAY
    assert await env.rd(ERR) == 0
    await env.job(j2, tl_b=lambda k: 0)                               # B: late (missing on KB-1)
    assert await env.rd(ERR) == 2
    await env.job(j3, tl_a=lambda k: int(k == j3.kb - 2), tl_b=lambda k: 1)   # both
    assert await env.rd(ERR) == 3
    assert await env.lite.write(ERR, 2) == OKAY
    assert await env.rd(ERR) == 1
    await env.wait_beats(48)
    env.check([j1, j2, j3])                                            # framing is by KB: all jobs complete
    assert await env.rd(JOBS) == 3


@cocotb.test()
async def test_soft_reset_midjob(dut):
    rs = jobs("random_s1")
    done = next(j for j in rs if 2 <= j.kb <= 4)
    half = next(j for j in rs if j.kb >= 6)
    after = next(j for j in rs if 2 <= j.kb <= 6 and j is not done)
    env = Env(dut, p_ready=0.0, seed=17)
    await env.start()
    await env.job(done)                                                # finished; its C beats are held
    assert await env.lite.write(KMINUS1, half.kb - 1) == OKAY
    ta = cocotb.start_soon(env.a.send(beats(half, "a")[:3]))
    tb = cocotb.start_soon(env.b.send(beats(half, "b")[:3]))
    await ta
    await tb
    for _ in range(10):
        await RisingEdge(env.clk)
    assert await env.rd(STATUS) == 3
    env.c.allow_drop = True
    assert await env.lite.write(CTRL, 3) == OKAY                       # SOFT_RESET (with ENABLE: reset wins)
    for _ in range(3):
        await RisingEdge(env.clk)
    env.c.allow_drop = False
    assert await env.rd(CTRL) == 0
    assert await env.rd(STATUS) == 0
    assert await env.rd(JOBS) == 0
    assert await env.rd(KMINUS1) == half.kb - 1
    env.c.p_ready = 1.0
    for _ in range(40):
        await RisingEdge(env.clk)
    assert not env.c.beats, "beats of a dropped job"
    assert await env.lite.write(CTRL, 1) == OKAY
    await env.job(after)
    await env.wait_beats(16)
    env.check([after])
    assert await env.rd(JOBS) == 1
