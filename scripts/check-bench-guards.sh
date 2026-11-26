#!/usr/bin/env bash
# Hang guard (review I16) and signed-zero guard (review I14).
#
# Builds a scratch copy of HEAD with git archive under build/bench-guards/ (uncommitted
# edits do not leak in) and checks two things:
#   (a) With mx_dot's in_ready tied low in that copy only, `make cocotb ARCH=1 PROPS=0`
#       ends by itself with failing tests, before an outer `timeout 1200`.
#       PROPS=0 leaves the property files out. With them compiled, h_count's $stop
#       fails every test in a few cycles and the bench bound never runs. The guard
#       passes only when the log shows that bench bound.
#   (b) With mutants/p3_pe_acc_neg0.patch applied in a second copy, `make cocotb-tile FMT=0`
#       fails in test_tile_signed_zero.
# Exits 0 only when both guards work. Reuses this checkout's .tools and .venv via symlinks.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BASE="$ROOT/build/bench-guards"
HANG_TIMEOUT=1200
NEG0_TIMEOUT=1800
mkdir -p "$BASE"

archive() {  # dest
  local dest=$1
  rm -rf "$dest"
  mkdir -p "$dest"
  git -C "$ROOT" archive HEAD | tar -x -C "$dest"
  ln -s "$ROOT/.tools" "$dest/.tools"
  ln -s "$ROOT/.venv" "$dest/.venv"
}

summarise() {  # results.xml  -> prints "FAIL name" / "PASS name", sets SUM_FAIL and SUM_PASS
  SUM_FAIL=""
  SUM_PASS=""
  python3 - "$1" << 'PY'
import sys
import xml.etree.ElementTree as ET
path = sys.argv[1]
try:
    cases = list(ET.parse(path).getroot().iter("testcase"))
except (OSError, ET.ParseError) as exc:
    print(f"no results: {exc}", file=sys.stderr)
    sys.exit(2)
fail, ok = [], []
for c in cases:
    name = c.get("name")
    bad = c.find("failure") is not None or c.find("error") is not None
    (fail if bad else ok).append(name)
    print(("FAIL" if bad else "PASS") + " " + name)
print(f"{len(fail)} failed, {len(ok)} passed, {len(cases)} total", file=sys.stderr)
sys.exit(0 if fail else 1)
PY
}

hang_guard() {
  local dest="$BASE/hang" log="$BASE/hang.log" t0 rc dt xml
  echo "hang-guard: archiving HEAD and tying mx_dot in_ready low"
  archive "$dest" || return 1
  python3 - "$dest/rtl/mx_dot.sv" << 'PY' || return 1
import sys
from pathlib import Path
p = Path(sys.argv[1])
old = "assign in_ready  = rdy_q && rst_n;"
new = "assign in_ready  = 1'b0;"
text = p.read_text()
n = text.count(old)
if n != 1:
    raise SystemExit(f"{p}: expected 1 in_ready assign, found {n}")
p.write_text(text.replace(old, new, 1))
PY
  # the working tree's mx_dot.sv must be untouched
  if ! git -C "$ROOT" diff --quiet -- rtl/mx_dot.sv; then
    echo "hang-guard: rtl/mx_dot.sv in the working tree changed" >&2
    return 1
  fi
  t0=$(date +%s)
  # Command-line PROPS reaches tests/cocotb through $(MAKE). PROPS ?= 1 does not override it.
  timeout -k 15 "$HANG_TIMEOUT" make -C "$dest" cocotb ARCH=1 PROPS=0 > "$log" 2>&1
  rc=$?
  dt=$(( $(date +%s) - t0 ))
  echo "hang-guard: make cocotb ARCH=1 PROPS=0 exit $rc after ${dt}s (timeout ${HANG_TIMEOUT}s) log $log"
  if [ "$rc" -eq 124 ] || [ "$dt" -ge "$HANG_TIMEOUT" ]; then
    echo "hang-guard: still running at the outer timeout" >&2
    return 1
  fi
  if [ "$rc" -eq 0 ]; then
    echo "hang-guard: suite passed; tying in_ready low did not fail the tests" >&2
    return 1
  fi
  xml="$dest/build/cocotb/arch1/results.xml"
  # summarise exits 0 when at least one testcase failed; its stdout is the PASS/FAIL lines
  if ! summarise "$xml" > "$BASE/hang.results"; then
    echo "hang-guard: no failing testcase in $xml" >&2
    return 1
  fi
  echo "hang-guard: results $xml"
  cat "$BASE/hang.results"
  if grep -q '^PASS ' "$BASE/hang.results"; then
    echo "hang-guard: a test passed with in_ready tied low" >&2
    return 1
  fi
  # Any all-fail results.xml is not enough: h_count's $stop does that too.
  if ! grep -q "no input handshake" "$log"; then
    echo "hang-guard: bench handshake bound did not fire" >&2
    return 1
  fi
  if grep -q "u_props.h_count" "$log"; then
    echo "hang-guard: property h_count stopped the sim; PROPS=0 did not take effect" >&2
    return 1
  fi
  if ! grep -q "sim_build_noprops" "$log"; then
    echo "hang-guard: black-box build directory was not used" >&2
    return 1
  fi
  return 0
}

neg0_guard() {
  local dest="$BASE/neg0" log="$BASE/neg0.log" t0 rc dt xml
  echo "signed-zero-guard: archiving HEAD and applying mutants/p3_pe_acc_neg0.patch"
  archive "$dest" || return 1
  if ! (cd "$dest" && git apply "$dest/mutants/p3_pe_acc_neg0.patch") > "$BASE/neg0.patch" 2>&1; then
    echo "signed-zero-guard: patch did not apply" >&2
    cat "$BASE/neg0.patch" >&2
    return 1
  fi
  t0=$(date +%s)
  timeout -k 15 "$NEG0_TIMEOUT" make -C "$dest" cocotb-tile FMT=0 > "$log" 2>&1
  rc=$?
  dt=$(( $(date +%s) - t0 ))
  echo "signed-zero-guard: make cocotb-tile FMT=0 exit $rc after ${dt}s log $log"
  if [ "$rc" -eq 0 ]; then
    echo "signed-zero-guard: suite passed on p3_pe_acc_neg0" >&2
    return 1
  fi
  if [ "$rc" -eq 124 ]; then
    echo "signed-zero-guard: timed out" >&2
    return 1
  fi
  xml="$dest/build/cocotb/tile_f0/results.xml"
  echo "signed-zero-guard: results $xml"
  if ! summarise "$xml" > "$BASE/neg0.results"; then
    echo "signed-zero-guard: no failing testcase in $xml" >&2
    return 1
  fi
  cat "$BASE/neg0.results"
  if ! grep -q '^FAIL test_tile_signed_zero$' "$BASE/neg0.results"; then
    echo "signed-zero-guard: test_tile_signed_zero did not fail" >&2
    return 1
  fi
  return 0
}

fail=0
hang_guard || fail=1
neg0_guard || fail=1
if [ "$fail" -eq 0 ]; then
  echo "bench-guards: PASS"
else
  echo "bench-guards: FAIL"
fi
exit "$fail"
