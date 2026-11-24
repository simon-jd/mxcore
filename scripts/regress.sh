#!/usr/bin/env bash
# Full regression from a clean checkout of HEAD: model tests, cocotb, all UVM tests and formal, for ARCH=1 and 0.
# The clone goes to build/clean/ and reuses this checkout's pinned tools (.tools) and Python env (.venv) via
# symlinks. Logs go to build/clean/logs/<step>.log; prints one PASS/FAIL line per step and exits 1 on any failure.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
C="$ROOT/build/clean"
rm -rf "$C"
git clone -q "$ROOT" "$C/mxcore" || exit 1
ln -s "$ROOT/.tools" "$C/mxcore/.tools"
ln -s "$ROOT/.venv" "$C/mxcore/.venv"
mkdir -p "$C/logs"
echo "clean checkout: $(git -C "$C/mxcore" log --oneline -1)"

fail=0
step() {  # step <name> <make args...>
  local name="$1"; shift
  if (cd "$C/mxcore" && PATH="$ROOT/.venv/bin:$PATH" make "$@") > "$C/logs/$name.log" 2>&1; then
    echo "PASS $name"
  else
    echo "FAIL $name (log $C/logs/$name.log)"; fail=1
  fi
}

step model-tests test
for a in 1 0; do
  step "cocotb_a$a"  cocotb ARCH="$a"
  step "uvm-all_a$a" uvm-all ARCH="$a" SEED=1
  step "coverage_a$a" coverage ARCH="$a" SEED=1
  step "formal_a$a"  formal ARCH="$a"
done
grep -h "^PASS\|^FAIL" "$C"/logs/uvm-all_a*.log
grep -h "^prove\|^bmc\|^cover" "$C"/logs/formal_a*.log
exit "$fail"
