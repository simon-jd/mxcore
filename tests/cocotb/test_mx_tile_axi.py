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
from bench import HANDSHAKE_LATENCY_MULTIPLIER  # noqa: E402
from test_mx_tile import bus, jobs, contract_latency  # noqa: E402  (helpers only)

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
        limit = contract_latency("mx_tile_axi") * HANDSHAKE_LATENCY_MULTIPLIER
        self.a = AxisSource(dut, "s_axis_a", self.clk, random.Random(seed + 1), limit)
        self.b = AxisSource(dut, "s_axis_b", self.clk, random.Random(seed + 2), limit)
        self.c = AxisSink(dut, "m_axis_c", self.clk, p_ready, random.Random(seed + 3))
        self.lite = AxiLiteMaster(dut, "s_axil", self.clk, limit)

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
    """I2: a presented C packet survives SOFT_RESET (16 beats, TLAST); a job still in the tile is dropped.
    TVALID stays high while the sink holds TREADY low. BUSY clears, OUT_PENDING stays 1 until TLAST, and JOBS
    counts the surviving packet only when its 16th beat transfers after the pulse."""
    rs = jobs("random_s1")
    done = next(j for j in rs if 2 <= j.kb <= 4)
    half = next(j for j in rs if j.kb >= 6)
    after = next(j for j in rs if 2 <= j.kb <= 6 and j is not done)
    env = Env(dut, p_ready=0.0, seed=17)
    await env.start()
    await env.job(done)                                                # finished; its C packet is held (TVALID high)
    assert await env.lite.write(KMINUS1, half.kb - 1) == OKAY
    ta = cocotb.start_soon(env.a.send(beats(half, "a")[:3]))
    tb = cocotb.start_soon(env.b.send(beats(half, "b")[:3]))
    await ta
    await tb
    for _ in range(10):
        await RisingEdge(env.clk)
    assert await env.rd(STATUS) == 3                                   # BUSY and OUT_PENDING
    held = None
    await RisingEdge(env.clk)
    await ReadOnly()
    assert int(dut.m_axis_c_tvalid.value) == 1
    held = (int(dut.m_axis_c_tdata.value), int(dut.m_axis_c_tlast.value))
    assert await env.lite.write(CTRL, 3) == OKAY                       # SOFT_RESET (ENABLE in the write is cleared)
    await RisingEdge(env.clk)
    await ReadOnly()
    assert int(dut.m_axis_c_tvalid.value) == 1, "SOFT_RESET withdrew a stalled TVALID"
    assert (int(dut.m_axis_c_tdata.value), int(dut.m_axis_c_tlast.value)) == held, "C beat changed across SOFT_RESET"
    assert await env.rd(CTRL) == 0
    assert await env.rd(STATUS) == 2, "BUSY clear, OUT_PENDING until the surviving TLAST"
    assert await env.rd(JOBS) == 0
    assert await env.rd(KMINUS1) == half.kb - 1
    dut._log.info("SOFT_RESET held packet: TDATA=%08x TLAST=%d STATUS=%d JOBS=%d",
                  held[0], held[1], 2, 0)
    env.c.p_ready = 1.0
    await env.wait_beats(16)
    env.check([done])                                                  # the 16 beats, TLAST on the last; half is gone
    assert await env.rd(JOBS) == 1
    assert await env.rd(STATUS) == 0
    assert not env.c.errors, env.c.errors[:3]
    assert await env.lite.write(CTRL, 1) == OKAY
    await env.job(after)
    await env.wait_beats(32)
    env.check([done, after])
    assert await env.rd(JOBS) == 2


@cocotb.test()
async def test_soft_reset_pulse_tlast(dut):
    """I2: the 16th beat of a presented packet may transfer in the pulse cycle, with TLAST, and JOBS does not
    count it. The write commits on one edge; soft_reset is high for the next cycle; the datapath updates on the
    edge that ends that cycle (contract section 5)."""
    done = next(j for j in jobs("directed") if j.kb == 1)
    env = Env(dut, p_ready=1.0)
    await env.start()
    await env.job(done)
    for _ in range(80):
        await RisingEdge(env.clk)
        if len(env.c.beats) >= 15:
            break
    assert len(env.c.beats) == 15, f"expected the packet held before its TLAST, got {len(env.c.beats)} beats"
    env.c.p_ready = 0.0
    await RisingEdge(env.clk)                                          # sink drops TREADY; the 16th beat stays offered
    await ReadOnly()
    assert int(dut.m_axis_c_tvalid.value) == 1 and int(dut.m_axis_c_tlast.value) == 1
    await RisingEdge(env.clk)                                          # leave ReadOnly before driving TREADY
    env.c.external_ready = True
    env.c.ready.value = 0
    # Bit-bang CTRL so TREADY rises on the commit edge, before the sink's ReadOnly in the pulse cycle.
    # RisingEdge resumes before the NBA, so soft_reset is visible only at the following ReadOnly; driving
    # there is illegal and one edge later is the edge that must already see TREADY.
    await RisingEdge(env.clk)
    dut.s_axil_awaddr.value = CTRL
    dut.s_axil_awvalid.value = 1
    dut.s_axil_wdata.value = 2
    dut.s_axil_wstrb.value = 0xF
    dut.s_axil_wvalid.value = 1
    dut.s_axil_bready.value = 1
    await ReadOnly()
    assert int(dut.s_axil_awready.value) == 1 and int(dut.s_axil_wready.value) == 1
    await RisingEdge(env.clk)                                          # AW/W accepted; do_wr is true afterwards
    await RisingEdge(env.clk)                                          # commit edge: soft_reset pulses next
    env.c.ready.value = 1
    dut.s_axil_awvalid.value = 0
    dut.s_axil_wvalid.value = 0
    await ReadOnly()
    assert int(dut.soft_reset.value) == 1, "TREADY was not armed for the SOFT_RESET pulse"
    assert int(dut.m_axis_c_tvalid.value) == 1 and int(dut.m_axis_c_tlast.value) == 1
    await RisingEdge(env.clk)                                          # pulse ends: 16th beat transfers, not counted
    dut.s_axil_bready.value = 0
    await ReadOnly()
    assert int(dut.m_axis_c_tvalid.value) == 0, "packet did not complete on the pulse"
    assert int(dut.jobs.value) == 0, "a 16th beat in the pulse cycle was counted"
    assert len(env.c.beats) == 16, f"pulse TLAST beat was not collected, got {len(env.c.beats)}"
    st = await env.rd(STATUS)
    dut._log.info("SOFT_RESET pulse TLAST: 16 beats, JOBS=%d BUSY=%d OUT_PENDING=%d STATUS=%d",
                  int(dut.jobs.value), st & 1, (st >> 1) & 1, st)
    assert await env.rd(JOBS) == 0
    assert st == 0                                                     # reseed c_v && !job_sent is 0
    env.check([done])


@cocotb.test()
async def test_soft_reset_streaming(dut):
    """I2 Reproduce: SOFT_RESET after 5 of 16 C beats, with TREADY high, so a non-16th beat transfers in the
    pulse and the packet continues through TLAST. JOBS counts that packet when its 16th beat goes afterwards."""
    rs = [j for j in jobs("random_s1") if 2 <= j.kb <= 6]
    job, job2 = rs[0], rs[1]
    env = Env(dut, p_ready=1.0, seed=23)
    await env.start()
    pulse = {}

    async def watch_pulse():
        while True:
            await RisingEdge(env.clk)
            await ReadOnly()
            if int(dut.soft_reset.value) == 1:
                pulse["v"] = int(dut.m_axis_c_tvalid.value)
                pulse["r"] = int(dut.m_axis_c_tready.value)
                pulse["beat"] = int(dut.beat.value)
                return

    cocotb.start_soon(watch_pulse())
    await env.job(job)
    for _ in range(200):
        if len(env.c.beats) >= 5:
            break
        await RisingEdge(env.clk)
    assert len(env.c.beats) >= 5, f"packet did not present 5 beats, got {len(env.c.beats)}"
    assert await env.lite.write(CTRL, 2) == OKAY
    for _ in range(20):
        if pulse:
            break
        await RisingEdge(env.clk)
    assert pulse, "SOFT_RESET pulse was not observed"
    assert pulse["v"] == 1 and pulse["r"] == 1 and pulse["beat"] != 15, (
        f"pulse was not a non-16th beat with TREADY high: TVALID={pulse['v']} TREADY={pulse['r']} beat={pulse['beat']}")
    dut._log.info("SOFT_RESET streaming: TVALID=%d TREADY=%d beat=%d in the pulse cycle (TVALID=1, TREADY=1 and beat != 15)",
                  pulse["v"], pulse["r"], pulse["beat"])
    await env.wait_beats(16)
    env.check([job])
    assert not env.c.errors, env.c.errors[:3]
    assert await env.rd(JOBS) == 1
    assert await env.rd(STATUS) == 0
    assert await env.rd(CTRL) == 0
    assert await env.lite.write(CTRL, 1) == OKAY
    await env.job(job2)
    await env.wait_beats(32)
    env.check([job, job2])
    assert await env.rd(JOBS) == 2


@cocotb.test()
async def test_aresetn_gates_valid(dut):
    """I1: TVALID, BVALID and RVALID are low while aresetn is low, before the resetting edge, and a C beat does
    not transfer. Gating with the datapath reset would also kill a SOFT_RESET packet; aresetn is the only reset."""
    done = next(j for j in jobs("directed") if j.kb == 1)
    env = Env(dut, p_ready=0.0)
    await env.start()
    await env.job(done)
    for _ in range(40):
        await RisingEdge(env.clk)
        await ReadOnly()
        if int(dut.m_axis_c_tvalid.value):
            break
    else:
        raise AssertionError("C packet was not presented")
    # Hold a read response and a write response so RVALID and BVALID stay high.
    await RisingEdge(env.clk)
    dut.s_axil_araddr.value = STATUS
    dut.s_axil_arvalid.value = 1
    dut.s_axil_rready.value = 0
    saw_r = False
    for _ in range(6):
        await RisingEdge(env.clk)
        await ReadOnly()
        if int(dut.s_axil_rvalid.value):
            saw_r = True
            break
    await RisingEdge(env.clk)                                          # leave ReadOnly before the next drive
    assert saw_r, "RVALID did not rise"
    dut.s_axil_arvalid.value = 0
    dut.s_axil_awaddr.value = KMINUS1
    dut.s_axil_awvalid.value = 1
    dut.s_axil_wdata.value = 1
    dut.s_axil_wstrb.value = 0xF
    dut.s_axil_wvalid.value = 1
    dut.s_axil_bready.value = 0
    saw_b = False
    for _ in range(8):
        await RisingEdge(env.clk)
        await ReadOnly()
        if int(dut.s_axil_bvalid.value):
            saw_b = True
            break
    await RisingEdge(env.clk)
    assert saw_b, "BVALID did not rise"
    dut.s_axil_awvalid.value = 0
    dut.s_axil_wvalid.value = 0
    await ReadOnly()
    assert int(dut.m_axis_c_tvalid.value) == 1
    assert int(dut.s_axil_rvalid.value) == 1, "RVALID did not stay high"
    assert int(dut.s_axil_bvalid.value) == 1, "BVALID did not stay high"
    n0 = len(env.c.beats)
    env.c.allow_drop = True                                            # aresetn may withdraw the stalled beat
    env.c.p_ready = 1.0                                                # TREADY high: the beat must still not transfer
    await RisingEdge(env.clk)
    dut.aresetn.value = 0
    await ReadOnly()                                                   # resetting edge has not happened yet
    assert int(dut.m_axis_c_tvalid.value) == 0, "TVALID high during aresetn"
    assert int(dut.s_axil_bvalid.value) == 0, "BVALID high during aresetn"
    assert int(dut.s_axil_rvalid.value) == 0, "RVALID high during aresetn"
    await RisingEdge(env.clk)
    await ReadOnly()
    assert len(env.c.beats) == n0, "a C beat transferred during aresetn"
    for _ in range(2):
        await RisingEdge(env.clk)
    dut.aresetn.value = 1
    dut.s_axil_arvalid.value = 0
    dut.s_axil_awvalid.value = 0
    dut.s_axil_wvalid.value = 0
    dut.s_axil_bready.value = 0
    dut.s_axil_rready.value = 0


@cocotb.test()
async def test_soft_reset_clears_err(dut):
    """I10: a TLAST error is sticky until SOFT_RESET, which clears ERR."""
    j = next(j for j in jobs("random_s1") if j.kb >= 3)
    env = Env(dut, p_ready=1.0, seed=21)
    await env.start()
    await env.job(j, tl_a=lambda k: 0)                                 # A TLAST missing on KB-1
    await env.wait_beats(16)                                           # drain C so the reset is only about ERR
    assert await env.rd(ERR) == 1
    assert await env.rd(JOBS) == 1
    assert await env.rd(STATUS) == 0
    assert await env.lite.write(CTRL, 2) == OKAY
    for _ in range(3):
        await RisingEdge(env.clk)
    assert await env.rd(ERR) == 0, "SOFT_RESET left ERR set"
    assert await env.rd(JOBS) == 0
    assert await env.rd(CTRL) == 0


@cocotb.test()
async def test_status_latency_window(dut):
    """I11: after the last k-step is taken and before the serializer presents C, a STATUS read returns
    OUT_PENDING=1 and BUSY=0. OUT_PENDING defined as serializer-busy (c_v) is 0 for this whole window."""
    j = next(j for j in jobs("directed") if j.kb == 1)
    env = Env(dut, p_ready=0.0)
    await env.start()
    found = {}

    async def read_status_in_window():
        # Sample TVALID/TREADY before the edge that takes them, then drive AR in the Active phase of that
        # cycle. The first C beat is still latency-1 cycles away (contract section 7).
        while True:
            await ReadOnly()
            take = (int(dut.s_axis_a_tvalid.value) and int(dut.s_axis_a_tready.value)
                    and int(dut.s_axis_a_tlast.value))
            await RisingEdge(env.clk)
            if take:
                break
        dut.s_axil_araddr.value = STATUS
        dut.s_axil_arvalid.value = 1
        dut.s_axil_rready.value = 0
        await ReadOnly()
        found["at_ar"] = (int(dut.m_axis_c_tvalid.value), int(dut.out_pending.value), int(dut.busy.value),
                          int(dut.s_axil_arready.value))
        await RisingEdge(env.clk)                                      # AR accepted; RDATA is registered
        await RisingEdge(env.clk)
        await ReadOnly()
        found["rdata"] = int(dut.s_axil_rdata.value) if int(dut.s_axil_rvalid.value) else None
        await RisingEdge(env.clk)                                      # leave ReadOnly before dropping AR/RREADY
        dut.s_axil_arvalid.value = 0
        dut.s_axil_rready.value = 1
        await RisingEdge(env.clk)
        dut.s_axil_rready.value = 0

    cocotb.start_soon(read_status_in_window())
    await env.job(j)
    for _ in range(20):
        if "rdata" in found:
            break
        await RisingEdge(env.clk)
    assert "rdata" in found, "STATUS read did not complete"
    tvalid, pending, busy, arready = found["at_ar"]
    dut._log.info("latency window at AR: TVALID=%d OUT_PENDING=%d BUSY=%d STATUS=%s",
                  tvalid, pending, busy, found["rdata"])
    assert arready == 1, "AR was not accepted in the latency window"
    assert tvalid == 0, "AR handshake was already at the serializer"
    assert pending == 1 and busy == 0
    assert found["rdata"] == 2, f"STATUS read in the latency window returned {found['rdata']}"
    env.c.p_ready = 1.0
    await env.wait_beats(16)
    env.check([j])


@cocotb.test()
async def test_csr_reset_after_write(dut):
    """I12: aresetn restores every register after non-zero values, not only from a zero initial state.
    done_once in the property module is cleared by the same reset (I4)."""
    j = next(j for j in jobs("directed") if j.kb == 1)
    env = Env(dut, p_ready=1.0)
    await env.start()
    assert await env.lite.write(ERR, 3) == OKAY                        # W1C, so the later check does not depend on reset init
    assert await env.rd(ERR) == 0
    await env.job(j, tl_a=lambda k: 0)                                 # KB=1, A TLAST missing: ERR[0], job completes
    await env.wait_beats(16)
    assert await env.rd(ERR) == 1
    assert await env.lite.write(KMINUS1, 0x2A5) == OKAY
    assert await env.rd(KMINUS1) == 0x2A5
    assert await env.rd(CTRL) == 1
    assert int(dut.u_props.done_once.value) == 1, "job completion did not set done_once"
    dut.aresetn.value = 0
    for _ in range(3):
        await RisingEdge(env.clk)
    dut.aresetn.value = 1
    for _ in range(2):
        await RisingEdge(env.clk)
    assert int(dut.u_props.done_once.value) == 0, "done_once was not cleared by aresetn"
    for addr, val in RESET.items():
        got = await env.rd(addr)
        assert got == val, f"{addr:#x} after aresetn: {got:#x}, reset value {val:#x}"


@cocotb.test()
async def test_full_rate(dut):
    """I13: with a source that holds TVALID high (gap 0) and TREADY high, a KB>=16 job is accepted every cycle.
    That is 16 block dots per cycle, contract section 7. A join that accepts every other cycle fails."""
    j = next(j for j in jobs("random_s1") if j.kb >= 32)
    env = Env(dut, p_ready=1.0, seed=4)
    await env.start()
    takes = []
    cyc = 0

    async def watch():
        # ReadOnly sees the values the next edge will accept, so the last beat is counted too.
        nonlocal cyc
        while True:
            await ReadOnly()
            cyc += 1
            if int(dut.s_axis_a_tvalid.value) and int(dut.s_axis_a_tready.value):
                takes.append(cyc)
            await RisingEdge(env.clk)

    cocotb.start_soon(watch())
    await env.job(j, gap_a=lambda r: 0, gap_b=lambda r: 0)
    await env.wait_beats(16)
    env.check([j])
    assert len(takes) == j.kb, f"{len(takes)} accepts, job has KB={j.kb}"
    span = takes[-1] - takes[0]
    dut._log.info("full rate: KB=%d first take cyc %d last %d span %d", j.kb, takes[0], takes[-1], span)
    assert span == j.kb - 1, f"KB={j.kb} accepted over {span + 1} cycles, section 7 requires one k-step per cycle"


@cocotb.test()
async def test_long_kb(dut):
    """I15: KB=100 and KB=1024 reach the framing logic (KMINUS1[9:6] is part of the latched length)."""
    js = [next(j for j in jobs("random_s1") if j.kind == f"kb{kb}") for kb in (100, 1024)]
    env = Env(dut, p_ready=1.0, seed=8)
    await env.start()
    for j in js:
        assert j.kb in (100, 1024)
        await env.job(j, gap_a=lambda r: 0, gap_b=lambda r: 0)
    await env.wait_beats(32, limit=20000)
    env.check(js)
    assert await env.rd(JOBS) == 2
    assert await env.rd(ERR) == 0
    dut._log.info("long KB: %s jobs, JOBS=%d", [j.kb for j in js], 2)
