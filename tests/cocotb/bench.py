"""Handshake bench base: reset, stall and in-order scoreboard, with bounded waits (review I16).

Every wait for a DUT handshake is capped from the contract section 7 latency (model/timing.py).
The margin is HANDSHAKE_LATENCY_MULTIPLIER times that latency. One latency is how long the
contract gives a result with out_ready held high; the multiplier covers the slowest initiation
interval in the table (mx_dot ARCH=0, one block every 4 cycles) and the suites' random
out_ready (never below 0.6). A stuck in_ready therefore fails in at most 6*32 cycles on the
slowest unit, which is immediate against a 1200s wall-clock timeout. The number is not a
sim-timeout stand-in and it is not tuned per test.
"""
import math
import random
from collections import deque

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge

# Margin on top of one section 7 latency. See the module docstring.
HANDSHAKE_LATENCY_MULTIPLIER = 32


def initiation_cycles(blocks_per_cycle):
    """Cycles between accepted blocks at the section 7 peak rate. At least one."""
    return max(1, math.ceil(1.0 / blocks_per_cycle))


class HandshakeBench:
    """Single-coroutine driver + monitor + in-order scoreboard.

    Drives after each rising edge and samples in ReadOnly. Subclasses define the pins
    (drive, sample_out, on_accept) and the mismatch text. Callers pass the section 7
    latency and blocks-per-cycle for the DUT.
    """

    drain_uses_p_ready = False  # mx_dot keeps the send's ready probability through drain
    tail_cycles = 10             # cycles after the last result; nothing extra may appear
    pending_left = "{n} results never arrived"
    got_count = "got {got} results, expected {n}"

    def __init__(self, dut, latency, blocks_per_cycle):
        self.dut = dut
        self.latency = int(latency)
        self.blocks_per_cycle = float(blocks_per_cycle)
        self.pending = deque()
        self.got = []
        self.errors = []
        self.prev_stall = None
        self.in_reset = False
        self.cycles_since_reset = None

    def handshake_limit(self):
        """Cycles to wait for the next accepted input before calling the DUT hung."""
        return self.latency * HANDSHAKE_LATENCY_MULTIPLIER

    def result_wait_cycles(self, n_results):
        """Cycles to wait for n_results already-accepted outputs with out_ready high.

        The first is due within one section 7 latency of its accept. Each further result
        follows one initiation interval later. The same multiplier margin as
        handshake_limit is added once, so a single pending result uses that same bound.
        """
        if n_results <= 0:
            return 0
        interval = initiation_cycles(self.blocks_per_cycle)
        margin = self.latency * (HANDSHAKE_LATENCY_MULTIPLIER - 1)
        return self.latency + (n_results - 1) * interval + margin

    def idle(self):
        raise NotImplementedError

    def drive(self, txn):
        raise NotImplementedError

    def sample_out(self):
        raise NotImplementedError

    def on_accept(self, txn):
        raise NotImplementedError

    def format_stall(self, out):
        return f"output changed under backpressure: {self.prev_stall:08x} -> {out}"

    def format_spurious(self, out):
        return f"spurious output {out:08x}"

    def format_mismatch(self, exp, out):
        return f"mismatch #{len(self.got) - 1}: expected {exp:08x} got {out:08x}"

    async def start(self):
        self.idle()
        cocotb.start_soon(Clock(self.dut.clk, 10, unit="ns").start())
        await self.reset(3)

    async def reset(self, cycles):
        self.in_reset = True  # rst_n is driven low in each of the next `cycles` cycles
        for _ in range(cycles):
            await self.cycle(None, 1)
        self.in_reset = False
        self.pending.clear()  # in-flight transactions are dropped
        self.prev_stall = None
        self.cycles_since_reset = 0

    async def cycle(self, txn, out_ready):
        """One clock. txn is a vector tuple or None (in_valid=0). Returns True if the input was accepted."""
        await RisingEdge(self.dut.clk)
        d = self.dut
        d.rst_n.value = 0 if self.in_reset else 1
        self.drive(txn)
        d.out_ready.value = out_ready
        await ReadOnly()
        in_ready = int(d.in_ready.value)
        out_valid = int(d.out_valid.value)
        out = self.sample_out() if out_valid else None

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

        # contract: stall keeps out_valid and the output payload
        if self.prev_stall is not None and (not out_valid or out != self.prev_stall):
            self.errors.append(self.format_stall(out))
        self.prev_stall = out if (out_valid and not out_ready) else None

        if out_valid and out_ready:
            if not self.pending:
                self.errors.append(self.format_spurious(out))
            else:
                exp = self.pending.popleft()
                self.got.append((exp, out))
                if exp != out and len(self.errors) < 10:
                    self.errors.append(self.format_mismatch(exp, out))
        accepted = txn is not None and in_ready == 1
        if accepted:
            self.on_accept(txn)
        return accepted

    def _check_stall(self, stall):
        """Fail once `stall` missed cycles have reached the section 7 bound.

        accept and send_all increment, then call this. `stall < limit` raises on
        the bound itself. `<=` would wait one more cycle and report limit + 1.
        Drain's `while waited < limit` already stops on this same count.
        """
        limit = self.handshake_limit()
        assert stall < limit, (
            f"no input handshake in {stall} cycles "
            f"(bound {limit} = latency {self.latency} * {HANDSHAKE_LATENCY_MULTIPLIER}, "
            f"contract section 7)"
        )

    async def accept(self, txn, out_ready):
        """Offer txn until it is accepted, or fail the section 7 handshake bound."""
        stall = 0
        while True:
            if await self.cycle(txn, out_ready):
                return
            stall += 1
            self._check_stall(stall)

    async def send_all(self, vecs, p_valid=1.0, p_ready=1.0, rng=None):
        rng = rng or random.Random(0)
        i = 0
        stall = 0
        while i < len(vecs):
            offer = rng.random() < p_valid
            ready = 1 if rng.random() < p_ready else 0
            if await self.cycle(vecs[i] if offer else None, ready):
                i += 1
                stall = 0
            else:
                stall += 1
                self._check_stall(stall)
        if self.drain_uses_p_ready:
            await self.drain(p_ready, rng)
        else:
            await self.drain()

    async def drain(self, p_ready=1.0, rng=None):
        rng = rng or random.Random(0)
        waited = 0
        limit = self.result_wait_cycles(len(self.pending))
        while self.pending and waited < limit:
            ready = 1 if rng.random() < p_ready else 0
            await self.cycle(None, ready)
            waited += 1
        for _ in range(self.tail_cycles):  # nothing extra may appear
            await self.cycle(None, 1)

    def check(self, n_expected):
        assert not self.errors, "\n".join(self.errors[:10])
        assert not self.pending, self.pending_left.format(n=len(self.pending))
        assert len(self.got) == n_expected, self.got_count.format(got=len(self.got), n=n_expected)
