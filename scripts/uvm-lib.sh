# Sourced by scripts/run-uvm.sh and scripts/run-uvm-tile.sh.
# Caller sets TEST, SEED, OUT, TOP, MARKER, DEFINE, TAG, SHOW, and the arrays SRCS, INC, DEPS.
# Extra plusargs are "$@". PROPS defaults to 1; PROPS=0 drops every *_props.sv from SRCS.
# The binary is rebuilt when it is missing, a source is newer, or PROPS/DEFINE/TOP changed.
# shellcheck disable=SC1091
if [ -z "${MXROOT:-}" ]; then
  source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
fi
: "${PROPS:=1}"

if [ "$PROPS" = 0 ]; then
  _kept=()
  for _s in "${SRCS[@]}"; do
    case "$_s" in
      *_props.sv) ;;
      *) _kept+=("$_s") ;;
    esac
  done
  SRCS=("${_kept[@]}")
fi

BIN="$OUT/obj_dir/V$TOP"
META="$OUT/obj_dir/uvm-build.meta"
meta_now="$PROPS $DEFINE $TOP"
need_build=0
if [ ! -x "$BIN" ]; then
  need_build=1
fi
if [ ! -f "$META" ] || [ "$(cat "$META")" != "$meta_now" ]; then
  need_build=1
fi
for _f in "${SRCS[@]}" "${DEPS[@]}"; do
  if [ "$_f" -nt "$BIN" ]; then
    need_build=1
  fi
done
if [ "$need_build" = 1 ]; then
  echo "building $TAG (log $OUT/build.log)"
  # shellcheck disable=SC2086
  verilator --binary -j "$(nproc)" --timing --coverage --assert --timescale 1ns/1ps \
    -Wno-fatal -Wno-lint -Wno-style \
    --Mdir "$OUT/obj_dir" --top-module "$TOP" -o "V$TOP" \
    +incdir+"$UVM_HOME" "${INC[@]}" +define+UVM_NO_DPI $DEFINE \
    "$UVM_HOME/uvm_pkg.sv" "${SRCS[@]}" > "$OUT/build.log" 2>&1
  rc=$?
  if [ $rc -ne 0 ]; then
    echo "BUILD FAILED rc=$rc"
    grep -E '%Error' "$OUT/build.log" | head -20
    exit "$rc"
  fi
  mkdir -p "$OUT/obj_dir"
  printf '%s\n' "$meta_now" > "$META"
fi

LOG="$OUT/${TEST}_s${SEED}.log"
"$BIN" +UVM_TESTNAME="$TEST" +verilator+seed+"$SEED" \
  +verilator+coverage+file+"$OUT/${TEST}_s${SEED}.dat" \
  +UVM_TIMEOUT=1000000000,YES +verilator+rand+reset+2 \
  "$@" > "$LOG" 2>&1
rc=$?
grep -E "$SHOW" "$LOG" | sed 's/^/  /'
grep -m 12 -E '^UVM_(ERROR|FATAL) [^:]' "$LOG" | sed 's/^/  /'
if [ "$rc" -ne 0 ] || ! grep -q "$MARKER" "$LOG" || ! grep -qE 'UVM_ERROR :\s+0' "$LOG" || ! grep -qE 'UVM_FATAL :\s+0' "$LOG"; then
  echo "FAIL $TEST $TAG seed=$SEED (rc=$rc, log $LOG)"
  exit 1
fi
echo "PASS $TEST $TAG seed=$SEED"
