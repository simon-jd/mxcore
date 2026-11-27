#!/usr/bin/env bash
# Hierarchical ASAP7 synthesis area for the phase-3 PPA paragraphs.
#
# No flatten and no place-and-route. Mapping follows scripts/synth.sh's ORFS
# script: synth without -flatten, extract_fa, the ASAP7 RVT adder map,
# dfflibmap, and the ABC speed script against the same NLDM libraries.
# `stat -hierarchy` reports each module's area including its submodules.
#
#   scripts/synth_area.sh                  all designs
#   scripts/synth_area.sh mx_dot_arch1     one design
#
# Writes build/area_hier/<name>.stat and, when every requested design
# produced a stat, docs/results/ppa_p3/area_hier.json. The sources are
# rtl/ of HEAD (git archive). Refuses a dirty or untracked rtl/, synth/,
# scripts/synth_area.sh or scripts/env.sh.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/scripts/env.sh"

COMMIT="$(git -C "$ROOT" rev-parse HEAD)"
dirty="$(git -C "$ROOT" status --porcelain -- rtl synth scripts/synth_area.sh scripts/env.sh)"
if [ -n "$dirty" ]; then
  echo "synth_area.sh: rtl/, synth/, scripts/synth_area.sh or scripts/env.sh differs from HEAD; refusing" >&2
  printf '%s\n' "$dirty" >&2
  exit 2
fi

OUT="$ROOT/build/area_hier"
rm -rf "$OUT"
mkdir -p "$OUT/src" "$OUT/stat"
git -C "$ROOT" archive "$COMMIT" rtl | tar -x -C "$OUT/src"

cat > "$OUT/abc.constr" <<'EOF'
set_driving_cell BUFx2_ASAP7_75t_R
set_load 3.898
EOF

# Yosys script. TOP, PARAM, VALUE, FILES, STAT come from the environment.
cat > "$OUT/area.tcl" <<'EOF'
# `yosys -import` is what flow/scripts/synth_preamble.tcl does: until then the
# only Yosys command in the Tcl interpreter is `yosys` itself.
yosys -import
set top $env(TOP)
set param $env(PARAM)
set value $env(VALUE)
set files [split $env(FILES)]
set stat $env(STAT)
set flow /OpenROAD-flow-scripts/flow
set lib $flow/platforms/asap7/lib/NLDM
set dont [list -dont_use *x1p*_ASAP7* -dont_use *xp*_ASAP7* -dont_use SDF* -dont_use ICG*]

# Same slang flags ORFS uses, including --keep-hierarchy so stat can split modules.
read_slang -D SYNTHESIS --keep-hierarchy --compat=vcs --ignore-assertions \
  --top $top -G ${param}=${value} {*}$files
hierarchy -check -top $top
# Coarse synthesis, hierarchy kept. The same extra map ORFS passes.
synth -top $top -run :fine -extra-map $flow/platforms/common/lcu_kogge_stone.v
# Fine synthesis without abc and without flattening.
synth -top $top -run fine: -noabc -extra-map $flow/platforms/common/lcu_kogge_stone.v
tribuf -logic
opt_clean
extract_fa
techmap -map $flow/platforms/asap7/yoSys/cells_adders_R.v
techmap
opt -fast -purge
dfflibmap -liberty $lib/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib {*}$dont
opt
setundef -zero
abc -script $flow/scripts/abc_speed.script \
  -liberty $lib/asap7sc7p5t_AO_RVT_FF_nldm_211120.lib.gz \
  -liberty $lib/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz \
  -liberty $lib/asap7sc7p5t_OA_RVT_FF_nldm_211120.lib.gz \
  -liberty $lib/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib.gz \
  -liberty $lib/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib \
  {*}$dont -constr $env(CONSTR)
splitnets
opt_clean -purge
hilomap -singleton -hicell TIEHIx1_ASAP7_75t_R H -locell TIELOx1_ASAP7_75t_R L
tee -o $stat stat -hierarchy \
  -liberty $lib/asap7sc7p5t_AO_RVT_FF_nldm_211120.lib.gz \
  -liberty $lib/asap7sc7p5t_INVBUF_RVT_FF_nldm_220122.lib.gz \
  -liberty $lib/asap7sc7p5t_OA_RVT_FF_nldm_211120.lib.gz \
  -liberty $lib/asap7sc7p5t_SIMPLE_RVT_FF_nldm_211120.lib.gz \
  -liberty $lib/asap7sc7p5t_SEQ_RVT_FF_nldm_220123.lib
EOF

cat > "$OUT/inside.sh" <<'EOF'
#!/bin/bash
set -eu
cd /OpenROAD-flow-scripts
source env.sh >/dev/null 2>&1
run_one() {
  name=$1
  top=$2
  param=$3
  value=$4
  shift 4
  echo "AREA $name"
  TOP="$top" PARAM="$param" VALUE="$value" FILES="$*" \
    STAT="/work/stat/${name}.stat" CONSTR="/work/abc.constr" \
    yosys -c /work/area.tcl > "/work/stat/${name}.log" 2>&1
  echo "AREA $name done"
}
EOF

# Designs. The tile elaborates mx_dot or mx_dot8 from FMT; both files are read.
RTL=/mx/rtl
DOT="$RTL/mx_dot.sv"
DOT8="$RTL/mx_dot8.sv"
TILE="$DOT $DOT8 $RTL/fp32_add.sv $RTL/mx_pe.sv $RTL/mx_tile.sv $RTL/mx_csr.sv $RTL/mx_tile_axi.sv"

want=("$@")
if [ ${#want[@]} -eq 0 ]; then
  want=(mx_dot_arch1 mx_dot8_f1 mx_dot8_f2 mx_tile_axi_f0 mx_tile_axi_f1 mx_tile_axi_f2)
fi

{
  echo "run_one mx_dot_arch1 mx_dot ARCH 1 $DOT"
  echo "run_one mx_dot8_f1 mx_dot8 FMT 1 $DOT8"
  echo "run_one mx_dot8_f2 mx_dot8 FMT 2 $DOT8"
  echo "run_one mx_tile_axi_f0 mx_tile_axi FMT 0 $TILE"
  echo "run_one mx_tile_axi_f1 mx_tile_axi FMT 1 $TILE"
  echo "run_one mx_tile_axi_f2 mx_tile_axi FMT 2 $TILE"
} > "$OUT/all_runs.sh"

# Only the requested designs, in the order listed above.
: > "$OUT/runs.sh"
for name in mx_dot_arch1 mx_dot8_f1 mx_dot8_f2 mx_tile_axi_f0 mx_tile_axi_f1 mx_tile_axi_f2; do
  for w in "${want[@]}"; do
    if [ "$w" = "$name" ]; then
      grep -F "run_one $name " "$OUT/all_runs.sh" >> "$OUT/runs.sh"
    fi
  done
done
if [ ! -s "$OUT/runs.sh" ]; then
  echo "synth_area.sh: no known design in: ${want[*]}" >&2
  exit 2
fi
cat "$OUT/inside.sh" "$OUT/runs.sh" > "$OUT/go.sh"
chmod +x "$OUT/go.sh"

echo "synth_area.sh: commit=$COMMIT designs=$(cut -d' ' -f2 "$OUT/runs.sh" | tr '\n' ' ')"
if ! docker run --rm -u "$(id -u):$(id -g)" \
  -v "$OUT/src:/mx:ro" \
  -v "$OUT:/work" \
  "$ORFS_IMAGE" bash /work/go.sh; then
  echo "synth_area.sh: yosys failed; logs follow" >&2
  cat "$OUT"/stat/*.log >&2 || true
  exit 1
fi

python3 - "$OUT" "$COMMIT" "$ORFS_IMAGE" "$ROOT/docs/results/ppa_p3/area_hier.json" <<'PY'
import json, re, sys
from pathlib import Path

out, commit, image, dest = sys.argv[1:]
stat_dir = Path(out) / "stat"
modules = {}
yosys = None
for stat in sorted(stat_dir.glob("*.stat")):
    text = stat.read_text(errors="replace")
    log = stat.with_suffix(".log").read_text(errors="replace") if stat.with_suffix(".log").exists() else ""
    m = re.search(r"^Yosys .*$", log, re.M)
    if m and yosys is None:
        yosys = m.group(0)
    found = {}
    name = None
    for line in text.splitlines():
        hdr = re.match(r"^=== (.+?) ===\s*$", line)
        if hdr:
            name = hdr.group(1).strip().lstrip("\\")
            found.setdefault(name, {})
            continue
        if name is None or name == "design hierarchy":
            continue
        # Cell rows use '-' for an empty count, so they are not parsed. The chip
        # line is the area including submodules, at full precision.
        chip = re.search(r"Chip area for module '\\?([^':]+)': ([\d.]+)", line)
        if chip:
            found[name]["chip_um2"] = float(chip.group(2))
    # `stat -hierarchy` prints "Chip area for module" as the area including
    # submodules (the cells row's "area including submodules", at full precision).
    # Adding child areas again would double-count.
    flat = {}
    for mod, info in found.items():
        if "chip_um2" not in info or mod == "design hierarchy":
            continue
        flat[mod] = round(float(info["chip_um2"]), 3)
    if not flat:
        raise SystemExit(f"no module areas in {stat}")
    modules[stat.stem] = {"modules": flat}
    print(stat.stem, "modules", len(flat))

doc = {
    "commit": commit,
    "dirty": False,
    "orfs_image": image,
    "yosys": yosys,
    "method": (
        "Hierarchical Yosys synthesis, no flatten and no place-and-route. "
        "synth without -flatten, extract_fa, ASAP7 RVT adder map, dfflibmap, "
        "abc speed script on the ASAP7 RVT NLDM libraries, stat -hierarchy. "
        "Each value is that module's area including its submodules, in µm²."
    ),
    "modules": modules,
}
path = Path(dest)
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(doc, indent=1) + "\n")
print(f"wrote {path}")
PY
