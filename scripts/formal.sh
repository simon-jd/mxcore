#!/usr/bin/env bash
# Run SymbiYosys tasks. The task name picks the .sby file:
#   *_a0 / *_a1          formal/mx_dot.sby       (mx_dot, ARCH 0/1)
#   *_f1 / *_f2          formal/mx_dot8.sby      (mx_dot8, E4M3/E5M2)
#   tile_*               formal/mx_tile.sby      (mx_tile_axi)
#   stub_bmc_*           formal/mx_dot_stub.sby  (mx_dot_stub on its own)
#   scripts/formal.sh [task ...]       e.g. scripts/formal.sh prove_a1 bmc_a1
# Default: the phase-1/2 mx_dot tasks. scripts/formal.sh p3 runs the phase-3 tasks.
# Work dirs and logs under build/formal/.
set -uo pipefail
source "$(dirname "$0")/env.sh"
TASKS=("$@")
P3=(prove_f1 bmc_f1 cover_f1 prove_f2 bmc_f2 cover_f2 tile_prove_f0 tile_prove_f1 tile_bmc_f0 tile_bmc_stub_f0 tile_cover_f0 stub_bmc_lat2 stub_bmc_lat3)
[ ${#TASKS[@]} -eq 0 ] && TASKS=(prove_a1 bmc_a1 cover_a1 prove_a0 bmc_a0 cover_a0)
[ "${TASKS[0]}" = p3 ] && TASKS=("${P3[@]}")
mkdir -p "$MXROOT/build/formal"
cd "$MXROOT/formal"; B="$MXROOT/build/formal"
fail=0
for t in "${TASKS[@]}"; do
  case "$t" in
    tile_*) sby=mx_tile ;;
    stub_bmc_*) sby=mx_dot_stub ;;
    *_f1|*_f2) sby=mx_dot8 ;;
    *) sby=mx_dot ;;
  esac
  start=$SECONDS
  sby -f -d "$B/${sby}_$t" "$sby.sby" "$t" > "$B/$t.log" 2>&1
  st=$(cut -d' ' -f1 "$B/${sby}_$t/status" 2>/dev/null || echo "NO-STATUS")
  echo "$t: $st ($((SECONDS - start)) s)"
  case "$st" in PASS*) ;; *) fail=1; grep -E 'Assert failed|failed|ERROR|Error|error' "$B/$t.log" | head -8 ;; esac
done
exit $fail
