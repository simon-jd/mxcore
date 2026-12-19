# Exact MXFP8 tile reference throughput

The software oracle computes all sixteen FP32 outputs of each 4×4 tile.
These measurements describe the host-side reference used by verification.
The patch leaves the RTL unchanged. Silicon metrics were outside this run.

| Revision | Tiles/s | Tile P50 / P95 / P99 / P99.9 (ms) | CPU s per arm | Process peak KiB |
| --- | ---: | --- | ---: | ---: |
| `490ed24a986fcdb459f23deae0c8e7ab8a0fa8ca` | 112.31 | 5.802 / 25.464 / 64.963 / 128.266 | 18.236 | 53,234 |
| `95b9e6731367698c105f89a118dc550850e3114e` | 334.44 | 2.098 / 8.834 / 15.155 / 45.314 | 6.124 | 53,238 |
| Change | 2.98× | −63.8% / −65.3% / −76.7% / −64.7% | −66.4% | +4 KiB |

## Workload and profile

One seeded stream (641579) contains 2,048 tiles per measured arm,
155,648 separate 32-element block evaluations and 32,768 output
words. The block counts cycle through 1, 2, 4, 8, 4, 2, 1 and 16.
E4M3 and E5M2 alternate every eight tiles. Scales span 110–140 with
deliberate NaNs, infinities and sentinel scales mixed into the traffic.
Both revisions use identical validation, K order, FP32 rounding and exact
arithmetic. Input generation and digesting are outside the timed loop.

A separate cProfile replay sampled every seventeenth tile (121 tiles).
Of baseline exclusive time, 66.4% was in MXFP8 code, including 20.8% in
`_check` and 13.7% in `int_form`. Another 7.7% was in `isinstance`, 9.0%
in Fraction operations and 2.5% in FP32 rounding. The implementation
rechecked valid codes during its NaN scan, infinity scan and integer
decode. Two immutable 256-entry format tables now describe every FP8
encoding, independent of the workload. After admission, a single pass
handles finite products and exceptional values. The tables occupy a fixed
amount of memory and save no block or tile outputs.

MXFP8 routines account for 24.1% of the final profile. Fraction operations
and rounding now take at least 40.3% combined among the reported functions.
Preserving these operations keeps the existing exact reference semantics.
Peak RSS includes the full input set. The 4 KiB difference is below the
run-to-run variation.

## Replication

Ubuntu 26.04.1 LTS, Linux 7.0.0-48-generic, Intel Core i9-13900K, CPU 28,
CPython 3.12.15 (Clang 23.1.3), default interpreter flags, hash seed zero.
[Measurements](docs/performance/tile.jsonl) contain six alternating AB/BA
pairs, separate profiles and output hashes. Each arm starts a fresh
interpreter and runs 32 warmup and 32 cooldown tiles outside measurement.
The table reports medians of per-run statistics, with nearest-rank
latencies. All six pairs improved by 2.81× to 3.37×. The two-sided sign
test gives p = 0.03125 assuming independent pairs. Throughput CV was 7.61%
before and 1.40% after. Other CPUs were active on the shared host.

Run in a full checkout with the repository's Python toolchain.

```sh
taskset -c 28 uv run --locked python scripts/bench_tile.py
```

## Validation

Every measured output digest matched. The new differential test compares
3,072 seeded block evaluations with a rational oracle, and eight invalid
late-code tests confirm that NaN inputs cannot bypass validation.
The first regression flagged stale coverage metadata after the model
changed. Replaying 24 UVM tile tests and reclassifying their logs with the
new oracle reproduced all 167 applicable coverage bins and their counts.
[Regenerated coverage](docs/results/coverage_p3.md) records the code
revision. All 16 provenance checks passed after the refresh.

The [gate inventory](docs/performance/verification.json) covers the 28
default stages across two hosts, including 93 cocotb cases, 36 UVM runs
and 19 formal tasks. All 359 model tests passed on the updated coverage
revision. Linux ran the original regression through ARCH=0 UVM
seed 2, plus an independent `make coverage-p3`. ARCH=0 and tile UVM used
existing verification binaries after comparing the complete RTL and UVM
Git trees and build scripts. All simulation outputs were regenerated.

Host thermal throttling interrupted the Linux run after measurement. The
remaining ARCH=0 seed 3, ARCH=0 and phase-3 formal tasks, and phase-3
cocotb tests ran on an Apple M3 Pro with 36 GB, macOS 27.0.1 arm64,
CPython 3.12.15 and the locked dependencies. Both hosts used OSS CAD
Suite 2026-11-24, Verilator 5.055 at `b3a6da96b`, Yosys at `c20ecc62a`,
SBY v0.71-7-gb21f778 and Yices 2.8.0. Linux passed the exact tool-version
checks. On macOS the upstream arm64 build reports a different Clang path
in the Yosys banner, so it fails the Linux-specific string comparison
despite matching source revision and compiler version. The optional
mutation and physical-design flows were outside this model-only run.

With the pinned Linux tools and shared contracts installed as described
in the README, reproduce the default verification matrix with
`bash scripts/regress.sh`. The timed comparison uses only Linux results.
