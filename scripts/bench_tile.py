"""Full MXFP8 tile oracle replay. Use a full Git checkout and Python 3.12."""
import argparse
import cProfile
import hashlib
import json
import math
import os
import platform
import pstats
import random
import resource
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "490ed24a986fcdb459f23deae0c8e7ab8a0fa8ca"
SEED = 641579
KB = (1, 2, 4, 8, 4, 2, 1, 16)
NUM_TILES = 2048


def workload():
    rng = random.Random(SEED)
    for i in range(NUM_TILES):
        fmt = 1 + ((i // 8) % 2)
        count = KB[i % 8]

        def block():
            # Admission is independent of the oracle under test.
            limit = 127 if fmt == 1 else 124
            codes = [rng.randrange(limit) | (rng.randrange(2) << 7) for _ in range(32)]
            return codes, rng.randrange(110, 141)

        a, b = ([[block() for _ in range(count)] for _ in range(4)] for _ in range(2))
        if i % 23 == 0:
            a[i % 4][0][0][0] = 0x7F  # NaN
        if i % 29 == 0:
            b[i % 4][-1][0][1] = 0x7C  # inf in E5M2, finite in E4M3
        if i % 31 == 0:
            a[0][0] = (a[0][0][0], 255)
        yield fmt, a, b


def worker(profile):
    from model.tileref import tile_ref

    inputs = list(workload())
    for row in inputs[-32:]:
        tile_ref(*row)
    if profile:
        profiler = cProfile.Profile()
        profiler.enable()
        for row in inputs[::17]:
            tile_ref(*row)
        profiler.disable()
        stats = pstats.Stats(profiler)
        # Exclusive times are additive. Never add cumulative columns.
        entries = sorted(stats.stats.items(), key=lambda v: -v[1][2])[:18]
        return dict(profile=True, count=len(inputs[::17]), self_pct={
            f"{Path(file).name}:{line}:{name}": round(t[2] / stats.total_tt * 100, 3)
            for (file, line, name), t in entries
        })

    timings, output = [], []
    cpu = time.process_time()
    start = time.perf_counter_ns()
    for row in inputs:
        t0 = time.perf_counter_ns()
        output.append(tile_ref(*row))
        timings.append(time.perf_counter_ns() - t0)
    elapsed = time.perf_counter_ns() - start
    cpu = time.process_time() - cpu
    for row in inputs[:32]:
        tile_ref(*row)
    payload = b"".join(struct.pack("<16I", *result) for result in output)
    timings.sort()
    return dict(profile=False, tiles=len(output), blocks=sum(16 * len(a[0]) for _, a, _ in inputs),
                digest=hashlib.sha256(payload).hexdigest(), elapsed_ns=elapsed, cpu_s=cpu,
                peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                tiles_s=len(output) * 1e9 / elapsed,
                latency_us=[timings[math.ceil(q * len(output)) - 1] / 1000 for q in (.5, .95, .99, .999)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before-only", action="store_true")
    parser.add_argument("--worker", choices=["profile", "time"], help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(worker(args.worker == "profile")))
        return
    revisions = [BASE]
    if not args.before_only:
        revisions.append(subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"], text=True).strip())
    print(json.dumps(dict(revisions=revisions, platform=platform.platform(), python=sys.version,
                          seed=SEED, affinity=sorted(os.sched_getaffinity(0)))), flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        for i, rev in enumerate(revisions):
            model = Path(tmp, str(i), "model")
            model.mkdir(parents=True)
            for name in ("__init__", "mxref", "mx8ref", "tileref"):
                filename = name + ".py"
                (model / filename).write_bytes(subprocess.check_output(
                    ["git", "-C", ROOT, "show", rev + ":model/" + filename]))
        digest = None
        for pair in range(-1, 1 if args.before_only else 6):
            for i in (range(len(revisions)) if pair % 2 == 0 else reversed(range(len(revisions)))):
                result = json.loads(subprocess.check_output(
                    [sys.executable, os.path.abspath(__file__), "--worker", "profile" if pair < 0 else "time"],
                    env=dict(os.environ, PYTHONPATH=str(Path(tmp, str(i))), PYTHONHASHSEED="0"), cwd=tmp))
                if pair >= 0:
                    if digest is None:
                        digest = result["digest"]
                    if result["digest"] != digest:
                        raise ValueError("FP32 results changed")
                print(json.dumps(dict(arm=i, pair=pair, **result)), flush=True)


if __name__ == "__main__":
    main()
