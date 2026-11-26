#!/usr/bin/env bash
# Run ORFS (ASAP7, RTL to GDS) in the ORFS image pinned by digest in scripts/env.sh.
#   scripts/synth.sh ARCH [PERIOD_PS]                mx_dot (phase 2 form)
#   scripts/synth.sh mx_dot ARCH [PERIOD_PS]         mx_dot, ARCH 0 or 1        -> build/synth/arch<ARCH>_p<PERIOD>/
#   scripts/synth.sh mx_dot8 FMT [PERIOD_PS]         mx_dot8, FMT 1 or 2        -> build/synth/mx_dot8_f<FMT>_p<PERIOD>/
#   scripts/synth.sh mx_tile_axi FMT [PERIOD_PS]     mx_tile_axi, FMT 0, 1 or 2 -> build/synth/mx_tile_axi_f<FMT>_p<PERIOD>/
# Default period 1000 ps (1.0 GHz). Output: the work dir, flow.log, metrics.json (tools/synth_metrics.py); prints the
# key metrics. SYNTH_DRY_RUN=1 prints the resolved settings and exits (tests/test_synth_metrics.py).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "$ROOT/scripts/env.sh"   # ORFS_IMAGE (pinned digest)
die() { echo "synth.sh: $*" >&2; exit 2; }

if [[ ${1:?DESIGN or ARCH} =~ ^[0-9]+$ ]]; then DESIGN=mx_dot; else DESIGN=$1; shift; fi
P=${1:?ARCH or FMT}
PER=${2:-1000}
case $DESIGN in
  mx_dot)      [[ $P =~ ^[01]$ ]]  || die "mx_dot ARCH must be 0 or 1"
               O="$ROOT/build/synth/arch${P}_p${PER}"; CFG=config.mk; ENVS="MX_ARCH=$P" ;;
  mx_dot8)     [[ $P =~ ^[12]$ ]]  || die "mx_dot8 FMT must be 1 or 2"
               O="$ROOT/build/synth/mx_dot8_f${P}_p${PER}"; CFG=config_p3.mk; ENVS="MX_TOP=mx_dot8 MX_FMT=$P MX_CLK_PORT=clk" ;;
  mx_tile_axi) [[ $P =~ ^[012]$ ]] || die "mx_tile_axi FMT must be 0, 1 or 2"
               O="$ROOT/build/synth/mx_tile_axi_f${P}_p${PER}"; CFG=config_p3.mk
               ENVS="MX_TOP=mx_tile_axi MX_FMT=$P MX_CLK_PORT=aclk" ;;
  *)           die "unknown design $DESIGN (mx_dot, mx_dot8, mx_tile_axi)" ;;
esac
if [ "${SYNTH_DRY_RUN:-0}" = 1 ]; then
  echo "design=$DESIGN param=$P period=$PER out=$O config=/mx/synth/$CFG $ENVS"; exit 0
fi

rm -rf "$O"; mkdir -p "$O"
# shellcheck disable=SC2086  # ENVS is a list of VAR=value words
docker run --rm -u "$(id -u):$(id -g)" -v "$ROOT:/mx:ro" -v "$O:/out" \
  -e MX_CLK_PS="$PER" -e MX_ENVS="$ENVS" "$ORFS_IMAGE" bash -c '
    cd /OpenROAD-flow-scripts/flow && source ../env.sh > /dev/null 2>&1
    export $MX_ENVS
    make DESIGN_CONFIG=/mx/synth/'"$CFG"' WORK_HOME=/out/work $MX_ENVS
  ' > "$O/flow.log" 2>&1
rc=$?
echo "$DESIGN param=$P period=${PER}ps rc=$rc (log $O/flow.log)"
python3 "$ROOT/tools/synth_metrics.py" "$O" "$DESIGN" "$P" "$PER"
exit $rc
