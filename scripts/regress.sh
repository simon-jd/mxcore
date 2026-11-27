#!/usr/bin/env bash
# Full regression from a clean checkout of HEAD, phases 1-3.
#   scripts/regress.sh [--mutation]      (or: make regress [MUTATION=1])
# Phase 1-2 (mx_dot, ARCH=1 and 0): model tests, lint, cocotb, all UVM tests (seed 1, plus random_test with seeds 2
# and 3), coverage and formal.
# Phase 3: cocotb for mx_dot8 (FMT 1, 2), fp32_add, mx_tile and mx_tile_axi (FMT 0, 1, 2); every UVM tile test for
# FMT 0, 1, 2 (seed 1); make coverage-p3 (checks the bins against docs/results/coverage_p3.md); scripts/formal.sh p3.
# --mutation also runs tools/mutation.sh for both ARCH, then without the properties (--noprops) on the mutants of
# the black-box tables, and tools/mutation_p3.sh for FMT 0, 1, 2, and checks every summary against
# docs/results/mutation.md with tools/check_mutation.py (several hours).
# The clone goes to build/clean/ and reuses this checkout's pinned tools (.tools) and Python env (.venv) via
# symlinks. Logs go to build/clean/logs/<step>.log; prints one PASS/FAIL line per step and exits 1 on any failure.
# The clone must be exactly this checkout's HEAD, including when regress is started from a git worktree.
# Record that sha, detach the clone onto it, and exit 1 if rev-parse HEAD in the clone differs. Do not
# assume git clone checked out the invoking commit.
# The frozen mx_dot port check (tests/test_frozen.py) reads the shared contracts from MXCORE_CONTRACTS, by default
# contracts/ next to this checkout (the clone's parent has none), and fails if they are missing (review M1).
# REGRESS_DRY_RUN=1 prints "STEP <name>: <command>" for each step and runs nothing (tests/test_scripts.py).
set -u
MUT=0
[ "${1:-}" = "--mutation" ] && MUT=1
DRY="${REGRESS_DRY_RUN:-0}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export MXCORE_CONTRACTS="${MXCORE_CONTRACTS:-$ROOT/../contracts}"
export MXCORE_REQUIRE_CONTRACT=1
C="$ROOT/build/clean"
T0=$(date +%s)
fail=0

if [ "$DRY" = 1 ]; then
  echo "regress: dry run, nothing is cloned or executed"
  step() { local name="$1"; shift; echo "STEP $name: $*"; }
else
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
echo "started: $(date -Is)"

step() {  # step <name> <command...>   (run inside the clone)
  local name="$1"; shift
  local t=$(date +%s)
  if (cd "$C/mxcore" && PATH="$ROOT/.venv/bin:$PATH" "$@") > "$C/logs/$name.log" 2>&1; then
    echo "PASS $name ($(( $(date +%s) - t )) s)"
  else
    echo "FAIL $name (log $C/logs/$name.log)"; fail=1
  fi
}
fi

# Phases 1-2
step model-tests make test
step lint make lint
for a in 1 0; do
  step "cocotb_a$a"   make cocotb ARCH="$a"
  step "uvm-all_a$a"  make uvm-all ARCH="$a" SEED=1
  step "coverage_a$a" make coverage ARCH="$a" SEED=1
  for s in 2 3; do step "uvm-random_a${a}_s$s" make uvm TEST=random_test ARCH="$a" SEED="$s"; done
  step "formal_a$a"   make formal ARCH="$a"
done

# Phase 3
for f in 1 2; do step "cocotb8_f$f" make cocotb8 FMT="$f"; done
step cocotb-add make cocotb-add
for f in 0 1 2; do
  step "cocotb-tile_f$f" make cocotb-tile FMT="$f"
  step "cocotb-axi_f$f"  make cocotb-axi FMT="$f"
done
for f in 0 1 2; do step "uvm-tile-all_f$f" make uvm-tile-all FMT="$f" SEED=1; done
step coverage-p3 make coverage-p3
step formal-p3 bash scripts/formal.sh p3

if [ "$MUT" = 1 ]; then
  for a in 1 0; do
    step "mutation_a$a" bash tools/mutation.sh "$a"
    step "mutation-check_a$a" python3 tools/check_mutation.py "build/mut_a$a/summary.md" docs/results/mutation.md
  done
  # The black-box tables of mutation.md cover these mutants (the ones the bound properties helped catch).
  NOPROPS_A1=(m5_stall_update.patch m6_reset_survivor.patch m8_skid_overrun.patch)
  NOPROPS_A0=(m5_stall_update.patch m6_reset_survivor.patch m9_a0_short_block.patch m10_a0_f_overwrite.patch
              m11_a0_early_ready.patch m12_a0_acc_no_clear.patch)
  step mutation-noprops_a1 bash tools/mutation.sh --noprops 1 "${NOPROPS_A1[@]}"
  step mutation-noprops-check_a1 python3 tools/check_mutation.py build/mut_a1_noprops/summary.md \
    docs/results/mutation.md
  step mutation-noprops_a0 bash tools/mutation.sh --noprops 0 "${NOPROPS_A0[@]}"
  step mutation-noprops-check_a0 python3 tools/check_mutation.py build/mut_a0_noprops/summary.md \
    docs/results/mutation.md
  for f in 0 1 2; do
    step "mutation-p3_f$f" bash tools/mutation_p3.sh "$f"
    step "mutation-p3-check_f$f" python3 tools/check_mutation.py "build/mut_p3_f$f/summary.md" \
      docs/results/mutation.md
  done
fi

if [ "$DRY" = 1 ]; then
  exit 0
fi
grep -h "^PASS\|^FAIL" "$C"/logs/uvm-all_a*.log "$C"/logs/uvm-tile-all_f*.log
grep -h "^prove\|^bmc\|^cover\|^tile_\|^stub_" "$C"/logs/formal_a*.log "$C"/logs/formal-p3.log
echo "finished: $(date -Is)"
echo "regress: $([ $fail = 0 ] && echo PASS || echo FAIL), $(( $(date +%s) - T0 )) s"
exit "$fail"
