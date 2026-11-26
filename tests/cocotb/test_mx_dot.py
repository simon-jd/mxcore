"""cocotb tests for rtl/mx_dot.sv. Expected values come only from the vector files (model/vecio.py)."""
import random
import sys
from pathlib import Path

import cocotb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench import HandshakeBench  # noqa: E402
from common import ROOT, arch, dot_timing, read_vec  # noqa: E402

VEC = ROOT / "vectors"


class Bench(HandshakeBench):
    """mx_dot and mx_dot8: one expected result per accepted block."""

    drain_uses_p_ready = True

    def __init__(self, dut):
        spec = dot_timing()
        super().__init__(dut, spec["latency"], spec["blocks_per_cycle"])

    def idle(self):
        d = self.dut
        d.in_valid.value = 0
        d.out_ready.value = 1
        d.a_elems.value = 0
        d.b_elems.value = 0
        d.a_scale.value = 0
        d.b_scale.value = 0

    def drive(self, txn):
        d = self.dut
        if txn is None:
            d.in_valid.value = 0
            return
        a, sa, b, sb, _ = txn
        d.in_valid.value = 1
        d.a_elems.value = a
        d.a_scale.value = sa
        d.b_elems.value = b
        d.b_scale.value = sb

    def sample_out(self):
        return int(self.dut.out_fp32.value)

    def on_accept(self, txn):
        self.pending.append(txn[4])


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
    for _ in range(50):  # hold out_ready low 50 cycles; the bench checks stability every cycle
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
    for txn in first:  # accept 3 with out_ready low so none can leave
        await tb.accept(txn, 0)
    assert len(tb.pending) == 3
    await tb.reset(2)
    await tb.send_all(last)
    tb.check(2)
    assert [e for e, _ in tb.got] == [v[4] for v in last]
