#!/usr/bin/env bash
# Read-only STA on a finished scripts/synth.sh directory.
#   scripts/sta_paths.sh OUTDIR RECORD.json
# Loads 6_final.odb the way the ORFS final report does: the same liberty files,
# 6_final.sdc, setRC.tcl, and the 6_final.spef written after extraction
# (flow/scripts/final_outputs.tcl). Prints report_wns and its difference from
# the record, then the worst max-delay path for
#   (a) the critical PE's rp flops to that PE's res and acc flops
#   (b) that PE's acc flops to its res and acc flops
#   (c) that PE's dot-unit output register (out_fp32, the y operand) to its res and acc flops
# Does not change the design, the SDC, or any constraint.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/scripts/env.sh"
OUT="${1:?outdir}"
REC="${2:?record json}"
LOG="$OUT/sta_paths.log"
TCL="$OUT/sta_paths.tcl"

die() { echo "sta_paths.sh: $*" >&2; exit 2; }
[ -f "$REC" ] || die "no record $REC"

ODB="$(find "$OUT/work/results" -name 6_final.odb -print -quit)"
[ -n "$ODB" ] || die "no 6_final.odb under $OUT"
SDC="${ODB%.odb}.sdc"
SPEF="${ODB%.odb}.spef"
[ -f "$SDC" ] && [ -f "$SPEF" ] || die "missing 6_final.sdc or 6_final.spef next to $ODB"

libs=()
for f in "$OUT"/work/objects/binary_libs/asap7/*.blib; do
  [ -f "$f" ] || die "no binary liberty under $OUT/work/objects/binary_libs"
  libs+=("/design${f#"$OUT"}")
done
libarg="$(IFS=:; echo "${libs[*]}")"

crel() { echo "/design${1#"$OUT"}"; }

PE="$(python3 - "$REC" <<'PY'
import json, re, sys
rec = json.load(open(sys.argv[1]))
start = rec["critical_path"]["startpoint"]
mark = ".rp["
if mark not in start:
    raise SystemExit(f"critical startpoint has no rp flop: {start}")
pe = start.split(mark, 1)[0]
print(re.escape(pe))
PY
)" || die "cannot read the critical PE from $REC"

cat > "$TCL" <<EOF
source /OpenROAD-flow-scripts/flow/platforms/asap7/liberty_suppressions.tcl
foreach lib [split {$libarg} :] {
  read_liberty \$lib
}
read_db {$(crel "$ODB")}
read_sdc {$(crel "$SDC")}
source /OpenROAD-flow-scripts/flow/platforms/asap7/setRC.tcl
read_spef {$(crel "$SPEF")}
puts "STA_WNS_BEGIN"
report_wns
puts "STA_WNS_END"
puts "STA_WORST_BEGIN"
report_worst_slack
puts "STA_WORST_END"
set pe_re {$PE}
set rp  [get_cells -quiet -hierarchical -regexp "\${pe_re}\\\\.rp\\\\\\[.*"]
set acc [get_cells -quiet -hierarchical -regexp "\${pe_re}\\\\.acc\\\\\\[.*"]
set res [get_cells -quiet -hierarchical -regexp "\${pe_re}\\\\.res\\\\\\[.*"]
set y   [get_cells -quiet -hierarchical -regexp "\${pe_re}\\\\.g_fp4\\\\.u_dot\\\\.out_fp32\\\\\\[.*"]
puts "STA_COUNTS rp [llength \$rp] acc [llength \$acc] res [llength \$res] y [llength \$y]"
if {[llength \$rp] == 0 || [llength \$acc] == 0 || [llength \$res] == 0 || [llength \$y] == 0} {
  puts "STA_FAIL empty cell set"
  exit 1
}
set ends [get_cells -quiet -hierarchical -regexp "\${pe_re}\\\\.(res|acc)\\\\\\[.*"]
proc dump_path {tag from to} {
  puts "STA_SEGMENT \$tag"
  puts "finish report_checks -path_delay max"
  report_checks -path_delay max -from \$from -to \$to \\
    -fields {slew cap input net fanout} -format full_clock_expanded
  puts "STA_SEGMENT_END \$tag"
}
dump_path a \$rp \$ends
dump_path b \$acc \$ends
dump_path c \$y \$ends
EOF

if [ "${STA_DRY:-0}" = 1 ]; then
  echo "wrote $TCL"
  exit 0
fi

# The image puts openroad on PATH only after its env.sh (same as scripts/synth.sh).
docker run --rm -u "$(id -u):$(id -g)" -w /tmp \
  -v "$OUT:/design:ro" -v "$TCL:/sta.tcl:ro" \
  "$ORFS_IMAGE" bash -c \
  'source /OpenROAD-flow-scripts/env.sh >/dev/null 2>&1; exec openroad -no_init -exit /sta.tcl' \
  > "$LOG" 2>&1
rc=$?
echo "sta_paths.sh: openroad rc=$rc log=$LOG"
python3 - "$ROOT" "$LOG" "$REC" "$rc" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from tools.ppa_report import parse_sta_log, sta_summary
import json
log = open(sys.argv[2], errors="replace").read()
rec = json.load(open(sys.argv[3]))
try:
    sta = parse_sta_log(log)
except ValueError as exc:
    print(f"sta_paths.sh: {exc}", file=sys.stderr)
    sys.exit(1)
print(sta_summary(sta, rec))
path = rec["critical_path"]
seg = sta["segments"]["a"]
if seg["startpoint"] != path["startpoint"] or seg["endpoint"] != path["endpoint"]:
    print("sta_paths.sh: segment (a) does not match the record critical path", file=sys.stderr)
    print(f"  record {path['startpoint']} -> {path['endpoint']}", file=sys.stderr)
    print(f"  sta    {seg['startpoint']} -> {seg['endpoint']}", file=sys.stderr)
    sys.exit(1)
print(f"openroad rc={sys.argv[4]}")
PY
