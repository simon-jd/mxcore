"""cocotb tests for rtl/fp32_add.sv (combinational, z = fp32_add_rne(x, y), contracts/mx_tile.md section 4).
Expected values come only from vectors/p3/fp32_add_*.vec."""
import sys
from pathlib import Path

import cocotb
from cocotb.triggers import Timer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from model.vecio import read_add  # noqa: E402


async def run(dut, name):
    v = read_add(ROOT / "vectors" / "p3" / name)
    bad = []
    for x, y, z in v:
        dut.x.value = x
        dut.y.value = y
        await Timer(1, unit="ns")
        got = int(dut.z.value)
        if got != z:
            bad.append((x, y, z, got))
    for x, y, z, got in bad[:10]:
        dut._log.error("x=%08x y=%08x expected %08x got %08x", x, y, z, got)
    assert not bad, f"{len(bad)}/{len(v)} mismatches in {name}"
    dut._log.info("%s: %d sums bit-exact", name, len(v))


@cocotb.test()
async def test_directed(dut):
    await run(dut, "fp32_add_directed.vec")


@cocotb.test()
async def test_random(dut):
    await run(dut, "fp32_add_random_s1.vec")
