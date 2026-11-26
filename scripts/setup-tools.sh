#!/usr/bin/env bash
# Install the pinned toolchain into .tools/ (git-ignored). No sudo. Idempotent: a tool that already matches its pin
# is left alone, and an install that does not match is reported, never replaced or deleted.
#   OSS CAD Suite (yosys, yosys-slang, sby, verilator, iverilog): dated release; the tarball is checked against its
#     sha256 before it is extracted, and an existing .tools/oss-cad-suite is kept only if its VERSION file names the
#     pinned release
#   Antmicro verilator-uvm-example at a pinned commit
#   UVM 1800.2-2017 1.0 (Antmicro's mirror of the Accellera kit) at a pinned commit
#   OpenROAD-flow-scripts Docker image, pinned by digest (needed only for synthesis, scripts/synth.sh)
# Every pin lives in scripts/env.sh; docs/versions.md records the same values and the host prerequisites (perl,
# make, g++, git, curl; Docker for synthesis only). scripts/check-tools.sh verifies what is installed.
#   SKIP_ORFS=1       do not pull the ORFS image (simulation and formal only). Without docker on PATH the pull is
#                     skipped with a warning.
#   SETUP_DRY_RUN=1   change nothing: print what would be downloaded, checked out or pulled.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "$ROOT/scripts/env.sh"   # OCS_DATE, OCS_SHA256, UVM_EX_COMMIT, UVM_COMMIT, ORFS_IMAGE
T="$ROOT/.tools"
DRY="${SETUP_DRY_RUN:-0}"
die() { echo "setup-tools: $*" >&2; exit 1; }
run() { if [ "$DRY" = 1 ]; then echo "   would run: $*"; else "$@"; fi; }

OCS="$T/oss-cad-suite"
OCS_STAMP="${OCS_DATE//-/}"   # what the suite's VERSION file holds
OCS_TGZ="oss-cad-suite-linux-x64-${OCS_STAMP}.tgz"
OCS_URL="https://github.com/YosysHQ/oss-cad-suite-build/releases/download/${OCS_DATE}/${OCS_TGZ}"
UVM_EX_URL="https://github.com/antmicro/verilator-uvm-example"
# The example's README downloads Accellera UVM from accellera.org; we use the same upstream 1800.2-2017 1.0 kit
# from Antmicro's GitHub mirror (master = upstream with workarounds reverted).
UVM_URL="https://github.com/antmicro/uvm-verilator"

[ -d "$T" ] || run mkdir -p "$T"

if [ -e "$OCS" ]; then
  have="$(cat "$OCS/VERSION" 2>/dev/null || echo "none (no VERSION file)")"
  [ "$have" = "$OCS_STAMP" ] || die "$OCS holds release $have, but scripts/env.sh pins OCS_DATE=$OCS_DATE \
(VERSION $OCS_STAMP). This script does not remove an existing install: move or delete $OCS yourself, then rerun it."
  echo "== OSS CAD Suite $OCS_DATE: installed, up to date"
else
  echo "== OSS CAD Suite $OCS_DATE"
  run curl -fL --retry 3 -o "$T/$OCS_TGZ" "$OCS_URL"
  if [ "$DRY" = 1 ]; then
    echo "   would check: sha256 $OCS_SHA256"
  elif ! echo "$OCS_SHA256  $T/$OCS_TGZ" | sha256sum -c -; then
    rm -f "$T/$OCS_TGZ"
    die "$OCS_TGZ does not match OCS_SHA256 in scripts/env.sh; removed the download, nothing was extracted"
  fi
  run tar -xzf "$T/$OCS_TGZ" -C "$T"
  run rm -f "$T/$OCS_TGZ"
  if [ "$DRY" != 1 ]; then
    [ "$(cat "$OCS/VERSION" 2>/dev/null)" = "$OCS_STAMP" ] || die "the extracted suite's VERSION is not $OCS_STAMP"
  fi
fi

# at_commit NAME DIR URL COMMIT [submodules]: clone DIR if it is missing, then check out COMMIT unless HEAD already
# is COMMIT.
at_commit() {
  local name="$1" dir="$2" url="$3" commit="$4" sub="${5:-}" head=none
  if [ ! -d "$dir/.git" ]; then
    echo "== $name: cloning $url"
    run git clone ${sub:+--recurse-submodules} "$url" "$dir"
  fi
  if [ -d "$dir/.git" ]; then
    head="$(git -C "$dir" rev-parse HEAD)"
  fi
  if [ "$head" = "$commit" ]; then
    echo "== $name: at $commit, up to date"
    return 0
  fi
  echo "== $name: checking out $commit"
  run git -C "$dir" checkout -q "$commit"
  if [ -n "$sub" ]; then
    run git -C "$dir" submodule update --init --recursive
  fi
}
at_commit verilator-uvm-example "$T/uvm-example" "$UVM_EX_URL" "$UVM_EX_COMMIT" submodules
at_commit "UVM 1800.2-2017 1.0" "$T/uvm" "$UVM_URL" "$UVM_COMMIT"

if [ "${SKIP_ORFS:-0}" = 1 ]; then
  echo "== ORFS image: skipped (SKIP_ORFS=1; only scripts/synth.sh needs it)"
elif ! command -v docker > /dev/null; then
  echo "setup-tools: WARNING: docker not found, ORFS image not pulled (only scripts/synth.sh needs it;" \
       "SKIP_ORFS=1 skips it without this warning)" >&2
elif docker image inspect "$ORFS_IMAGE" > /dev/null 2>&1; then
  echo "== ORFS image $ORFS_IMAGE: present, up to date"
else
  echo "== ORFS image $ORFS_IMAGE"
  run docker pull "$ORFS_IMAGE"
fi
if [ "$DRY" = 1 ]; then echo "setup-tools: done (dry run, nothing changed)"; else echo "setup-tools: done"; fi
