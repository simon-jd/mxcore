"""Small AXI4-Stream source/sink and AXI4-Lite master for cocotb (written here; no external AXI library).
All drive after a rising edge and sample handshakes in ReadOnly, so a transfer happens at the next rising edge."""
import random

from cocotb.triggers import ReadOnly, RisingEdge

OKAY, SLVERR = 0, 2


def sig(dut, prefix, name):
    return getattr(dut, f"{prefix}_{name}")


class AxisSource:
    """Sends (tdata, tlast) beats. gap(rng) gives idle cycles before each beat."""

    def __init__(self, dut, prefix, clk, rng=None):
        self.clk = clk
        self.valid = sig(dut, prefix, "tvalid")
        self.ready = sig(dut, prefix, "tready")
        self.data = sig(dut, prefix, "tdata")
        self.last = sig(dut, prefix, "tlast")
        self.rng = rng or random.Random(0)
        self.valid.value = 0
        self.last.value = 0
        self.sent = 0

    async def send(self, beats, gap=None):
        for data, last in beats:
            n = gap(self.rng) if gap else 0
            for _ in range(n):
                await RisingEdge(self.clk)
                self.valid.value = 0
            await RisingEdge(self.clk)
            self.valid.value = 1
            self.data.value = data
            self.last.value = last
            while True:
                await ReadOnly()
                hs = int(self.ready.value) == 1
                await RisingEdge(self.clk)
                if hs:
                    break
            self.valid.value = 0
            self.sent += 1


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
        self.allow_drop = False   # set around a reset: a reset may withdraw a stalled beat
        self.ready.value = 0

    async def run(self):
        held = None
        while True:
            await RisingEdge(self.clk)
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

    def __init__(self, dut, prefix, clk):
        self.dut, self.p, self.clk = dut, prefix, clk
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
        while True:
            await ReadOnly()
            hs = int(ready.value) == 1
            await RisingEdge(self.clk)
            if hs:
                break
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
        while True:
            await ReadOnly()
            if int(self.s("bvalid").value):
                resp = int(self.s("bresp").value)
                await RisingEdge(self.clk)
                break
            await RisingEdge(self.clk)
        self.s("bready").value = 0
        return resp

    async def read(self, addr):
        def ar():
            self.s("araddr").value = addr

        await self._hs(self.s("arvalid"), self.s("arready"), 0, ar)
        self.s("rready").value = 1
        while True:
            await ReadOnly()
            if int(self.s("rvalid").value):
                data, resp = int(self.s("rdata").value), int(self.s("rresp").value)
                await RisingEdge(self.clk)
                break
            await RisingEdge(self.clk)
        self.s("rready").value = 0
        return data, resp
