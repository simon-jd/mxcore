#!/usr/bin/env python3
"""Render the phase-3 PPA report, compare a fresh run with a record, and build a record from an ORFS work dir.

usage:
  tools/ppa_report.py
      Write docs/results/ppa_p3.md from the JSON records in docs/results/ppa_p3/.
  tools/ppa_report.py --compare FRESH.json RECORD.json
      Check a metrics.json just produced by scripts/synth.sh against a record.
      design, param, period and latency must be equal; synth area and cells equal;
      final area within 0.5%; WNS within 5 ps; power within 2%. Exit 0 on a match.
  tools/ppa_report.py --record OUTDIR --out RECORD.json --commit SHA [--reused]
      [--basis TEXT] [--experiment NAME --note TEXT]
      Build one record from OUTDIR/metrics.json, flow.log and the finish report.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model.timing import timing  # noqa: E402

RECORDS = ROOT / "docs/results/ppa_p3"
REPORT = ROOT / "docs/results/ppa_p3.md"
AREA_HIER = RECORDS / "area_hier.json"

# Synthesis inputs per design. A record's commit must still match HEAD on these paths,
# except a labelled experiment (the pre-WP05 tile run, whose RTL has since changed).
INPUTS = {
    "mx_dot": ["rtl/mx_dot.sv", "synth/config.mk", "synth/constraint.sdc"],
    "mx_dot8": ["rtl/mx_dot8.sv", "synth/config_p3.mk", "synth/constraint_p3.sdc"],
    "mx_tile_axi": [
        "rtl/mx_dot.sv", "rtl/mx_dot8.sv", "rtl/fp32_add.sv", "rtl/mx_pe.sv",
        "rtl/mx_tile.sv", "rtl/mx_csr.sv", "rtl/mx_tile_axi.sv",
        "synth/config_p3.mk", "synth/constraint_p3.sdc",
    ],
}


def orfs_image():
    m = re.search(r'^ORFS_IMAGE="([^"]+)"', (ROOT / "scripts/env.sh").read_text(), re.M)
    if not m:
        raise SystemExit("ORFS_IMAGE missing from scripts/env.sh")
    return m.group(1)


def k_steps_per_cycle(design, blocks_per_cycle):
    """One k-step per cycle per PE (contracts/mx_tile.md section 5). The tile issues 16 block dots per k-step."""
    if design in ("mx_tile", "mx_tile_axi"):
        return blocks_per_cycle / 16.0
    return blocks_per_cycle


def load_records(directory=RECORDS):
    records = []
    if not directory.is_dir():
        return records
    for path in sorted(directory.glob("*.json")):
        data = json.loads(path.read_text())
        if isinstance(data, dict) and "design" in data and "period_ps" in data:
            data["_file"] = path.name
            records.append(data)
    return records


def is_result(record):
    return not record.get("experiment")


def met(record):
    return float(record["wns_ps"]) >= 0.0


# --------------------------------------------------------------------------------------------- records from a run


def _finish_report(outdir: Path) -> Path:
    found = sorted((outdir / "work/reports").rglob("6_finish.rpt"))
    if not found:
        raise SystemExit(f"no 6_finish.rpt under {outdir}")
    return found[0]


def _cell_output_arc(line, pin, endpoint):
    """True for a mapped cell's output pin on the combinational cone.

    A full OpenROAD path line has fanout, cap, slew, delay and time (five numbers)
    on an output arc, and slew, delay and time (three) on an input pin. The short
    report has delay and time only, and every such line between the launch Q and
    the endpoint D is one output arc. The endpoint D pin is the capture pin.
    """
    if "/" not in pin or pin.endswith("/CLK"):
        return False
    if pin.startswith(endpoint) and pin.endswith("/D"):
        return False
    prefix = line[:line.rfind(pin)]
    nnums = len(re.findall(r"-?\d+(?:\.\d+)?", prefix))
    return nnums >= 5 or nnums == 2


def parse_setup_path(text: str) -> dict:
    """Worst setup path (the first report_checks -path_delay max) and its delay split."""
    parts = text.split("finish report_checks -path_delay max")
    if len(parts) < 2:
        raise ValueError("finish report has no setup path")
    body = parts[1]
    end = body.find("\n====")
    section = body[:end if end > 0 else None]
    start = re.search(r"Startpoint: (\S+)", section)
    endp = re.search(r"Endpoint: (\S+)", section)
    slack = re.search(r"(-?[\d.]+)\s+slack \((MET|VIOLATED)\)", section)
    arrival = re.search(r"([\d.]+)\s+data arrival time", section)
    required = re.search(r"([\d.]+)\s+data required time", section)
    if not (start and endp and slack and arrival and required):
        raise ValueError("setup path is missing startpoint, endpoint or slack")

    def incr(label):
        m = re.search(rf"(-?[\d.]+)\s+-?[\d.]+\s+{label}", section)
        return float(m.group(1)) if m else None

    launch = q_time = cone_start = None
    cells = []
    cone_cells = 0
    in_cone = False
    for ln in section.splitlines():
        if "data arrival time" in ln:
            break
        # An input-port path has no launch flop. The constraint's external
        # delay is not cell delay; the mapped cone starts after that line.
        if "input external delay" in ln:
            tm = re.search(r"(-?[\d.]+)\s+(-?[\d.]+)\s+[\^v]", ln)
            if tm:
                cone_start = float(tm.group(2))
            in_cone = True
            continue
        dm = re.search(r"(-?[\d.]+)\s+(-?[\d.]+)\s+[\^v]\s+(\S+)", ln)
        if not dm:
            continue
        delay, time, pin = float(dm.group(1)), float(dm.group(2)), dm.group(3)
        if pin.startswith(start.group(1)) and pin.endswith("/CLK"):
            launch = time
        if pin.startswith(start.group(1)) and pin.endswith(("/Q", "/QN")):
            q_time = time
            cone_start = time
            in_cone = True
            continue
        if not in_cone or pin == start.group(1):
            continue
        tm = re.search(r"\(([A-Za-z0-9_]+)\)", ln)
        cells.append((delay, tm.group(1) if tm else "?"))
        if _cell_output_arc(ln, pin, endp.group(1)):
            cone_cells += 1

    def family(typ):
        if typ.startswith(("FA", "HA")):
            return "fa_ha"
        if typ.startswith(("BUF", "INV")):
            return "buffer"
        return "other"

    split = {"fa_ha": 0.0, "buffer": 0.0, "other": 0.0}
    hist = {}
    for delay, typ in cells:
        split[family(typ)] += delay
        prefix = re.match(r"[A-Za-z]+", typ)
        key = prefix.group(0) if prefix else typ
        hist[key] = hist.get(key, 0.0) + delay
    arrival_ps = float(arrival.group(1))
    comb = None if cone_start is None else arrival_ps - cone_start
    comb_r = None if comb is None else round(comb, 2)
    mean = None if not cone_cells or comb_r is None else round(comb_r / cone_cells, 2)
    startpoint, endpoint = start.group(1), endp.group(1)
    same_pe = ".u_pe." in startpoint and ".u_pe." in endpoint and (
        startpoint.split(".u_pe.")[0] == endpoint.split(".u_pe.")[0])
    acc = bool(same_pe and re.search(r"\.(res|acc)\[", endpoint))
    return {
        "startpoint": startpoint,
        "endpoint": endpoint,
        "slack_ps": float(slack.group(1)),
        "met": slack.group(2) == "MET",
        "data_arrival_ps": arrival_ps,
        "data_required_ps": float(required.group(1)),
        "launch_clk_ps": launch,
        "clk_to_q_ps": None if launch is None or q_time is None else round(q_time - launch, 2),
        "combinational_ps": comb_r,
        "cone_cells": cone_cells,
        "mean_cell_ps": mean,
        "setup_ps": incr("library setup time"),
        "crpr_ps": incr("clock reconvergence pessimism"),
        "fa_ha_ps": round(split["fa_ha"], 2),
        "buffer_ps": round(split["buffer"], 2),
        "other_logic_ps": round(split["other"], 2),
        "cell_delay_ps": {k: round(v, 2) for k, v in sorted(hist.items(), key=lambda kv: -kv[1])[:8]},
        "accumulator_loop": acc,
        "bounds": _bounds(startpoint, endpoint, acc),
    }


def _bounds(start, end, acc):
    if acc:
        return ("per-PE single-cycle fp32_add. The tag-FIFO read pointer selects the accumulator "
                "operand (first k-step adds zero) and whether the sum is written to acc or res, "
                "and the path ends in that register. The combinational cone is fp32_add.")
    if "s0_" in end and "skid" in start:
        return ("mx_dot8 stage 0: decode, the 32 products and the first two adder-tree levels, "
                "from the skid-buffer valid to a partial-sum bit.")
    if "s0_" in end and "$" not in start:
        return ("mx_dot8 stage 0: decode, the 32 products and the first two adder-tree levels, "
                "from an input port to a partial-sum bit.")
    if "s0_" in end:
        return ("mx_dot8 stage 0: decode, the 32 products and the first two adder-tree levels, "
                "from the launching register to a partial-sum bit.")
    if end.startswith("out_fp32") or "s1_" in start:
        return "mx_dot8 stage 2: normalise and round, from the stage-1 sign/magnitude register to out_fp32."
    return "see the startpoint and endpoint; the path is not the tile accumulator loop."


def parse_cellmix(text: str) -> dict:
    """Prefix areas (µm²) from a Yosys `stat` report, plus the chip area.

    Large areas are printed as 1.12E+03. The summary row named ``cells`` is not a gate.
    """
    area = r"\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
    mix = {}
    for m in re.finditer(rf"^\s+\d+\s+({area})\s+\d+\s+{area}\s+(\S+)\s*$", text, re.M):
        name = m.group(2)
        if "_" not in name:
            continue
        prefix = re.match(r"[A-Za-z]+", name)
        key = prefix.group(0) if prefix else name
        mix[key] = mix.get(key, 0.0) + float(m.group(1))
    chip = re.search(r"Chip area for module '\\?\w+': ([\d.]+)", text)
    out = {k: round(v, 3) for k, v in sorted(mix.items())}
    if chip:
        out["chip"] = round(float(chip.group(1)), 3)
    return out


def _flow_facts(outdir: Path) -> dict:
    log = (outdir / "flow.log").read_text(errors="replace") if (outdir / "flow.log").exists() else ""
    elapsed = re.findall(r"^Total\s+(\d+)\s+", log, re.M)
    rtlil = re.findall(r"1_1_yosys_canonicalize \.rtlil\s+\d+\s+\d+\s+[\d.]+\s+\d+\s+([0-9a-f]{10})", log)
    drc = re.findall(r"Number of violations = (\d+)", log)
    yosys = re.search(r"^Yosys .*$", log, re.M)
    return {
        "elapsed_s": int(elapsed[-1]) if elapsed else None,
        "rtlil_sha1": rtlil[-1] if rtlil else None,
        "drc_violations": int(drc[-1]) if drc else None,
        "flow_yosys": yosys.group(0) if yosys else None,
    }


def build_record(outdir: Path, commit, reused, basis, experiment, note) -> dict:
    metrics = json.loads((outdir / "metrics.json").read_text())
    design, param = metrics["design"], int(metrics["param"])
    table = timing(design, param)
    if int(metrics["latency_cycles"]) != table["latency"]:
        raise SystemExit(f"latency {metrics['latency_cycles']} != contract {table['latency']} for {design} {param}")
    if float(metrics["blocks_per_cycle"]) != table["blocks_per_cycle"]:
        raise SystemExit(f"blocks_per_cycle disagrees with the contract for {design} {param}")
    path = parse_setup_path(_finish_report(outdir).read_text(errors="replace"))
    stats = sorted((outdir / "work/reports").rglob("synth_stat.txt"))
    record = dict(metrics)
    record.update(_flow_facts(outdir))
    record.update({
        "commit": commit,
        "dirty": False,
        "orfs_image": record.get("orfs_image") or orfs_image(),
        "reused": bool(reused),
        "reuse_basis": basis,
        "k_steps_per_cycle": k_steps_per_cycle(design, float(metrics["blocks_per_cycle"])),
        "met": float(metrics["wns_ps"]) >= 0.0,
        "critical_path": path,
        "experiment": None if not experiment else {"name": experiment, "adopted": False, "note": note or ""},
    })
    if stats:
        record["synth_cellmix_um2"] = parse_cellmix(stats[0].read_text(errors="replace"))
    record.pop("_file", None)
    return record


# ------------------------------------------------------------------------------------------------------- compare


def _num(record, key):
    value = record[key]
    if value is None:
        raise KeyError(key)
    return float(value)


def compare(fresh: dict, record: dict) -> list:
    """Empty list when the fresh metrics.json matches the record within the WP's tolerances."""
    errors = []

    def eq(key, cast=None):
        a, b = fresh.get(key), record.get(key)
        if cast:
            a, b = cast(a), cast(b)
        if a != b:
            errors.append(f"{key}: fresh={a} record={b}")

    eq("design", str)
    eq("param", int)
    eq("period_ps", float)
    eq("latency_cycles", int)
    eq("synth_area_um2", float)
    eq("cells", int)
    area_f, area_r = _num(fresh, "final_area_um2"), _num(record, "final_area_um2")
    if area_r == 0 or abs(area_f - area_r) / abs(area_r) > 0.005:
        errors.append(f"final_area_um2: fresh={area_f} record={area_r} "
                      f"({abs(area_f - area_r) / abs(area_r) * 100:.3f}%, limit 0.5%)")
    wns_f, wns_r = _num(fresh, "wns_ps"), _num(record, "wns_ps")
    if abs(wns_f - wns_r) > 5.0:
        errors.append(f"wns_ps: fresh={wns_f} record={wns_r} (delta {wns_f - wns_r:.3f} ps, limit 5)")
    pow_f, pow_r = _num(fresh, "power_w"), _num(record, "power_w")
    if pow_r == 0 or abs(pow_f - pow_r) / abs(pow_r) > 0.02:
        errors.append(f"power_w: fresh={pow_f} record={pow_r} "
                      f"({abs(pow_f - pow_r) / abs(pow_r) * 100:.3f}%, limit 2%)")
    return errors


def compare_report(fresh: dict, record: dict) -> str:
    errors = compare(fresh, record)
    area_f, area_r = _num(fresh, "final_area_um2"), _num(record, "final_area_um2")
    wns_f, wns_r = _num(fresh, "wns_ps"), _num(record, "wns_ps")
    pow_f, pow_r = _num(fresh, "power_w"), _num(record, "power_w")
    lines = [
        "compare " + ("ok" if not errors else "FAIL"),
        f"design={fresh.get('design')} param={fresh.get('param')} period_ps={fresh.get('period_ps')} "
        f"latency_cycles={fresh.get('latency_cycles')}",
        f"synth_area_um2={fresh.get('synth_area_um2')} cells={fresh.get('cells')}",
        f"final_area_um2 fresh={area_f} record={area_r} delta={abs(area_f - area_r) / abs(area_r) * 100:.4f}%",
        f"wns_ps fresh={wns_f} record={wns_r} delta={wns_f - wns_r:.4f} ps",
        f"power_w fresh={pow_f} record={pow_r} delta={abs(pow_f - pow_r) / abs(pow_r) * 100:.4f}%",
    ]
    lines.extend(errors)
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------------------- render


def _fmt(value, spec):
    if value is None:
        return ""
    return format(value, spec)


def _run_name(record):
    return Path(record.get("_file", "run.json")).stem


def _by_design(records):
    groups = {}
    for record in records:
        groups.setdefault((record["design"], int(record["param"])), []).append(record)
    return groups


def fastest_met(records):
    """{(design, param): period} for result records. A group with no met period is absent."""
    found = {}
    for key, group in _by_design([r for r in records if is_result(r)]).items():
        mets = [r for r in group if met(r)]
        if mets:
            found[key] = min(float(r["period_ps"]) for r in mets)
    return found


def _row_run(record):
    return " | ".join([
        _run_name(record),
        _fmt(record["period_ps"], ".0f"),
        "yes" if met(record) else "no",
        _fmt(record.get("synth_area_um2"), ".2f"),
        _fmt(record.get("final_area_um2"), ".2f"),
        _fmt(record.get("core_area_um2"), ".2f"),
        _fmt(record.get("wns_ps"), ".2f"),
        _fmt(record.get("tns_ps"), ".2f"),
        _fmt(float(record["power_w"]) * 1e3, ".3f") if record.get("power_w") is not None else "",
        str(int(record["cells"])),
        str(int(record["latency_cycles"])),
        _fmt(record.get("k_steps_per_cycle"), ".0f"),
        _fmt(record.get("blocks_per_s_per_um2"), ".3e"),
        _fmt(record.get("area_per_mac_um2"), ".3f"),
    ])


def _path_block(record):
    path = record["critical_path"]
    hist = ", ".join(f"{k} {v:.0f}" for k, v in path.get("cell_delay_ps", {}).items())
    loop = "yes" if path.get("accumulator_loop") else "no"
    return "\n".join([
        f"### `{_run_name(record)}`  period {record['period_ps']:.0f} ps, "
        f"WNS {path['slack_ps']:.2f} ps ({'meets' if path['met'] else 'violates'})",
        "",
        f"- Startpoint: `{path['startpoint']}`",
        f"- Endpoint: `{path['endpoint']}`",
        f"- Data arrival {path['data_arrival_ps']:.2f} ps, required {path['data_required_ps']:.2f} ps.",
        "- Delay split: "
        f"launch clock {path['launch_clk_ps']:.2f} ps, "
        f"clock-to-Q {path['clk_to_q_ps']:.2f} ps, "
        f"combinational {path['combinational_ps']:.2f} ps "
        f"(full/half adders {path['fa_ha_ps']:.2f}, buffers and inverters {path['buffer_ps']:.2f}, "
        f"other mapped logic {path['other_logic_ps']:.2f}), "
        f"library setup {path['setup_ps']:.2f} ps, "
        f"clock reconvergence pessimism {path['crpr_ps']:.2f} ps.",
        f"- Cell delay on the combinational cone (ps), largest first: {hist}.",
        f"- Accumulator loop: {loop}. {path['bounds']}",
        "",
    ])


def _cellmix_delta(a, b):
    """b minus a, for prefixes other than the chip total."""
    keys = sorted((set(a) | set(b)) - {"chip"})
    return {k: round(b.get(k, 0.0) - a.get(k, 0.0), 3) for k in keys}


def _paragraphs(records, area):
    results = [r for r in records if is_result(r)]
    stars = fastest_met(records)

    def at(design, param, period):
        for record in results:
            if record["design"] == design and int(record["param"]) == param and float(record["period_ps"]) == period:
                return record
        return None

    e4 = at("mx_dot8", 1, stars.get(("mx_dot8", 1), -1))
    e5 = at("mx_dot8", 2, stars.get(("mx_dot8", 2), -1))
    tile0 = at("mx_tile_axi", 0, stars.get(("mx_tile_axi", 0), -1))
    lines = ["## What MXFP8 costs over MXFP4, and where the area goes", ""]
    if e4 and e5:
        ratio = float(e5["area_per_mac_um2"]) / float(e4["area_per_mac_um2"])
        lines.append(
            f"At the fastest period each format meets "
            f"({e4['period_ps']:.0f} ps for E4M3, {e5['period_ps']:.0f} ps for E5M2), "
            f"the routed cell area per MAC is {e4['area_per_mac_um2']:.3f} µm² for E4M3 and "
            f"{e5['area_per_mac_um2']:.3f} µm² for E5M2, {ratio:.2f}×. "
            f"Post-synthesis area, which does not include the clock tree, is "
            f"{e4['synth_area_um2']:.2f} µm² and {e5['synth_area_um2']:.2f} µm² "
            f"({e5['synth_area_um2'] - e4['synth_area_um2']:.2f} µm² more for E5M2). "
            "Both numbers are one block dot product, 32 MACs, one result per cycle."
        )
        lines.append("")
        if e4.get("synth_cellmix_um2") and e5.get("synth_cellmix_um2"):
            delta = _cellmix_delta(e4["synth_cellmix_um2"], e5["synth_cellmix_um2"])
            fa = delta.get("FAx", 0.0) + delta.get("HAxp", 0.0)
            total = e5["synth_area_um2"] - e4["synth_area_um2"]
            growing = sorted(((k, v) for k, v in delta.items() if v > 1.0), key=lambda kv: -kv[1])
            top = ", ".join(f"{k} {v:.1f} µm²" for k, v in growing[:6])
            multiply = delta.get("XNOR", 0.0) + delta.get("XOR", 0.0)
            flops = delta.get("DFFHQNx", 0.0)
            align_keys = ("AND", "AO", "AOI", "NAND", "NOR", "OA", "OAI", "OR")
            align = sum(delta.get(k, 0.0) for k in align_keys)
            align_name = "/".join(align_keys)
            lines.append(
                "The synthesis cell mix of those two runs (Yosys `stat` in `synth_stat.txt`, "
                f"chip area {e4['synth_cellmix_um2'].get('chip')} and {e5['synth_cellmix_um2'].get('chip')} µm², "
                "equal to the recorded synthesis area) is where the extra E5M2 area goes. "
                f"Prefixes that grow by more than 1 µm²: {top}. "
                f"XNOR and XOR grow by {multiply:.1f} µm², full-adder and half-adder cells by {fa:.1f} µm² "
                f"({fa / total * 100:.0f}% of the {total:.1f} µm² difference), DFFHQNx by {flops:.1f} µm², "
                f"and {align_name} together by {align:.1f} µm². "
                "E5M2 forms a 3×3-bit mantissa product shifted into a 70-bit sum; E4M3 forms a 4×4-bit "
                "product into a 42-bit sum (`rtl/mx_dot8.sv`). The XNOR/XOR growth is the mantissa multiply, "
                "FAx/HAxp is the carry tree, the extra flip-flops hold the wider stage-0 partial sums, and "
                f"the {align_name} growth is the alignment into that wider tree. "
                "The multiply cells and the alignment cells each grow by more than the carry cells."
            )
            lines.append("")
        else:
            lines.append("Where that extra area sits inside the tree is a hypothesis until a cell mix is recorded.")
            lines.append("")
    else:
        lines.append("The E4M3 and E5M2 fastest-met runs are not both recorded yet.")
        lines.append("")
    lines.extend(_format_vs_fp4(area, e4, e5))
    lines.extend(_axi_and_array(records, area, tile0, e4, e5))
    return lines


def _collapsed(info):
    """Mean area per RTL module. slang --keep-hierarchy names a copy Name$instance_path."""
    groups = {}
    for name, area in (info or {}).get("modules", {}).items():
        groups.setdefault(name.split("$", 1)[0], []).append(float(area))
    return {base: (sum(values) / len(values), len(values)) for base, values in groups.items()}


def _mod(area, design, module):
    info = (area or {}).get("modules", {}).get(design) or {}
    hit = _collapsed(info).get(module)
    return None if hit is None else hit[0]


def _format_vs_fp4(area, e4_rec=None, e5_rec=None):
    """MXFP4 vs MXFP8 from the hierarchical synthesis, or an explicit hypothesis."""
    if not area or not area.get("modules"):
        return [
            "A like-for-like MXFP4 dot (`mx_dot` ARCH=1) was not re-synthesised for this report. "
            "The comparison above is E5M2 against E4M3. What MXFP8 costs over MXFP4 in the array is the "
            "tile section: FMT 0 instantiates `mx_dot`, FMT 1 and 2 instantiate `mx_dot8`, and the "
            "accumulator and the AXI wrapper are in all three.",
            "",
        ]
    lines = [
        "Hierarchical synthesis area (no flatten, no place-and-route) from `scripts/synth_area.sh` "
        f"at commit `{area['commit'][:12]}`. Each number is that module's area including its "
        "submodules. It is not the flattened synthesis area in the table above, and it is not a "
        "routed area.",
        "",
    ]
    dot = _mod(area, "mx_dot_arch1", "mx_dot")
    e4 = _mod(area, "mx_dot8_f1", "mx_dot8")
    e5 = _mod(area, "mx_dot8_f2", "mx_dot8")
    if dot and e4 and e5:
        lines.append(
            f"One `mx_dot` ARCH 1 (MXFP4, one block per cycle) is {dot:.1f} µm². "
            f"One E4M3 `mx_dot8` is {e4:.1f} µm², {e4 / dot:.2f}× the MXFP4 dot. "
            f"One E5M2 `mx_dot8` is {e5:.1f} µm², {e5 / dot:.2f}× the MXFP4 dot and "
            f"{e5 / e4:.2f}× the E4M3 dot."
        )
        if e4_rec and e5_rec:
            flat4 = float(e4_rec["synth_area_um2"])
            flat5 = float(e5_rec["synth_area_um2"])
            lines.append("")
            lines.append(
                f"The same script's `mx_dot8` areas are above the flattened ORFS synthesis "
                f"in the table ({flat4:.2f} µm² E4M3, {flat5:.2f} µm² E5M2), because this "
                f"script does not flatten and does not run every ORFS synthesis pass. "
                f"The E5M2/E4M3 ratio is {e5 / e4:.2f}× here and {flat5 / flat4:.2f}× there."
            )
        lines.append("")
    for name, info in area["modules"].items():
        parts = []
        for base, (value, copies) in _collapsed(info).items():
            if copies == 1:
                parts.append(f"`{base}` {value:.1f} µm²")
            else:
                parts.append(f"`{base}` {value:.1f} µm² each ({copies} copies)")
        lines.append(f"- `{name}`: " + ", ".join(parts) + ".")
    lines.append("")
    return lines


def _axi_and_array(records, area, tile0, e4, e5):
    lines = ["## What the AXI wrapper costs", ""]
    mods = (area or {}).get("modules", {})
    tile = _collapsed(mods.get("mx_tile_axi_f0"))
    if tile and "mx_tile" in tile and "mx_tile_axi" in tile:
        top, _ = tile["mx_tile_axi"]
        core, _ = tile["mx_tile"]
        csr = tile.get("mx_csr", (0.0, 0))[0]
        wrap = top - core
        lines.append(
            f"On the hierarchical synthesis of `mx_tile_axi` FMT 0, the top is {top:.1f} µm² and "
            f"`mx_tile` inside it is {core:.1f} µm². The wrapper around the tile, including `mx_csr` "
            f"({csr:.1f} µm²) and the stream join and C serializer that live in `mx_tile_axi` itself, "
            f"is {wrap:.1f} µm², {wrap / top * 100:.1f}% of the synthesis area. "
            "This is post-synthesis hierarchy, before clock-tree and buffer growth; the routed tile "
            "numbers in the table are the whole top."
        )
        if "mx_pe" in tile and "fp32_add" in tile and ("mx_dot" in tile or "mx_dot8" in tile):
            pe, npe = tile["mx_pe"]
            add, _ = tile["fp32_add"]
            dot = tile["mx_dot"][0] if "mx_dot" in tile else tile["mx_dot8"][0]
            glue = pe - add - dot
            if glue >= 0:
                pe_areas = [
                    float(v) for n, v in mods["mx_tile_axi_f0"]["modules"].items()
                    if n.split("$", 1)[0] == "mx_pe"
                ]
                span = ""
                if pe_areas and (max(pe_areas) - min(pe_areas)) / pe > 0.01:
                    span = (
                        f" The {npe} copies are not identical: PE area spans "
                        f"{min(pe_areas):.1f} to {max(pe_areas):.1f} µm²."
                    )
                lines.append(
                    f"One PE is {pe:.1f} µm² on average: the dot unit {dot:.1f} µm², "
                    f"`fp32_add` {add:.1f} µm², and the PE's own cells {glue:.1f} µm². "
                    f"{npe} PEs are {npe * pe:.1f} µm².{span}"
                )
    else:
        lines.append(
            "The AXI wrapper's share of the area is a hypothesis until `scripts/synth_area.sh` records "
            "a hierarchical synthesis of `mx_tile_axi`: the routed runs are flattened, so they do not "
            "separate `mx_csr` and the stream logic from the 16 PEs."
        )
    lines.append("")
    if tile0:
        lines.append(
            f"The routed FMT 0 tile at its fastest met period ({tile0['period_ps']:.0f} ps) is "
            f"{tile0['final_area_um2']:.2f} µm² of cells in a {tile0['core_area_um2']:.2f} µm² core, "
            f"{tile0['area_per_mac_um2']:.3f} µm² per MAC. That MAC figure divides the whole top "
            "(16 PEs, accumulators, wrapper) by 16×32, so it is not the FP4 multiplier area."
        )
        lines.append("")
    lines.extend(["## Whether a larger array should use E4M3 only", ""])
    if e4 and e5 and tile0:
        dot_period = max(float(e4["period_ps"]), float(e5["period_ps"]))
        if (tile0.get("critical_path") or {}).get("accumulator_loop"):
            clock = (
                "Its critical path is the per-PE `fp32_add`. The other formats use that same "
                "accumulator, so the element format does not replace the path that sets the clock. "
            )
        else:
            clock = ""
        ratio = float(e5["area_per_mac_um2"]) / float(e4["area_per_mac_um2"])
        lines.append(
            f"Both dot formats meet {dot_period:.0f} ps "
            f"(E4M3 WNS {e4['wns_ps']:.2f} ps at {e4['period_ps']:.0f} ps, "
            f"E5M2 WNS {e5['wns_ps']:.2f} ps at {e5['period_ps']:.0f} ps). "
            f"The FMT 0 tile's fastest met period is {tile0['period_ps']:.0f} ps. {clock}"
            f"A larger array pays the E5M2 dot area ({ratio:.2f}× E4M3 per MAC, routed) "
            "and does not get a higher clock out of it: the clock is the accumulator, which "
            "every format has. Use E5M2 only where its exponent range is required. "
            "Where E4M3's range is enough, E4M3 is the smaller dot."
        )
    else:
        lines.append("The recommendation waits on the fastest-met dot runs and the tile FMT 0 period.")
    lines.append("")
    t1 = [r for r in records if is_result(r) and r["design"] == "mx_tile_axi" and int(r["param"]) == 1]
    t2 = [r for r in records if is_result(r) and r["design"] == "mx_tile_axi" and int(r["param"]) == 2]
    if tile0 and t1 and t2:
        pstar = float(tile0["period_ps"]) if met(tile0) else None
        # tile0 above is the fastest met, so pstar is that period. FMT1/2 may have been run at pstar
        # and may have failed; say what they did.
        def sentence(group, fmt):
            same = [r for r in group if pstar is not None and float(r["period_ps"]) == pstar]
            if not same:
                return f"FMT {fmt} has no run at {pstar:.0f} ps."
            run = same[0]
            if met(run):
                return (f"FMT {fmt} meets {pstar:.0f} ps "
                        f"(WNS {run['wns_ps']:.2f} ps, routed area {run['final_area_um2']:.2f} µm², "
                        f"{run['area_per_mac_um2']:.3f} µm²/MAC).")
            return (f"FMT {fmt} misses {pstar:.0f} ps "
                    f"(WNS {run['wns_ps']:.2f} ps, achieved {run['achieved_period_ps']:.1f} ps, "
                    f"routed area {run['final_area_um2']:.2f} µm²).")
        lines.append(sentence(t1, 1) + " " + sentence(t2, 2))
        lines.append("")
    return lines


def _experiments(records):
    lines = ["## Flow experiments and the pre-WP05 tile run", ""]
    experiments = [r for r in records if r.get("experiment")]
    if not experiments:
        lines.append("No flow-knob experiment was run, and the pre-WP05 tile run is not in the records.")
        lines.append("")
        return lines
    for record in experiments:
        exp = record["experiment"]
        lines.append(
            f"- `{_run_name(record)}` ({exp.get('name')}): period {record['period_ps']:.0f} ps, "
            f"WNS {record['wns_ps']:.2f} ps, TNS {record['tns_ps']:.2f} ps, "
            f"{'meets' if met(record) else 'violates'}. Adopted: {exp.get('adopted')}. {exp.get('note', '')}"
        )
    lines.append("")
    stars = fastest_met(records)
    pstar = stars.get(("mx_tile_axi", 0))
    results = [r for r in records if is_result(r) and r["design"] == "mx_tile_axi" and int(r["param"]) == 0]
    met_run = next((r for r in results if pstar is not None and float(r["period_ps"]) == pstar), None)
    fail = next((r for r in results
                 if pstar is not None and float(r["period_ps"]) == pstar - 50 and not met(r)), None)
    path = (met_run or {}).get("critical_path") or {}
    if path.get("combinational_ps"):
        buf_frac = 100.0 * path["buffer_ps"] / path["combinational_ps"]
        miss = ""
        if fail is not None:
            miss = (
                f" The {fail['period_ps']:.0f} ps run, 50 ps below it, misses by "
                f"{-float(fail['wns_ps']):.2f} ps "
                f"(achieved period {fail['achieved_period_ps']:.2f} ps) on the same accumulator loop."
            )
        lines.append(
            "No ORFS knob was adopted. "
            f"The fastest-met tile path ({met_run['period_ps']:.0f} ps, WNS {met_run['wns_ps']:.2f} ps) "
            "is the per-PE `fp32_add` accumulator: "
            f"combinational {path['combinational_ps']:.2f} ps, of which buffers and inverters are "
            f"{path['buffer_ps']:.2f} ps ({buf_frac:.0f}%), full and half adders {path['fa_ha_ps']:.2f} ps, "
            f"and other mapped logic {path['other_logic_ps']:.2f} ps. "
            f"Clock reconvergence pessimism is {path['crpr_ps']:.2f} ps.{miss} "
            "The cone is logic-dominated, so a placement or clock-tree knob does not open the next "
            "50 ps step, which is the bar for adopting a knob and re-running every format. "
            "`synth/config_p3.mk` and `synth/constraint_p3.sdc` are unchanged, and no "
            "`synth/config_tile.mk` was added."
        )
    else:
        lines.append(
            "No ORFS knob was adopted. `synth/config_p3.mk` and `synth/constraint_p3.sdc` are unchanged."
        )
    lines.append("")
    return lines


def render(records, area=None) -> str:
    if area is None and AREA_HIER.exists():
        area = json.loads(AREA_HIER.read_text())
    image = orfs_image()
    results = [r for r in records if is_result(r)]
    results_sorted = sorted(results, key=lambda r: (r["design"], int(r["param"]), float(r["period_ps"])))
    header = [
        "# PPA: `mx_dot8` and `mx_tile_axi` (ASAP7)",
        "",
        "Rendered by `tools/ppa_report.py` from the JSON records in `docs/results/ppa_p3/`. "
        "Every number in the tables is a field of one of those records. "
        "Latency and throughput are the timing table in `contracts/mx_tile.md` section 7, read by "
        "`model/timing.py`. A k-step is one block dot product for `mx_dot8` and one array step "
        "(16 block dot products) for `mx_tile_axi`, so both run at one k-step per cycle.",
        "",
        f"ORFS image: `{image}`.",
        "",
        "The phase-3 flow is `scripts/synth.sh` with `synth/config_p3.mk` and `synth/constraint_p3.sdc` "
        "(one clock, input and output delay 20% of the period). The plan's `constraint_tile.sdc` and the "
        "`// LATENCY:` lines were not added: the parameterised config and the contract table superseded them.",
        "",
        "## Per-run results",
        "",
        "Cell area is the standard-cell area after synthesis and after routing. Core area is the finished "
        "core. Power is the ORFS default-activity total, in mW. `blocks/s/µm²` uses the achieved period "
        "(the constraint, or longer by the negative slack) and the finished cell area. Area per MAC divides "
        "that cell area by block-dots per cycle times 32.",
        "",
        "| run | period (ps) | met | synth µm² | cell µm² | core µm² | WNS (ps) | TNS (ps) | power (mW) | cells | latency | k-steps/cycle | blocks/s/µm² | µm²/MAC |",
        "|---|---:|:---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    header.extend("| " + _row_run(r) + " |" for r in results_sorted)
    header.append("")
    header.extend([
        "## Sweep history",
        "",
        "A period meets when WNS is at least zero. Elapsed time is the ORFS `Total` line in `flow.log`. "
        "The pre-WP05 row is the FMT 0 tile at 1100 ps on the RTL before WP04/WP05; it is not a result.",
        "",
        "| run | period (ps) | WNS (ps) | TNS (ps) | met | elapsed (s) | hold WNS (ps) | DRC | note |",
        "|---|---:|---:|---:|:---:|---:|---:|---:|---|",
    ])
    sweep = sorted(records, key=lambda r: (r["design"], int(r["param"]), float(r["period_ps"]), r.get("_file", "")))
    for record in sweep:
        note = ""
        if record.get("experiment"):
            note = record["experiment"].get("name", "experiment")
        elif record.get("reused"):
            note = "reused"
        header.append("| " + " | ".join([
            _run_name(record),
            _fmt(record["period_ps"], ".0f"),
            _fmt(record.get("wns_ps"), ".2f"),
            _fmt(record.get("tns_ps"), ".2f"),
            "yes" if met(record) else "no",
            "" if record.get("elapsed_s") is None else str(int(record["elapsed_s"])),
            _fmt(record.get("hold_ws_ps"), ".2f"),
            "" if record.get("drc_violations") is None else str(int(record["drc_violations"])),
            note,
        ]) + " |")
    header.append("")
    stars = fastest_met(records)
    header.extend(["## Critical paths", ""])
    header.append(
        "From the first `report_checks -path_delay max` in `6_finish.rpt`. "
        "The combinational delay is data-arrival time minus the launching flip-flop's Q time, "
        "split by the delay column of the gates on that cone."
    )
    header.append("")
    shown = []
    for record in results_sorted:
        key = (record["design"], int(record["param"]))
        want = record["design"] == "mx_tile_axi" or (
            record["design"] == "mx_dot8" and key in stars and float(record["period_ps"]) == stars[key])
        if want and record.get("critical_path"):
            shown.append(record)
    # Experiments that are tile runs are part of "every tile run" in the analysis.
    for record in sweep:
        if record.get("experiment") and record["design"] == "mx_tile_axi" and record.get("critical_path"):
            shown.append(record)
    for record in shown:
        header.extend(_path_block(record).splitlines())
        header.append("")
    header.extend(_paragraphs(records, area))
    header.extend(_experiments(records))
    header.extend(_bases(records))
    return "\n".join(header).rstrip() + "\n"


def _bases(records):
    lines = ["## Reuse basis", ""]
    for record in records:
        if not record.get("reused"):
            continue
        lines.append(f"### `{_run_name(record)}`")
        lines.append("")
        lines.append(record.get("reuse_basis") or "(no basis recorded)")
        lines.append("")
    fresh = [r for r in records if is_result(r) and not r.get("reused")]
    if fresh:
        lines.append("Runs produced by `scripts/synth.sh` on this branch (not reused): "
                     + ", ".join(f"`{_run_name(r)}` at `{r['commit'][:12]}`" for r in fresh) + ".")
        lines.append("")
    return lines


# -------------------------------------------------------------------------------------------------------------- cli


def _write_record(args):
    record = build_record(
        Path(args.record), args.commit, args.reused, args.basis, args.experiment, args.note)
    if args.orfs_image:
        record["orfs_image"] = args.orfs_image
    if args.dirty is not None:
        record["dirty"] = args.dirty == "true"
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=1) + "\n")
    print(f"wrote {out} met={record['met']} wns={record['wns_ps']} path={record['critical_path']['startpoint']}")


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--compare", nargs=2, metavar=("FRESH", "RECORD"))
    ap.add_argument("--record", help="ORFS output directory (metrics.json, flow.log, work/)")
    ap.add_argument("--out")
    ap.add_argument("--commit")
    ap.add_argument("--reused", action="store_true")
    ap.add_argument("--basis", default="")
    ap.add_argument("--experiment", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--orfs-image")
    ap.add_argument("--dirty", choices=["true", "false"])
    ap.add_argument("--stdout", action="store_true", help="print the report instead of writing it")
    args = ap.parse_args(argv)
    if args.compare:
        fresh = json.loads(Path(args.compare[0]).read_text())
        record = json.loads(Path(args.compare[1]).read_text())
        text = compare_report(fresh, record)
        print(text)
        return 0 if text.startswith("compare ok") else 1
    if args.record:
        if not args.out or not args.commit:
            raise SystemExit("--record needs --out and --commit")
        _write_record(args)
        return 0
    text = render(load_records())
    if args.stdout:
        print(text, end="")
    else:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(text)
        print(f"wrote {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
