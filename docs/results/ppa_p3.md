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

A period meets when WNS is at least zero. Elapsed time is the ORFS `Total` line in `flow.log`. The pre-WP05 row is the FMT 0 tile at 1100 ps on the RTL before WP04/WP05; it is not a result.

| run | period (ps) | WNS (ps) | TNS (ps) | met | elapsed (s) | hold WNS (ps) | DRC | note |
|---|---:|---:|---:|:---:|---:|---:|---:|---|
| mx_dot8_f1_p1000 | 1000 | -3.24 | -8.58 | no | 254 | 35.44 | 0 | reused |
| mx_dot8_f1_p1050 | 1050 | 11.74 | 0.00 | yes | 208 | 35.40 | 0 | reused |
| mx_dot8_f1_p1100 | 1100 | 28.64 | 0.00 | yes | 293 | 35.45 | 0 | reused |
| mx_dot8_f2_p1000 | 1000 | -21.87 | -121.08 | no | 378 | 35.26 | 0 |  |
| mx_dot8_f2_p1050 | 1050 | 6.44 | 0.00 | yes | 297 | 35.71 | 0 | reused |
| mx_dot8_f2_p1100 | 1100 | 15.94 | 0.00 | yes | 445 | 35.64 | 0 | reused |
| mx_tile_axi_f0_p1100_pre_wp05 | 1100 | -831.93 | -745156.00 | no | 3105 | 9.26 | 0 | pre-WP05 |
| mx_tile_axi_f0_p1900 | 1900 | -14.97 | -136.68 | no | 2228 | 28.16 | 0 |  |
| mx_tile_axi_f0_p1950 | 1950 | 18.62 | 0.00 | yes | 2576 | 33.81 | 0 |  |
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
- Accumulator loop: yes. per-PE single-cycle fp32_add. The tag-FIFO read pointer selects the accumulator operand (first k-step adds zero) and whether the sum is written to acc or res, and the path ends in that register. The combinational cone is fp32_add.

### `mx_tile_axi_f0_p1950`  period 1950 ps, WNS 18.62 ps (meets)

- Startpoint: `u_tile.g_row[1].g_col[1].u_pe.rp[0]$_SDFFE_PN0P_`
- Endpoint: `u_tile.g_row[1].g_col[1].u_pe.res[26]$_DFFE_PP_`
- Data arrival 2132.81 ps, required 2151.43 ps.
- Delay split: launch clock 210.39 ps, clock-to-Q 54.02 ps, combinational 1868.40 ps (full/half adders 185.66, buffers and inverters 194.73, other mapped logic 1488.00), library setup 0.12 ps, clock reconvergence pessimism 3.01 ps.
- Cell delay on the combinational cone (ps), largest first: OA 439, OR 301, AND 286, AO 222, HAxp 186, BUFx 99, INVx 95, AOI 77.
- Accumulator loop: yes. per-PE single-cycle fp32_add. The tag-FIFO read pointer selects the accumulator operand (first k-step adds zero) and whether the sum is written to acc or res, and the path ends in that register. The combinational cone is fp32_add.

### `mx_tile_axi_f0_p2000`  period 2000 ps, WNS 19.68 ps (meets)

- Startpoint: `u_tile.g_row[1].g_col[2].u_pe.rp[0]$_SDFFE_PN0P_`
- Endpoint: `u_tile.g_row[1].g_col[2].u_pe.res[30]$_DFFE_PP_`
- Data arrival 2184.48 ps, required 2204.17 ps.
- Delay split: launch clock 204.87 ps, clock-to-Q 48.15 ps, combinational 1931.46 ps (full/half adders 231.18, buffers and inverters 163.43, other mapped logic 1536.86), library setup 0.09 ps, clock reconvergence pessimism 2.65 ps.
- Cell delay on the combinational cone (ps), largest first: OR 527, OA 338, AND 259, HAxp 202, AO 129, INVx 118, NAND 74, AOI 65.
- Accumulator loop: yes. per-PE single-cycle fp32_add. The tag-FIFO read pointer selects the accumulator operand (first k-step adds zero) and whether the sum is written to acc or res, and the path ends in that register. The combinational cone is fp32_add.

### `mx_tile_axi_f1_p1950`  period 1950 ps, WNS -14.26 ps (violates)

- Startpoint: `u_tile.g_row[0].g_col[2].u_pe.rp[0]$_SDFFE_PN0P_`
- Endpoint: `u_tile.g_row[0].g_col[2].u_pe.res[14]$_DFFE_PP_`
- Data arrival 2265.83 ps, required 2251.57 ps.
- Delay split: launch clock 317.72 ps, clock-to-Q 48.31 ps, combinational 1899.80 ps (full/half adders 181.97, buffers and inverters 189.56, other mapped logic 1528.30), library setup -11.38 ps, clock reconvergence pessimism 7.58 ps.
- Cell delay on the combinational cone (ps), largest first: OR 489, OA 446, AO 324, HAxp 161, BUFx 103, INVx 86, OAI 64, AND 57.
- Accumulator loop: yes. per-PE single-cycle fp32_add. The tag-FIFO read pointer selects the accumulator operand (first k-step adds zero) and whether the sum is written to acc or res, and the path ends in that register. The combinational cone is fp32_add.

### `mx_tile_axi_f2_p1950`  period 1950 ps, WNS -42.16 ps (violates)

- Startpoint: `u_tile.g_row[1].g_col[2].u_pe.rp[0]$_SDFFE_PN0P_`
- Endpoint: `u_tile.g_row[1].g_col[2].u_pe.acc[29]$_DFFE_PP_`
- Data arrival 2306.83 ps, required 2264.68 ps.
- Delay split: launch clock 334.82 ps, clock-to-Q 48.80 ps, combinational 1923.21 ps (full/half adders 210.05, buffers and inverters 141.99, other mapped logic 1571.21), library setup -11.90 ps, clock reconvergence pessimism 8.90 ps.
- Cell delay on the combinational cone (ps), largest first: OA 404, AO 402, AND 309, OR 281, HAxp 164, INVx 72, BUFx 70, XNOR 69.
- Accumulator loop: yes. per-PE single-cycle fp32_add. The tag-FIFO read pointer selects the accumulator operand (first k-step adds zero) and whether the sum is written to acc or res, and the path ends in that register. The combinational cone is fp32_add.

### `mx_tile_axi_f0_p1100_pre_wp05`  period 1100 ps, WNS -831.93 ps (violates)

- Startpoint: `u_tile.g_row[0].g_col[0].u_pe.rp[0]$_SDFFE_PN0P_`
- Endpoint: `u_tile.g_row[0].g_col[0].u_pe.res[24]$_DFFE_PP_`
- Data arrival 2150.06 ps, required 1318.13 ps.
- Delay split: launch clock 223.45 ps, clock-to-Q 52.05 ps, combinational 1874.56 ps (full/half adders 229.30, buffers and inverters 135.45, other mapped logic 1509.79), library setup -0.11 ps, clock reconvergence pessimism 7.45 ps.
- Cell delay on the combinational cone (ps), largest first: OA 661, OR 337, HAxp 208, AO 191, AND 157, BUFx 71, INVx 65, XNOR 64.
- Accumulator loop: yes. per-PE single-cycle fp32_add. The tag-FIFO read pointer selects the accumulator operand (first k-step adds zero) and whether the sum is written to acc or res, and the path ends in that register. The combinational cone is fp32_add.

## What MXFP8 costs over MXFP4, and where the area goes

At the fastest period each format meets (1050 ps for E4M3, 1050 ps for E5M2), the routed cell area per MAC is 76.941 µm² for E4M3 and 102.218 µm² for E5M2, 1.33×. Post-synthesis area, which does not include the clock tree, is 2293.49 µm² and 3025.20 µm² (731.71 µm² more for E5M2). Both numbers are one block dot product, 32 MACs, one result per cycle.

The synthesis cell mix of those two runs (Yosys `stat` in `synth_stat.txt`, chip area 2293.492 and 3025.204 µm², equal to the recorded synthesis area) is where the extra E5M2 area goes. Prefixes that grow by more than 1 µm²: XNOR 170.5 µm², FAx 112.7 µm², DFFHQNx 74.9 µm², OA 60.8 µm², INVx 55.6 µm², OR 49.5 µm². XNOR and XOR grow by 195.9 µm², full-adder and half-adder cells by 128.4 µm² (18% of the 731.7 µm² difference), DFFHQNx by 74.9 µm², and AND/AO/AOI/NAND/NOR/OA/OAI/OR together by 257.0 µm². E5M2 forms a 3×3-bit mantissa product shifted into a 70-bit sum; E4M3 forms a 4×4-bit product into a 42-bit sum (`rtl/mx_dot8.sv`). The XNOR/XOR growth is the mantissa multiply, FAx/HAxp is the carry tree, the extra flip-flops hold the wider stage-0 partial sums, and the AND/AO/AOI/NAND/NOR/OA/OAI/OR growth is the alignment into that wider tree. The multiply cells and the alignment cells each grow by more than the carry cells.

Hierarchical synthesis area (no flatten, no place-and-route) from `scripts/synth_area.sh` at commit `c85a316072c0`. Each number is that module's area including its submodules. It is not the flattened synthesis area in the table above, and it is not a routed area.

One `mx_dot` ARCH 1 (MXFP4, one block per cycle) is 1370.1 µm². One E4M3 `mx_dot8` is 2622.4 µm², 1.91× the MXFP4 dot. One E5M2 `mx_dot8` is 3485.6 µm², 2.54× the MXFP4 dot and 1.33× the E4M3 dot.

The same script's `mx_dot8` areas are above the flattened ORFS synthesis in the table (2293.49 µm² E4M3, 3025.20 µm² E5M2), because this script does not flatten and does not run every ORFS synthesis pass. The E5M2/E4M3 ratio is 1.33× here and 1.32× there.

- `mx_dot8_f1`: `mx_dot8` 2622.4 µm².
- `mx_dot8_f2`: `mx_dot8` 3485.6 µm².
- `mx_dot_arch1`: `mx_dot` 1370.1 µm².
- `mx_tile_axi_f0`: `fp32_add` 289.0 µm² each (16 copies), `mx_dot` 1371.1 µm² each (16 copies), `mx_pe` 1707.5 µm² each (16 copies), `mx_tile` 28521.5 µm², `mx_csr` 41.5 µm², `mx_tile_axi` 28960.5 µm².
- `mx_tile_axi_f1`: `fp32_add` 292.6 µm² each (16 copies), `mx_dot8` 2618.6 µm² each (16 copies), `mx_pe` 2958.6 µm² each (16 copies), `mx_tile` 49591.7 µm², `mx_csr` 42.4 µm², `mx_tile_axi` 50030.4 µm².
- `mx_tile_axi_f2`: `fp32_add` 293.6 µm² each (16 copies), `mx_dot8` 3502.7 µm² each (16 copies), `mx_pe` 3843.6 µm² each (16 copies), `mx_tile` 63752.0 µm², `mx_csr` 41.8 µm², `mx_tile_axi` 64190.1 µm².

## What the AXI wrapper costs

On the hierarchical synthesis of `mx_tile_axi` FMT 0, the top is 28960.5 µm² and `mx_tile` inside it is 28521.5 µm². The wrapper around the tile, including `mx_csr` (41.5 µm²) and the stream join and C serializer that live in `mx_tile_axi` itself, is 439.0 µm², 1.5% of the synthesis area. This is post-synthesis hierarchy, before clock-tree and buffer growth; the routed tile numbers in the table are the whole top.
One PE is 1707.5 µm² on average: the dot unit 1371.1 µm², `fp32_add` 289.0 µm², and the PE's own cells 47.4 µm². 16 PEs are 27320.8 µm². The 16 copies are not identical: PE area spans 1700.8 to 1719.5 µm².

The routed FMT 0 tile at its fastest met period (1950 ps) is 20845.70 µm² of cells in a 51120.30 µm² core, 40.714 µm² per MAC. That MAC figure divides the whole top (16 PEs, accumulators, wrapper) by 16×32, so it is not the FP4 multiplier area.

## Whether a larger array should use E4M3 only

Both dot formats meet 1050 ps (E4M3 WNS 11.74 ps at 1050 ps, E5M2 WNS 6.44 ps at 1050 ps). The FMT 0 tile's fastest met period is 1950 ps. Its critical path is the per-PE `fp32_add`. The other formats use that same accumulator, so the element format does not replace the path that sets the clock. A larger array pays the E5M2 dot area (1.33× E4M3 per MAC, routed) and does not get a higher clock out of it: the clock is the accumulator, which every format has. Use E5M2 only where its exponent range is required. Where E4M3's range is enough, E4M3 is the smaller dot.

FMT 1 misses 1950 ps (WNS -14.26 ps, achieved 1964.3 ps, routed area 42502.20 µm²). FMT 2 misses 1950 ps (WNS -42.16 ps, achieved 1992.2 ps, routed area 54256.60 µm²).

## Flow experiments and the pre-WP05 tile run

- `mx_tile_axi_f0_p1100_pre_wp05` (pre-WP05): period 1100 ps, WNS -831.93 ps, TNS -745156.00 ps, violates. Adopted: False. Not a result for P*. Completed run build/synth/mx_tile_axi_f0_p1100 (flow.log mtime 2026-11-25 17:45:29 -0800), RTLIL sha1 prefix 22b7350646, on the RTL committed in b13bc30. A run of the same design at HEAD cfffc90 canonicalises to 7e8ba6699c, because rtl/mx_tile.sv, rtl/mx_csr.sv and rtl/mx_tile_axi.sv changed in bf85a4c (2026-11-26 07:12:31 -0800). The source SDC in the work dir still matches synth/constraint_p3.sdc and the Yosys banner matches the pinned image. WNS is -831.9 ps, so the achieved period is 1931.9 ps, and the critical path is the per-PE fp32_add. The incomplete 1950 ps and 2000 ps directories from that day are the same RTLIL prefix and did not finish; they are not records.

No ORFS knob was adopted. The fastest-met tile path (1950 ps, WNS 18.62 ps) is the per-PE `fp32_add` accumulator: combinational 1868.40 ps, of which buffers and inverters are 194.73 ps (10%), full and half adders 185.66 ps, and other mapped logic 1488.00 ps. Clock reconvergence pessimism is 3.01 ps. The 1900 ps run, 50 ps below it, misses by 14.97 ps (achieved period 1914.97 ps) on the same accumulator loop. The cone is logic-dominated, so a placement or clock-tree knob does not open the next 50 ps step, which is the bar for adopting a knob and re-running every format. `synth/config_p3.mk` and `synth/constraint_p3.sdc` are unchanged, and no `synth/config_tile.mk` was added.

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

Runs produced by `scripts/synth.sh` on this branch (not reused): `mx_dot8_f2_p1000` at `cfffc907b25c`, `mx_tile_axi_f0_p1900` at `cfffc907b25c`, `mx_tile_axi_f0_p1950` at `cfffc907b25c`, `mx_tile_axi_f0_p2000` at `cfffc907b25c`, `mx_tile_axi_f1_p1950` at `cfffc907b25c`, `mx_tile_axi_f2_p1950` at `cfffc907b25c`.
