#!/usr/bin/env bash
# Full regression from a clean checkout of HEAD: model tests, cocotb, all UVM tests (seed 1, plus random_test with
# seeds 2 and 3), coverage and formal, for ARCH=1 and 0.
#   scripts/regress.sh [--mutation]      (or: make regress [MUTATION=1])
# --mutation also runs tools/mutation.sh for both ARCH in the clone and checks each summary against
# docs/results/mutation.md with tools/check_mutation.py (about an hour).
# The clone goes to build/clean/ and reuses this checkout's pinned tools (.tools) and Python env (.venv) via
# symlinks. Logs go to build/clean/logs/<step>.log; prints one PASS/FAIL line per step and exits 1 on any failure.
# The clone must be exactly this checkout's HEAD, including when regress is started from a git worktree.
# Record that sha, detach the clone onto it, and exit 1 if rev-parse HEAD in the clone differs. Do not
# assume git clone checked out the invoking commit.
# The frozen mx_dot port check (tests/test_frozen.py) reads the shared contracts from MXCORE_CONTRACTS, by default
# contracts/ next to this checkout (the clone's parent has none), and fails if they are missing (review M1).
set -u
MUT=0
[ "${1:-}" = "--mutation" ] && MUT=1
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export MXCORE_CONTRACTS="${MXCORE_CONTRACTS:-$ROOT/../contracts}"
export MXCORE_REQUIRE_CONTRACT=1
C="$ROOT/build/clean"
rm -rf "$C"
HEAD_SHA="$(git -C "$ROOT" rev-parse HEAD)" || exit 1
git clone -q "$ROOT" "$C/mxcore" || exit 1
git -C "$C/mxcore" checkout --detach "$HEAD_SHA" || exit 1
CLONE_SHA="$(git -C "$C/mxcore" rev-parse HEAD)" || exit 1
if [ "$CLONE_SHA" != "$HEAD_SHA" ]; then
  echo "regress: clean clone HEAD $CLONE_SHA differs from invoking HEAD $HEAD_SHA" >&2
  exit 1
fi
ln -s "$ROOT/.tools" "$C/mxcore/.tools"
ln -s "$ROOT/.venv" "$C/mxcore/.venv"
mkdir -p "$C/logs"
echo "clean checkout: $(git -C "$C/mxcore" log --oneline -1)"
T0=$(date +%s)

fail=0
step() {  # step <name> <command...>   (run inside the clone)
  local name="$1"; shift
  local t=$(date +%s)
  if (cd "$C/mxcore" && PATH="$ROOT/.venv/bin:$PATH" "$@") > "$C/logs/$name.log" 2>&1; then
    echo "PASS $name ($(( $(date +%s) - t )) s)"
  else
    echo "FAIL $name (log $C/logs/$name.log)"; fail=1
  fi
}

step model-tests make test
for a in 1 0; do
  step "cocotb_a$a"   make cocotb ARCH="$a"
  step "uvm-all_a$a"  make uvm-all ARCH="$a" SEED=1
  step "coverage_a$a" make coverage ARCH="$a" SEED=1
  for s in 2 3; do step "uvm-random_a${a}_s$s" make uvm TEST=random_test ARCH="$a" SEED="$s"; done
  step "formal_a$a"   make formal ARCH="$a"
done
if [ "$MUT" = 1 ]; then
  for a in 1 0; do
    step "mutation_a$a" bash tools/mutation.sh "$a"
    step "mutation-check_a$a" python3 tools/check_mutation.py "build/mut_a$a/summary.md" docs/results/mutation.md
  done
fi
grep -h "^PASS\|^FAIL" "$C"/logs/uvm-all_a*.log
grep -h "^prove\|^bmc\|^cover" "$C"/logs/formal_a*.log
echo "regress: $([ $fail = 0 ] && echo PASS || echo FAIL), $(( $(date +%s) - T0 )) s"
exit "$fail"
