# Source me: puts the pinned tools on PATH and defines every toolchain pin.
# This is the one place the pins live. docs/versions.md records the same values (tests/test_scripts.py checks),
# scripts/setup-tools.sh installs exactly these and scripts/check-tools.sh verifies what is installed.
# shellcheck disable=SC2034  # the pins are read by the scripts that source this file
MXROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export MXROOT
export PATH="$MXROOT/.tools/oss-cad-suite/bin:$PATH"
export UVM_HOME="$MXROOT/.tools/uvm/src"

# OSS CAD Suite: the dated release and the sha256 of its linux-x64 tarball.
OCS_DATE="2026-11-24"
OCS_SHA256="b19b923934ff1625c8d8057d1f652e37f4272bcb6a5e391df5b090d06ff51efb"
# What the pinned suite's tools print for `verilator --version` and `yosys -V`.
VERILATOR_VERSION="Verilator 5.055 devel rev v5.054-374-gb3a6da96b (mod)"
YOSYS_VERSION="Yosys 0.71+101 (git sha1 c20ecc62a, Release, Clang /usr/bin/clang++ 21.1.8)"
# UVM 1800.2-2017 1.0 (Antmicro's mirror of the Accellera kit) and the Antmicro verilator-uvm-example.
UVM_COMMIT="795b5f263c5d440c26e6d3598b406d44dd23fbd9"
UVM_EX_COMMIT="e2c9b49ab9a99298190dd1fb580bd59e2c0a7dd8"
# OpenROAD-flow-scripts image, pinned by digest (scripts/synth.sh, scripts/check-tools.sh orfs).
ORFS_IMAGE="openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124"
export ORFS_IMAGE
