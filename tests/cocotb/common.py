"""ROOT, vector loaders and contract timing for the cocotb benches.

Readers come from model/vecio.py. Latency and throughput come from the section 7 table in
contracts/mx_tile.md, parsed by model/timing.py. Expected values are never computed here.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from model.timing import timing  # noqa: E402
from model.vecio import NAME, read_add, read_tvec, read_vec, read_vec8  # noqa: E402


def arch():
    return int(os.environ.get("ARCH", "1"))


def dot_timing():
    """Section 7 row for the dot cocotb TOP. mx_dot uses ARCH; mx_dot8 uses FMT."""
    top = os.environ.get("TOP", "mx_dot")
    if top == "mx_dot8":
        return timing("mx_dot8", int(os.environ.get("FMT", "1")))
    if top != "mx_dot":
        raise KeyError(top)
    return timing("mx_dot", arch())
