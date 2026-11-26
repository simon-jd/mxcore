"""Static checks for the cocotb Makefile knobs (review M2, I12, and the PROPS=0 black-box switch).

No simulation: the file is parsed. A run that needs Verilator goes through tests/cocotb/Makefile itself.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAKEFILE = ROOT / "tests" / "cocotb" / "Makefile"


def _text():
    return MAKEFILE.read_text()


def _code_lines(text):
    """Makefile lines with comments stripped, so a mention in a comment does not count."""
    lines = []
    for line in text.splitlines():
        code = line.split("#", 1)[0].strip()
        if code:
            lines.append(code)
    return lines


def test_verilator_bin_dir_not_path():
    """Verilator comes from VERILATOR_BIN_DIR. The suite bin is not put on PATH (M2)."""
    text = _text()
    code = _code_lines(text)
    bin_dir = [ln for ln in code if "VERILATOR_BIN_DIR" in ln]
    assert bin_dir, "tests/cocotb/Makefile must set VERILATOR_BIN_DIR"
    assert any(".tools/oss-cad-suite/bin" in ln for ln in bin_dir)
    for ln in code:
        if "PATH" in ln and "oss-cad-suite" in ln:
            raise AssertionError(f"suite bin must not be added to PATH: {ln}")


def test_rand_reset_is_runtime_plusarg():
    """+verilator+rand+reset+2 is passed to the sim, not only to verilator -cc (I12)."""
    code = _code_lines(_text())
    hits = [ln for ln in code if "rand+reset+2" in ln]
    assert hits, "missing +verilator+rand+reset+2"
    assert any("SIM_ARGS" in ln or "COCOTB_PLUSARGS" in ln for ln in hits), hits
    assert not any(ln.startswith("EXTRA_ARGS") and "SIM_ARGS" not in ln for ln in hits), hits


def test_props_switch_defaults_on_and_filters():
    """PROPS=0 drops every *_props.sv file. The default still compiles them."""
    text = _text()
    assert re.search(r"^PROPS\s*\?=\s*1\s*$", text, re.M), "PROPS must default to 1"
    assert re.search(r"^ifeq\s*\(\$\(PROPS\),0\)\s*$", text, re.M)
    window = text.split("ifeq ($(PROPS),0)", 1)[1].split("endif", 1)[0]
    assert "filter-out" in window and "%_props.sv" in window, window
    assert "VERILOG_SOURCES" in window
    # the per-TOP lists still name the property files; the switch removes them
    for name in ("mx_dot_props.sv", "mx_dot8_props.sv", "mx_tile_axi_props.sv"):
        assert name in text, name
    sim = [ln for ln in _code_lines(text) if ln.startswith("SIM_BUILD")]
    assert sim and "PROPS" in sim[0], sim  # a black-box build must not reuse the props binary


def test_hang_guard_requires_bench_bound():
    """The hang guard builds black-box and passes only if the bench bound fired.

    A property $stop also fails every test. That must not satisfy the guard.
    """
    script = ROOT / "scripts" / "check-bench-guards.sh"
    code = _code_lines(script.read_text())
    hang = [ln for ln in code if "make" in ln and "cocotb" in ln and "cocotb-tile" not in ln]
    assert hang, "hang guard must invoke make cocotb"
    assert any("PROPS=0" in ln for ln in hang), hang
    assert any("no input handshake" in ln for ln in code)
    assert any("u_props.h_count" in ln for ln in code)
    assert any("sim_build_noprops" in ln for ln in code)

