#!/usr/bin/env bash
# Mutation run: for the unmodified design (baseline) and each mutants/*.patch, apply the patch to a scratch copy
# under build/mut/<name>/, run the cocotb tests, the four UVM tests and the formal tasks for ARCH, and record which
# of them fail. A mutant is caught if anything fails; the baseline must pass everything.
#   tools/mutation.sh [ARCH] [patch ...]      summary: build/mut/summary.md, logs: build/mut/<name>/*.log
#   tools/mutation.sh --noprops ...         same without rtl/mx_dot_props.sv in the simulations (build/mut_noprops/)
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [ "${1:-}" = "--noprops" ]; then NOPROPS=1; shift; fi
ARCH=${1:-1}
shift || true
PATCHES=("$@")
[ ${#PATCHES[@]} -eq 0 ] && PATCHES=("$ROOT"/mutants/*.patch)
UVM_TESTS=(directed_test random_test backpressure_test reset_inflight_test)
OUT="$ROOT/build/mut${NOPROPS:+_noprops}"
mkdir -p "$OUT"
SUM="$OUT/summary.md"
echo "| mutant | result | cocotb failures | UVM failures | formal failures |" > "$SUM"
echo "|---|---|---|---|---|" >> "$SUM"

run_one() {  # name, patch-or-empty
  local name=$1 patch=$2 S="$OUT/$1"
  rm -rf "$S"; mkdir -p "$S"
  cp -r "$ROOT"/rtl "$ROOT"/uvm "$ROOT"/tests "$ROOT"/vectors "$ROOT"/scripts "$ROOT"/tools "$ROOT"/formal \
        "$ROOT"/Makefile "$S"/
  rm -rf "$S/tests/cocotb/__pycache__"
  ln -s "$ROOT/.tools" "$S/.tools"
  ln -s "$ROOT/.venv" "$S/.venv"
  if [ -n "$patch" ]; then
    if ! patch -s -p1 -d "$S" < "$patch" > "$S/patch.log" 2>&1; then
      echo "| $name | PATCH FAILED | | | |" >> "$SUM"; echo "$name: patch failed"; return
    fi
  fi
  if [ "${NOPROPS:-0}" = 1 ]; then  # black-box only: drop the bound assertions from the simulations
    sed -i 's| \$(ROOT)/rtl/mx_dot_props.sv||' "$S/tests/cocotb/Makefile"
    sed -i 's| rtl/mx_dot_props.sv||' "$S/scripts/run-uvm.sh"
  fi
  # cocotb
  local coc_fail="" uvm_fail="" frm_fail=""
  ( cd "$S" && PATH="$ROOT/.venv/bin:$PATH" make -s -C tests/cocotb ARCH="$ARCH" ) > "$S/cocotb.log" 2>&1
  coc_fail=$(python3 - "$S/build/cocotb/arch$ARCH/results.xml" <<'EOF'
import sys, xml.etree.ElementTree as ET
try:
    root = ET.parse(sys.argv[1]).getroot()
except Exception:
    print("no-results"); sys.exit()
bad = [tc.get("name") for tc in root.iter("testcase") if tc.find("failure") is not None or tc.find("error") is not None]
n = sum(1 for _ in root.iter("testcase"))
print(" ".join(bad) if n else "no-tests")
EOF
)
  # UVM
  for t in "${UVM_TESTS[@]}"; do
    "$S/scripts/run-uvm.sh" "$t" "$ARCH" 1 > "$S/uvm_$t.log" 2>&1 || uvm_fail="$uvm_fail $t"
  done
  # formal
  "$S/scripts/formal.sh" "prove_a$ARCH" "bmc_a$ARCH" > "$S/formal.log" 2>&1
  frm_fail=$(grep -v ': PASS' "$S/formal.log" | grep -oE '^(prove|bmc)_a[01]' | tr '\n' ' ')
  local res
  if [ -z "$coc_fail$uvm_fail$frm_fail" ]; then res="missed"; else res="caught"; fi
  [ "$name" = baseline ] && { [ "$res" = missed ] && res="clean (expected)" || res="BASELINE FAILS"; }
  echo "| $name | $res | ${coc_fail:-none} | ${uvm_fail:- none} | ${frm_fail:-none} |" >> "$SUM"
  echo "$name: $res | cocotb: ${coc_fail:-none} | uvm:${uvm_fail:- none} | formal: ${frm_fail:-none}"
}

run_one baseline ""
for p in "${PATCHES[@]}"; do run_one "$(basename "$p" .patch)" "$p"; done
echo "summary: $SUM"
