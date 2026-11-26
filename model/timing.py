"""Latency and throughput of each unit, parsed from the timing table in contracts/mx_tile.md section 7, the single
source for them (review finding M2). tools/synth_metrics.py, the tests and the cocotb benches read the table here."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "contracts/mx_tile.md"


def timing(unit: str, param: int) -> dict:
    """{'latency': cycles, 'blocks_per_cycle': peak block dot products started per cycle} for unit at ARCH/FMT
    param, from contracts/mx_tile.md section 7. KeyError if the table has no such row."""
    sec = CONTRACT.read_text().split("## 7. Timing", 1)[1]
    for m in re.finditer(r"^\| (\w+) \| (ARCH|FMT)=([0-9,]+) \| (\d+) \| ([0-9.]+) \|$", sec, re.M):
        if m.group(1) == unit and str(param) in m.group(3).split(","):
            return {"latency": int(m.group(4)), "blocks_per_cycle": float(m.group(5))}
    raise KeyError(f"{unit} {param}: no row in {CONTRACT.name} section 7")
