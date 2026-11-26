"""cocotb tests for rtl/mx_dot8.sv (FMT 1 = E4M3, 2 = E5M2). Expected values come only from the vector files
(model/gen_vectors8.py). Same handshake checks as mx_dot (the Bench of test_mx_dot.py)."""
import os
import random
import sys
from pathlib import Path

import cocotb

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from model.vecio import NAME, read_vec8  # noqa: E402
from test_mx_dot import Bench  # noqa: E402  (the class only; its tests are not collected here)

FMT = int(os.environ.get("FMT", "1"))
VEC = ROOT / "vectors" / "p3"


def vecs(kind):
    return read_vec8(VEC / f"{NAME[FMT]}_{kind}.vec")


@cocotb.test()
async def test_directed(dut):
    v = vecs("directed")
    tb = Bench(dut)
    await tb.start()
    await tb.send_all(v)
    tb.check(len(v))
    dut._log.info("FMT=%d directed: %d results bit-exact", FMT, len(v))


@cocotb.test()
async def test_random_backpressure(dut):
    v = vecs("random_s1")[:10000]
    tb = Bench(dut)
    await tb.start()
    await tb.send_all(v, p_valid=0.7, p_ready=0.7, rng=random.Random(42))
    tb.check(len(v))
    dut._log.info("FMT=%d random+backpressure: %d results bit-exact", FMT, len(v))


@cocotb.test()
async def test_backpressure_long(dut):
    v = vecs("directed")[:12]
    tb = Bench(dut)
    await tb.start()
    i = 0
    for _ in range(200):
        if i < len(v) and await tb.cycle(v[i], 0):
            i += 1
        if len(tb.pending) >= 3 and int(dut.in_ready.value) == 0:
            break
    assert len(tb.pending) >= 3, f"only {len(tb.pending)} pending"
    for _ in range(50):
        await tb.cycle(None, 0)
    assert int(dut.out_valid.value) == 1
    assert not tb.got, "nothing may leave while out_ready is low"
    await tb.send_all(v[i:])
    tb.check(len(v))


@cocotb.test()
async def test_reset_inflight(dut):
    v = vecs("directed")
    first, last = v[100:103], v[200:202]
    tb = Bench(dut)
    await tb.start()
    i = 0
    while i < 3:
        if await tb.cycle(first[i], 0):
            i += 1
    assert len(tb.pending) == 3
    await tb.reset(2)
    await tb.send_all(last)
    tb.check(2)
    assert [e for e, _ in tb.got] == [x[4] for x in last]
