#!/usr/bin/env bash
# Install the pinned toolchain into .tools/ (git-ignored). No sudo. Idempotent.
#   OSS CAD Suite (yosys, yosys-slang, sby, verilator, iverilog) - dated release
#   Antmicro verilator-uvm-example (+ its UVM submodule) at a pinned commit
#   OpenROAD-flow-scripts Docker image
# Versions/digests actually installed are written by scripts/versions.sh into docs/versions.md.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
T="$ROOT/.tools"
mkdir -p "$T"

OCS_DATE="${OCS_DATE:-2026-11-24}"
OCS_TGZ="oss-cad-suite-linux-x64-${OCS_DATE//-/}.tgz"
OCS_URL="https://github.com/YosysHQ/oss-cad-suite-build/releases/download/${OCS_DATE}/${OCS_TGZ}"
UVM_EX_URL="https://github.com/antmicro/verilator-uvm-example"
UVM_EX_COMMIT="${UVM_EX_COMMIT:-e2c9b49ab9a99298190dd1fb580bd59e2c0a7dd8}"
# The example's README downloads Accellera UVM from accellera.org; we use the same upstream 1800.2-2017 1.0 kit
# from Antmicro's GitHub mirror (master = upstream with workarounds reverted).
UVM_URL="https://github.com/antmicro/uvm-verilator"
UVM_COMMIT="${UVM_COMMIT:-795b5f263c5d440c26e6d3598b406d44dd23fbd9}"
ORFS_IMAGE="${ORFS_IMAGE:-openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124}"

if [ ! -x "$T/oss-cad-suite/bin/yosys" ]; then
  echo "== OSS CAD Suite $OCS_DATE"
  curl -fL --retry 3 -o "$T/$OCS_TGZ" "$OCS_URL"
  sha256sum "$T/$OCS_TGZ" > "$T/$OCS_TGZ.sha256"
  tar -xzf "$T/$OCS_TGZ" -C "$T"
  rm -f "$T/$OCS_TGZ"
fi

if [ ! -d "$T/uvm-example/.git" ]; then
  echo "== verilator-uvm-example"
  git clone --recurse-submodules "$UVM_EX_URL" "$T/uvm-example"
fi
if [ -n "$UVM_EX_COMMIT" ]; then
  git -C "$T/uvm-example" checkout -q "$UVM_EX_COMMIT"
  git -C "$T/uvm-example" submodule update --init --recursive
fi

if [ ! -d "$T/uvm/.git" ]; then
  echo "== UVM 1800.2-2017 1.0"
  git clone "$UVM_URL" "$T/uvm"
fi
git -C "$T/uvm" checkout -q "$UVM_COMMIT"

if [ "${SKIP_ORFS:-0}" != 1 ]; then
  echo "== ORFS image $ORFS_IMAGE"
  docker pull "$ORFS_IMAGE"
  docker tag "$ORFS_IMAGE" openroad/orfs:latest 2>/dev/null || true
fi
echo "setup-tools: done"
