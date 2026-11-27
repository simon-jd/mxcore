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
    compare,
    is_result,
    k_steps_per_cycle,
    load_records,
    orfs_image,
    parse_cellmix,
    parse_setup_path,
    render,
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


def test_pre_wp05_tile_is_an_experiment():
    exp = [r for r in records() if r.get("experiment") and r["experiment"].get("name") == "pre-WP05"]
    assert len(exp) == 1
    record = exp[0]
    assert record["design"] == "mx_tile_axi" and int(record["param"]) == 0
    assert float(record["period_ps"]) == 1100
    assert float(record["wns_ps"]) < 0
    diff = subprocess.run(
        ["git", "diff", "--quiet", record["commit"], "HEAD", "--", "rtl/mx_tile.sv"], cwd=ROOT)
    assert diff.returncode != 0, "the pre-WP05 RTL must differ from HEAD, or it is not that experiment"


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


def test_stored_input_port_path_matches_the_parser():
    """The FMT1 1000 ps worst path starts at an input, not the skid buffer."""
    record = next(r for r in records() if r["_file"] == "mx_dot8_f1_p1000.json")
    path = record["critical_path"]
    assert path["startpoint"] == "b_elems[3]"
    assert path["combinational_ps"] == pytest.approx(1077.89 - 200.00)
    assert path["fa_ha_ps"] > 0
    assert path["buffer_ps"] > 0
    assert "skid" not in path["bounds"]


def test_alignment_sentence_names_every_prefix_it_sums():
    text = render(records())
    match = re.search(r"and ([A-Z0-9/]+) together by ([\d.]+) µm²", text)
    assert match, text
    named = match.group(1).split("/")
    stated = float(match.group(2))
    by_file = {r["_file"]: r for r in records()}
    e4 = by_file["mx_dot8_f1_p1050.json"]["synth_cellmix_um2"]
    e5 = by_file["mx_dot8_f2_p1050.json"]["synth_cellmix_um2"]
    total = sum(e5.get(k, 0.0) - e4.get(k, 0.0) for k in named)
    assert stated == pytest.approx(total, abs=0.05)
    for key in named:
        assert key in text
