"""The handshake stall bound fails on the stated cycle, not one past it.

accept and send_all count a missed cycle, then call HandshakeBench._check_stall.
The bound is latency * HANDSHAKE_LATENCY_MULTIPLIER (contract section 7). Drain
stops after exactly that many cycles; this check must raise on the same count.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _bench():
    spec = importlib.util.spec_from_file_location(
        "mxcore_cocotb_bench", ROOT / "tests" / "cocotb" / "bench.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_stall_check_fails_on_the_stated_bound():
    bench = _bench()
    tb = bench.HandshakeBench(dut=None, latency=2, blocks_per_cycle=1.0)
    limit = tb.handshake_limit()
    assert limit == 2 * bench.HANDSHAKE_LATENCY_MULTIPLIER
    stall = 0
    failed_at = None
    # Same increment-then-check order as accept and send_all.
    for _ in range(limit + 2):
        stall += 1
        try:
            tb._check_stall(stall)
        except AssertionError as exc:
            failed_at = stall
            assert f"no input handshake in {limit} cycles" in str(exc)
            assert f"bound {limit}" in str(exc)
            break
    assert failed_at == limit, failed_at
