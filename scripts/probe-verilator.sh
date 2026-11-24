#!/usr/bin/env bash
# Probe Verilator feature support with scripts/probe/probe.sv (log: build/probe/probe.log)
set -uo pipefail
source "$(dirname "$0")/env.sh"
mkdir -p "$MXROOT/build/probe"; cp "$MXROOT/scripts/probe/probe.sv" "$MXROOT/build/probe/"; cd "$MXROOT/build/probe"
{ verilator --binary --timing --coverage -Wno-fatal --top-module probe probe.sv -o Vprobe && ./obj_dir/Vprobe; } > probe.log 2>&1
echo "rc=$?"
grep -E 'Warning|Error|gap=|coverage=' probe.log | head -30
