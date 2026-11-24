#!/usr/bin/env bash
# Run SymbiYosys tasks of formal/mx_dot.sby (default: all tasks of the given ARCH list).
#   scripts/formal.sh [task ...]       e.g. scripts/formal.sh prove_a1 bmc_a1
# Work dirs and logs under build/formal/.
set -uo pipefail
source "$(dirname "$0")/env.sh"
TASKS=("$@")
[ ${#TASKS[@]} -eq 0 ] && TASKS=(prove_a1 bmc_a1 cover_a1 prove_a0 bmc_a0 cover_a0)
mkdir -p "$MXROOT/build/formal"
cd "$MXROOT/formal"; B="$MXROOT/build/formal"
fail=0
for t in "${TASKS[@]}"; do
  sby -f -d "$B/mx_dot_$t" mx_dot.sby "$t" > "$B/$t.log" 2>&1
  st=$(cat "$B/mx_dot_$t/status" 2>/dev/null || echo "NO-STATUS")
  echo "$t: $st"
  case "$st" in PASS*) ;; *) fail=1; grep -E 'Assert failed|failed|ERROR|Error|error' "$B/$t.log" | head -8 ;; esac
done
exit $fail
