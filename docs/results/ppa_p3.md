# PPA: `mx_dot8` and `mx_tile_axi` (ASAP7)

Rendered by `tools/ppa_report.py` from the JSON records in `docs/results/ppa_p3/`. Every number in the tables is a field of one of those records. Latency and throughput are the timing table in `contracts/mx_tile.md` section 7, read by `model/timing.py`. A k-step is one block dot product for `mx_dot8` and one array step (16 block dot products) for `mx_tile_axi`, so both run at one k-step per cycle.

ORFS image: `openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124`.

The phase-3 flow is `scripts/synth.sh` with `synth/config_p3.mk` and `synth/constraint_p3.sdc` (one clock, input and output delay 20% of the period). The plan's `constraint_tile.sdc` and the `// LATENCY:` lines were not added: the parameterised config and the contract table superseded them.

## Per-run results

Cell area is the standard-cell area after synthesis and after routing. Core area is the finished core. Power is the ORFS default-activity total, in mW. `blocks/s/µm²` uses the achieved period (the constraint, or longer by the negative slack) and the finished cell area. Area per MAC divides that cell area by block-dots per cycle times 32.

| run | period (ps) | met | synth µm² | cell µm² | core µm² | WNS (ps) | TNS (ps) | power (mW) | cells | latency | k-steps/cycle | blocks/s/µm² | µm²/MAC |
|---|---:|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| mx_dot8_f1_p1000 | 1000 | no | 2293.49 | 2521.07 | 5699.02 | -3.24 | -8.58 | 10.142 | 23765 | 3 | 1 | 3.954e+05 | 78.783 |
| mx_dot8_f1_p1050 | 1050 | yes | 2293.49 | 2462.12 | 5699.02 | 11.74 | 0.00 | 9.461 | 23170 | 3 | 1 | 3.868e+05 | 76.941 |
| mx_dot8_f1_p1100 | 1100 | yes | 2293.49 | 2396.08 | 5699.02 | 28.64 | 0.00 | 8.888 | 22441 | 3 | 1 | 3.794e+05 | 74.877 |
| mx_dot8_f2_p1000 | 1000 | no | 3025.20 | 3392.50 | 7530.41 | -21.87 | -121.08 | 14.221 | 31595 | 3 | 1 | 2.885e+05 | 106.016 |
| mx_dot8_f2_p1050 | 1050 | yes | 3025.20 | 3270.99 | 7530.41 | 6.44 | 0.00 | 13.272 | 30377 | 3 | 1 | 2.912e+05 | 102.218 |
| mx_dot8_f2_p1100 | 1100 | yes | 3025.20 | 3177.89 | 7530.41 | 15.94 | 0.00 | 12.292 | 29387 | 3 | 1 | 2.861e+05 | 99.309 |
| mx_tile_axi_f0_p1900 | 1900 | no | 20485.20 | 20996.80 | 51120.30 | -14.97 | -136.68 | 17.916 | 196928 | 5 | 1 | 3.979e+05 | 41.009 |
| mx_tile_axi_f0_p1950 | 1950 | yes | 20485.20 | 20845.70 | 51120.30 | 18.62 | 0.00 | 17.425 | 195342 | 5 | 1 | 3.936e+05 | 40.714 |
| mx_tile_axi_f0_p2000 | 2000 | yes | 20485.20 | 20773.20 | 51120.30 | 19.68 | 0.00 | 17.047 | 194478 | 5 | 1 | 3.851e+05 | 40.573 |
| mx_tile_axi_f1_p1950 | 1950 | no | 41785.00 | 42502.20 | 104347.00 | -14.26 | -477.83 | 35.068 | 381129 | 6 | 1 | 1.917e+05 | 83.012 |
| mx_tile_axi_f2_p1950 | 1950 | no | 53000.60 | 54256.60 | 132349.00 | -42.16 | -1763.77 | 45.974 | 482669 | 6 | 1 | 1.480e+05 | 105.970 |

## Sweep history

A period meets when WNS is at least zero. Elapsed time is the ORFS `Total` line in `flow.log`. The `mx_tile_axi_f0_p1100_bd8baba` row is the FMT 0 tile at 1100 ps on the RTL of b13bc30, before the later changes to `rtl/mx_tile.sv`, `rtl/mx_csr.sv` and `rtl/mx_tile_axi.sv`; it is an experiment, not a result.

| run | period (ps) | WNS (ps) | TNS (ps) | met | elapsed (s) | hold WNS (ps) | DRC | note |
|---|---:|---:|---:|:---:|---:|---:|---:|---|
| mx_dot8_f1_p1000 | 1000 | -3.24 | -8.58 | no | 254 | 35.44 | 0 | reused |
| mx_dot8_f1_p1050 | 1050 | 11.74 | 0.00 | yes | 208 | 35.40 | 0 | reused |
| mx_dot8_f1_p1100 | 1100 | 28.64 | 0.00 | yes | 293 | 35.45 | 0 | reused |
| mx_dot8_f2_p1000 | 1000 | -21.87 | -121.08 | no | 378 | 35.26 | 0 |  |
| mx_dot8_f2_p1050 | 1050 | 6.44 | 0.00 | yes | 297 | 35.71 | 0 | reused |
| mx_dot8_f2_p1100 | 1100 | 15.94 | 0.00 | yes | 445 | 35.64 | 0 | reused |
| mx_tile_axi_f0_p1100_bd8baba | 1100 | -831.93 | -745156.00 | no | 3105 | 9.26 | 0 | earlier-RTL |
| mx_tile_axi_f0_p1900 | 1900 | -14.97 | -136.68 | no | 2228 | 28.16 | 0 |  |
| mx_tile_axi_f0_p1950 | 1950 | 18.62 | 0.00 | yes | 1835 | 33.81 | 0 |  |
| mx_tile_axi_f0_p2000 | 2000 | 19.68 | 0.00 | yes | 2566 | 27.83 | 0 |  |
| mx_tile_axi_f1_p1950 | 1950 | -14.26 | -477.83 | no | 5654 | 28.29 | 0 |  |
| mx_tile_axi_f2_p1950 | 1950 | -42.16 | -1763.77 | no | 7863 | 29.95 | 0 |  |

## Critical paths

From the first `report_checks -path_delay max` in `6_finish.rpt`. The combinational delay is data-arrival time minus the launching flip-flop's Q time, split by the delay column of the gates on that cone.

### `mx_dot8_f1_p1050`  period 1050 ps, WNS 11.74 ps (meets)

- Startpoint: `skid_v$_SDFFE_PP0P_`
- Endpoint: `s0_ps[125]$_DFFE_PP_`
- Data arrival 1120.11 ps, required 1131.85 ps.
- Delay split: launch clock 85.05 ps, clock-to-Q 40.59 ps, combinational 994.47 ps (full/half adders 179.78, buffers and inverters 238.14, other mapped logic 576.58), library setup -0.96 ps, clock reconvergence pessimism 3.16 ps.
- Cell delay on the combinational cone (ps), largest first: OA 244, BUFx 185, AO 133, FAx 124, OR 83, AND 60, HAxp 55, INVx 54.
- Accumulator loop: no. mx_dot8 stage 0: decode, the 32 products and the first two adder-tree levels, from the skid-buffer valid to a partial-sum bit.

### `mx_dot8_f2_p1050`  period 1050 ps, WNS 6.44 ps (meets)

- Startpoint: `skid_v$_SDFFE_PP0P_`
- Endpoint: `s0_ps[206]$_DFFE_PP_`
- Data arrival 1132.95 ps, required 1139.39 ps.
- Delay split: launch clock 96.98 ps, clock-to-Q 37.70 ps, combinational 998.27 ps (full/half adders 202.74, buffers and inverters 193.29, other mapped logic 602.27), library setup -7.29 ps, clock reconvergence pessimism 3.92 ps.
- Cell delay on the combinational cone (ps), largest first: OA 164, FAx 150, OR 141, BUFx 139, AO 133, INVx 55, HAxp 53, NAND 38.
- Accumulator loop: no. mx_dot8 stage 0: decode, the 32 products and the first two adder-tree levels, from the skid-buffer valid to a partial-sum bit.

### `mx_tile_axi_f0_p1900`  period 1900 ps, WNS -14.97 ps (violates)

- Startpoint: `u_tile.g_row[3].g_col[3].u_pe.rp[1]$_SDFFE_PN0P_`
- Endpoint: `u_tile.g_row[3].g_col[3].u_pe.acc[28]$_DFFE_PP_`
- Data arrival 2116.77 ps, required 2101.80 ps.
- Delay split: launch clock 212.51 ps, clock-to-Q 52.73 ps, combinational 1851.53 ps (full/half adders 148.05, buffers and inverters 390.19, other mapped logic 1313.29), library setup -6.18 ps, clock reconvergence pessimism 5.36 ps.
- Cell delay on the combinational cone (ps), largest first: OR 457, OA 338, BUFx 292, AND 270, HAxp 126, AO 98, INVx 98, XNOR 45.
- Accumulator loop: yes. per-PE single-cycle fp32_add. The tag-FIFO read pointer selects the accumulator operand (first k-step adds zero) and whether the sum is written to acc or res, and the path ends in that register. The combinational cone is fp32_add. This path was not analysed beyond the cell-class split.

### `mx_tile_axi_f0_p1950`  period 1950 ps, WNS 18.62 ps (meets)

- Startpoint: `u_tile.g_row[1].g_col[1].u_pe.rp[0]$_SDFFE_PN0P_`
- Endpoint: `u_tile.g_row[1].g_col[1].u_pe.res[26]$_DFFE_PP_`
- Logic depth: 88 cell output arcs on the combinational cone, mean cell delay 21.23 ps.
- Delay split along the path: launch clock 210.39 ps, clock-to-Q 54.02 ps, operand select 59.77 ps (segment (a) combinational 1868.40 minus segment (b) combinational 1808.63), fp32_add cone 1808.63 ps, library setup 0.12 ps, clock reconvergence pessimism 3.01 ps.
- Cell-class split of the same cone, for reference: full/half adders 185.66 ps, buffers and inverters 194.73 ps, other mapped logic 1488.00 ps. Largest prefixes: OA 439, OR 301, AND 286, AO 222, HAxp 186, BUFx 99, INVx 95, AOI 77.
- STA segments from `scripts/sta_paths.sh` at commit `273f1972292a` (same SDC and SPEF as the final report). (a) rp flops to res/acc: arrival 2132.81 ps, combinational 1868.40 ps, 88 cells, `u_tile.g_row[1].g_col[1].u_pe.rp[0]$_SDFFE_PN0P_` to `u_tile.g_row[1].g_col[1].u_pe.res[26]$_DFFE_PP_`. (b) acc flops to res/acc: arrival 2072.77 ps, combinational 1808.63 ps, 85 cells, `u_tile.g_row[1].g_col[1].u_pe.acc[13]$_DFFE_PP_` to `u_tile.g_row[1].g_col[1].u_pe.res[26]$_DFFE_PP_`. Segment (b) ends at the same register. (c) dot-unit output register `out_fp32` (the y operand) to res/acc: arrival 2061.55 ps, combinational 1814.61 ps, 84 cells, `u_tile.g_row[1].g_col[1].u_pe.g_fp4.u_dot.out_fp32[12]$_SDFFCE_PP0P_` to `u_tile.g_row[1].g_col[1].u_pe.res[26]$_DFFE_PP_`.
- Serial structures of `rtl/fp32_add.sv` on this path, all in the one accumulation cycle. The 31-bit magnitude compare finishes before the exponent subtract (lines 32-43). The alignment mask is `(27'd1 << d) - 27'd1` (line 45). The significands then take a 28-bit add or subtract (line 48). A 28-step priority loop finds the leading one (line 51). 32-bit `be`/`lsb` arithmetic drives the variable shift, and the sticky mask is `(28'd1 << (lsb - 1)) - 1` (lines 52-62). The result is packed with a 32-bit add (line 66). `rtl/mx_pe.sv` lines 61 and 72 put `f_first[rp]` in front of the x operand.
- RTL-local headroom: analysis only, not implemented. Measured: taking the `f_first[rp]` select off this path, for example by registering the head tag's first bit, changes no cycle count and can gain at most the operand-select delay, 59.77 ps.

Serial runs measured on this path (`critical_path.serial_runs`, cut from the excerpt `docs/results/ppa_p3/mx_tile_axi_f0_p1950.path.txt`): maximal runs of three or more consecutive cone cells that are all carry/ripple cells (AO21, OA21, AO221, OA211 and their inverting forms) or all wide OR/AND cells (OR3 to OR5, AND3 to AND5).

| class | first | last | length | delay (ps) |
|---|---|---|---:|---:|
| wide_or_and | `_218875_` | `_218896_` | 3 | 111.95 |
| carry_ripple | `_219012_` | `_264897_` | 3 | 60.78 |
| carry_ripple | `_229416_` | `_229986_` | 11 | 215.74 |
| carry_ripple | `_267115_` | `_267123_` | 6 | 109.40 |

Total 497.87 ps in 23 of the path's 88 cells, 27.5% of the 1808.63 ps fp32_add cone.

Hypothesis: a restructured single-cycle `fp32_add` (same function, same RNE and subnormal results, still one accumulation per cycle) is expected to cut P* by 20% or more, that is by at least 390 ps from 1950 ps. Estimate from the runs above: the carry/ripple runs in parallel-prefix form (ceil(log2(n+1)) levels for an n-cell run, at that run's own mean cell delay) take out about 212.25 ps. The wide OR/AND run, near the start of the path (excerpt), is already a reduction tree; it is consistent with the 31-bit magnitude compare that lines 32-43 put in front of the exponent subtract, and computing the exponent difference alongside that compare takes it off the path: 111.95 ps. Together 324.20 ps. The remaining 65.80 ps is 3.1 cells at the path's 21.23 ps mean, out of the 65 path cells outside the runs. It has to come from serial operations the run measure does not isolate. The RTL on this cone also has the alignment-mask decrement (line 45), the 32-bit `be`/`lsb` arithmetic and the sticky-mask decrement (lines 52-62) and the separate 32-bit rounding and packing add (line 66); a decoded mask, a narrow shift-amount path or rounding folded into the significand add each remove a carry-propagate stage. This is an estimate from the measured runs, not a measured result: no restructured `fp32_add` was written or synthesised, and changing it would invalidate the phase-3 mutation, formal, coverage and tile PPA records.

### `mx_tile_axi_f0_p2000`  period 2000 ps, WNS 19.68 ps (meets)

- Startpoint: `u_tile.g_row[1].g_col[2].u_pe.rp[0]$_SDFFE_PN0P_`
- Endpoint: `u_tile.g_row[1].g_col[2].u_pe.res[30]$_DFFE_PP_`
- Data arrival 2184.48 ps, required 2204.17 ps.
- Delay split: launch clock 204.87 ps, clock-to-Q 48.15 ps, combinational 1931.46 ps (full/half adders 231.18, buffers and inverters 163.43, other mapped logic 1536.86), library setup 0.09 ps, clock reconvergence pessimism 2.65 ps.
- Cell delay on the combinational cone (ps), largest first: OR 527, OA 338, AND 259, HAxp 202, AO 129, INVx 118, NAND 74, AOI 65.
- Accumulator loop: yes. per-PE single-cycle fp32_add. The tag-FIFO read pointer selects the accumulator operand (first k-step adds zero) and whether the sum is written to acc or res, and the path ends in that register. The combinational cone is fp32_add. This path was not analysed beyond the cell-class split.

### `mx_tile_axi_f1_p1950`  period 1950 ps, WNS -14.26 ps (violates)

- Startpoint: `u_tile.g_row[0].g_col[2].u_pe.rp[0]$_SDFFE_PN0P_`
- Endpoint: `u_tile.g_row[0].g_col[2].u_pe.res[14]$_DFFE_PP_`
- Data arrival 2265.83 ps, required 2251.57 ps.
- Delay split: launch clock 317.72 ps, clock-to-Q 48.31 ps, combinational 1899.80 ps (full/half adders 181.97, buffers and inverters 189.56, other mapped logic 1528.30), library setup -11.38 ps, clock reconvergence pessimism 7.58 ps.
- Cell delay on the combinational cone (ps), largest first: OR 489, OA 446, AO 324, HAxp 161, BUFx 103, INVx 86, OAI 64, AND 57.
- Accumulator loop: yes. per-PE single-cycle fp32_add. The tag-FIFO read pointer selects the accumulator operand (first k-step adds zero) and whether the sum is written to acc or res, and the path ends in that register. The combinational cone is fp32_add. This path was not analysed beyond the cell-class split.

### `mx_tile_axi_f2_p1950`  period 1950 ps, WNS -42.16 ps (violates)

- Startpoint: `u_tile.g_row[1].g_col[2].u_pe.rp[0]$_SDFFE_PN0P_`
- Endpoint: `u_tile.g_row[1].g_col[2].u_pe.acc[29]$_DFFE_PP_`
- Data arrival 2306.83 ps, required 2264.68 ps.
- Delay split: launch clock 334.82 ps, clock-to-Q 48.80 ps, combinational 1923.21 ps (full/half adders 210.05, buffers and inverters 141.99, other mapped logic 1571.21), library setup -11.90 ps, clock reconvergence pessimism 8.90 ps.
- Cell delay on the combinational cone (ps), largest first: OA 404, AO 402, AND 309, OR 281, HAxp 164, INVx 72, BUFx 70, XNOR 69.
- Accumulator loop: yes. per-PE single-cycle fp32_add. The tag-FIFO read pointer selects the accumulator operand (first k-step adds zero) and whether the sum is written to acc or res, and the path ends in that register. The combinational cone is fp32_add. This path was not analysed beyond the cell-class split.

### `mx_tile_axi_f0_p1100_bd8baba`  period 1100 ps, WNS -831.93 ps (violates)

- Startpoint: `u_tile.g_row[0].g_col[0].u_pe.rp[0]$_SDFFE_PN0P_`
- Endpoint: `u_tile.g_row[0].g_col[0].u_pe.res[24]$_DFFE_PP_`
- Data arrival 2150.06 ps, required 1318.13 ps.
- Delay split: launch clock 223.45 ps, clock-to-Q 52.05 ps, combinational 1874.56 ps (full/half adders 229.30, buffers and inverters 135.45, other mapped logic 1509.79), library setup -0.11 ps, clock reconvergence pessimism 7.45 ps.
- Cell delay on the combinational cone (ps), largest first: OA 661, OR 337, HAxp 208, AO 191, AND 157, BUFx 71, INVx 65, XNOR 64.
- Accumulator loop: yes. per-PE single-cycle fp32_add. The tag-FIFO read pointer selects the accumulator operand (first k-step adds zero) and whether the sum is written to acc or res, and the path ends in that register. The combinational cone is fp32_add. This path was not analysed beyond the cell-class split.

## What MXFP8 costs over MXFP4, and where the area goes

On the routed tile at 1950 ps, area per MAC is 40.714 µm² for FMT 0 (MXFP4), 83.012 µm² for FMT 1 (2.04× FMT 0) and 105.970 µm² for FMT 2 (2.60× FMT 0). FMT 1 misses 1950 ps by 14.26 ps (WNS -14.26 ps) and FMT 2 misses it by 42.16 ps (WNS -42.16 ps). FMT 0 meets it (WNS 18.62 ps). The MAC figure divides the whole top by 16×32.

Hierarchical synthesis area (no flatten, no place-and-route) from `scripts/synth_area.sh` at commit `2fd39945693a`. Each number is that module's area including its submodules. It is not the flattened synthesis area in the table above, and it is not a routed area.

One `mx_dot` ARCH 1 (MXFP4, one block per cycle) is 1370.1 µm². One E4M3 `mx_dot8` is 2622.4 µm², 1.91× the MXFP4 dot. One E5M2 `mx_dot8` is 3485.6 µm², 2.54× the MXFP4 dot and 1.33× the E4M3 dot.

The same script's `mx_dot8` areas are above the flattened ORFS synthesis in the table (2293.49 µm² E4M3, 3025.20 µm² E5M2), because this script does not flatten and does not run every ORFS synthesis pass. The E5M2/E4M3 ratio is 1.33× here and 1.32× there.

- `mx_dot8_f1`: `mx_dot8` 2622.4 µm².
- `mx_dot8_f2`: `mx_dot8` 3485.6 µm².
- `mx_dot_arch1`: `mx_dot` 1370.1 µm².
- `mx_tile_axi_f0`: `fp32_add` 289.0 µm² each (16 copies), `mx_dot` 1371.1 µm² each (16 copies), `mx_pe` 1707.5 µm² each (16 copies), `mx_tile` 28521.5 µm², `mx_csr` 41.5 µm², `mx_tile_axi` 28960.5 µm².
- `mx_tile_axi_f1`: `fp32_add` 292.6 µm² each (16 copies), `mx_dot8` 2618.6 µm² each (16 copies), `mx_pe` 2958.6 µm² each (16 copies), `mx_tile` 49591.7 µm², `mx_csr` 42.4 µm², `mx_tile_axi` 50030.4 µm².
- `mx_tile_axi_f2`: `fp32_add` 293.6 µm² each (16 copies), `mx_dot8` 3502.7 µm² each (16 copies), `mx_pe` 3843.6 µm² each (16 copies), `mx_tile` 63752.0 µm², `mx_csr` 41.8 µm², `mx_tile_axi` 64190.1 µm².

The second comparison is E4M3 against E5M2, at the fastest period each dot meets (1050 ps and 1050 ps). Routed cell area per MAC is 76.941 µm² and 102.218 µm², 1.33×. Post-synthesis area, which does not include the clock tree, is 2293.49 µm² and 3025.20 µm² (731.71 µm² more for E5M2). Each number is one block dot product, 32 MACs, one result per cycle.

`rtl/mx_dot8.sv` sets MB to 4 for E4M3 and 3 for E5M2, PW to 36 and 64, and SW to 42 and 70. The mantissa product is 4×4 bits for E4M3 and 3×3 bits for E5M2, so the E5M2 multipliers are smaller. The extra E5M2 area is not in the multipliers.

The synthesis cell mix of those two runs (Yosys `stat` in `synth_stat.txt`, chip area 2293.492 and 3025.204 µm², equal to the recorded synthesis area) is the measured delta. The six largest of the 15 prefixes that grow by more than 1 µm²: XNOR 170.5 µm², FAx 112.7 µm², DFFHQNx 74.9 µm², OA 60.8 µm², INVx 55.6 µm², OR 49.5 µm². XNOR and XOR change by 195.9 µm² and full-adder and half-adder cells by 128.4 µm². That growth is consistent with the wider product shift into PW, the 70-bit adder tree (XOR/XNOR and FA/HA), the wider stage registers and the wider normalise and round. That placement of the cells is a hypothesis.

The flip-flop growth is a measurement. Flip-flop cells (`dff_cells`, counted from `synth_stat.txt`) are 976 for E4M3 and 1233 for E5M2, 257 more. The SW-scaled pipeline registers in `rtl/mx_dot8.sv` are `s0_ps` (8×SW) and `s1_s.mag` (SW): 378 bits and 630 bits, 252 more.

## What the AXI wrapper costs

On the hierarchical synthesis of `mx_tile_axi` FMT 0, the top is 28960.5 µm² and `mx_tile` inside it is 28521.5 µm². The wrapper around the tile, including `mx_csr` (41.5 µm²) and the stream join and C serializer that live in `mx_tile_axi` itself, is 439.0 µm², 1.5% of the synthesis area. This is post-synthesis hierarchy, before clock-tree and buffer growth; the routed tile numbers in the table are the whole top.
One PE is 1707.5 µm² on average: the dot unit 1371.1 µm², `fp32_add` 289.0 µm², and the PE's own cells 47.4 µm². 16 PEs are 27320.8 µm². The 16 copies are not identical: PE area spans 1700.8 to 1719.5 µm².

The routed FMT 0 tile at its fastest met period (1950 ps) is 20845.70 µm² of cells in a 51120.30 µm² core, 40.714 µm² per MAC. That MAC figure divides the whole top (16 PEs, accumulators, wrapper) by 16×32, so it is not the FP4 multiplier area.

## Whether a larger array should use E4M3 only

Both dot formats meet 1050 ps (E4M3 WNS 11.74 ps at 1050 ps, E5M2 WNS 6.44 ps at 1050 ps). The FMT 0 tile's fastest met period is 1950 ps. Its critical path is the per-PE `fp32_add`. The other formats use that same accumulator, so the element format does not replace the path that sets the clock. A larger array pays the E5M2 dot area (1.33× E4M3 per MAC, routed) and does not get a higher clock out of it: the clock is the accumulator, which every format has. Use E5M2 only where its exponent range is required. Where E4M3's range is enough, E4M3 is the smaller dot.

FMT 1 misses 1950 ps (WNS -14.26 ps, achieved 1964.3 ps, routed area 42502.20 µm²). FMT 2 misses 1950 ps (WNS -42.16 ps, achieved 1992.2 ps, routed area 54256.60 µm²).

## Flow experiments and the earlier-RTL tile run

- `mx_tile_axi_f0_p1100_bd8baba` (earlier-RTL): period 1100 ps, WNS -831.93 ps, TNS -745156.00 ps, violates. Adopted: False. Not a result for P*. Completed run build/synth/mx_tile_axi_f0_p1100 (flow.log mtime 2026-11-25 17:45:29 -0800), RTLIL sha1 prefix 22b7350646, on the RTL committed in b13bc30. A run of the same design at HEAD cfffc90 canonicalises to 7e8ba6699c, because rtl/mx_tile.sv, rtl/mx_csr.sv and rtl/mx_tile_axi.sv changed in bf85a4c (2026-11-26 07:12:31 -0800). The source SDC in the work dir still matches synth/constraint_p3.sdc and the Yosys banner matches the pinned image. WNS is -831.9 ps, so the achieved period is 1931.9 ps, and the critical path is the per-PE fp32_add. The incomplete 1950 ps and 2000 ps directories from that day are the same RTLIL prefix and did not finish; they are not records.

Optional step 5 was not run. No tile-only fragment was added, and no flow knob was measured. The flow already uses `abc_speed.script`. The fastest-met tile path (1950 ps, WNS 18.62 ps) is the per-PE `fp32_add` accumulator: combinational 1868.40 ps, of which buffers and inverters are 194.73 ps (10%), full and half adders 185.66 ps, and other mapped logic 1488.00 ps. Clock reconvergence pessimism is 3.01 ps. The 1900 ps run, 50 ps below it, misses by 14.97 ps (achieved period 1914.97 ps) on the same accumulator loop. Whether a placement or clock-tree knob would move the next period step is a hypothesis; this report does not measure one. `synth/config_p3.mk` and `synth/constraint_p3.sdc` are unchanged.

## Reuse basis

### `mx_dot8_f1_p1000`

Reused the completed run in build/synth/mx_dot8_f1_p1000/. Synthesis inputs are rtl/mx_dot8.sv, synth/config_p3.mk and synth/constraint_p3.sdc. Their blobs are identical at b13bc30 (2026-11-25 16:45:58 -0800, the commit that pipelined mx_dot8 and added the phase-3 config) and at HEAD; git log shows no later change. The run's flow.log mtime is 2026-11-25 18:01:23 -0800. One SDC copied into work/results is byte-identical to synth/constraint_p3.sdc (sha256 d5030e90c02999e9bb250a19401869a965e6e451642bab81e91f27fa2f9d28d4). flow.log's Yosys banner is "Yosys 0.68+post (git sha1 UNKNOWN, Release, GNU /usr/local/bin/wrapped-cc/g++ 15.2.0)", the Yosys in the pinned ORFS image, and the canonicalized RTLIL sha1 prefix is 4e68137cef, shared by every completed period of this FMT. A fresh run of FMT 2 at HEAD cfffc90 reproduced rtlil prefix 1c7ff6754d, so the image, the slang frontend and rtl/mx_dot8.sv are the ones these runs used; FMT 1 differs only by the MX_FMT parameter and its three periods share one prefix. ORFS_IMAGE has been openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124 since ccbb6c5 (2026-11-25 13:16:42 -0800), before these runs, and that day's scripts/synth.sh passed the digest to docker. ORFS does not print the image digest into flow.log. dirty=false: the synthesized sources are the b13bc30 blobs, which HEAD still has. The run finished after b13bc30, and the dot8 sources were not edited again.

### `mx_dot8_f1_p1050`

Reused the completed run in build/synth/mx_dot8_f1_p1050/. Synthesis inputs are rtl/mx_dot8.sv, synth/config_p3.mk and synth/constraint_p3.sdc. Their blobs are identical at b13bc30 (2026-11-25 16:45:58 -0800, the commit that pipelined mx_dot8 and added the phase-3 config) and at HEAD; git log shows no later change. The run's flow.log mtime is 2026-11-25 17:50:29 -0800. One SDC copied into work/results is byte-identical to synth/constraint_p3.sdc (sha256 d5030e90c02999e9bb250a19401869a965e6e451642bab81e91f27fa2f9d28d4). flow.log's Yosys banner is "Yosys 0.68+post (git sha1 UNKNOWN, Release, GNU /usr/local/bin/wrapped-cc/g++ 15.2.0)", the Yosys in the pinned ORFS image, and the canonicalized RTLIL sha1 prefix is 4e68137cef, shared by every completed period of this FMT. A fresh run of FMT 2 at HEAD cfffc90 reproduced rtlil prefix 1c7ff6754d, so the image, the slang frontend and rtl/mx_dot8.sv are the ones these runs used; FMT 1 differs only by the MX_FMT parameter and its three periods share one prefix. ORFS_IMAGE has been openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124 since ccbb6c5 (2026-11-25 13:16:42 -0800), before these runs, and that day's scripts/synth.sh passed the digest to docker. ORFS does not print the image digest into flow.log. dirty=false: the synthesized sources are the b13bc30 blobs, which HEAD still has. The run finished after b13bc30, and the dot8 sources were not edited again.

### `mx_dot8_f1_p1100`

Reused the completed run in build/synth/mx_dot8_f1_p1100/. Synthesis inputs are rtl/mx_dot8.sv, synth/config_p3.mk and synth/constraint_p3.sdc. Their blobs are identical at b13bc30 (2026-11-25 16:45:58 -0800, the commit that pipelined mx_dot8 and added the phase-3 config) and at HEAD; git log shows no later change. The run's flow.log mtime is 2026-11-25 16:35:56 -0800. One SDC copied into work/results is byte-identical to synth/constraint_p3.sdc (sha256 d5030e90c02999e9bb250a19401869a965e6e451642bab81e91f27fa2f9d28d4). flow.log's Yosys banner is "Yosys 0.68+post (git sha1 UNKNOWN, Release, GNU /usr/local/bin/wrapped-cc/g++ 15.2.0)", the Yosys in the pinned ORFS image, and the canonicalized RTLIL sha1 prefix is 4e68137cef, shared by every completed period of this FMT. A fresh run of FMT 2 at HEAD cfffc90 reproduced rtlil prefix 1c7ff6754d, so the image, the slang frontend and rtl/mx_dot8.sv are the ones these runs used; FMT 1 differs only by the MX_FMT parameter and its three periods share one prefix. ORFS_IMAGE has been openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124 since ccbb6c5 (2026-11-25 13:16:42 -0800), before these runs, and that day's scripts/synth.sh passed the digest to docker. ORFS does not print the image digest into flow.log. dirty=false: the synthesized sources are the b13bc30 blobs, which HEAD still has. The flow.log was written ten minutes before b13bc30 was committed; that commit is the working tree this run read.

### `mx_dot8_f2_p1050`

Reused the completed run in build/synth/mx_dot8_f2_p1050/. Synthesis inputs are rtl/mx_dot8.sv, synth/config_p3.mk and synth/constraint_p3.sdc. Their blobs are identical at b13bc30 (2026-11-25 16:45:58 -0800, the commit that pipelined mx_dot8 and added the phase-3 config) and at HEAD; git log shows no later change. The run's flow.log mtime is 2026-11-25 17:56:10 -0800. One SDC copied into work/results is byte-identical to synth/constraint_p3.sdc (sha256 d5030e90c02999e9bb250a19401869a965e6e451642bab81e91f27fa2f9d28d4). flow.log's Yosys banner is "Yosys 0.68+post (git sha1 UNKNOWN, Release, GNU /usr/local/bin/wrapped-cc/g++ 15.2.0)", the Yosys in the pinned ORFS image, and the canonicalized RTLIL sha1 prefix is 1c7ff6754d, shared by every completed period of this FMT. A fresh run of FMT 2 at HEAD cfffc90 reproduced rtlil prefix 1c7ff6754d, so the image, the slang frontend and rtl/mx_dot8.sv are the ones these runs used; FMT 1 differs only by the MX_FMT parameter and its three periods share one prefix. ORFS_IMAGE has been openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124 since ccbb6c5 (2026-11-25 13:16:42 -0800), before these runs, and that day's scripts/synth.sh passed the digest to docker. ORFS does not print the image digest into flow.log. dirty=false: the synthesized sources are the b13bc30 blobs, which HEAD still has. The run finished after b13bc30, and the dot8 sources were not edited again.

### `mx_dot8_f2_p1100`

Reused the completed run in build/synth/mx_dot8_f2_p1100/. Synthesis inputs are rtl/mx_dot8.sv, synth/config_p3.mk and synth/constraint_p3.sdc. Their blobs are identical at b13bc30 (2026-11-25 16:45:58 -0800, the commit that pipelined mx_dot8 and added the phase-3 config) and at HEAD; git log shows no later change. The run's flow.log mtime is 2026-11-25 16:38:32 -0800. One SDC copied into work/results is byte-identical to synth/constraint_p3.sdc (sha256 d5030e90c02999e9bb250a19401869a965e6e451642bab81e91f27fa2f9d28d4). flow.log's Yosys banner is "Yosys 0.68+post (git sha1 UNKNOWN, Release, GNU /usr/local/bin/wrapped-cc/g++ 15.2.0)", the Yosys in the pinned ORFS image, and the canonicalized RTLIL sha1 prefix is 1c7ff6754d, shared by every completed period of this FMT. A fresh run of FMT 2 at HEAD cfffc90 reproduced rtlil prefix 1c7ff6754d, so the image, the slang frontend and rtl/mx_dot8.sv are the ones these runs used; FMT 1 differs only by the MX_FMT parameter and its three periods share one prefix. ORFS_IMAGE has been openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124 since ccbb6c5 (2026-11-25 13:16:42 -0800), before these runs, and that day's scripts/synth.sh passed the digest to docker. ORFS does not print the image digest into flow.log. dirty=false: the synthesized sources are the b13bc30 blobs, which HEAD still has. The flow.log was written seven minutes before b13bc30 was committed; that commit is the working tree this run read.

Runs produced by `scripts/synth.sh` on this branch (not reused): `mx_dot8_f2_p1000` at `cfffc907b25c`, `mx_tile_axi_f0_p1900` at `cfffc907b25c`, `mx_tile_axi_f0_p1950` at `273f1972292a`, `mx_tile_axi_f0_p2000` at `cfffc907b25c`, `mx_tile_axi_f1_p1950` at `cfffc907b25c`, `mx_tile_axi_f2_p1950` at `cfffc907b25c`.
