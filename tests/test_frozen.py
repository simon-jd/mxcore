"""mx_dot is frozen in phase 3 (the H3 project drives it): its header matches ../contracts/mx_dot.md and the RTL
and its properties are unchanged since the end of phase 2."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT.parent / "contracts" / "mx_dot.md"
PHASE2_END = "9a2f18f"  # h1: independent review (last phase-2 commit)


def header(text: str) -> list[str]:
    m = re.search(r"module mx_dot\s*#\((.*?)\)\s*\((.*?)\);", text, re.S)
    assert m, "mx_dot header not found"
    body = re.sub(r"//[^\n]*|/\*.*?\*/", "", m.group(1) + "," + m.group(2), flags=re.S)
    return [re.sub(r"\s+", " ", p).strip() for p in body.split(",") if p.strip()]


@pytest.mark.skipif(not CONTRACT.exists(), reason="shared contract not present next to the repository")
def test_ports_match_contract():
    want = header(CONTRACT.read_text())
    got = header((ROOT / "rtl/mx_dot.sv").read_text())
    assert got == want


def test_mx_dot_unchanged_since_phase2():
    r = subprocess.run(["git", "-C", str(ROOT), "diff", "--quiet", PHASE2_END, "--",
                        "rtl/mx_dot.sv", "rtl/mx_dot_props.sv", "vectors/directed.vec", "vectors/random_s1.vec"])
    assert r.returncode == 0, "mx_dot RTL, its properties or the MXFP4 vectors changed in phase 3"


def run_port_check(contracts: Path) -> subprocess.CompletedProcess:
    """test_ports_match_contract in a fresh pytest, as regress.sh runs it: MXCORE_CONTRACTS=contracts and
    MXCORE_REQUIRE_CONTRACT=1."""
    env = dict(os.environ, MXCORE_CONTRACTS=str(contracts), MXCORE_REQUIRE_CONTRACT="1")
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
                           f"{Path(__file__).resolve()}::test_ports_match_contract"],
                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)


def test_missing_contract_fails_when_required(tmp_path):
    """Review M1: in a clean clone the shared contract is not next to the repository. Under regress
    (MXCORE_REQUIRE_CONTRACT=1) that is a failure, not a silent skip."""
    r = run_port_check(tmp_path)
    assert r.returncode == 1 and "1 failed" in r.stdout, r.stdout


def test_port_check_uses_mxcore_contracts(tmp_path):
    """The check compares against the contract MXCORE_CONTRACTS points at: one renamed port there fails it."""
    m = re.search(r"module mx_dot\s*#\(.*?\)\s*\(.*?\);", (ROOT / "rtl/mx_dot.sv").read_text(), re.S)
    (tmp_path / "mx_dot.md").write_text("```systemverilog\n" + m.group(0).replace("in_ready", "in_rdy") + "\n```\n")
    r = run_port_check(tmp_path)
    assert r.returncode == 1 and "1 failed" in r.stdout, r.stdout


def test_regress_requires_the_contract():
    """scripts/regress.sh points the check at the shared contracts next to this checkout and requires them, before
    its first step runs in the clone."""
    src = (ROOT / "scripts/regress.sh").read_text()
    first_step = src.index("\nstep ")
    m = re.search(r"^export MXCORE_CONTRACTS=\S*\$ROOT/\.\./contracts", src, re.M)
    assert m and m.start() < first_step, "regress.sh must export MXCORE_CONTRACTS=$ROOT/../contracts"
    m = re.search(r"^export MXCORE_REQUIRE_CONTRACT=1$", src, re.M)
    assert m and m.start() < first_step, "regress.sh must export MXCORE_REQUIRE_CONTRACT=1"
