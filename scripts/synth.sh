#!/usr/bin/env bash
# Run ORFS (ASAP7, RTL to GDS) on mx_dot in the ORFS image pinned by digest in scripts/env.sh.
#   scripts/synth.sh ARCH [PERIOD_PS]      default period 1000 ps (1.0 GHz)
# Output: build/synth/arch<ARCH>_p<PERIOD>/ (work dir, log flow.log); prints the key metrics.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "$ROOT/scripts/env.sh"   # ORFS_IMAGE (pinned digest)
ARCH=${1:?ARCH}
PER=${2:-1000}
O="$ROOT/build/synth/arch${ARCH}_p${PER}"
rm -rf "$O"; mkdir -p "$O"
docker run --rm -u "$(id -u):$(id -g)" -v "$ROOT:/mx:ro" -v "$O:/out" \
  -e MX_ARCH="$ARCH" -e MX_CLK_PS="$PER" "$ORFS_IMAGE" bash -c '
    cd /OpenROAD-flow-scripts/flow && source ../env.sh > /dev/null 2>&1
    make DESIGN_CONFIG=/mx/synth/config.mk WORK_HOME=/out/work MX_ARCH=$MX_ARCH
  ' > "$O/flow.log" 2>&1
rc=$?
echo "ARCH=$ARCH period=${PER}ps rc=$rc (log $O/flow.log)"
python3 "$ROOT/tools/synth_metrics.py" "$O" "$ARCH" "$PER"
exit $rc
