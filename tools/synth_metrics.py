#!/usr/bin/env python3
"""Extract PPA metrics from an ORFS work dir (scripts/synth.sh output).

usage: tools/synth_metrics.py OUTDIR ARCH PERIOD_PS
Prints one line of key=value and writes OUTDIR/metrics.json.
"""
import glob
import json
import sys
from pathlib import Path

LAT = {"1": 2, "0": 6}
CPB = {"1": 1, "0": 4}


def main():
    out, arch, per = Path(sys.argv[1]), sys.argv[2], float(sys.argv[3])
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

    m = {
        "arch": int(arch),
        "period_ps": per,
        "synth_area_um2": pick("synth__design__instance__area__stdcell"),
        "final_area_um2": pick("finish__design__instance__area__stdcell", "finish__design__instance__area"),
        "final_util": pick("finish__design__instance__utilization"),
        "wns_ps": pick("finish__timing__setup__ws"),
        "tns_ps": pick("finish__timing__setup__tns"),
        "hold_ws_ps": pick("finish__timing__hold__ws"),
        "power_w": pick("finish__power__total"),
        "cells": pick("finish__design__instance__count__stdcell", "finish__design__instance__count"),
        "latency_cycles": LAT[arch],
        "cycles_per_block": CPB[arch],
    }
    if m["final_area_um2"] and m["wns_ps"] is not None:
        fmax_hz = 1e12 / (per - min(0.0, float(m["wns_ps"])))  # achieved period if negative slack
        m["achieved_period_ps"] = per - min(0.0, float(m["wns_ps"]))
        m["blocks_per_s_per_um2"] = fmax_hz / CPB[arch] / float(m["final_area_um2"])
    (out / "metrics.json").write_text(json.dumps(m, indent=1))
    print(" ".join(f"{k}={v}" for k, v in m.items()))
    missing = [k for k, v in m.items() if v is None]
    if missing:
        print("missing metrics:", ", ".join(missing))
        print("available keys sample:", ", ".join(sorted(k for k in merged if k.startswith("finish"))[:40]))


if __name__ == "__main__":
    main()
