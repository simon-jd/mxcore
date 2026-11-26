#!/usr/bin/env python3
"""Extract PPA metrics from an ORFS work dir (scripts/synth.sh output).

usage: tools/synth_metrics.py OUTDIR DESIGN PARAM PERIOD_PS [PROVENANCE]   DESIGN: mx_dot (PARAM = ARCH), mx_dot8,
                                                                           mx_tile_axi (PARAM = FMT)
       tools/synth_metrics.py OUTDIR ARCH PERIOD_PS [PROVENANCE]           phase-2 form, DESIGN = mx_dot
       PROVENANCE: --commit SHA --dirty true|false --orfs-image IMAGE      (scripts/synth.sh passes all three)
Prints one line of key=value and writes OUTDIR/metrics.json, including commit, dirty and orfs_image (review I18; null
when not given).

Latency and throughput come from the timing table in contracts/mx_tile.md section 7 (review finding M2: they used to
be constants here, and ARCH=0's latency was wrong until formal found it). The tests check that table against the
proved LAT of the dot-unit properties and, for the tile, in simulation.
"""
import argparse
import glob
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "contracts/mx_tile.md"
MACS_PER_BLOCK = 32   # element products per block dot product


def timing(unit: str, param: int) -> dict:
    """{'latency': cycles, 'blocks_per_cycle': peak block dot products started per cycle} for unit at ARCH/FMT
    param, from contracts/mx_tile.md section 7. KeyError if the table has no such row."""
    sec = CONTRACT.read_text().split("## 7. Timing", 1)[1]
    for m in re.finditer(r"^\| (\w+) \| (ARCH|FMT)=([0-9,]+) \| (\d+) \| ([0-9.]+) \|$", sec, re.M):
        if m.group(1) == unit and str(param) in m.group(3).split(","):
            return {"latency": int(m.group(4)), "blocks_per_cycle": float(m.group(5))}
    raise KeyError(f"{unit} {param}: no row in {CONTRACT.name} section 7")


def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pos", nargs="+")
    ap.add_argument("--commit")
    ap.add_argument("--dirty", choices=["true", "false"])
    ap.add_argument("--orfs-image")
    a = ap.parse_args(argv[1:])
    prov = {"commit": a.commit, "dirty": None if a.dirty is None else a.dirty == "true", "orfs_image": a.orfs_image}
    if len(a.pos) == 3:           # OUTDIR ARCH PERIOD
        return Path(a.pos[0]), "mx_dot", int(a.pos[1]), float(a.pos[2]), prov
    if len(a.pos) == 4:
        return Path(a.pos[0]), a.pos[1], int(a.pos[2]), float(a.pos[3]), prov
    sys.exit(__doc__)


def show(v):
    return str(v).lower() if isinstance(v, bool) else v


def main():
    out, design, param, per, prov = parse_args(sys.argv)
    t = timing(design, param)
    merged = {}
    for f in sorted(glob.glob(str(out / "work/logs/**/*.json"), recursive=True)):
        try:
            d = json.loads(Path(f).read_text())
        except Exception:
            continue
        if isinstance(d, dict):
            merged.update({k: v for k, v in d.items() if not isinstance(v, (dict, list))})

    def pick(*keys):
        for k in keys:
            if k in merged:
                return merged[k]
        return None

    m = {"design": design, "param": param}
    if design == "mx_dot":
        m["arch"] = param
    else:
        m["fmt"] = param
    m.update(prov)   # commit, dirty, orfs_image: which source and image produced these numbers
    m.update({
        "period_ps": per,
        "synth_area_um2": pick("synth__design__instance__area__stdcell"),
        "final_area_um2": pick("finish__design__instance__area__stdcell", "finish__design__instance__area"),
        "core_area_um2": pick("finish__design__core__area"),
        "final_util": pick("finish__design__instance__utilization"),
        "wns_ps": pick("finish__timing__setup__ws"),
        "tns_ps": pick("finish__timing__setup__tns"),
        "hold_ws_ps": pick("finish__timing__hold__ws"),
        "power_w": pick("finish__power__total"),
        "cells": pick("finish__design__instance__count__stdcell", "finish__design__instance__count"),
        "latency_cycles": t["latency"],
        "blocks_per_cycle": t["blocks_per_cycle"],
        "cycles_per_block": 1.0 / t["blocks_per_cycle"],
    })
    if m["final_area_um2"] and m["wns_ps"] is not None:
        area = float(m["final_area_um2"])
        m["achieved_period_ps"] = per - min(0.0, float(m["wns_ps"]))   # longer than PERIOD if slack is negative
        m["blocks_per_s_per_um2"] = 1e12 / m["achieved_period_ps"] * t["blocks_per_cycle"] / area
        m["area_per_mac_um2"] = area / (t["blocks_per_cycle"] * MACS_PER_BLOCK)   # per element product per cycle
    (out / "metrics.json").write_text(json.dumps(m, indent=1))
    print(" ".join(f"{k}={show(v)}" for k, v in m.items()))
    missing = [k for k, v in m.items() if v is None]
    if missing:
        print("missing metrics:", ", ".join(missing))
        print("available keys sample:", ", ".join(sorted(k for k in merged if k.startswith("finish"))[:40]))


if __name__ == "__main__":
    main()
