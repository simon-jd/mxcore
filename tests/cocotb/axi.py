"""Small AXI4-Stream source/sink and AXI4-Lite master for cocotb (written here; no external AXI library).
All drive after a rising edge and sample handshakes in ReadOnly, so a transfer happens at the next rising edge.

Every wait for TREADY or a response is bounded (review I16, the same multiplier as bench.py). A gap of 0 keeps
TVALID high and presents the next beat on the handshake edge, so the source can run at one beat per cycle
(contract section 7). A non-zero gap is that many cycles with TVALID low before the beat.
"""
import random

from cocotb.triggers import ReadOnly, RisingEdge

from bench import HANDSHAKE_LATENCY_MULTIPLIER

OKAY, SLVERR = 0, 2
# Slowest mx_tile_axi latency in contract section 7. Callers pass the FMT's own latency * the multiplier.
DEFAULT_LIMIT = 6 * HANDSHAKE_LATENCY_MULTIPLIER


def sig(dut, prefix, name):
    return getattr(dut, f"{prefix}_{name}")


class AxisSource:
    """Sends (tdata, tlast) beats. gap(rng) gives idle cycles before each beat (0 = full rate)."""

    def __init__(self, dut, prefix, clk, rng=None, limit=DEFAULT_LIMIT):
        self.clk = clk
        self.valid = sig(dut, prefix, "tvalid")
        self.ready = sig(dut, prefix, "tready")
        self.data = sig(dut, prefix, "tdata")
        self.last = sig(dut, prefix, "tlast")
        self.rng = rng or random.Random(0)
        self.limit = limit
        self.valid.value = 0
        self.last.value = 0
        self.sent = 0

    async def _wait_ready(self):
        """Bound: a stuck TREADY fails instead of hanging the simulator (bench.handshake_limit)."""
        for waited in range(self.limit):
            await ReadOnly()
            hs = int(self.ready.value) == 1
            await RisingEdge(self.clk)
            if hs:
                return
            if waited + 1 >= self.limit:
                break
        raise AssertionError(f"{self.valid._name} TREADY low for {self.limit} cycles")

    async def send(self, beats, gap=None):
        for idx, (data, last) in enumerate(beats):
            n = gap(self.rng) if gap else 0
            if idx == 0 or n:
                self.valid.value = 0
                # First beat also spends one edge aligning to the clock. Later beats spend exactly n low cycles.
                for _ in range((n + 1) if idx == 0 else n):
                    await RisingEdge(self.clk)
            # n == 0 after the first beat: TVALID stays high, TDATA/TLAST update on the handshake edge.
            self.valid.value = 1
            self.data.value = data
            self.last.value = last
            await self._wait_ready()
            self.sent += 1
        self.valid.value = 0


class AxisSink:
    """Collects (tdata, tlast) beats; tready high with probability p_ready each cycle. Checks that TDATA/TLAST hold
    while TVALID && !TREADY."""

    def __init__(self, dut, prefix, clk, p_ready=1.0, rng=None):
        self.clk = clk
        self.valid = sig(dut, prefix, "tvalid")
        self.ready = sig(dut, prefix, "tready")
        self.data = sig(dut, prefix, "tdata")
        self.last = sig(dut, prefix, "tlast")
        self.p_ready = p_ready
        self.rng = rng or random.Random(1)
        self.beats = []
        self.errors = []
        self.allow_drop = False   # set around aresetn: only aresetn may withdraw a stalled beat
        self.external_ready = False  # the test drives TREADY; this monitor only samples it
        self.ready.value = 0

    async def run(self):
        held = None
        while True:
            await RisingEdge(self.clk)
            if not self.external_ready:
                self.ready.value = int(self.rng.random() < self.p_ready)
            await ReadOnly()
            if int(self.valid.value):
                cur = (int(self.data.value), int(self.last.value))
                if held is not None and cur != held:
                    self.errors.append(f"beat changed while stalled: {held} -> {cur}")
                if int(self.ready.value):
                    self.beats.append(cur)
                    held = None
                else:
                    held = cur
            elif held is not None:
                if not self.allow_drop:
                    self.errors.append("TVALID dropped while stalled")
                held = None


class AxiLiteMaster:
    """One transaction at a time. aw_delay / w_delay: cycles before raising AWVALID / WVALID (tests independent AW/W
    acceptance)."""

    def __init__(self, dut, prefix, clk, limit=DEFAULT_LIMIT):
        self.dut, self.p, self.clk = dut, prefix, clk
        self.limit = limit
        for n in ("awvalid", "wvalid", "bready", "arvalid", "rready"):
            sig(dut, prefix, n).value = 0
        for n in ("awaddr", "wdata", "wstrb", "araddr", "awprot", "arprot"):
            sig(dut, prefix, n).value = 0

    def s(self, name):
        return sig(self.dut, self.p, name)

    async def _hs(self, valid, ready, delay, setup):
        for _ in range(delay):
            await RisingEdge(self.clk)
        await RisingEdge(self.clk)
        setup()
        valid.value = 1
        for waited in range(self.limit):
            await ReadOnly()
            hs = int(ready.value) == 1
            await RisingEdge(self.clk)
            if hs:
                break
        else:
            raise AssertionError(f"{valid._name} not accepted in {self.limit} cycles")
        valid.value = 0

    async def write(self, addr, data, strb=0xF, aw_delay=0, w_delay=0):
        import cocotb

        def aw():
            self.s("awaddr").value = addr

        def w():
            self.s("wdata").value = data
            self.s("wstrb").value = strb

        t_aw = cocotb.start_soon(self._hs(self.s("awvalid"), self.s("awready"), aw_delay, aw))
        t_w = cocotb.start_soon(self._hs(self.s("wvalid"), self.s("wready"), w_delay, w))
        await t_aw
        await t_w
        self.s("bready").value = 1
        for _ in range(self.limit):
            await ReadOnly()
            if int(self.s("bvalid").value):
                resp = int(self.s("bresp").value)
                await RisingEdge(self.clk)
                break
            await RisingEdge(self.clk)
        else:
            raise AssertionError(f"BVALID low for {self.limit} cycles")
        self.s("bready").value = 0
        return resp

    async def read(self, addr):
        def ar():
            self.s("araddr").value = addr

        await self._hs(self.s("arvalid"), self.s("arready"), 0, ar)
        self.s("rready").value = 1
        for _ in range(self.limit):
            await ReadOnly()
            if int(self.s("rvalid").value):
                data, resp = int(self.s("rdata").value), int(self.s("rresp").value)
                await RisingEdge(self.clk)
                break
            await RisingEdge(self.clk)
        else:
            raise AssertionError(f"RVALID low for {self.limit} cycles")
        self.s("rready").value = 0
        return data, resp
