# Contract: MXFP8 dot product, FP32 accumulation and the 4×4 `mx_tile` (H1 phase 3)

Written on 2026-11-25 for H1 phase 3. It lives in this repository. `../contracts/mx_dot.md` stays binding and
unchanged: `mx_dot` keeps its ports and its MXFP4 arithmetic exactly. Everything here is **additive**: new modules
(`mx_dot8`, `fp32_add`, `mx_tile`, `mx_tile_axi`), new model functions and new vector files.

## 1. Element formats (OCP Microscaling Formats v1.0; FP8 encodings from OCP OFP8 v1.0)

`FMT` selects the element format of both operands (mixed formats are out of scope):

| FMT | name | element bits | bias | max normal | min subnormal | Inf | NaN |
|---|---|---|---|---|---|---|---|
| 0 | MXFP4 E2M1 | 4 | 1 | 6.0 | 0.5 | none | none |
| 1 | MXFP8 E4M3 | 8 | 7 | 448 (`S.1111.110`) | 2^−9 | none | `S.1111.111` (0x7F, 0xFF) only |
| 2 | MXFP8 E5M2 | 8 | 15 | 57344 (`S.11110.11`) | 2^−16 | `S.11111.00` (0x7C, 0xFC) | `S.11111.{01,10,11}` |

E4M3 uses exponent field 1111 for normal numbers except mantissa 111. Exponent field 0 means subnormal
(value m·2^(1−bias−mbits)). Code 0x80 is −0 in both FP8 formats.

**Integer form.** For a finite element x, I(x) = x·2^u is an integer, with unit exponent u = 1 (FMT 0; I = q from
mx_dot.md), 9 (E4M3) or 16 (E5M2). |I| ≤ 12, 229376 (< 2^18), 3758096384 (< 2^32).

The scale is E8M0 as in mx_dot.md: 2^(e−127), e = 0xFF is NaN.

## 2. Block dot product (`mx_dot8`, and `mx_dot` for FMT 0)

For blocks A, B of 32 elements with scales sa, sb, in this order:

1. sa == 0xFF or sb == 0xFF → `0x7FC00000`.
2. Any element of A or B is NaN → `0x7FC00000`.
3. (E5M2 only) Products with an Inf factor: Inf·0 → `0x7FC00000`; +Inf and −Inf products both present →
   `0x7FC00000`; otherwise, if any product is ±Inf, the result is that Inf (`0x7F800000` / `0xFF800000`), whatever
   the scales are.
4. S = Σ I(a_i)·I(b_i), exact. |S| < 2^15 (FMT 0), < 2^41 (E4M3), < 2^69 (E5M2).
5. S == 0 → `0x00000000`.
6. V = S · 2^(sa + sb − 254 − 2u), rounded **once** to binary32, round to nearest, ties to even. Overflow → ±Inf;
   results below the normal range become subnormals; a value that rounds to zero gives a zero with the sign of S.

For FMT 0 this is mx_dot.md exactly (−254 − 2 = −256). Unlike FMT 0, both FP8 formats can round inside the normal
range, because S can be wider than 24 bits. OCP MX v1.0 leaves the internal precision and the order of the dot
product implementation-defined. This contract fixes them as exact, with a single rounding.

## 3. Conversion to MX (reference model only; used to make realistic test data)

- Shared exponent of a block: E = floor(log2(max |x_i|)) − emax_elem, with emax_elem = 2 (E2M1), 8 (E4M3), 15 (E5M2).
  The scale code is clamp(E + 127, 0, 254). All-zero block → scale 127. Any NaN input → scale 0xFF.
- Element = x_i / 2^(scale − 127), using the clamped scale, rounded to nearest even in the element format.
- Overflow: **saturating** (default): ±max normal. Non-saturating: E4M3 → NaN, E5M2 → ±Inf. E2M1 always saturates.

## 4. FP32 accumulation (`fp32_add`, matches `mxcore-accel/docs/device.md`)

`fp32_add_rne(x, y)` is IEEE 754 binary32 addition with round to nearest, ties to even, and subnormals kept (no
flush to zero). Any NaN result, including NaN inputs and Inf + (−Inf), is `0x7FC00000`. x + (−x) = +0. (+0) + (−0) = +0.

For a job of KB k-steps, C[i][j] = fold of `fp32_add_rne` starting from +0.0 (`0x00000000`) over the block results
d(i,j,k), for k = 0, 1, …, KB−1 in increasing order: acc = fp32_add_rne(acc, d(i,j,k)).

## 5. RTL interfaces

### `mx_dot8` (new module; same handshake rules as `mx_dot`, see mx_dot.md "RTL ports")

```systemverilog
module mx_dot8 #(parameter int FMT = 1) (   // 1: E4M3, 2: E5M2
  input  logic clk, rst_n, in_valid, output logic in_ready,
  input  logic [255:0] a_elems, input logic [7:0] a_scale,   // element i at bits [8i+7:8i]
  input  logic [255:0] b_elems, input logic [7:0] b_scale,
  output logic out_valid, input logic out_ready, output logic [31:0] out_fp32);
```

### `fp32_add` (combinational)

`module fp32_add (input logic [31:0] x, y, output logic [31:0] z);` z = fp32_add_rne(x, y).

### `mx_tile` (4×4 output-stationary core)

```systemverilog
module mx_tile #(parameter int FMT = 0) (   // 0: MXFP4 (PE = mx_dot ARCH=1), 1: E4M3, 2: E5M2 (PE = mx_dot8)
  input  logic clk, rst_n,                  // synchronous, active low
  input  logic in_valid, output logic in_ready,
  input  logic in_last,                      // this k-step is the last of its job
  input  logic [4*BW-1:0] a_blks,            // A row i block in slot i, B column j block in slot j:
  input  logic [4*BW-1:0] b_blks,            //   slot s = bits [s*BW +: BW]; elements in [EW-1:0], scale in [EW+7:EW]
  output logic out_valid, input logic out_ready,
  output logic [511:0] out_c);               // C[i][j] at bits [(4i+j)*32 +: 32]
// EW = 128 (FMT 0) or 256 (FMT 1, 2); BW = EW + 8
```

- A k-step is accepted on `in_valid && in_ready`. Every PE (i, j) computes d(i,j,k) from A slot i and B slot j.
- After the k-step with `in_last`, one result (all 16 C values) leaves per job, in job order.
- While `out_valid && !out_ready`, `out_valid` stays high and `out_c` does not change.
- During reset and on the cycle after it, `out_valid` is low. Jobs in progress, and results not yet taken, are
  dropped.

### `mx_tile_axi` (top: AXI4-Stream data, AXI4-Lite control)

Parameter `FMT` as for `mx_tile`. Clock `aclk`, reset `aresetn` (synchronous, active low).

- `s_axis_a`, `s_axis_b`: AXI4-Stream slaves (TVALID, TREADY, TDATA[4·BW−1:0], TLAST). One beat carries one k-step
  of A (4 row blocks) or of B (4 column blocks), in the slot layout above. A k-step starts when both streams present
  a beat. Both beats are taken in the same cycle (stream join).
- `m_axis_c`: AXI4-Stream master, TDATA[31:0], 16 beats per job in the order C[0][0], C[0][1], …, C[3][3], TLAST on
  the 16th beat.
- `s_axil`: AXI4-Lite slave, 32-bit data, 8-bit address. Responses are OKAY, or SLVERR for an unmapped address.
  WSTRB is honoured per byte on RW registers.

| addr | name | access | reset | fields |
|---|---|---|---|---|
| 0x00 | ID | RO | 0x4D585431 | "MXT1" |
| 0x04 | CONFIG | RO | per FMT | [1:0] FMT, [7:4] ROWS = 4, [11:8] COLS = 4 |
| 0x08 | CTRL | RW | 0 | [0] ENABLE; [1] SOFT_RESET (write 1: pulse, reads 0) |
| 0x0C | KMINUS1 | RW | 0 | [9:0] KB − 1 (KB = 1…1024), latched when a job starts |
| 0x10 | STATUS | RO | 0 | [0] BUSY (a job has accepted k-steps but not its last); [1] OUT_PENDING (results not yet sent) |
| 0x14 | JOBS | RO | 0 | number of jobs whose 16th C beat has been sent (mod 2^32) |
| 0x18 | ERR | W1C | 0 | [0] A_TLAST, [1] B_TLAST: TLAST was not set exactly on step KB−1 |

- Inputs are accepted only while ENABLE = 1. Results drain whatever ENABLE is.
- Jobs are framed by the KB count. A TLAST error only sets the sticky ERR bit. The job still completes and produces
  its 16 beats.
- SOFT_RESET is a one-cycle datapath pulse, not a second `aresetn` for `m_axis_c`. The write that sets CTRL[1]
  commits on a clock edge; `soft_reset` is high for the next cycle (the pulse cycle) and low again on the edge that
  ends it. That ending edge is when `rst_n = aresetn && !soft_reset` resets the tile and the k-step counter.
  ENABLE and ERR clear. KMINUS1 keeps its value. On that same edge:
  - Jobs in progress, and tile results not yet presented on `m_axis_c`, are dropped. The upstream master must
    abandon a cut job: beats it has not had accepted are not part of any result.
  - A C packet whose TVALID is already high is kept. It runs to its 16th beat with TLAST on that beat. A beat of
    it may transfer during the pulse cycle when TREADY is high. TVALID is not withdrawn without a handshake, and
    while TVALID && !TREADY, TDATA and TLAST hold, including across the pulse. Only `aresetn` drops a stalled
    TVALID; a sink that holds TREADY low is recovered only by `aresetn`.
  - BUSY becomes 0. `pend` is reseeded with `c_v && !job_sent`, so OUT_PENDING is 1 until the surviving packet's
    TLAST and 0 when none survives (including when the pulse cycle itself is the 16th beat).
  - JOBS is cleared. It then counts the surviving packet when that packet's 16th beat transfers on a later cycle.
    A 16th beat that transfers in the pulse cycle is not counted.
  This is what the AXI4-Stream master rule above requires. TVALID falls only after a handshake, or while `aresetn`
  is low. Ending a presented packet without TLAST, or dropping it on SOFT_RESET, would withdraw TVALID with no
  handshake and no reset the downstream slave can see.

## 6. Vector files

The phase-3 files live in `vectors/p3/`. `vectors/*.vec` holds only MXFP4 files (`../contracts/mx_dot.md`).

- `vectors/p3/e4m3_*.vec`, `vectors/p3/e5m2_*.vec`: `<a: 64 hex> <sa: 2> <b: 64> <sb: 2> <expected: 8>`. Element i
  is byte i, and element 31 comes first, as in mx_dot.md.
- `vectors/p3/fp32_add_*.vec`: `<x: 8> <y: 8> <z: 8>`.
- `vectors/p3/tile_f<FMT>_*.tvec`: per job, the line `j <KB>`, then KB lines
  `k <a0> <sa0> <a1> <sa1> <a2> <sa2> <a3> <sa3> <b0> <sb0> <b1> <sb1> <b2> <sb2> <b3> <sb3>`, then the line
  `c <C00> <C01> … <C33>` (16 × 8 hex). Element blocks use the per-format width above. `#` starts a comment.

## 7. Timing

The single source for latency and throughput. `tools/synth_metrics.py` reads this table for the PPA reports
(review finding M2), and the tests check it against the design:

- the `mx_dot` and `mx_dot8` rows against the `LAT` of the BMC-checked `p_bounded_latency` in
  `rtl/mx_dot_props.sv` and `rtl/mx_dot8_props.sv` (`tests/test_synth_metrics.py`);
- the `mx_tile` and `mx_tile_axi` rows in simulation (`test_latency` in `tests/cocotb/test_mx_tile.py` and
  `tests/cocotb/test_mx_tile_axi.py`).

Latency is in cycles with no backpressure: for the dot units, from the accepting edge to `out_valid`; for `mx_tile`,
from the cycle the last k-step of a job is accepted to the cycle `out_valid` is high with its C; for `mx_tile_axi`,
from the cycle the last A/B beats are taken to the cycle the first C beat is valid. "Blocks per cycle" is the peak
number of block dot products started per cycle. For `mx_tile_axi` that peak needs KB ≥ 16, because each job's C
takes 16 cycles to leave `m_axis_c`.

| unit | param | latency | blocks per cycle |
|---|---|---:|---:|
| mx_dot | ARCH=0 | 6 | 0.25 |
| mx_dot | ARCH=1 | 2 | 1 |
| mx_dot8 | FMT=1 | 3 | 1 |
| mx_dot8 | FMT=2 | 3 | 1 |
| mx_tile | FMT=0 | 4 | 16 |
| mx_tile | FMT=1,2 | 5 | 16 |
| mx_tile_axi | FMT=0 | 5 | 16 |
| mx_tile_axi | FMT=1,2 | 6 | 16 |

## Corrections

- 2026-11-25, section 6: the phase-3 vector files moved to `vectors/p3/` (same names). `../contracts/mx_dot.md`
  ("Vector files (`mxcore/vectors/*.vec`)") defines every `vectors/*.vec` as an MXFP4 file, and the H3 project reads
  every `vectors/*.vec` at its pinned commit. Refactor review M25.
- 2026-11-26, section 3: the element is x_i / 2^(scale−127) with the scale code clamp(E+127, 0, 254), not x_i / 2^E
  with the unclamped E. Refactor review M13.
- 2026-11-26, section 7: `p_bounded_latency` is BMC-checked, not proved by k-induction. The latency and throughput
  numbers are unchanged. Refactor review I5.
- 2026-11-26, section 5: SOFT_RESET no longer behaves as `aresetn` for a C packet already presented on `m_axis_c`.
  Dropping that packet withdrew TVALID without a handshake and cut it off before TLAST, which contradicted the
  AXI4-Stream master rule in the same section (16 beats, TLAST on the 16th). The pulse cycle, the `pend` reseed
  (`c_v && !job_sent`), BUSY/OUT_PENDING and the JOBS count are as now written there. Reset values, the CSR map,
  the port list and section 7 are unchanged. Refactor review I2.
