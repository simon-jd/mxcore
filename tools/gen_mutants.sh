#!/usr/bin/env bash
# Regenerate mutants/*.patch from rtl/mx_dot.sv. Each mutant is one sed edit; the script checks that the edit
# changed the file. Usage: tools/gen_mutants.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
W="$ROOT/build/mutgen"
rm -rf "$W"; mkdir -p "$W/a/rtl" "$ROOT/mutants"
cp "$ROOT/rtl/mx_dot.sv" "$W/a/rtl/mx_dot.sv"

mut() {  # name, description, sed expression
  local name=$1 desc=$2 expr=$3
  rm -rf "$W/b"; mkdir -p "$W/b/rtl"
  sed -e "$expr" "$W/a/rtl/mx_dot.sv" > "$W/b/rtl/mx_dot.sv"
  if cmp -s "$W/a/rtl/mx_dot.sv" "$W/b/rtl/mx_dot.sv"; then echo "mutant $name: sed did not match" >&2; exit 1; fi
  { echo "Mutant $name: $desc"; echo; (cd "$W" && diff -u a/rtl/mx_dot.sv b/rtl/mx_dot.sv) || true; } \
    > "$ROOT/mutants/$name.patch"
  echo "mutants/$name.patch"
}

mut m1_tie_away      "subnormal ties round away from zero instead of to even" \
  's/m = 24.(sh) + 24.(guard & (sticky | sh\[0\]));/m = 24'"'"'(sh) + 24'"'"'(guard);/'
mut m2_sub_ftz       "subnormal results flushed to zero" \
  's/^    if (e9 >= 9.d107) return .*$/    return {sign, 31'"'"'d0};  \/\/ MUTANT: flush subnormals/'
mut m3_neg_zero      "S == 0 (cancellation) returns -0 instead of +0" \
  's/if (s == 14.sd0) return 32.h0000_0000;/if (s == 14'"'"'sd0) return 32'"'"'h8000_0000;/'
mut m4_nan_b_ignored "NaN scale ignored on operand B" \
  's/s1_nan <= (src_sa == 8.hFF) || (src_sb == 8.hFF);/s1_nan <= (src_sa == 8'"'"'hFF);/'
mut m5_stall_update  "out_fp32 reloads from stage 1 during an output stall" \
  's/^      if (s1_v) o_d <= to_fp32(s1_s, s1_e, s1_nan);$/&\n    end else if (s1_v) begin\n      o_d <= to_fp32(s1_s, s1_e, s1_nan);  \/\/ MUTANT: update while stalled/'
mut m6_reset_survivor "reset does not clear the output register's valid bit (one in-flight result survives)" \
  's/^      o_v <= 1.b0;$/      o_v <= o_v;  \/\/ MUTANT/'
mut m7_exp_offset    "exponent offset -255 instead of -256 on the normal path" \
  's/be = 11.(p) + 11.(e9) - 11.sd129;/be = 11'"'"'(p) + 11'"'"'(e9) - 11'"'"'sd128;/'
mut m8_skid_overrun  "in_ready stays high while the skid buffer is full (accepted input overwrites the skid)" \
  's/rdy_q <= adv ? 1.b1 : !(skid_v || acc);/rdy_q <= 1'"'"'b1;  \/\/ MUTANT/'
