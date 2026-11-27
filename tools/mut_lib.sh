# Sourced by tools/mutation.sh, tools/mutation_p3.sh, tools/gen_mutants.sh and tools/gen_mutants_p3.sh.
# Runners resolve patches, tags and list files with `git show` of HEAD (a dirty worktree cannot change them).
# Each checker runs under `timeout`. A classifier that exits non-zero or prints nothing becomes CLASSIFY-FAILED.
# PROPS=0 is the cocotb/UVM switch from the benches; the runners do not edit sources.
# Generators share mut(). Caller sets ROOT, or mut_init derives it. Generators call mut_workdir first.

: "${MUT_COCOTB_TIMEOUT:=1200}"
: "${MUT_UVM_TIMEOUT:=900}"
: "${MUT_FORMAL_TIMEOUT:=1800}"

mut_init() {
  if [ -z "${ROOT:-}" ]; then
    ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
  fi
  HEAD_SHA=$(git -C "$ROOT" rev-parse --short=12 HEAD)
}

mut_workdir() {
  MUT_W=$(mktemp -d)
}

# name, kind (ARCH or FMT), tag, rtl file under rtl/, description, sed -e expression.
# The patch has no timestamps. A sed that does not change the file fails the generator.
mut() {
  local name=$1 kind=$2 tag=$3 file=$4 desc=$5 expr=$6
  rm -rf "$MUT_W/a" "$MUT_W/b"
  mkdir -p "$MUT_W/a/rtl" "$MUT_W/b/rtl"
  cp "$ROOT/rtl/$file" "$MUT_W/a/rtl/$file"
  sed -e "$expr" "$MUT_W/a/rtl/$file" > "$MUT_W/b/rtl/$file"
  if cmp -s "$MUT_W/a/rtl/$file" "$MUT_W/b/rtl/$file"; then
    echo "mutant $name: sed did not match" >&2
    exit 1
  fi
  {
    echo "Mutant $name [$kind $tag]: $desc"
    echo
    (cd "$MUT_W" && diff -u --label "a/rtl/$file" --label "b/rtl/$file" \
      "a/rtl/$file" "b/rtl/$file") || true
  } > "$OUTDIR/$name.patch"
  echo "$OUTDIR/$name.patch"
}

mut_archive_lines() {
  git -C "$ROOT" show "$HEAD_SHA:$1" | sed '/^[[:space:]]*$/d'
}

# Print repo-relative patch paths in HEAD whose header tag contains value.
# glob is a bash pattern, quoted by the caller, for example 'mutants/m*.patch'.
mut_select_patches() {
  local glob=$1 kind=$2 value=$3 path hdr tag re
  case "$kind" in
    ARCH) re='^Mutant [^ ]+ \[ARCH ([0-9,]+)\]:' ;;
    FMT) re='^Mutant [^ ]+ \[FMT ([0-9,]+)\]:' ;;
    *) echo "mut_select_patches: bad kind $kind" >&2; return 1 ;;
  esac
  git -C "$ROOT" ls-tree -r --name-only "$HEAD_SHA" -- mutants | while IFS= read -r path; do
    # shellcheck disable=SC2254
    case "$path" in
      $glob) ;;
      *) continue ;;
    esac
    hdr=$(git -C "$ROOT" show "$HEAD_SHA:$path" | sed -n '1p')
    tag=$(printf '%s\n' "$hdr" | sed -nE "s/${re}.*/\\1/p")
    [ -n "$tag" ] || continue
    case ",$tag," in
      *",$value,"*) printf '%s\n' "$path" ;;
    esac
  done
}

mut_patched_rtl() {
  git -C "$ROOT" show "$HEAD_SHA:$1" | sed -nE 's|^\+\+\+ b/rtl/([a-z0-9_]+)\.sv$|\1|p' | sed -n '1p'
}

mut_note_dirty() {
  if [ -n "$(git -C "$ROOT" status --porcelain)" ]; then
    echo "note: uncommitted changes are ignored; the run uses HEAD ($HEAD_SHA)"
  fi
}

# OUT_DIR and the summary's first line. Sets OUT, SUM, S is set later by mut_extract.
mut_open_summary() {
  OUT=$1
  mkdir -p "$OUT"
  SUM="$OUT/summary.md"
  {
    echo "$2"
    echo "| mutant | result | cocotb failures | UVM failures | formal failures |"
    echo "|---|---|---|---|---|"
  } > "$SUM"
  mut_note_dirty
}

mut_extract() {
  local name=$1
  S="$OUT/$name"
  rm -rf "$S"
  mkdir -p "$S"
  git -C "$ROOT" archive "$HEAD_SHA" | tar -x -C "$S"
  ln -s "$ROOT/.tools" "$S/.tools"
  ln -s "$ROOT/.venv" "$S/.venv"
}

mut_apply() {
  (cd "$S" && git apply -- "$S/$1") > "$S/patch.log" 2>&1
}

mut_simple_row() {
  local row="| $1 | $2 | | | |"
  printf '%s\n' "$row" >> "$SUM"
  printf '%s\n' "$row"
}

# NAME SUMMARY COMMAND...  A crash or empty stdout is one CLASSIFY-FAILED row, and the function returns 0.
mut_classify_row() {
  local name=$1 sum=$2 row rc=0 err
  shift 2
  err=$(mktemp)
  row=$("$@" 2>"$err") || rc=$?
  rm -f "$err"
  if [ "$rc" -ne 0 ] || [ -z "$row" ]; then
    row="| $name | CLASSIFY-FAILED | | | |"
  fi
  printf '%s\n' "$row" >> "$sum"
  printf '%s\n' "$row"
}

# SECONDS LOG COMMAND...  Exit status is timeout's (124 when the command is killed).
mut_timeout() {
  local sec=$1 log=$2
  shift 2
  timeout -k 15 "$sec" "$@" > "$log" 2>&1
}

# NAME SECONDS LOG COMMAND...  Always returns 0. A kill is reported on stderr.
mut_run() {
  local name=$1 sec=$2 log=$3 rc=0
  shift 3
  mut_timeout "$sec" "$log" "$@" || rc=$?
  if [ "$rc" -eq 124 ]; then
    echo "$name: timeout after ${sec}s (log $log)" >&2
  fi
  return 0
}

# LOG MAKE_ARGS...  cocotb in the scratch. PROPS=0 when NOPROPS=1. Uses $S and $MUT_NAME.
mut_cocotb() {
  local log=$1
  shift
  if [ "${NOPROPS:-0}" = 1 ]; then
    mut_run "$MUT_NAME" "$MUT_COCOTB_TIMEOUT" "$log" \
      env "PATH=$S/.venv/bin:$PATH" PROPS=0 make -s -C "$S/tests/cocotb" "$@"
  else
    mut_run "$MUT_NAME" "$MUT_COCOTB_TIMEOUT" "$log" \
      env "PATH=$S/.venv/bin:$PATH" make -s -C "$S/tests/cocotb" "$@"
  fi
}

# LOG COMMAND...  UVM script. PROPS=0 when NOPROPS=1. Formal is mut_run directly: it always uses the properties.
mut_uvm() {
  local log=$1
  shift
  if [ "${NOPROPS:-0}" = 1 ]; then
    mut_run "$MUT_NAME" "$MUT_UVM_TIMEOUT" "$log" env PROPS=0 "$@"
  else
    mut_run "$MUT_NAME" "$MUT_UVM_TIMEOUT" "$log" "$@"
  fi
}
