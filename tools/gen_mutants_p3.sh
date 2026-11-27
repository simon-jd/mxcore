#!/usr/bin/env bash
# Regenerate the phase-3 seeded-bug patches (mutants/p3_*.patch) from the phase-3 RTL. mut() is tools/mut_lib.sh,
# shared with tools/gen_mutants.sh: one sed edit per mutant, a no-op edit fails, and the patches have no timestamps.
# First line of each patch: "Mutant <name> [FMT <list>]: <description>" (the FMT values whose code the edit touches;
# tools/mutation_p3.sh runs a mutant only for those).
#   tools/gen_mutants_p3.sh [OUTDIR]      default OUTDIR: mutants/
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUTDIR="${1:-$ROOT/mutants}"
# shellcheck disable=SC1091
source "$ROOT/tools/mut_lib.sh"
mut_workdir
trap 'rm -rf "$MUT_W"' EXIT
mkdir -p "$OUTDIR"
Q="'"

# mx_dot8 (MXFP8 dot product)
mut p3_e4m3_7e_nan FMT 1 mx_dot8.sv "E4M3 0x7E (448) decoded as NaN" \
  "s/d.nan = (c\[6:0\] == 7.h7F);/d.nan = (c[6:0] >= 7${Q}h7E);  \/\/ MUTANT/"
mut p3_e5m2_inf_zero FMT 2 mx_dot8.sv "E5M2 Inf times 0 gives Inf instead of NaN" \
  "s/nan  = nan || x.nan || y.nan || (x.inf \&\& y.zero) || (y.inf \&\& x.zero);/nan  = nan || x.nan || y.nan;  \/\/ MUTANT/"
mut p3_e5m2_opp_inf FMT 2 mx_dot8.sv "Inf products of both signs give +Inf instead of NaN" \
  "s/r.nan   = nan || (inf_p \&\& inf_n);/r.nan   = nan;  \/\/ MUTANT/;s/r.isign = inf_n;/r.isign = inf_n \&\& !inf_p;  \/\/ MUTANT/"
mut p3_e5m2_acc64 FMT 2 mx_dot8.sv "E5M2 block sum S kept in 64 bits instead of 70 (large sums wrap)" \
  "s/localparam int SW = E4 ? 42 : 70; /localparam int SW = E4 ? 42 : 64; /"
mut p3_dot8_no_sticky FMT 1,2 mx_dot8.sv "sticky bit dropped when the result is normal (ties-to-even on inexact halves)" \
  "s/^    up = guard \& (sticky | kept\[0\]);/    up = guard \& (((be < 1) \&\& sticky) | kept[0]);  \/\/ MUTANT/"
# fp32_add (accumulator adder)
mut p3_add_tie_away FMT 0,1,2 fp32_add.sv "fp32_add rounds ties away from zero" \
  "s/^    up   = guard \& (sticky | kept\[0\]);/    up   = guard;  \/\/ MUTANT/"
mut p3_add_ftz FMT 0,1,2 fp32_add.sv "fp32_add flushes subnormal results to zero" \
  "s/^    bits = (32.(ef) << 23) + 32.(kept\[23:0\]) + 32.(up);\$/&\n    if (bits[30:23] == 8${Q}d0) bits = 32${Q}d0;  \/\/ MUTANT/"
# mx_pe / mx_tile
mut p3_pe_acc_neg0 FMT 0,1,2 mx_pe.sv "accumulator starts from the first block result instead of +0 (a -0 result survives)" \
  "s/fp32_add u_add (.x(h_first ? 32.h0000_0000 : acc)/fp32_add u_add (.x(h_first ? 32${Q}h8000_0000 : acc)/"
mut p3_tile_transpose FMT 0,1,2 mx_tile.sv "PE (i, j) reads B slot i instead of j (C transposed)" \
  "s/\.b_blk    (r_b\[j\*BW +: BW\]),/.b_blk    (r_b[i*BW +: BW]),  \/\/ MUTANT/"
# mx_tile_axi / mx_csr
mut p3_axi_kb_unlatched FMT 0,1,2 mx_tile_axi.sv "KMINUS1 not latched per job (a write mid-job reframes the job)" \
  "s/wire  \[9:0\]   kb_m1 = (step == 10.d0) ? kminus1 : kb_q;/wire  [9:0]   kb_m1 = kminus1;  \/\/ MUTANT/"
mut p3_axi_c_data_moves FMT 0,1,2 mx_tile_axi.sv "m_axis_c TDATA shows the next word while TREADY is low" \
  "s/assign m_axis_c_tdata  = c_buf\[beat\*32 +: 32\];/assign m_axis_c_tdata  = c_buf[(beat + 4${Q}(!m_axis_c_tready))*32 +: 32];  \/\/ MUTANT/"
mut p3_axi_join_a_only FMT 0,1,2 mx_tile_axi.sv "stream join takes A without waiting for B TVALID" \
  "s/wire          take  = enable \&\& t_in_ready \&\& s_axis_a_tvalid \&\& s_axis_b_tvalid;/wire          take  = enable \&\& t_in_ready \&\& s_axis_a_tvalid;  \/\/ MUTANT/"
mut p3_csr_err_w1s FMT 0,1,2 mx_csr.sv "ERR is write-1-to-set instead of write-1-to-clear" \
  "s/err <= (err \& ~((do_wr \&\& wa == 6.d6 \&\& w_s\[0\]) ? w_d\[1:0\] : 2.b00)) | err_set;/err <= err | ((do_wr \&\& wa == 6${Q}d6 \&\& w_s[0]) ? w_d[1:0] : 2${Q}b00) | err_set;  \/\/ MUTANT/"
mut p3_csr_soft_keeps_err FMT 0,1,2 mx_csr.sv "SOFT_RESET leaves ERR" \
  "s/^        err    <= '0;\$/        \/\/ MUTANT: SOFT_RESET leaves ERR/"
mut p3_axi_pending_busy FMT 0,1,2 mx_tile_axi.sv "OUT_PENDING = serializer busy" \
  "s/assign out_pending     = (pend != 11.d0);/assign out_pending     = c_v;  \/\/ MUTANT: serializer busy/"
mut p3_axi_kb_low6 FMT 0,1,2 mx_tile_axi.sv "KB loses KMINUS1[9:6]" \
  "s/if (step == 10.d0) kb_q <= kminus1;/if (step == 10${Q}d0) kb_q <= {4${Q}b0, kminus1[5:0]};  \/\/ MUTANT: drop KMINUS1[9:6]/"
mut p3_axi_tvalid_reset FMT 0,1,2 mx_tile_axi.sv "TVALID not gated in reset" \
  "s/assign m_axis_c_tvalid = c_v && aresetn;/assign m_axis_c_tvalid = c_v;  \/\/ MUTANT: not gated in reset/"
