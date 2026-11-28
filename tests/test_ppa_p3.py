"""Task 21: the PPA report is the render of the JSON records, and the records are reproducible.

docs/results/ppa_p3.md is what tools/ppa_report.py renders. Each record was produced by scripts/synth.sh
on a clean tree with the image in scripts/env.sh, or is a reused run whose synthesis inputs are unchanged
between its commit and HEAD. Latency and throughput come from contracts/mx_tile.md section 7.
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

from model.timing import timing
from tools.ppa_report import (
    INPUTS,
    attach_dff,
    attach_serial_runs,
    attach_sta,
    compare,
    dff_cells_from_stat,
    headroom_estimate,
    is_result,
    k_steps_per_cycle,
    load_records,
    orfs_image,
    parse_cellmix,
    parse_setup_path,
    parse_sta_log,
    prefix_levels,
    register_bits_from_rtl,
    render,
    serial_runs_from_report,
    setup_excerpt,
)

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/results/ppa_p3.md"


def records():
    found = load_records()
    assert found, "docs/results/ppa_p3/ has no run records"
    return found


def test_report_is_the_render_of_the_records():
    assert REPORT.read_text() == render(records())


def test_provenance_is_clean_and_the_pinned_image():
    image = orfs_image()
    for record in records():
        assert record["dirty"] is False, record["_file"]
        assert record["orfs_image"] == image, record["_file"]


def test_synthesis_inputs_unchanged_since_the_record_commit():
    """An experiment on earlier RTL is not an identity claim. Every result record is."""
    for record in records():
        if record.get("experiment"):
            assert record["experiment"].get("adopted") is False
            continue
        files = list(INPUTS[record["design"]])
        diff = subprocess.run(
            ["git", "diff", "--quiet", record["commit"], "HEAD", "--", *files], cwd=ROOT)
        assert diff.returncode == 0, f"{record['_file']} inputs differ from {record['commit']}"


def test_reused_runs_record_why():
    reused = [r for r in records() if r.get("reused")]
    assert len(reused) >= 5  # the five completed mx_dot8 runs
    for record in reused:
        assert record.get("reuse_basis") and "rtlil" in record["reuse_basis"]
        assert record.get("rtlil_sha1")


def test_dot8_of_one_fmt_is_one_netlist():
    """Every mx_dot8 period of a format canonicalises to the same RTLIL, reused or fresh."""
    by_fmt = {}
    for record in records():
        if record["design"] == "mx_dot8" and is_result(record):
            by_fmt.setdefault(int(record["param"]), set()).add(record.get("rtlil_sha1"))
    assert set(by_fmt) == {1, 2}
    for fmt, hashes in by_fmt.items():
        assert hashes != {None} and len(hashes) == 1, (fmt, hashes)


def _group(design, param):
    return [r for r in records() if is_result(r) and r["design"] == design and int(r["param"]) == param]


def _fastest(group):
    met = [r for r in group if float(r["wns_ps"]) >= 0]
    assert met, "no period meets"
    return min(float(r["period_ps"]) for r in met)


def test_brackets_and_tile_formats_at_pstar():
    """Each mx_dot8 FMT and tile FMT 0: fastest met period, with a failing run 50 ps below. FMT 1 and 2 at P*."""
    for fmt in (1, 2):
        group = _group("mx_dot8", fmt)
        pstar = _fastest(group)
        assert any(float(r["period_ps"]) == pstar - 50 and float(r["wns_ps"]) < 0 for r in group), fmt
    tile = _group("mx_tile_axi", 0)
    pstar = _fastest(tile)
    assert any(float(r["period_ps"]) == pstar - 50 and float(r["wns_ps"]) < 0 for r in tile)
    for fmt in (1, 2):
        assert any(float(r["period_ps"]) == pstar for r in _group("mx_tile_axi", fmt)), fmt


def test_latency_and_k_steps_match_the_contract():
    for record in records():
        table = timing(record["design"], int(record["param"]))
        assert record["latency_cycles"] == table["latency"]
        assert record["blocks_per_cycle"] == table["blocks_per_cycle"]
        assert record["k_steps_per_cycle"] == k_steps_per_cycle(record["design"], table["blocks_per_cycle"])


def test_tile_critical_path_is_the_accumulator():
    seen = [r for r in records() if r["design"] == "mx_tile_axi" and (is_result(r) or r.get("experiment"))]
    assert seen
    for record in seen:
        path = record["critical_path"]
        assert ".u_pe." in path["startpoint"] and ".u_pe." in path["endpoint"]
        assert path["startpoint"].split(".u_pe.")[0] == path["endpoint"].split(".u_pe.")[0]
        assert path["accumulator_loop"] is True
        assert path["combinational_ps"] > 0


def test_fastest_dot8_has_a_critical_path():
    for fmt in (1, 2):
        group = _group("mx_dot8", fmt)
        pstar = _fastest(group)
        run = next(r for r in group if float(r["period_ps"]) == pstar)
        path = run["critical_path"]
        assert path["startpoint"] and path["endpoint"]
        assert path["accumulator_loop"] is False
        assert path["met"] is True


def test_results_have_no_hold_or_drc_violation():
    for record in records():
        if not is_result(record):
            continue
        assert float(record["hold_ws_ps"]) >= 0, record["_file"]
        assert record["drc_violations"] == 0, record["_file"]


def test_earlier_rtl_tile_is_an_experiment():
    exp = [r for r in records() if r.get("experiment") and r["experiment"].get("name") == "earlier-RTL"]
    assert len(exp) == 1
    record = exp[0]
    assert record["design"] == "mx_tile_axi" and int(record["param"]) == 0
    assert float(record["period_ps"]) == 1100
    assert float(record["wns_ps"]) < 0
    diff = subprocess.run(
        ["git", "diff", "--quiet", record["commit"], "HEAD", "--", "rtl/mx_tile.sv"], cwd=ROOT)
    assert diff.returncode != 0, "the experiment RTL must differ from HEAD, or it is not that experiment"


def _base():
    return {
        "design": "mx_dot8", "param": 2, "period_ps": 1050.0, "latency_cycles": 3,
        "synth_area_um2": 3025.2, "cells": 30377, "final_area_um2": 3270.99,
        "wns_ps": 6.43618, "power_w": 0.0132721,
    }


def test_compare_accepts_equal_metrics_and_the_stated_tolerances():
    fresh = _base()
    assert compare(fresh, _base()) == []
    within = _base()
    within["final_area_um2"] = 3270.99 * 1.005
    within["wns_ps"] = 6.43618 + 5.0
    within["power_w"] = 0.0132721 * 1.02
    assert compare(within, _base()) == []
    area = _base()
    area["final_area_um2"] = 3270.99 * 1.005 + 0.1
    assert any("final_area" in err for err in compare(area, _base()))
    wns = _base()
    wns["wns_ps"] = 6.43618 + 5.01
    assert any("wns" in err for err in compare(wns, _base()))
    power = _base()
    power["power_w"] = 0.0132721 * 1.021
    assert any("power" in err for err in compare(power, _base()))
    cells = _base()
    cells["cells"] = 30378
    assert any("cells" in err for err in compare(cells, _base()))
    synth = _base()
    synth["synth_area_um2"] = 3025.3
    assert any("synth_area" in err for err in compare(synth, _base()))
    other = _base()
    other["latency_cycles"] = 4
    assert any("latency" in err for err in compare(other, _base()))


def test_path_parser_splits_a_finish_report():
    text = """
finish report_checks -path_delay max
Startpoint: skid_v$_SDFFE_PP0P_
Endpoint: s0_ps[125]$_DFFE_PP_
                 12.98    1.00   85.05 ^ skid_v$_SDFFE_PP0P_/CLK (DFFHQNx1_ASAP7_75t_R)
     2    2.07   21.03   40.60  125.64 v skid_v$_SDFFE_PP0P_/QN (DFFHQNx1_ASAP7_75t_R)
                 20.88    0.12  455.94 ^ _42661_/A (HAxp5_ASAP7_75t_R)
     1    0.69   15.83   22.90  478.84 v _42661_/SN (HAxp5_ASAP7_75t_R)
                  7.28    0.05 1120.11 v s0_ps[125]$_DFFE_PP_/D (DFFHQNx1_ASAP7_75t_R)
                               1120.11   data arrival time
                       1050.00 1050.00   clock core_clock (rise edge)
                          3.16 1132.81   clock reconvergence pessimism
                         -0.96 1131.85   library setup time
                               1131.85   data required time
                                 11.74   slack (MET)
====
"""
    path = parse_setup_path(text)
    assert path["startpoint"].startswith("skid_v")
    assert path["endpoint"].startswith("s0_ps")
    assert path["slack_ps"] == pytest.approx(11.74)
    assert path["launch_clk_ps"] == pytest.approx(85.05)
    assert path["clk_to_q_ps"] == pytest.approx(40.59)
    assert path["combinational_ps"] == pytest.approx(1120.11 - 125.64)
    assert path["setup_ps"] == pytest.approx(-0.96)
    assert path["crpr_ps"] == pytest.approx(3.16)
    assert path["fa_ha_ps"] == pytest.approx(0.12 + 22.90)
    assert path["accumulator_loop"] is False
    # One cell output arc (the half-adder SN). The launch Q and the endpoint D are not in the cone.
    assert path["cone_cells"] == 1
    assert path["mean_cell_ps"] == pytest.approx(path["combinational_ps"] / path["cone_cells"])


def test_cellmix_parser_sums_prefixes():
    text = """
    21107 2.29E+03    21107 2.29E+03 cells
     1034   211.06     1034   211.06   FAx1_ASAP7_75t_R
     1067  140.012     1067  140.012   HAxp5_ASAP7_75t_R
   Chip area for module '\\mx_dot8': 2293.492320
"""
    mix = parse_cellmix(text)
    assert mix["FAx"] == pytest.approx(211.06)
    assert mix["HAxp"] == pytest.approx(140.012)
    assert mix["chip"] == pytest.approx(2293.492, abs=0.01)
    assert "cells" not in mix


def test_cellmix_parser_reads_scientific_notation():
    """Yosys prints large areas as 1.12E+03. Those rows are cell area too."""
    text = """
    192085 2.04E+04   192085 2.04E+04 cells
    12855 1.12E+03    12855 1.12E+03   AND2x2_ASAP7_75t_R
    11422  1.5E+03    11422  1.5E+03   HAxp5_ASAP7_75t_R
     1034   211.06     1034   211.06   FAx1_ASAP7_75t_R
   Chip area for module '\\mx_tile_axi': 20393.687520
"""
    mix = parse_cellmix(text)
    assert mix["AND"] == pytest.approx(1120.0)
    assert mix["HAxp"] == pytest.approx(1500.0)
    assert mix["FAx"] == pytest.approx(211.06)
    assert "cells" not in mix


def test_input_port_path_keeps_the_cell_split_and_is_not_the_skid():
    text = """
finish report_checks -path_delay max
Startpoint: b_elems[3] (input port clocked by core_clock)
Endpoint: s0_ps[39]$_DFFE_PP_
                          0.00    0.00   clock core_clock (rise edge)
                        200.00  200.00 v input external delay
     1    2.43    0.00    0.00  200.00 v b_elems[3] (in)
                  0.86    0.27  200.27 v input518/A (BUFx6f_ASAP7_75t_R)
     2    2.77    5.71   10.13  210.40 v input518/Y (BUFx6f_ASAP7_75t_R)
                 10.92    0.28  236.13 ^ _42283_/B (HAxp5_ASAP7_75t_R)
     2    2.81   33.94   19.00  255.13 v _42283_/CON (HAxp5_ASAP7_75t_R)
                  7.67    0.05  255.18 v s0_ps[39]$_DFFE_PP_/D (DFFHQNx1_ASAP7_75t_R)
                               255.18   data arrival time
                          0.00 1075.41   clock reconvergence pessimism
                         -0.76 1074.65   library setup time
                               1074.65   data required time
                                 -3.24   slack (VIOLATED)
====
"""
    path = parse_setup_path(text)
    assert path["startpoint"] == "b_elems[3]"
    assert path["combinational_ps"] == pytest.approx(255.18 - 200.00)
    assert path["buffer_ps"] == pytest.approx(0.27 + 10.13)
    assert path["fa_ha_ps"] == pytest.approx(0.28 + 19.00)
    assert path["launch_clk_ps"] is None
    assert "skid" not in path["bounds"]
    assert "input port" in path["bounds"]
    # BUFx Y and HAxp CON. The input port pin and the endpoint D are not cell output arcs.
    assert path["cone_cells"] == 2
    assert path["mean_cell_ps"] == pytest.approx(path["combinational_ps"] / path["cone_cells"])


def test_stored_input_port_path_matches_the_parser():
    """The FMT1 1000 ps worst path starts at an input, not the skid buffer."""
    record = next(r for r in records() if r["_file"] == "mx_dot8_f1_p1000.json")
    path = record["critical_path"]
    assert path["startpoint"] == "b_elems[3]"
    assert path["combinational_ps"] == pytest.approx(1077.89 - 200.00)
    assert path["fa_ha_ps"] > 0
    assert path["buffer_ps"] > 0
    assert "skid" not in path["bounds"]


def test_short_report_counts_cell_output_arcs_not_the_endpoint():
    """The 1100 ps experiment's finish report prints delay and time only. Each of those lines is one output arc."""
    text = """
finish report_checks -path_delay max
Startpoint: rp$_DFF_
Endpoint: res$_DFF_
   0.00    0.00   clock core_clock (rise edge)
   3.01  223.45 ^ rp$_DFF_/CLK (DFFHQNx2_ASAP7_75t_R)
  52.05  275.50 ^ rp$_DFF_/QN (DFFHQNx2_ASAP7_75t_R)
  10.90  286.40 v _221744_/Y (NAND2x1_ASAP7_75t_R)
  37.98  324.38 v _221746_/Y (OA211x2_ASAP7_75t_R)
   0.07  324.45 v res$_DFF_/D (DFFHQNx1_ASAP7_75t_R)
        324.45   data arrival time
   7.45  400.00   clock reconvergence pessimism
  -0.11  399.89   library setup time
        399.89   data required time
        -75.00   slack (VIOLATED)
====
"""
    path = parse_setup_path(text)
    assert path["cone_cells"] == 2
    assert path["combinational_ps"] == pytest.approx(324.45 - 275.50)
    assert path["mean_cell_ps"] == pytest.approx(path["combinational_ps"] / 2, abs=0.01)
    # The endpoint D delay stays in the cell-class split. It is not a cone cell.
    assert path["other_logic_ps"] == pytest.approx(10.90 + 37.98 + 0.07)


def test_reparsed_paths_record_cone_depth():
    """Finish reports that are still on disk were reparsed. The 1100 ps experiment cone is 100 cells."""
    want = {
        "mx_dot8_f1_p1000.json",
        "mx_dot8_f1_p1050.json",
        "mx_dot8_f1_p1100.json",
        "mx_dot8_f2_p1050.json",
        "mx_dot8_f2_p1100.json",
        "mx_tile_axi_f0_p1100_bd8baba.json",
    }
    seen = set()
    for record in records():
        path = record.get("critical_path") or {}
        if record["_file"] not in want:
            continue
        seen.add(record["_file"])
        assert path["cone_cells"] > 0, record["_file"]
        assert path["mean_cell_ps"] == pytest.approx(
            path["combinational_ps"] / path["cone_cells"], abs=0.01)
    assert seen == want
    pre = next(r for r in records() if r["_file"] == "mx_tile_axi_f0_p1100_bd8baba.json")
    assert pre["critical_path"]["cone_cells"] == 100
    assert pre["critical_path"]["mean_cell_ps"] == pytest.approx(18.75)


def test_cellmix_prefix_sum_is_the_chip_area():
    """A prefix mix that drops the scientific-notation rows does not add up to the chip."""
    for record in records():
        mix = record.get("synth_cellmix_um2")
        if not mix:
            continue
        chip = float(mix["chip"])
        total = sum(float(v) for k, v in mix.items() if k != "chip")
        assert abs(total - chip) / chip <= 0.005, (record["_file"], total, chip)
        assert abs(chip - float(record["synth_area_um2"])) / float(record["synth_area_um2"]) <= 0.0005, (
            record["_file"], chip, record["synth_area_um2"])


def test_every_ppa_p3_file_is_checked_here():
    """tools/provenance.py delegates docs/results/ppa_p3/ to this module. Each file there must be a run record,
    area_hier.json, or the path excerpt of a run record (each has its own test above)."""
    runs = {r["_file"][:-len(".json")] for r in records()}
    for path in sorted((ROOT / "docs/results/ppa_p3").iterdir()):
        name = path.name
        if name.endswith(".json"):
            assert name == "area_hier.json" or name[:-len(".json")] in runs, name
        elif name.endswith(".path.txt"):
            assert name[:-len(".path.txt")] in runs, name
        else:
            raise AssertionError(f"unchecked file docs/results/ppa_p3/{name}")
    assert (ROOT / "docs/results/ppa_p3.md").is_file()
    assert PSTAR_EXCERPT.is_file()


def test_load_records_skips_non_run_json(tmp_path):
    (tmp_path / "area_hier.json").write_text(json.dumps({"commit": "abc", "dirty": False}))
    (tmp_path / "notes.json").write_text(json.dumps({"sta": "segments"}))
    (tmp_path / "mx_dot8_f1_p1050.json").write_text(json.dumps({
        "design": "mx_dot8", "period_ps": 1050}))
    found = load_records(tmp_path)
    assert [r["_file"] for r in found] == ["mx_dot8_f1_p1050.json"]


def test_area_hier_provenance_and_not_a_run_record():
    names = {r["_file"] for r in records()}
    assert "area_hier.json" not in names
    area = json.loads((ROOT / "docs/results/ppa_p3/area_hier.json").read_text())
    assert area["dirty"] is False
    assert area["orfs_image"] == orfs_image()
    diff = subprocess.run(
        ["git", "diff", "--quiet", area["commit"], "HEAD", "--",
         "rtl", "scripts/synth_area.sh", "scripts/env.sh"], cwd=ROOT)
    assert diff.returncode == 0, f"area_hier inputs differ since {area['commit']}"
    script = (ROOT / "scripts/synth_area.sh").read_text()
    status = "status --porcelain -- rtl synth scripts/synth_area.sh scripts/env.sh"
    assert status in script, "synth_area.sh must refuse a dirty copy of itself or scripts/env.sh"


def _sta_log(body):
    log = (
        "STA_WNS_BEGIN\nwns max 0.00\nSTA_WNS_END\n"
        "STA_WORST_BEGIN\nworst slack max 18.62\nSTA_WORST_END\n"
    )
    for tag in "abc":
        log += f"STA_SEGMENT {tag}\n{body}\nSTA_SEGMENT_END {tag}\n"
    return log


_SHORT_PATH = """
finish report_checks -path_delay max
Startpoint: rp$_DFF_
Endpoint: res$_DFF_
   3.01  223.45 ^ rp$_DFF_/CLK (DFFHQNx2_ASAP7_75t_R)
  52.05  275.50 ^ rp$_DFF_/QN (DFFHQNx2_ASAP7_75t_R)
  10.90  286.40 v _221744_/Y (NAND2x1_ASAP7_75t_R)
  37.98  324.38 v _221746_/Y (OA211x2_ASAP7_75t_R)
   0.07  324.45 v res$_DFF_/D (DFFHQNx1_ASAP7_75t_R)
        324.45   data arrival time
   7.45  400.00   clock reconvergence pessimism
  -0.11  399.89   library setup time
        399.89   data required time
        -75.00   slack (VIOLATED)
====
"""


def test_sta_log_parses_segments_and_the_operand_select():
    sta = parse_sta_log(_sta_log(_SHORT_PATH))
    assert sta["wns_ps"] == pytest.approx(0.0)
    assert sta["worst_slack_ps"] == pytest.approx(18.62)
    assert sta["segments"]["a"]["cell_count"] == 2
    assert sta["segments"]["a"]["startpoint"] == "rp$_DFF_"
    assert sta["segments"]["operand_select_ps"] == pytest.approx(0.0)
    record = {"wns_ps": 18.62, "critical_path": {"startpoint": "rp$_DFF_", "endpoint": "res$_DFF_"}}
    attached = attach_sta(record, sta, "273f1972292a80434f0f4c1e4ec3d01683c92f9f")
    assert attached["critical_path"]["sta_script"] == "scripts/sta_paths.sh"
    assert attached["critical_path"]["sta_commit"].startswith("273f197")
    other = {"wns_ps": 18.62, "critical_path": {"startpoint": "nope", "endpoint": "res$_DFF_"}}
    with pytest.raises(SystemExit):
        attach_sta(other, sta, "273f1972292a80434f0f4c1e4ec3d01683c92f9f")


def test_area_paragraph_uses_the_routed_tile_and_not_the_multipliers():
    text = render(records())
    rtl = (ROOT / "rtl/mx_dot8.sv").read_text()
    mb = re.search(r"localparam int MB\s*=\s*E4 \? (\d+) : (\d+)", rtl)
    pw = re.search(r"localparam int PW\s*=\s*E4 \? (\d+) : (\d+)", rtl)
    sw = re.search(r"localparam int SW\s*=\s*E4 \? (\d+) : (\d+)", rtl)
    assert mb and pw and sw
    assert f"MB to {mb.group(1)} for E4M3 and {mb.group(2)} for E5M2" in text
    assert f"PW to {pw.group(1)} and {pw.group(2)}" in text
    assert f"SW to {sw.group(1)} and {sw.group(2)}" in text
    assert "4×4" in text and "3×3" in text
    assert "not in the multipliers" in text
    assert "consistent with" in text
    assert "mantissa multiply" not in text
    by_file = {r["_file"]: r for r in records()}
    t0 = by_file["mx_tile_axi_f0_p1950.json"]
    t1 = by_file["mx_tile_axi_f1_p1950.json"]
    t2 = by_file["mx_tile_axi_f2_p1950.json"]
    assert f"{float(t1['area_per_mac_um2']) / float(t0['area_per_mac_um2']):.2f}× FMT 0" in text
    assert f"{float(t2['area_per_mac_um2']) / float(t0['area_per_mac_um2']):.2f}× FMT 0" in text
    e4 = by_file["mx_dot8_f1_p1050.json"]
    e5 = by_file["mx_dot8_f2_p1050.json"]
    assert str(int(e4["dff_cells"])) in text and str(int(e5["dff_cells"])) in text
    assert str(int(e5["dff_cells"]) - int(e4["dff_cells"])) in text
    bits4, bits5 = 9 * int(sw.group(1)), 9 * int(sw.group(2))
    assert f"{bits4} bits and {bits5} bits, {bits5 - bits4} more" in text
    # The stated DFF area is not required. The cell-count sentence must use the records, not a retuned total.
    assert "The flip-flop growth is a measurement." in text


def test_flow_knob_claims_are_labelled_or_absent():
    text = render(records())
    plan = (ROOT / "docs/plan-phase3.md").read_text()
    task = plan.split("### Task 21", 1)[1].split("### Task 22", 1)[0]
    for bad in ("met the 50 ps bar", "does not open the next 50 ps"):
        assert bad not in text
        assert bad not in task
    assert "was not run" in text
    assert "was not run" in task
    assert "abc_speed.script" in text
    assert "abc_speed.script" in task
    assert "hypothesis" in text


def test_pstar_analysis_states_depth_split_and_headroom():
    text = render(records())
    parts = re.split(r"(?=^### )", text, flags=re.M)
    pstar = next(p for p in parts if p.startswith("### `mx_tile_axi_f0_p1950`"))
    assert "Logic depth:" in pstar
    assert "operand select" in pstar
    assert "fp32_add cone" in pstar
    assert "rtl/fp32_add.sv" in pstar
    assert "(27'd1 << d) - 27'd1" in pstar
    assert "f_first[rp]" in pstar
    assert "Hypothesis:" in pstar
    assert "Measured:" in pstar
    assert "not analysed beyond the cell-class split" not in pstar
    record = next(r for r in records() if r["_file"] == "mx_tile_axi_f0_p1950.json")
    path = record["critical_path"]
    assert path["cone_cells"] > 0
    assert f"{path['cone_cells']} cell output arcs" in pstar
    seg = path["segments"]
    assert seg["a"]["startpoint"] == path["startpoint"]
    assert seg["a"]["endpoint"] == path["endpoint"]
    assert path["sta_script"] == "scripts/sta_paths.sh"
    for part in parts:
        head = part.splitlines()[0] if part.startswith("### `mx_tile") else ""
        if head.startswith("### `mx_tile") and "mx_tile_axi_f0_p1950" not in head:
            assert "not analysed beyond the cell-class split" in part


_SERIAL_PATH = """
finish report_checks -path_delay max
Startpoint: rp$_DFF_
Endpoint: res$_DFF_
   3.01  10.00 ^ rp$_DFF_/CLK (DFFHQNx2_ASAP7_75t_R)
  50.00  60.00 ^ rp$_DFF_/QN (DFFHQNx2_ASAP7_75t_R)
  10.00  70.00 v _a_/Y (OR4x1_ASAP7_75t_R)
  11.00  81.00 v _b_/Y (OR5x1_ASAP7_75t_R)
  12.00  93.00 v _c_/Y (OR4x2_ASAP7_75t_R)
   5.00  98.00 v _buf_/Y (BUFx2_ASAP7_75t_R)
   4.00 102.00 v _d_/Y (OA21x2_ASAP7_75t_R)
   4.00 106.00 v _e_/Y (OA21x2_ASAP7_75t_R)
   6.00 112.00 v _f_/Y (AO21x1_ASAP7_75t_R)
   1.00 113.00 v _g_/Y (AND2x2_ASAP7_75t_R)
   7.00 120.00 v _h_/Y (AND4x1_ASAP7_75t_R)
   8.00 128.00 v _i_/Y (AND5x1_ASAP7_75t_R)
   9.00 137.00 v _j_/Y (AND3x1_ASAP7_75t_R)
   0.07 137.07 v res$_DFF_/D (DFFHQNx1_ASAP7_75t_R)
        137.07   data arrival time
        200.00   data required time
        62.93   slack (MET)
====
"""


def test_serial_runs_need_three_cone_cells_of_one_class():
    """Two cells of a class are not a run. A buffer splits runs. The endpoint D is not a cone cell."""
    runs = serial_runs_from_report(_SERIAL_PATH)
    assert [r["class"] for r in runs["runs"]] == ["wide_or_and", "carry_ripple", "wide_or_and"]
    wide, carry, ands = runs["runs"]
    assert wide["first"] == "_a_" and wide["last"] == "_c_"
    assert wide["length"] == 3
    assert wide["cell_types"] == [
        "OR4x1_ASAP7_75t_R", "OR5x1_ASAP7_75t_R", "OR4x2_ASAP7_75t_R"]
    assert wide["delay_ps"] == pytest.approx(33.0)
    assert carry["first"] == "_d_" and carry["last"] == "_f_" and carry["length"] == 3
    assert carry["delay_ps"] == pytest.approx(14.0)
    assert ands["length"] == 3 and ands["delay_ps"] == pytest.approx(24.0)
    assert runs["total_delay_ps"] == pytest.approx(71.0)


def test_attach_serial_runs_keeps_every_other_path_field():
    parsed = parse_setup_path(_SERIAL_PATH)
    record = {"critical_path": dict(parsed), "extra": 1}
    record["critical_path"]["segments"] = {"a": {"startpoint": parsed["startpoint"]}}
    record["critical_path"]["cone_cells"] = parsed["cone_cells"]
    before = json.loads(json.dumps(record))
    attach_serial_runs(record, _SERIAL_PATH)
    after = record["critical_path"]
    for key, value in before["critical_path"].items():
        assert after[key] == value
    assert record["extra"] == 1
    assert after["serial_runs"]["total_delay_ps"] == pytest.approx(71.0)
    assert "serial_runs" not in before["critical_path"]


PSTAR = "mx_tile_axi_f0_p1950"
PSTAR_EXCERPT = ROOT / "docs/results/ppa_p3" / f"{PSTAR}.path.txt"
PSTAR_BUILD_REPORT = ROOT / "build/synth" / PSTAR / "work/reports/asap7/mx_tile_axi_f0/base/6_finish.rpt"


def _pstar_record():
    return next(r for r in records() if r["_file"] == f"{PSTAR}.json")


def test_pstar_path_excerpt_is_the_record_path():
    """The committed excerpt is the P* finish report's first setup path, and the record's path is its parse.

    build/ is not in a clean clone, so the excerpt is the evidence there. Where the run directory still
    exists, the excerpt must be exactly what tools/ppa_report.py --excerpt cuts from its 6_finish.rpt.
    """
    text = PSTAR_EXCERPT.read_text()
    assert text.startswith("finish report_checks -path_delay max\n")
    record = _pstar_record()
    path = record["critical_path"]
    fresh = parse_setup_path(text)
    for key, value in fresh.items():
        assert path[key] == value, key
    assert path["slack_ps"] == pytest.approx(float(record["wns_ps"]), abs=0.005)
    assert path["cone_cells"] == 88
    assert path["mean_cell_ps"] == pytest.approx(21.23)
    assert path["segments"]["a"]["startpoint"] == path["startpoint"]
    assert path["segments"]["a"]["endpoint"] == path["endpoint"]
    assert path["segments"]["operand_select_ps"] == pytest.approx(59.77)
    runs = path["serial_runs"]
    assert runs == serial_runs_from_report(text)
    assert runs["total_delay_ps"] == pytest.approx(sum(item["delay_ps"] for item in runs["runs"]))
    assert runs["total_delay_ps"] > 0
    if PSTAR_BUILD_REPORT.is_file():
        assert setup_excerpt(PSTAR_BUILD_REPORT.read_text(errors="replace")) == text


def test_setup_excerpt_is_the_first_setup_path_verbatim():
    text = "header\n" + _SERIAL_PATH.lstrip("\n") + "\nfinish report_checks -path_delay max reg to reg\nmore\n"
    cut = setup_excerpt(text)
    assert cut.startswith("finish report_checks -path_delay max\n")
    assert cut.rstrip("\n").endswith("62.93   slack (MET)")
    assert "reg to reg" not in cut
    assert parse_setup_path(cut) == parse_setup_path(text)


def test_prefix_estimate_rule():
    """An n-cell ripple is a prefix over n+1 signals: ceil(log2(n+1)) levels in parallel-prefix form."""
    assert [prefix_levels(n) for n in (3, 6, 11)] == [2, 3, 4]
    runs = {"runs": [
        {"class": "carry_ripple", "length": 11, "delay_ps": 220.0},
        {"class": "carry_ripple", "length": 3, "delay_ps": 60.0},
        {"class": "wide_or_and", "length": 3, "delay_ps": 90.0},
    ], "total_delay_ps": 370.0}
    est = headroom_estimate(runs)
    assert est["prefix_ps"] == pytest.approx(220.0 * (1 - 4 / 11) + 60.0 * (1 - 2 / 3), abs=0.01)
    assert est["reorder_ps"] == pytest.approx(90.0)
    assert est["total_ps"] == pytest.approx(est["prefix_ps"] + est["reorder_ps"], abs=0.01)


def test_pstar_headroom_answers_twenty_percent_from_the_serial_runs():
    """One explicit answer on a 20% cut of P*, backed by every stored serial run and the estimate from them."""
    text = render(records())
    parts = re.split(r"(?=^### )", text, flags=re.M)
    pstar = next(p for p in parts if p.startswith(f"### `{PSTAR}`"))
    hyp = pstar.split("Hypothesis:", 1)[1]
    has_not = "is not expected to cut" in hyp
    has_yes = "is expected to cut" in hyp.replace("is not expected to cut", "")
    assert has_not != has_yes
    record = _pstar_record()
    period = float(record["period_ps"])
    runs = record["critical_path"]["serial_runs"]
    for run in runs["runs"]:
        row = (f"| {run['class']} | `{run['first']}` | `{run['last']}` | {run['length']} | "
               f"{run['delay_ps']:.2f} |")
        assert row in pstar, row
    assert f"{runs['total_delay_ps']:.2f} ps" in pstar
    est = headroom_estimate(runs)
    for value in (est["prefix_ps"], est["reorder_ps"], est["total_ps"]):
        assert f"{value:.2f} ps" in hyp
    assert f"{0.2 * period:.0f} ps" in hyp
    remainder = 0.2 * period - est["total_ps"]
    assert f"{remainder:.2f} ps" in hyp
    assert "not implemented" in pstar.lower()


def test_dff_cells_come_from_the_stat_and_register_bits_from_the_rtl():
    """dff_cells is counted from synth_stat.txt by the tool. RTL widths are not run data."""
    text = """
    21107 2.29E+03    21107 2.29E+03 cells
      970  282.854      970  282.854   DFFHQNx1_ASAP7_75t_R
        6    2.748        6    2.748   DFFHQNx2_ASAP7_75t_R
     1034   211.06     1034   211.06   FAx1_ASAP7_75t_R
   Chip area for module '\\mx_dot8': 496.662
"""
    assert dff_cells_from_stat(text) == 976
    for record in records():
        assert "sw_scaled_register_bits" not in record, record["_file"]
    rtl = (ROOT / "rtl/mx_dot8.sv").read_text()
    sw = re.search(r"localparam int SW\s*=\s*E4 \? (\d+) : (\d+)", rtl)
    assert register_bits_from_rtl(rtl) == (9 * int(sw.group(1)), 9 * int(sw.group(2)))


def test_attach_dff_needs_the_recorded_cell_mix():
    stat = """
     970  282.854      970  282.854   DFFHQNx1_ASAP7_75t_R
    1034   211.06     1034   211.06   FAx1_ASAP7_75t_R
   Chip area for module '\\mx_dot8': 493.914
"""
    record = {"synth_cellmix_um2": parse_cellmix(stat), "sw_scaled_register_bits": 1}
    attach_dff(record, stat)
    assert record["dff_cells"] == 970
    assert "sw_scaled_register_bits" not in record
    other = {"synth_cellmix_um2": {"FAx": 1.0, "chip": 1.0}}
    with pytest.raises(SystemExit):
        attach_dff(other, stat)


@pytest.mark.parametrize("change", ["script", "env", "untracked-rtl", "synth"])
def test_synth_area_refuses_a_dirty_or_untracked_input(tmp_path, change):
    """Run the working tree's synth_area.sh in a scratch repository with one input changed: it must refuse."""
    repo = tmp_path / "repo"
    for rel in ("scripts/synth_area.sh", "scripts/env.sh", "rtl/fp32_add.sv", "synth/config_p3.mk"):
        dest = repo / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((ROOT / rel).read_bytes())
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    subprocess.run(git + ["init", "-q"], cwd=repo, check=True)
    subprocess.run(git + ["add", "-A"], cwd=repo, check=True)
    subprocess.run(git + ["commit", "-q", "-m", "base"], cwd=repo, check=True)
    if change == "script":
        with open(repo / "scripts/synth_area.sh", "a") as fh:
            fh.write("# local edit\n")
    elif change == "env":
        with open(repo / "scripts/env.sh", "a") as fh:
            fh.write("# local edit\n")
    elif change == "untracked-rtl":
        (repo / "rtl/extra.sv").write_text("module extra; endmodule\n")
    else:
        with open(repo / "synth/config_p3.mk", "a") as fh:
            fh.write("# local edit\n")
    run = subprocess.run(["bash", "scripts/synth_area.sh"], cwd=repo, capture_output=True, text=True,
                         timeout=60)
    assert run.returncode == 2, run.stdout + run.stderr
    assert "refusing" in run.stderr
    assert not (repo / "docs").exists()
    assert not (repo / "build").exists()
