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
  tools/ppa_report.py --attach-sta LOG --out RECORD.json --commit SHA
      Merge the segments printed by scripts/sta_paths.sh into that record.
  tools/ppa_report.py --attach-serial REPORT --out RECORD.json
      Store critical_path.serial_runs from the first setup path of REPORT.
      Every other critical_path field must match a fresh parse of that report.
  tools/ppa_report.py --excerpt OUTDIR --out FILE
      Write the first setup path of OUTDIR's 6_finish.rpt, verbatim, to FILE.
  tools/ppa_report.py --attach-dff OUTDIR --out RECORD.json
      Store dff_cells counted from OUTDIR's synth_stat.txt. The cell mix of that
      stat must equal the record's synth_cellmix_um2.
"""
import argparse
import json
import math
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
# except a labelled experiment (the 1100 ps tile run on the b13bc30 RTL, which has since changed).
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


# A serial run is a maximal run of three or more consecutive cone cells of one class.
# The function name is the liberty cell with its drive suffix removed (OR4x1 -> OR4).
_CARRY = {
    "AO21", "OA21", "AOI21", "OAI21", "AO211", "OA211", "AOI211", "OAI211",
    "AO221", "OA221", "AOI221", "OAI221", "AO31", "OA31",
}
_WIDE = {"OR3", "OR4", "OR5", "AND3", "AND4", "AND5", "NOR3", "NAND3"}


def _gate_function(typ: str) -> str:
    m = re.match(r"([A-Za-z]+[0-9]*)x\d", typ)
    return m.group(1) if m else typ


def _gate_class(typ: str):
    fn = _gate_function(typ)
    if fn in _CARRY:
        return "carry_ripple"
    if fn in _WIDE:
        return "wide_or_and"
    return None


def _setup_section(text: str) -> str:
    parts = text.split("finish report_checks -path_delay max")
    if len(parts) < 2:
        raise ValueError("finish report has no setup path")
    body = parts[1]
    end = body.find("\n====")
    return body[:end if end > 0 else None]


def setup_excerpt(text: str) -> str:
    """The first `report_checks -path_delay max` of a finish report, from its title line to the slack line."""
    marker = "finish report_checks -path_delay max"
    start = text.find(marker)
    if start < 0:
        raise ValueError("finish report has no setup path")
    end = text.find("\n====", start)
    body = text[start:end if end > 0 else None]
    slack = list(re.finditer(r"^.*slack \((?:MET|VIOLATED)\)[ \t]*$", body, re.M))
    if not slack:
        raise ValueError("setup path has no slack line")
    return body[:slack[0].end()] + "\n"


def prefix_levels(length: int) -> int:
    """Levels of a parallel-prefix form of an n-cell ripple (a prefix over n+1 signals)."""
    return math.ceil(math.log2(length + 1))


def headroom_estimate(serial: dict) -> dict:
    """Delay a restructure could take out of the measured serial runs. An estimate, not a measurement.

    carry/ripple runs: the same cells in parallel-prefix form, prefix_levels(n) levels at the run's own
    mean cell delay. wide OR/AND runs are already reduction trees; only moving them off the path removes them.
    """
    prefix = 0.0
    reorder = 0.0
    for run in serial["runs"]:
        delay, length = float(run["delay_ps"]), int(run["length"])
        if run["class"] == "carry_ripple":
            prefix += delay * (1.0 - prefix_levels(length) / length)
        elif run["class"] == "wide_or_and":
            reorder += delay
    return {"prefix_ps": round(prefix, 2), "reorder_ps": round(reorder, 2),
            "total_ps": round(round(prefix, 2) + round(reorder, 2), 2)}


def _cone_output_arcs(section: str):
    """(instance, liberty name, incremental delay) for each cone output arc.

    The same filter as parse_setup_path: after the launch Q, before data arrival,
    and only pins _cell_output_arc accepts. Input pins and the endpoint D are not arcs.
    """
    start = re.search(r"Startpoint: (\S+)", section)
    endp = re.search(r"Endpoint: (\S+)", section)
    if not (start and endp):
        raise ValueError("setup path is missing startpoint or endpoint")
    startpoint, endpoint = start.group(1), endp.group(1)
    in_cone = False
    for ln in section.splitlines():
        if "data arrival time" in ln:
            break
        if "input external delay" in ln:
            in_cone = True
            continue
        dm = re.search(r"(-?[\d.]+)\s+(-?[\d.]+)\s+[\^v]\s+(\S+)", ln)
        if not dm:
            continue
        delay, pin = float(dm.group(1)), dm.group(3)
        if pin.startswith(startpoint) and pin.endswith(("/Q", "/QN")):
            in_cone = True
            continue
        if not in_cone or pin == startpoint:
            continue
        if not _cell_output_arc(ln, pin, endpoint):
            continue
        tm = re.search(r"\(([A-Za-z0-9_]+)\)", ln)
        yield pin.rsplit("/", 1)[0], (tm.group(1) if tm else "?"), delay


def serial_runs_from_report(text: str) -> dict:
    """Maximal runs of 3+ consecutive cone cells, all carry/ripple or all wide OR/AND."""
    runs = []
    current = []
    current_class = None

    def flush():
        nonlocal current, current_class
        if len(current) >= 3:
            delay = round(sum(item[2] for item in current), 2)
            runs.append({
                "class": current_class,
                "first": current[0][0],
                "last": current[-1][0],
                "length": len(current),
                "cell_types": [item[1] for item in current],
                "delay_ps": delay,
            })
        current = []
        current_class = None

    for inst, typ, delay in _cone_output_arcs(_setup_section(text)):
        cls = _gate_class(typ)
        if cls is None or cls != current_class:
            flush()
            if cls is not None:
                current = [(inst, typ, delay)]
                current_class = cls
        else:
            current.append((inst, typ, delay))
    flush()
    total = round(sum(item["delay_ps"] for item in runs), 2)
    return {"runs": runs, "total_delay_ps": total}


def attach_serial_runs(record: dict, report_text: str) -> dict:
    """Add serial_runs. A reparse that changes any other path field is refused."""
    fresh = parse_setup_path(report_text)
    path = record["critical_path"]
    for key, value in fresh.items():
        if path.get(key) != value:
            raise SystemExit(
                f"reparse changed {key}: stored {path.get(key)!r} fresh {value!r}")
    path["serial_runs"] = serial_runs_from_report(report_text)
    record["critical_path"] = path
    return record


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


def dff_cells_from_stat(text: str) -> int:
    """Number of flip-flop cells (liberty names starting DFF) in a Yosys `stat` report."""
    area = r"\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
    return sum(int(m.group(1)) for m in re.finditer(
        rf"^\s+(\d+)\s+{area}\s+\d+\s+{area}\s+(DFF\S*_\S+)\s*$", text, re.M))


def attach_dff(record: dict, stat_text: str) -> dict:
    """Store dff_cells from the run's synth_stat.txt; that stat must be the one the record's cell mix came from."""
    fresh = parse_cellmix(stat_text)
    if fresh != record.get("synth_cellmix_um2"):
        raise SystemExit("synth_stat.txt does not give the record's synth_cellmix_um2; not the same netlist")
    record["dff_cells"] = dff_cells_from_stat(stat_text)
    # RTL widths are read from rtl/mx_dot8.sv when the report is rendered; they are not run data.
    record.pop("sw_scaled_register_bits", None)
    return record


def register_bits_from_rtl(rtl_text: str):
    """(E4M3, E5M2) bits of the SW-wide pipeline registers of rtl/mx_dot8.sv: s0_ps (8×SW) and s1_s.mag (SW)."""
    sw = re.search(r"localparam int SW\s*=\s*E4 \? (\d+) : (\d+)", rtl_text)
    if not sw:
        raise ValueError("rtl/mx_dot8.sv has no SW localparam")
    return 9 * int(sw.group(1)), 9 * int(sw.group(2))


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
        stat_text = stats[0].read_text(errors="replace")
        record["synth_cellmix_um2"] = parse_cellmix(stat_text)
        record["dff_cells"] = dff_cells_from_stat(stat_text)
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


def _segment_from_path(path: dict) -> dict:
    return {
        "startpoint": path["startpoint"],
        "endpoint": path["endpoint"],
        "arrival_ps": path["data_arrival_ps"],
        "combinational_ps": path["combinational_ps"],
        "cell_count": path["cone_cells"],
        "slack_ps": path["slack_ps"],
        "launch_clk_ps": path["launch_clk_ps"],
        "clk_to_q_ps": path["clk_to_q_ps"],
        "setup_ps": path["setup_ps"],
        "crpr_ps": path["crpr_ps"],
    }


def parse_sta_log(text: str) -> dict:
    """Paths printed by scripts/sta_paths.sh. (a) minus (b) is the operand-select delay."""
    def block(begin, end):
        m = re.search(rf"{begin}\n(.*?)\n{end}", text, re.S)
        if not m:
            raise ValueError(f"STA log has no {begin}")
        return m.group(1)

    def first_number(body, label):
        m = re.search(rf"{label}\s+(-?[\d.]+)", body)
        if not m:
            raise ValueError(f"STA log has no {label}")
        return float(m.group(1))

    wns = first_number(block("STA_WNS_BEGIN", "STA_WNS_END"), "wns max")
    worst = first_number(block("STA_WORST_BEGIN", "STA_WORST_END"), "worst slack max")
    segments = {}
    for tag in ("a", "b", "c"):
        body = block(f"STA_SEGMENT {tag}", f"STA_SEGMENT_END {tag}")
        if "finish report_checks -path_delay max" not in body:
            body = "finish report_checks -path_delay max\n" + body
        segments[tag] = _segment_from_path(parse_setup_path(body))
    a, b = segments["a"]["combinational_ps"], segments["b"]["combinational_ps"]
    segments["operand_select_ps"] = round(a - b, 2)
    return {"wns_ps": wns, "worst_slack_ps": worst, "segments": segments}


def sta_summary(sta: dict, record: dict) -> str:
    """Human-readable self-check. A difference does not reject the run."""
    wns_r = float(record["wns_ps"])
    lines = [
        f"report_wns {sta['wns_ps']:.4f} ps, record wns {wns_r:.4f} ps, "
        f"difference {sta['wns_ps'] - wns_r:.4f} ps",
        f"report_worst_slack {sta['worst_slack_ps']:.4f} ps, "
        f"difference from record {sta['worst_slack_ps'] - wns_r:.4f} ps",
    ]
    names = {"a": "rp to res/acc", "b": "acc to res/acc", "c": "dot out_fp32 to res/acc"}
    for tag in ("a", "b", "c"):
        seg = sta["segments"][tag]
        lines.append(
            f"({tag}) {names[tag]}: {seg['startpoint']} -> {seg['endpoint']}; "
            f"arrival {seg['arrival_ps']:.2f} ps, "
            f"combinational {seg['combinational_ps']:.2f} ps, "
            f"cells {seg['cell_count']}"
        )
    lines.append(f"operand select (a)-(b) = {sta['segments']['operand_select_ps']:.2f} ps")
    return "\n".join(lines)


def attach_sta(record: dict, sta: dict, commit: str) -> dict:
    """Store segments (a)-(c) on the critical path. Segment (a) must be that path."""
    path = record["critical_path"]
    seg = sta["segments"]["a"]
    if seg["startpoint"] != path["startpoint"] or seg["endpoint"] != path["endpoint"]:
        raise SystemExit(
            "segment (a) does not match the record critical path: "
            f"sta {seg['startpoint']} -> {seg['endpoint']}, "
            f"record {path['startpoint']} -> {path['endpoint']}")
    path["segments"] = sta["segments"]
    path["sta_script"] = "scripts/sta_paths.sh"
    path["sta_commit"] = commit
    path["sta_wns_ps"] = sta["wns_ps"]
    path["sta_worst_slack_ps"] = sta["worst_slack_ps"]
    record["critical_path"] = path
    return record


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


def _pstar_block(record):
    """The tile P* path: depth, the STA split, the serial fp32_add structures, and headroom."""
    path = record["critical_path"]
    seg = path["segments"]
    a, b, c = seg["a"], seg["b"], seg["c"]
    period = float(record["period_ps"])
    twenty = 0.2 * period
    depth = path["cone_cells"]
    mean = path["mean_cell_ps"]
    hist = ", ".join(f"{k} {v:.0f}" for k, v in path.get("cell_delay_ps", {}).items())
    serial = path["serial_runs"]
    serial_total = float(serial["total_delay_ps"])
    cone_b = float(b["combinational_ps"])
    serial_pct = 100.0 * serial_total / cone_b
    run_cells = sum(int(item["length"]) for item in serial["runs"])
    est = headroom_estimate(serial)
    remainder = round(twenty - est["total_ps"], 2)
    serial_rows = [
        f"| {item['class']} | `{item['first']}` | `{item['last']}` | {item['length']} | "
        f"{item['delay_ps']:.2f} |"
        for item in serial["runs"]
    ]
    if remainder > 0:
        rest = (
            f"The remaining {remainder:.2f} ps is {remainder / mean:.1f} cells at the path's "
            f"{mean:.2f} ps mean, out of the {depth - run_cells} path cells outside the runs. It has to come "
            "from serial operations the run measure does not isolate. The RTL on this cone also has the "
            "alignment-mask decrement (line 45), the 32-bit `be`/`lsb` arithmetic and the sticky-mask "
            "decrement (lines 52-62) and the separate 32-bit rounding and packing add (line 66); a decoded "
            "mask, a narrow shift-amount path or rounding folded into the significand add each remove a "
            "carry-propagate stage."
        )
    else:
        rest = "The runs alone account for more than that."
    same_b = a["endpoint"] == b["endpoint"]
    endpoint_note = (
        "Segment (b) ends at the same register."
        if same_b else
        f"Segment (b) ends at `{b['endpoint']}`, not the critical endpoint.")
    return "\n".join([
        f"### `{_run_name(record)}`  period {period:.0f} ps, "
        f"WNS {path['slack_ps']:.2f} ps ({'meets' if path['met'] else 'violates'})",
        "",
        f"- Startpoint: `{path['startpoint']}`",
        f"- Endpoint: `{path['endpoint']}`",
        f"- Logic depth: {depth} cell output arcs on the combinational cone, "
        f"mean cell delay {mean:.2f} ps.",
        "- Delay split along the path: "
        f"launch clock {path['launch_clk_ps']:.2f} ps, "
        f"clock-to-Q {path['clk_to_q_ps']:.2f} ps, "
        f"operand select {seg['operand_select_ps']:.2f} ps "
        f"(segment (a) combinational {a['combinational_ps']:.2f} minus "
        f"segment (b) combinational {b['combinational_ps']:.2f}), "
        f"fp32_add cone {b['combinational_ps']:.2f} ps, "
        f"library setup {path['setup_ps']:.2f} ps, "
        f"clock reconvergence pessimism {path['crpr_ps']:.2f} ps.",
        f"- Cell-class split of the same cone, for reference: full/half adders {path['fa_ha_ps']:.2f} ps, "
        f"buffers and inverters {path['buffer_ps']:.2f} ps, "
        f"other mapped logic {path['other_logic_ps']:.2f} ps. Largest prefixes: {hist}.",
        "- STA segments from `scripts/sta_paths.sh` "
        f"at commit `{path['sta_commit'][:12]}` (same SDC and SPEF as the final report). "
        f"(a) rp flops to res/acc: arrival {a['arrival_ps']:.2f} ps, "
        f"combinational {a['combinational_ps']:.2f} ps, {a['cell_count']} cells, "
        f"`{a['startpoint']}` to `{a['endpoint']}`. "
        f"(b) acc flops to res/acc: arrival {b['arrival_ps']:.2f} ps, "
        f"combinational {b['combinational_ps']:.2f} ps, {b['cell_count']} cells, "
        f"`{b['startpoint']}` to `{b['endpoint']}`. {endpoint_note} "
        f"(c) dot-unit output register `out_fp32` (the y operand) to res/acc: "
        f"arrival {c['arrival_ps']:.2f} ps, combinational {c['combinational_ps']:.2f} ps, "
        f"{c['cell_count']} cells, `{c['startpoint']}` to `{c['endpoint']}`.",
        "- Serial structures of `rtl/fp32_add.sv` on this path, all in the one accumulation cycle. "
        "The 31-bit magnitude compare finishes before the exponent subtract (lines 32-43). "
        "The alignment mask is `(27'd1 << d) - 27'd1` (line 45). "
        "The significands then take a 28-bit add or subtract (line 48). "
        "A 28-step priority loop finds the leading one (line 51). "
        "32-bit `be`/`lsb` arithmetic drives the variable shift, and the sticky mask is "
        "`(28'd1 << (lsb - 1)) - 1` (lines 52-62). "
        "The result is packed with a 32-bit add (line 66). "
        "`rtl/mx_pe.sv` lines 61 and 72 put `f_first[rp]` in front of the x operand.",
        "- RTL-local headroom: analysis only, not implemented. "
        f"Measured: taking the `f_first[rp]` select off this path, for example by registering "
        f"the head tag's first bit, changes no cycle count and can gain at most the operand-select "
        f"delay, {seg['operand_select_ps']:.2f} ps.",
        "",
        "Serial runs measured on this path (`critical_path.serial_runs`, cut from the excerpt "
        f"`docs/results/ppa_p3/{_run_name(record)}.path.txt`): maximal runs of three or more consecutive "
        "cone cells that are all carry/ripple cells (AO21, OA21, AO221, OA211 and their inverting forms) "
        "or all wide OR/AND cells (OR3 to OR5, AND3 to AND5).",
        "",
        "| class | first | last | length | delay (ps) |",
        "|---|---|---|---:|---:|",
        *serial_rows,
        "",
        f"Total {serial_total:.2f} ps in {run_cells} of the path's {depth} cells, "
        f"{serial_pct:.1f}% of the {cone_b:.2f} ps fp32_add cone.",
        "",
        f"Hypothesis: a restructured single-cycle `fp32_add` (same function, same RNE and subnormal "
        f"results, still one accumulation per cycle) is expected to cut P* by 20% or more, that is by at "
        f"least {twenty:.0f} ps from {period:.0f} ps. Estimate from the runs above: the carry/ripple runs in "
        f"parallel-prefix form (ceil(log2(n+1)) levels for an n-cell run, at that run's own mean cell delay) "
        f"take out about {est['prefix_ps']:.2f} ps. The wide OR/AND run, near the start of the path (excerpt), is "
        "already a reduction tree; it is consistent with the 31-bit magnitude compare that lines 32-43 put "
        "in front of the exponent subtract, and computing the exponent difference alongside that compare "
        f"takes it off the path: {est['reorder_ps']:.2f} ps. Together {est['total_ps']:.2f} ps. {rest} "
        "This is an estimate from the measured runs, not a measured result: no restructured `fp32_add` "
        "was written or synthesised, and changing it would invalidate the phase-3 mutation, formal, "
        "coverage and tile PPA records.",
        "",
    ])


def _path_block(record):
    path = record["critical_path"]
    if path.get("segments"):
        return _pstar_block(record)
    hist = ", ".join(f"{k} {v:.0f}" for k, v in path.get("cell_delay_ps", {}).items())
    loop = "yes" if path.get("accumulator_loop") else "no"
    bounds = path["bounds"]
    if record["design"] == "mx_tile_axi":
        bounds += " This path was not analysed beyond the cell-class split."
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
        f"- Accumulator loop: {loop}. {bounds}",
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
    if tile0:
        period = float(tile0["period_ps"])
        t1 = at("mx_tile_axi", 1, period)
        t2 = at("mx_tile_axi", 2, period)
        if t1 and t2:
            r1 = float(t1["area_per_mac_um2"]) / float(tile0["area_per_mac_um2"])
            r2 = float(t2["area_per_mac_um2"]) / float(tile0["area_per_mac_um2"])
            lines.append(
                f"On the routed tile at {period:.0f} ps, area per MAC is "
                f"{tile0['area_per_mac_um2']:.3f} µm² for FMT 0 (MXFP4), "
                f"{t1['area_per_mac_um2']:.3f} µm² for FMT 1 ({r1:.2f}× FMT 0) and "
                f"{t2['area_per_mac_um2']:.3f} µm² for FMT 2 ({r2:.2f}× FMT 0). "
                f"FMT 1 misses {period:.0f} ps by {-float(t1['wns_ps']):.2f} ps "
                f"(WNS {t1['wns_ps']:.2f} ps) and FMT 2 misses it by {-float(t2['wns_ps']):.2f} ps "
                f"(WNS {t2['wns_ps']:.2f} ps). FMT 0 meets it (WNS {tile0['wns_ps']:.2f} ps). "
                "The MAC figure divides the whole top by 16×32."
            )
            lines.append("")
    lines.extend(_format_vs_fp4(area, e4, e5))
    if e4 and e5:
        ratio = float(e5["area_per_mac_um2"]) / float(e4["area_per_mac_um2"])
        lines.append(
            "The second comparison is E4M3 against E5M2, at the fastest period each dot meets "
            f"({e4['period_ps']:.0f} ps and {e5['period_ps']:.0f} ps). "
            f"Routed cell area per MAC is {e4['area_per_mac_um2']:.3f} µm² and "
            f"{e5['area_per_mac_um2']:.3f} µm², {ratio:.2f}×. "
            f"Post-synthesis area, which does not include the clock tree, is "
            f"{e4['synth_area_um2']:.2f} µm² and {e5['synth_area_um2']:.2f} µm² "
            f"({e5['synth_area_um2'] - e4['synth_area_um2']:.2f} µm² more for E5M2). "
            "Each number is one block dot product, 32 MACs, one result per cycle."
        )
        lines.append("")
        lines.append(
            "`rtl/mx_dot8.sv` sets MB to 4 for E4M3 and 3 for E5M2, PW to 36 and 64, and SW to 42 and 70. "
            "The mantissa product is 4×4 bits for E4M3 and 3×3 bits for E5M2, so the E5M2 multipliers "
            "are smaller. The extra E5M2 area is not in the multipliers."
        )
        lines.append("")
        if e4.get("synth_cellmix_um2") and e5.get("synth_cellmix_um2"):
            delta = _cellmix_delta(e4["synth_cellmix_um2"], e5["synth_cellmix_um2"])
            fa = delta.get("FAx", 0.0) + delta.get("HAxp", 0.0)
            growing = sorted(((k, v) for k, v in delta.items() if v > 1.0), key=lambda kv: -kv[1])
            top = ", ".join(f"{k} {v:.1f} µm²" for k, v in growing[:6])
            xor = delta.get("XNOR", 0.0) + delta.get("XOR", 0.0)
            lines.append(
                "The synthesis cell mix of those two runs (Yosys `stat` in `synth_stat.txt`, "
                f"chip area {e4['synth_cellmix_um2'].get('chip')} and {e5['synth_cellmix_um2'].get('chip')} µm², "
                "equal to the recorded synthesis area) is the measured delta. "
                f"The six largest of the {len(growing)} prefixes that grow by more than 1 µm²: {top}. "
                f"XNOR and XOR change by {xor:.1f} µm² and full-adder and half-adder cells by {fa:.1f} µm². "
                "That growth is consistent with the wider product shift into PW, the 70-bit adder tree "
                "(XOR/XNOR and FA/HA), the wider stage registers and the wider normalise and round. "
                "That placement of the cells is a hypothesis."
            )
            lines.append("")
            if e4.get("dff_cells") is not None and e5.get("dff_cells") is not None:
                dff_d = int(e5["dff_cells"]) - int(e4["dff_cells"])
                bits4, bits5 = register_bits_from_rtl((ROOT / "rtl/mx_dot8.sv").read_text())
                lines.append(
                    "The flip-flop growth is a measurement. "
                    f"Flip-flop cells (`dff_cells`, counted from `synth_stat.txt`) are {int(e4['dff_cells'])} "
                    f"for E4M3 and {int(e5['dff_cells'])} for E5M2, {dff_d} more. The SW-scaled pipeline "
                    "registers in `rtl/mx_dot8.sv` are "
                    f"`s0_ps` (8×SW) and `s1_s.mag` (SW): {bits4} bits and {bits5} bits, {bits5 - bits4} more."
                )
                lines.append("")
        else:
            lines.append("Where that extra area sits inside the tree is a hypothesis until a cell mix is recorded.")
            lines.append("")
    else:
        lines.append("The E4M3 and E5M2 fastest-met runs are not both recorded yet.")
        lines.append("")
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
    lines = ["## Flow experiments and the earlier-RTL tile run", ""]
    experiments = [r for r in records if r.get("experiment")]
    if not experiments:
        lines.append("No flow-knob experiment was run, and the earlier-RTL tile run is not in the records.")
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
            "Optional step 5 was not run. No tile-only fragment was added, and no flow knob was measured. "
            "The flow already uses `abc_speed.script`. "
            f"The fastest-met tile path ({met_run['period_ps']:.0f} ps, WNS {met_run['wns_ps']:.2f} ps) "
            "is the per-PE `fp32_add` accumulator: "
            f"combinational {path['combinational_ps']:.2f} ps, of which buffers and inverters are "
            f"{path['buffer_ps']:.2f} ps ({buf_frac:.0f}%), full and half adders {path['fa_ha_ps']:.2f} ps, "
            f"and other mapped logic {path['other_logic_ps']:.2f} ps. "
            f"Clock reconvergence pessimism is {path['crpr_ps']:.2f} ps.{miss} "
            "Whether a placement or clock-tree knob would move the next period step is a hypothesis; "
            "this report does not measure one. "
            "`synth/config_p3.mk` and `synth/constraint_p3.sdc` are unchanged."
        )
    else:
        lines.append(
            "Optional step 5 was not run. No tile-only fragment was added, and no flow knob was measured. "
            "The flow already uses `abc_speed.script`. "
            "`synth/config_p3.mk` and `synth/constraint_p3.sdc` are unchanged."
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
        "The `mx_tile_axi_f0_p1100_bd8baba` row is the FMT 0 tile at 1100 ps on the RTL of b13bc30, before "
        "the later changes to `rtl/mx_tile.sv`, `rtl/mx_csr.sv` and `rtl/mx_tile_axi.sv`; it is an experiment, "
        "not a result.",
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
    ap.add_argument("--attach-sta", help="sta_paths.sh log to merge into --out")
    ap.add_argument("--attach-serial", help="finish report whose setup path is stored as serial_runs")
    ap.add_argument("--excerpt", help="ORFS output directory whose first setup path is written to --out")
    ap.add_argument("--attach-dff", help="ORFS output directory whose synth_stat.txt gives dff_cells for --out")
    ap.add_argument("--stdout", action="store_true", help="print the report instead of writing it")
    args = ap.parse_args(argv)
    if args.excerpt:
        if not args.out:
            raise SystemExit("--excerpt needs --out")
        text = setup_excerpt(_finish_report(Path(args.excerpt)).read_text(errors="replace"))
        Path(args.out).write_text(text)
        path = parse_setup_path(text)
        print(f"wrote {args.out}: {path['startpoint']} -> {path['endpoint']}, slack {path['slack_ps']}, "
              f"{path['cone_cells']} cone cells")
        return 0
    if args.attach_dff:
        if not args.out:
            raise SystemExit("--attach-dff needs --out")
        stats = sorted((Path(args.attach_dff) / "work/reports").rglob("synth_stat.txt"))
        if not stats:
            raise SystemExit(f"no synth_stat.txt under {args.attach_dff}")
        out = Path(args.out)
        record = json.loads(out.read_text())
        before = record.get("dff_cells")
        attach_dff(record, stats[0].read_text(errors="replace"))
        out.write_text(json.dumps(record, indent=1) + "\n")
        print(f"{out}: dff_cells {before} -> {record['dff_cells']} from {stats[0]}")
        return 0
    if args.attach_serial:
        if not args.out:
            raise SystemExit("--attach-serial needs --out")
        out = Path(args.out)
        record = json.loads(out.read_text())
        report_text = Path(args.attach_serial).read_text(errors="replace")
        attach_serial_runs(record, report_text)
        out.write_text(json.dumps(record, indent=1) + "\n")
        runs = record["critical_path"]["serial_runs"]
        print(f"attached {len(runs['runs'])} serial runs, total {runs['total_delay_ps']} ps, to {out}")
        for run in runs["runs"]:
            print(f"  {run['class']} len {run['length']} {run['delay_ps']} ps "
                  f"{run['first']} .. {run['last']}")
        return 0
    if args.attach_sta:
        if not args.out or not args.commit:
            raise SystemExit("--attach-sta needs --out and --commit")
        out = Path(args.out)
        record = json.loads(out.read_text())
        sta = parse_sta_log(Path(args.attach_sta).read_text(errors="replace"))
        print(sta_summary(sta, record))
        attach_sta(record, sta, args.commit)
        out.write_text(json.dumps(record, indent=1) + "\n")
        print(f"attached sta segments to {out}")
        return 0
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
