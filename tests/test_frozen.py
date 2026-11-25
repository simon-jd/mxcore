"""mx_dot is frozen in phase 3 (the H3 project drives it): its header matches ../contracts/mx_dot.md and the RTL
and its properties are unchanged since the end of phase 2."""
import re
import subprocess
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
