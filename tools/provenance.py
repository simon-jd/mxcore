"""Result provenance and the one freshness table (refactor review I8, I9).

`header` is what a result tool writes at the top of a generated file: the commit, whether the tree is dirty
(untracked files included), and the tool versions. `FRESHNESS` maps each docs/results file to the inputs
named in docs/review/refactor-review.md ("The exact inputs in the freshness table").

docs/results/ppa_p3.md and docs/results/ppa_p3/ are not in the table. tests/test_ppa_p3.py owns them.
"""
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Phase-2 mutation: rtl/mx_dot*.sv (the MXFP4 pair, not mx_dot8), mutants/m*.patch, the mutation tools,
# the phase-2 bench, uvm/ without uvm/tile/, the UVM and formal runners, formal/mx_dot.sby, the two MXFP4 vectors.
PHASE2_MUTATION = [
    "rtl/mx_dot.sv",
    "rtl/mx_dot_props.sv",
    ":(glob)mutants/m*.patch",
    "tools/mutation.sh",
    "tools/mut_lib.sh",  # sourced by the runner: patch select, git archive, timeout, PROPS=0
    "tools/gen_mutants.sh",
    "tools/mut_classify.py",
    "tools/check_mutation.py",
    "tests/cocotb/test_mx_dot.py",
    "tests/cocotb/bench.py",
    "tests/cocotb/common.py",
    "tests/cocotb/Makefile",
    "uvm/mx_dot_if.sv",
    "uvm/mx_pkg.sv",
    "uvm/mx_tests_pkg.sv",
    "uvm/tb_top.sv",
    "uvm/tests",
    "uvm/tests.list",  # sibling of uvm/tests/; that directory path does not match it
    "scripts/run-uvm.sh",
    "scripts/uvm-lib.sh",
    "scripts/formal.sh",
    "formal/mx_dot.sby",
    "vectors/directed.vec",
    "vectors/random_s1.vec",
]

# Phase-3 mutation: the phase-3 RTL and props, p3_*.patch, the phase-3 benches, uvm/tile/, formal/ and vectors/p3/.
PHASE3_MUTATION = [
    "rtl/mx_dot.sv",
    "rtl/mx_dot_props.sv",
    "rtl/mx_dot8.sv",
    "rtl/mx_dot8_props.sv",
    "rtl/fp32_add.sv",
    "rtl/mx_pe.sv",
    "rtl/mx_pe_props.sv",
    "rtl/mx_tile.sv",
    "rtl/mx_csr.sv",
    "rtl/mx_tile_axi.sv",
    "rtl/mx_tile_axi_props.sv",
    ":(glob)mutants/p3_*.patch",
    "tools/mutation_p3.sh",
    "tools/mut_lib.sh",  # sourced by the runner: patch select, git archive, timeout, PROPS=0
    "tools/gen_mutants_p3.sh",
    "tools/mut_classify_p3.py",
    "tests/cocotb/bench.py",
    "tests/cocotb/common.py",
    "tests/cocotb/Makefile",
    "tests/cocotb/axi.py",
    "tests/cocotb/test_mx_dot8.py",
    "tests/cocotb/test_fp32_add.py",
    "tests/cocotb/test_mx_tile.py",
    "tests/cocotb/test_mx_tile_axi.py",
    "uvm/tile",
    "scripts/run-uvm-tile.sh",
    "scripts/uvm-lib.sh",
    "scripts/formal.sh",
    "formal",
    "vectors/p3",
]

# Coverage: RTL + benches + vectors + the report tool. coverage_p3.md also depends on the model modules
# the offline classifier imports; naming them is not an edit of model/.
COVERAGE = [
    "rtl/mx_dot.sv",
    "rtl/mx_dot_props.sv",
    "uvm/mx_dot_if.sv",
    "uvm/mx_pkg.sv",
    "uvm/mx_tests_pkg.sv",
    "uvm/tb_top.sv",
    "uvm/tests",
    "uvm/tests.list",  # make uvm-all and make coverage read this file; uvm/tests/ does not include it
    "scripts/run-uvm.sh",
    "scripts/uvm-lib.sh",
    "vectors/directed.vec",
    "vectors/random_s1.vec",
    "tools/coverage_report.py",
]
COVERAGE_P3 = [
    "rtl/mx_dot.sv",
    "rtl/mx_dot_props.sv",
    "rtl/mx_dot8.sv",
    "rtl/mx_dot8_props.sv",
    "rtl/fp32_add.sv",
    "rtl/mx_pe.sv",
    "rtl/mx_pe_props.sv",
    "rtl/mx_tile.sv",
    "rtl/mx_csr.sv",
    "rtl/mx_tile_axi.sv",
    "rtl/mx_tile_axi_props.sv",
    "uvm/tile",
    "scripts/run-uvm-tile.sh",
    "scripts/uvm-lib.sh",
    "vectors/p3",
    "tools/coverage_report_tile.py",
    "model/mx8ref.py",
    "model/tileref.py",
    "model/mxref.py",
    "model/vecio.py",
]

# Formal: RTL + props + the formal files the run uses + formal.sh.
FORMAL = [
    "rtl/mx_dot.sv",
    "rtl/mx_dot_props.sv",
    "formal/mx_dot.sby",
    "formal/mx_dot_later.sv",
    "scripts/formal.sh",
]
FORMAL_P3 = [
    "rtl/mx_dot.sv",
    "rtl/mx_dot_props.sv",
    "rtl/mx_dot8.sv",
    "rtl/mx_dot8_props.sv",
    "rtl/fp32_add.sv",
    "rtl/mx_pe.sv",
    "rtl/mx_pe_props.sv",
    "rtl/mx_tile.sv",
    "rtl/mx_csr.sv",
    "rtl/mx_tile_axi.sv",
    "rtl/mx_tile_axi_props.sv",
    "formal",
    "scripts/formal.sh",
]

# ppa.md: these three files, plus the ORFS digest check. The doc names the commit by subject
# (`h1: synthesis comparison`), not the older "RTL as of e7c3e24" line: config.mk and constraint.sdc
# changed after e7c3e24 and match that synthesis commit. synth.sh and synth_metrics.py are not inputs.
PPA = ["rtl/mx_dot.sv", "synth/config.mk", "synth/constraint.sdc"]

# One entry per check. `case` is the pytest id. `paths` empty means a dated record: the commit must exist,
# and git diff is not run (an empty path list would diff the whole tree).
FRESHNESS = [
    {"doc": "docs/results/mutation.md", "case": "mutation-phase2",
     "pattern": r"Produced at commit `([0-9a-f]{7,40})`", "paths": PHASE2_MUTATION},
    {"doc": "docs/results/mutation.md", "case": "mutation-phase3",
     "pattern": r"Phase-3 results produced at commit `([0-9a-f]{7,40})`", "paths": PHASE3_MUTATION},
    {"doc": "docs/results/coverage.md", "case": "coverage",
     "pattern": r"Produced at commit `([0-9a-f]{7,40})`", "paths": COVERAGE, "require_clean": True},
    {"doc": "docs/results/coverage_p3.md", "case": "coverage-p3",
     "pattern": r"Produced at commit `([0-9a-f]{7,40})`", "paths": COVERAGE_P3, "require_clean": True},
    {"doc": "docs/results/formal.md", "case": "formal",
     "pattern": r"Produced at commit `([0-9a-f]{7,40})`", "paths": FORMAL, "require_clean": True},
    {"doc": "docs/results/formal_p3.md", "case": "formal-p3",
     "pattern": r"Produced at commit `([0-9a-f]{7,40})`", "paths": FORMAL_P3, "require_clean": True},
    {"doc": "docs/results/ppa.md", "case": "ppa",
     "pattern": r"written in the commit\s+`([^`]+)`", "paths": PPA, "orfs": True},
    {"doc": "docs/results/regress.md", "case": "regress",
     "pattern": r"Clean checkout tested: `([0-9a-f]{7,40})\b", "paths": []},
]

DELEGATED_DOCS = ("docs/results/ppa_p3.md",)
DELEGATED_DIRS = ("docs/results/ppa_p3/",)


def _git(*args, check=False):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=check)


def commit():
    return _git("rev-parse", "HEAD", check=True).stdout.strip()


def dirty():
    """True when `git status --porcelain` is non-empty. That includes untracked files and ignores gitignored ones."""
    return bool(_git("status", "--porcelain").stdout.strip())


def resolve_commit(text, pattern):
    m = re.search(pattern, text)
    if not m:
        raise LookupError(f"no commit matching {pattern}")
    token = m.group(1)
    if re.fullmatch(r"[0-9a-f]{7,40}", token):
        r = _git("rev-parse", "--verify", token + "^{commit}")
        if r.returncode != 0:
            raise LookupError(f"unknown commit {token}: {r.stderr.strip()}")
        return r.stdout.strip()
    r = _git("log", "-n", "1", "--format=%H", "--grep", f"^{token}$")
    sha = r.stdout.strip()
    if r.returncode != 0 or not sha:
        raise LookupError(f"no commit with subject {token!r}")
    return sha


def unchanged(rev, paths):
    """True when paths are identical at rev and HEAD. An empty list does not run git diff."""
    if not paths:
        return True
    r = _git("diff", "--quiet", rev, "HEAD", "--", *paths)
    if r.returncode not in (0, 1):
        raise RuntimeError(r.stderr.strip() or f"git diff failed ({r.returncode})")
    return r.returncode == 0


def orfs_matches(doc_text):
    """The ORFS digest quoted in the doc equals ORFS_IMAGE in scripts/env.sh."""
    env = (ROOT / "scripts/env.sh").read_text()
    pinned = re.search(r'^ORFS_IMAGE="([^"]+)"', env, re.M)
    quoted = re.search(r"openroad/orfs@sha256:[0-9a-f]{64}", doc_text)
    return bool(pinned and quoted and pinned.group(1) == quoted.group(0))


def _tool_env():
    env = os.environ.copy()
    bindir = str(ROOT / ".tools/oss-cad-suite/bin")
    env["PATH"] = bindir + os.pathsep + env.get("PATH", "")
    return env


def _first_line(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, env=_tool_env(), check=False)
    text = (r.stdout or r.stderr).strip()
    if not text:
        return f"{' '.join(cmd)} rc={r.returncode}"
    return text.splitlines()[0]


def tool_versions():
    env = (ROOT / "scripts/env.sh").read_text()
    uvm = re.search(r'^UVM_COMMIT="([0-9a-f]+)"', env, re.M)
    return {
        "Verilator": _first_line(["verilator", "--version"]),
        "Yosys": _first_line(["yosys", "-V"]),
        "SymbiYosys": _first_line(["sby", "--version"]),
        "Yices": _first_line(["yices", "--version"]),
        "Python": _first_line(["python3", "--version"]),
        "UVM": uvm.group(1) if uvm else "unknown",
    }


def header(command):
    """Markdown block: commit, dirty flag, command, tool versions."""
    flag = "true" if dirty() else "false"
    lines = [
        f"Produced at commit `{commit()}` (dirty: {flag}).",
        "",
        f"Command: `{command}`.",
        "",
        "Tools:",
    ]
    for name, ver in tool_versions().items():
        lines.append(f"- {name}: {ver}")
    lines.append("")
    return "\n".join(lines)


def is_delegated(rel):
    rel = rel.replace("\\", "/")
    if rel in DELEGATED_DOCS:
        return True
    return any(rel.startswith(p) for p in DELEGATED_DIRS)


def results_files():
    root = ROOT / "docs/results"
    if not root.is_dir():
        return []
    return sorted(p.relative_to(ROOT).as_posix() for p in root.rglob("*") if p.is_file())
