#!/usr/bin/env bash
# Regenerate the seeded-bug patches from rtl/mx_dot.sv. mut() lives in tools/mut_lib.sh: one sed edit per mutant,
# the script fails if an edit does not change the file, and the patches carry no timestamps.
# First line of each patch: "Mutant <name> [ARCH 0|1|0,1]: <description>" (which ARCH values contain the code).
#   tools/gen_mutants.sh [OUTDIR]      default OUTDIR: mutants/
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUTDIR="${1:-$ROOT/mutants}"
# shellcheck disable=SC1091
source "$ROOT/tools/mut_lib.sh"
mut_workdir
trap 'rm -rf "$MUT_W"' EXIT
mkdir -p "$OUTDIR"
Q="'"

# shared back end (both ARCH)
mut m1_tie_away ARCH 0,1 mx_dot.sv "subnormal ties round away from zero instead of to even" \
  "s/m = 24.(sh) + 24.(guard & (sticky | sh\[0\]));/m = 24${Q}(sh) + 24${Q}(guard);/"
mut m2_sub_ftz ARCH 0,1 mx_dot.sv "subnormal results flushed to zero" \
  "s/^    if (e9 >= 9.d107) return .*\$/    return {sign, 31${Q}d0};  \/\/ MUTANT: flush subnormals/"
mut m3_neg_zero ARCH 0,1 mx_dot.sv "S == 0 (cancellation) returns -0 instead of +0" \
  "s/if (s == 14.sd0) return 32.h0000_0000;/if (s == 14${Q}sd0) return 32${Q}h8000_0000;/"
mut m5_stall_update ARCH 0,1 mx_dot.sv "out_fp32 reloads from stage 1 during an output stall" \
  "s/^      if (s1_v) o_d <= to_fp32(s1_s, s1_e, s1_nan);\$/&\n    end else if (s1_v) begin\n      o_d <= to_fp32(s1_s, s1_e, s1_nan);  \/\/ MUTANT: update while stalled/"
mut m6_reset_survivor ARCH 0,1 mx_dot.sv "reset does not clear the output register's valid bit (one in-flight result survives)" \
  "s/^      o_v <= 1.b0;\$/      o_v <= o_v;  \/\/ MUTANT/"
mut m7_exp_offset ARCH 0,1 mx_dot.sv "exponent offset -255 instead of -256 on the normal path" \
  "s/be = 11.(p) + 11.(e9) - 11.sd129;/be = 11${Q}(p) + 11${Q}(e9) - 11${Q}sd128;/"
# ARCH=1 front end
mut m4_nan_b_ignored ARCH 1 mx_dot.sv "NaN scale ignored on operand B" \
  "s/s1_nan <= (src_sa == 8.hFF) || (src_sb == 8.hFF);/s1_nan <= (src_sa == 8${Q}hFF);/"
mut m8_skid_overrun ARCH 1 mx_dot.sv "in_ready stays high while the skid buffer is full (accepted input overwrites the skid)" \
  "s/rdy_q <= adv ? 1.b1 : !(skid_v || acc);/rdy_q <= 1${Q}b1;  \/\/ MUTANT/"
# ARCH=0 front end (8 lanes, 4 quarters per block, holding register f)
mut m9_a0_short_block ARCH 0 mx_dot.sv "lane counter off by one: the block finishes after 3 quarters (k == 2)" \
  "s/wire fin     = in_v \&\& (k == 2.d3);/wire fin     = in_v \&\& (k == 2${Q}d2);  \/\/ MUTANT/"
mut m10_a0_f_overwrite ARCH 0 mx_dot.sv "holding register f is overwritten while the accumulator is stalled" \
  "s/if (fin \&\& step \&\& (f_v || !s1_free)) begin/if (fin \&\& (f_v || !s1_free)) begin  \/\/ MUTANT/"
mut m11_a0_early_ready ARCH 0 mx_dot.sv "in_ready rises one quarter early (a new block overwrites the one in its last quarter)" \
  "s/rdy_q <= !in_v_n || (k_n == 2.d3 \&\& !f_v_n);/rdy_q <= !in_v_n || (k_n == 2${Q}d2 \&\& !f_v_n);  \/\/ MUTANT/"
mut m12_a0_acc_no_clear ARCH 0 mx_dot.sv "accumulator not cleared at the first quarter (sums leak between blocks)" \
  "s/acc_s <= (k == 2.d0) ? part : acc_s + part;/acc_s <= acc_s + part;  \/\/ MUTANT/"
