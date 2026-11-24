"""cocotb tests for rtl/mx_dot.sv. Expected values come only from the vector files (model/gen_vectors.py)."""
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
from model.gen_vectors import read_vec  # noqa: E402

VEC = ROOT / "vectors"
TIMEOUT = 2000  # idle cycles allowed while waiting for results


class Bench:
    """Single-coroutine driver + monitor + in-order scoreboard. Drives after each rising edge, samples in ReadOnly."""

    def __init__(self, dut):
        self.dut = dut
        self.pending = deque()  # expected results of accepted transactions, in order
        self.got = []  # (expected, actual) for every output handshake
        self.errors = []
        self.prev_stall = None  # out_fp32 while out_valid && !out_ready in the previous cycle
        self.in_reset = False
        self.cycles_since_reset = None

    async def start(self):
        self.dut.in_valid.value = 0
        self.dut.out_ready.value = 1
        self.dut.a_elems.value = 0
        self.dut.b_elems.value = 0
        self.dut.a_scale.value = 0
        self.dut.b_scale.value = 0
        cocotb.start_soon(Clock(self.dut.clk, 10, unit="ns").start())
        await self.reset(3)

    async def reset(self, cycles):
        self.in_reset = True  # rst_n is driven low in each of the next `cycles` cycles
        for _ in range(cycles):
            await self.cycle(drive=None, out_ready=1)
        self.in_reset = False
        self.pending.clear()  # in-flight transactions are dropped
        self.prev_stall = None
        self.cycles_since_reset = 0

    async def cycle(self, drive, out_ready):
        """One clock: `drive` is a vector tuple or None (in_valid=0). Returns True if the input was accepted."""
        await RisingEdge(self.dut.clk)
        d = self.dut
        d.rst_n.value = 0 if self.in_reset else 1
        if drive is None:
            d.in_valid.value = 0
        else:
            a, sa, b, sb, _ = drive
            d.in_valid.value = 1
            d.a_elems.value = a
            d.a_scale.value = sa
            d.b_elems.value = b
            d.b_scale.value = sb
        d.out_ready.value = out_ready
        await ReadOnly()
        in_ready = int(d.in_ready.value)
        out_valid = int(d.out_valid.value)
        out = int(d.out_fp32.value) if out_valid else None

        # contract: out_valid low during reset and on the cycle after it
        if self.in_reset or self.cycles_since_reset == 0:
            if out_valid:
                self.errors.append("out_valid high during/just after reset")
        if self.in_reset:
            if in_ready:
                self.errors.append("in_ready high during reset")
            return False
        if self.cycles_since_reset is not None:
            self.cycles_since_reset += 1

        # contract: stall keeps out_valid and out_fp32
        if self.prev_stall is not None:
            if not out_valid or out != self.prev_stall:
                self.errors.append(f"output changed under backpressure: {self.prev_stall:08x} -> {out}")
        self.prev_stall = out if (out_valid and not out_ready) else None

        if out_valid and out_ready:
            if not self.pending:
                self.errors.append(f"spurious output {out:08x}")
            else:
                exp = self.pending.popleft()
                self.got.append((exp, out))
                if exp != out and len(self.errors) < 10:
                    self.errors.append(f"mismatch #{len(self.got) - 1}: expected {exp:08x} got {out:08x}")
        accepted = drive is not None and in_ready == 1
        if accepted:
            self.pending.append(drive[4])
        return accepted

    async def send_all(self, vecs, p_valid=1.0, p_ready=1.0, rng=None):
        rng = rng or random.Random(0)
        i = 0
        while i < len(vecs):
            v = vecs[i] if rng.random() < p_valid else None
            if await self.cycle(v, 1 if rng.random() < p_ready else 0):
                i += 1
        await self.drain(p_ready, rng)

    async def drain(self, p_ready=1.0, rng=None):
        rng = rng or random.Random(0)
        idle = 0
        while self.pending and idle < TIMEOUT:
            await self.cycle(None, 1 if rng.random() < p_ready else 0)
            idle += 1
        for _ in range(10):  # nothing extra may appear
            await self.cycle(None, 1)

    def check(self, n_expected):
        assert not self.errors, "\n".join(self.errors[:10])
        assert not self.pending, f"{len(self.pending)} results never arrived"
        assert len(self.got) == n_expected, f"got {len(self.got)} results, expected {n_expected}"


def arch():
    return int(os.environ.get("ARCH", "1"))


@cocotb.test()
async def test_directed(dut):
    vecs = read_vec(VEC / "directed.vec")
    tb = Bench(dut)
    await tb.start()
    await tb.send_all(vecs)
    tb.check(len(vecs))
    dut._log.info("ARCH=%d directed: %d results bit-exact", arch(), len(vecs))


@cocotb.test()
async def test_random_backpressure(dut):
    vecs = read_vec(VEC / "random_s1.vec")[:10000]
    tb = Bench(dut)
    await tb.start()
    await tb.send_all(vecs, p_valid=0.7, p_ready=0.7, rng=random.Random(42))
    tb.check(len(vecs))
    dut._log.info("ARCH=%d random+backpressure: %d results bit-exact", arch(), len(vecs))


@cocotb.test()
async def test_backpressure_long(dut):
    vecs = read_vec(VEC / "directed.vec")[:12]
    tb = Bench(dut)
    await tb.start()
    # fill the pipeline with out_ready low until in_ready drops and >= 3 results are pending
    i = 0
    for _ in range(200):
        if i < len(vecs) and await tb.cycle(vecs[i], 0):
            i += 1
        if len(tb.pending) >= 3 and int(dut.in_ready.value) == 0:
            break
    assert len(tb.pending) >= 3, f"only {len(tb.pending)} pending"
    for _ in range(50):  # hold out_ready low 50 cycles; Bench checks stability every cycle
        await tb.cycle(None, 0)
    assert int(dut.out_valid.value) == 1
    assert not tb.got, "nothing may leave while out_ready is low"
    await tb.send_all(vecs[i:])
    tb.check(len(vecs))


@cocotb.test()
async def test_reset_inflight(dut):
    vecs = read_vec(VEC / "directed.vec")
    first, last = vecs[100:103], vecs[200:202]
    tb = Bench(dut)
    await tb.start()
    i = 0
    while i < 3:  # accept 3 with out_ready low so none can leave
        if await tb.cycle(first[i], 0):
            i += 1
    assert len(tb.pending) == 3
    await tb.reset(2)
    await tb.send_all(last)
    tb.check(2)
    assert [e for e, _ in tb.got] == [v[4] for v in last]
