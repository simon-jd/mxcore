# Coverage plan: mx_dot

## Mechanism

Functional coverage uses native SystemVerilog covergroups in the UVM collector (`mx_coverage` in `uvm/mx_pkg.sv`).
`scripts/probe-verilator.sh` checked the pinned Verilator 5.055 (OSS CAD Suite 2026-11-24) first:

- covergroups with explicit bins work: `get_coverage()` is correct, and each bin is written to the
  `--coverage` data file as a `tcovergroup` entry;
- constrained `randomize()` with `dist` works;
- `cover property` is recorded in the coverage file.

So the fallback (a transaction log plus `tools/coverage.py`) is not needed. Each UVM run writes
`build/uvm/archN/<test>_s<seed>.dat`.

Bins and exclusions: see below (Task 6).
