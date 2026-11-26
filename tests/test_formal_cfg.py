"""Formal task configuration (refactor step 4, review findings I3, I5, I6).

Every task in formal/*.sby is named in scripts/formal.sh, either the default phase-2 list or the p3 list.
Each dot-unit BMC depth is at least the contract section 7 latency (model/timing.py) plus that unit's
holding capacity plus a margin, so a steady-state acceptance is inside the BMC window. The stubbed-PE
tile BMC task compiles p_results_le_jobs: its read line does not define MXT_INDUCTIVE_ONLY.
"""
import re
from pathlib import Path

from model.timing import timing

ROOT = Path(__file__).resolve().parents[1]
FORMAL = ROOT / "formal"

# Holding capacity: maximum transactions in the unit (ppa.md; c_full in the props).
# mx_dot ARCH=1 and the S0=0 stub hold 3; ARCH=0 and mx_dot8 (and the S0=1 stub) hold 4.
# BMC_MARGIN is the smallest constant such that latency + capacity + margin is at least one past the
# measured steady-state step for every row. ARCH=0 binds: the second acceptance is checked at step 13,
# and 6 + 4 + 4 = 14 checks through step 13 (sby depth N checks steps 0..N-1).
BMC_MARGIN = 4

# BMC task -> (unit, param) in the section 7 table. Stub tasks use the unit they model.
DOT_BMC = {
    "bmc_a0": ("mx_dot", 0),
    "bmc_a1": ("mx_dot", 1),
    "bmc_f1": ("mx_dot8", 1),
    "bmc_f2": ("mx_dot8", 2),
    "stub_bmc_lat2": ("mx_dot", 1),
    "stub_bmc_lat3": ("mx_dot8", 1),
}


def holding_capacity(unit: str, param: int) -> int:
    if unit == "mx_dot" and param == 1:
        return 3
    if unit == "mx_dot" and param == 0:
        return 4
    if unit == "mx_dot8":
        return 4
    raise KeyError(f"{unit} {param}")


def _tasks_section(text: str) -> str:
    m = re.search(r"^\[tasks\]\n(.*?)(?=^\[|\Z)", text, re.M | re.S)
    assert m, "sby file has no [tasks] section"
    return m.group(1)


def sby_task_tags(text: str) -> dict:
    """Task name -> tags, including the task name. Tag insertion order matches sby's set."""
    tags_of = {}
    order = []
    for raw in _tasks_section(text).splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if ":" in line:
            lhs, rhs = line.split(":", 1)
            names, taglist = lhs.split(), rhs.split()
        else:
            parts = line.split()
            names, taglist = parts[:1], parts[1:]
        for name in names:
            tags = []
            for tag in [*taglist, name]:
                if tag == "default" or tag in tags:
                    continue
                tags.append(tag)
                if tag not in order:
                    order.append(tag)
            tags_of[name] = tags
    tags_of["__order__"] = order
    return tags_of


def preprocess_sby(text: str, task: str) -> list:
    """Lines sby keeps for one task. Same tag and '--' block rules as libexec/sby read_sbyconfig."""
    info = sby_task_tags(text)
    assert task in info, task
    active = set(info[task])
    order = info["__order__"]
    in_tasks = False
    skipping = False
    skip_block = False
    kept = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if line.strip() == "[tasks]":
            in_tasks = True
            continue
        if in_tasks:
            if line.startswith("["):
                in_tasks = False
            else:
                continue
        if skipping and line.strip() == "--":
            skipping = False
            skip_block = False
            continue
        skip_line = False
        for tag in order:
            if line.startswith(tag + ":"):
                line = line[len(tag) + 1:].lstrip()
                match = tag in active
            elif line.startswith("~" + tag + ":"):
                line = line[len(tag) + 2:].lstrip()
                match = tag not in active
            else:
                continue
            if line == "":
                skipping = True
                skip_block = not match
                skip_line = True
            else:
                skip_line = not match
            break
        else:
            token = line.split()[:1]
            if order and token and token[0].endswith(":"):
                raise AssertionError(f"invalid sby task specifier {token[0]!r}")
        if skip_line or skip_block:
            continue
        kept.append(line)
    return kept


def sby_options(text: str, task: str) -> dict:
    """Option dictionary sby builds for one task (later lines overwrite)."""
    lines = preprocess_sby(text, task)
    mode = None
    opts = {}
    for raw in lines:
        if mode in ("options", "engines", "script", "files"):
            line = re.sub(r"\s*(\s#.*)?$", "", raw)
            if line == "" or line[0] == "#":
                continue
        else:
            line = raw.strip()
            if line == "" or line.startswith("#"):
                continue
        m = re.match(r"^\[(\w+)\]$", line.strip())
        if m:
            mode = m.group(1)
            continue
        if mode == "options":
            key, value = line.strip().split(maxsplit=1)
            opts[key] = value
    return opts


def sby_script(text: str, task: str) -> str:
    lines = preprocess_sby(text, task)
    mode = None
    body = []
    for raw in lines:
        if raw.strip().startswith("[") and raw.strip().endswith("]"):
            mode = raw.strip()[1:-1]
            continue
        if mode == "script":
            body.append(raw)
    return "\n".join(body)


def formal_sh_lists(text: str) -> set:
    """Task names in the default phase-2 list and the p3 list. Shell expansions are not names."""
    names = set()
    for m in re.finditer(r"\b(?:P3|TASKS)=\(([^)]*)\)", text):
        for tok in m.group(1).split():
            tok = tok.strip('"').strip("'")
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", tok):
                names.add(tok)
    return names


def sby_files() -> list:
    return sorted(FORMAL.glob("*.sby"))


def all_sby_tasks() -> dict:
    """task name -> sby file text. Task names are unique across files."""
    found = {}
    for path in sby_files():
        text = path.read_text()
        info = sby_task_tags(text)
        for name in info:
            if name == "__order__":
                continue
            assert name not in found, name
            found[name] = text
    return found


def test_parser_matches_current_sby_modes():
    """The tag preprocessor agrees with the modes these files are written for."""
    tasks = all_sby_tasks()
    for name, text in tasks.items():
        mode = sby_options(text, name)["mode"]
        if name.startswith("prove") or name.startswith("tile_prove"):
            assert mode == "prove", name
        elif "bmc" in name:
            assert mode == "bmc", name
        elif name.startswith("cover") or name.startswith("tile_cover"):
            assert mode == "cover", name
        else:
            raise AssertionError(f"{name}: mode {mode} is not classified")


def test_every_sby_task_is_in_formal_sh():
    listed = formal_sh_lists((ROOT / "scripts/formal.sh").read_text())
    tasks = set(all_sby_tasks())
    assert tasks == listed, f"only in sby: {sorted(tasks - listed)}; only in formal.sh: {sorted(listed - tasks)}"


def test_dot_bmc_depth_covers_steady_state():
    tasks = all_sby_tasks()
    for name, (unit, param) in DOT_BMC.items():
        assert name in tasks, name
        depth = int(sby_options(tasks[name], name)["depth"])
        lat = timing(unit, param)["latency"]
        need = lat + holding_capacity(unit, param) + BMC_MARGIN
        assert depth >= need, f"{name}: depth {depth} < latency {lat} + capacity + margin = {need}"


def test_tile_bmc_f0_is_not_deepened():
    text = (FORMAL / "mx_tile.sby").read_text()
    assert int(sby_options(text, "tile_bmc_f0")["depth"]) == 12


def _i3_task(tasks: dict) -> str:
    """The stubbed-PE BMC task that compiles p_results_le_jobs."""
    found = []
    for name, text in tasks.items():
        if sby_options(text, name).get("mode") != "bmc":
            continue
        script = sby_script(text, name)
        if "MX_FORMAL_STUB_PE" in script and "mx_tile_axi_props.sv" in script:
            found.append(name)
    assert found, "no stubbed-PE tile BMC task"
    assert len(found) == 1, found
    return found[0]


def test_i3_task_compiles_p_results_le_jobs():
    tasks = all_sby_tasks()
    name = _i3_task(tasks)
    script = sby_script(tasks[name], name)
    assert "MXT_INDUCTIVE_ONLY" not in script, name
    props = (ROOT / "rtl/mx_tile_axi_props.sv").read_text()
    assert "p_results_le_jobs" in props
    assert "ifndef MXT_INDUCTIVE_ONLY" in props
    # Depth measured to reach a 16th C beat (step 24). sby depth 26 checks through step 25.
    assert int(sby_options(tasks[name], name)["depth"]) >= 26
